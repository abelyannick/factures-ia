import hashlib  # Empreintes SHA-256
import json  # Mise en forme stable du contenu à hacher
from contextlib import contextmanager  # Permet de créer un bloc "with" personnalisé
from datetime import datetime  # Date de l'action
from typing import Optional  # Valeur possiblement absente

from fastapi import HTTPException  # Erreurs HTTP
from sqlalchemy import text  # Requêtes SQL brutes (verrou)
from sqlalchemy.orm import Session  # Session de base de données

from app.models.document import Document  # Table des documents
from app.models.historique import Historique  # Table du journal

EMPREINTE_ORIGINE = "0" * 64  # Empreinte fictive qui précède la toute première ligne protégée
VERROU_JOURNAL = 424242  # Numéro du verrou PostgreSQL : une seule écriture de journal à la fois


def champs_ligne(ligne: Historique) -> list:  # Les champs protégés par l'empreinte
    return [  # Toute modification d'un de ces champs change l'empreinte
        ligne.date_action.isoformat(), ligne.document_id, ligne.nom_document, ligne.action, ligne.detail,
        ligne.succes, ligne.utilisateur_id, ligne.nom_utilisateur, ligne.adresse_ip,
    ]


def calculer_empreinte(precedente: str, ligne: Historique) -> str:  # Empreinte = SHA-256(précédente + contenu)
    contenu = json.dumps([precedente] + champs_ligne(ligne), ensure_ascii=False, separators=(",", ":"))  # Texte stable et reproductible
    return hashlib.sha256(contenu.encode("utf-8")).hexdigest()  # Empreinte de 64 caractères


def journaliser(db: Session, document_id: Optional[int], action: str, detail: str, succes: bool = True, nom: Optional[str] = None, commit: bool = True, utilisateur: Optional[dict] = None, ip: Optional[str] = None):  # Ajoute une ligne au journal
    if nom is None and document_id is not None:  # Nom non fourni
        document = db.query(Document).filter(Document.id == document_id).first()  # On le retrouve
        nom = document.nom_original if document else None  # Nom du document (ou rien s'il n'existe plus)
    acteur = utilisateur or db.info.get("utilisateur") or {}  # Qui agit : explicite, sinon l'utilisateur connecté de la requête
    ligne = Historique(  # Nouvelle ligne de journal
        document_id=document_id, nom_document=nom, action=action, detail=detail[:2000], succes=succes,
        date_action=datetime.now(),  # Date fixée ici (elle fait partie de l'empreinte)
        utilisateur_id=acteur.get("id"), nom_utilisateur=acteur.get("nom"),  # Auteur de l'action
        adresse_ip=ip or db.info.get("ip"),  # Adresse IP
    )
    db.execute(text("SELECT pg_advisory_xact_lock(:cle)"), {"cle": VERROU_JOURNAL})  # Verrou : deux écritures simultanées ne peuvent pas fourcher la chaîne
    db.flush()  # On rend visibles les lignes encore en attente dans cette transaction
    dernier = db.query(Historique).order_by(Historique.id.desc()).first()  # Dernière ligne du journal
    precedente = dernier.empreinte if dernier is not None and dernier.empreinte else EMPREINTE_ORIGINE  # Son empreinte (ou l'origine)
    ligne.empreinte_precedente = precedente  # Lien avec la ligne précédente
    ligne.empreinte = calculer_empreinte(precedente, ligne)  # Empreinte de cette ligne
    db.add(ligne)  # Ajout à la session
    if commit:  # Validation immédiate (sauf si l'appelant valide lui-même)
        db.commit()  # Écriture en base (libère aussi le verrou)


@contextmanager  # Transforme cette fonction en bloc "with tracer(...):"
def tracer(db: Session, document_id: Optional[int], action: str, nom: Optional[str] = None):  # Journalise automatiquement les échecs
    try:  # On exécute le bloc protégé
        yield  # Le code du bloc "with" s'exécute ici
    except HTTPException as erreur:  # Erreur prévue (fichier refusé, étape manquante...)
        db.rollback()  # On annule les écritures en cours
        journaliser(db, document_id, action, f"Échec : {erreur.detail}", succes=False, nom=nom)  # On note l'échec
        raise  # On relance l'erreur pour que l'utilisateur la voie
    except Exception as erreur:  # Erreur imprévue
        db.rollback()  # On annule les écritures en cours
        journaliser(db, document_id, action, f"Erreur interne : {type(erreur).__name__}", succes=False, nom=nom)  # On note l'échec
        raise  # On relance l'erreur


def verifier_chaine(db: Session) -> dict:  # Contrôle l'intégrité de tout le journal
    non_protegees, verifiees, precedente, derniere = 0, 0, None, None  # Compteurs et mémoire de la boucle
    for ligne in db.query(Historique).order_by(Historique.id).all():  # Toutes les lignes, dans l'ordre
        if ligne.empreinte is None:  # Ligne sans empreinte
            if verifiees > 0:  # Au milieu de la chaîne : anormal
                return resultat_chaine(False, verifiees, non_protegees, ligne.id, "Ligne sans empreinte au milieu de la chaîne : journal modifié.", derniere)  # Anomalie
            non_protegees += 1  # Ancienne ligne d'avant la mise en place de la sécurité
            continue  # Suivante
        if precedente is None and ligne.empreinte_precedente != EMPREINTE_ORIGINE:  # Première ligne protégée mal rattachée
            return resultat_chaine(False, verifiees, non_protegees, ligne.id, "Le début de la chaîne a été altéré.", derniere)  # Anomalie
        if precedente is not None and ligne.empreinte_precedente != precedente:  # Rupture entre deux lignes
            return resultat_chaine(False, verifiees, non_protegees, ligne.id, "Chaîne rompue : une ligne a été supprimée ou insérée juste avant celle-ci.", derniere)  # Anomalie
        if calculer_empreinte(ligne.empreinte_precedente, ligne) != ligne.empreinte:  # Contenu différent de l'original
            return resultat_chaine(False, verifiees, non_protegees, ligne.id, "Contenu de la ligne modifié après coup.", derniere)  # Anomalie
        precedente, derniere, verifiees = ligne.empreinte, ligne.empreinte, verifiees + 1  # Maillon valide
    return resultat_chaine(True, verifiees, non_protegees, None, "Journal intègre : aucune modification détectée.", derniere)  # Tout est bon


def resultat_chaine(integre, verifiees, non_protegees, anomalie_id, message, derniere) -> dict:  # Met en forme le résultat
    return {  # Dictionnaire de réponse
        "integre": integre, "lignes_verifiees": verifiees, "lignes_anterieures_non_protegees": non_protegees,
        "premiere_anomalie_id": anomalie_id, "message": message, "derniere_empreinte": derniere,
    }