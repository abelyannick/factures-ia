import re  # Expressions régulières
from pathlib import Path  # Chemins

from fastapi import HTTPException, UploadFile  # Erreurs HTTP et fichier reçu
from sqlalchemy.orm import Session  # Session de base de données

from app.config import settings  # Paramètres (dossiers)
from app.models.classification import Classification  # Table des classifications
from app.models.controle import Controle  # Table des contrôles
from app.models.document import Document  # Table des documents
from app.models.extraction import Extraction  # Table des extractions
from app.models.imputation import Imputation  # Table des imputations
from app.schemas.document import DocumentUpdate  # Modifications autorisées sur un document
from app.schemas.extraction import ExtractionUpdate  # Corrections autorisées sur une extraction
from app.services.classification import classifier_document  # Pour recalculer la classification
from app.services.controle import controler_document  # Pour recalculer le contrôle
from app.services.ecritures import regenerer_ecriture_si_existe, supprimer_ecriture  # Gestion de l'écriture enregistrée
from app.services.extraction import luhn_valide  # Contrôle de la clé d'un SIRET
from app.services.historique import journaliser  # Journal des traitements
from app.services.import_documents import sauvegarder_fichier  # Sauvegarde d'un fichier validé
from app.services.imputation import imputer_document  # Pour recalculer l'imputation


def trouver_document(document_id: int, db: Session) -> Document:  # Cherche un document ou renvoie une erreur 404
    document = db.query(Document).filter(Document.id == document_id).first()  # Recherche par id
    if document is None:  # Introuvable
        raise HTTPException(status_code=404, detail="Document introuvable.")  # Erreur 404
    return document  # Sinon on le renvoie


def supprimer_fichier(chemin: Path):  # Supprime un fichier sans jamais planter
    try:  # On tente
        chemin.unlink(missing_ok=True)  # Suppression (pas d'erreur si le fichier n'existe plus)
    except OSError:  # Fichier verrouillé par un autre programme (Windows)
        pass  # On ignore : la base reste cohérente


def supprimer_fichiers_derives(document_id: int):  # Supprime les fichiers produits par l'extraction
    supprimer_fichier(settings.DOSSIER_PROCESSED / f"doc_{document_id}.txt")  # Texte extrait
    for image in settings.DOSSIER_PROCESSED.glob(f"doc_{document_id}_page_*.png"):  # Images nettoyées pour l'OCR
        supprimer_fichier(image)  # Suppression de chaque image


def supprimer_resultats(document_id: int, db: Session):  # Efface tous les résultats d'un document (pas le document)
    supprimer_ecriture(document_id, db)  # Validation, lignes d'écriture et écriture
    db.query(Controle).filter(Controle.document_id == document_id).delete()  # Contrôle
    db.query(Imputation).filter(Imputation.document_id == document_id).delete()  # Imputation
    db.query(Classification).filter(Classification.document_id == document_id).delete()  # Classification
    db.query(Extraction).filter(Extraction.document_id == document_id).delete()  # Extraction


def reimputer_si_existe(document_id: int, db: Session):  # Recalcule l'imputation (puis l'écriture) si elle existait
    imputation = db.query(Imputation).filter(Imputation.document_id == document_id).first()  # Imputation actuelle ?
    if imputation is None:  # Pas d'imputation
        return  # Rien à faire
    try:  # Le recalcul peut devenir impossible
        nouvelle = imputer_document(document_id, db, imputation.sens_impose)  # On recalcule en gardant le sens imposé éventuel
        journaliser(db, document_id, "imputation", f"Recalcul automatique : {nouvelle.compte_principal} (confiance {round(nouvelle.confiance * 100)} %)")  # Journal
        regenerer_ecriture_si_existe(document_id, db)  # On régénère l'écriture qui en dépend
    except HTTPException:  # Ex. le document est devenu un devis : plus d'imputation possible
        db.rollback()  # On annule
        supprimer_ecriture(document_id, db)  # L'écriture n'est plus valable
        db.query(Imputation).filter(Imputation.document_id == document_id).delete()  # L'imputation non plus
        db.commit()  # Validation
        journaliser(db, document_id, "imputation", "Imputation et écriture supprimées : le document n'est plus imputable", succes=False)  # Journal


def reclasser_si_existe(document_id: int, db: Session):  # Recalcule la classification (puis imputation, écriture) si elles existaient
    existe = db.query(Classification).filter(Classification.document_id == document_id).first()  # Classification actuelle ?
    if existe is not None:  # Le document était déjà classé
        nouvelle = classifier_document(document_id, db)  # On la recalcule pour rester cohérent
        journaliser(db, document_id, "classification", f"Recalcul automatique : {nouvelle.type_final} (confiance {round(nouvelle.confiance * 100)} %)")  # Journal
        reimputer_si_existe(document_id, db)  # Puis on recalcule ce qui en dépend


def recontroler_si_existe(document_id: int, db: Session):  # Recalcule le contrôle s'il existait déjà
    existe = db.query(Controle).filter(Controle.document_id == document_id).first()  # Contrôle actuel ?
    if existe is not None:  # Le document était déjà contrôlé
        nouveau = controler_document(document_id, db)  # On le recalcule pour rester cohérent
        journaliser(db, document_id, "controle", f"Recalcul automatique : {nouveau.statut}, confiance {round(nouveau.confiance_globale * 100)} %")  # Journal


def supprimer_document(document_id: int, db: Session) -> dict:  # Supprime un document et tout ce qui en dépend
    document = trouver_document(document_id, db)  # On vérifie qu'il existe
    chemin = Path(document.chemin)  # Chemin du fichier original
    supprimer_resultats(document_id, db)  # Tous les résultats
    db.delete(document)  # Puis le document lui-même
    db.commit()  # Tout est validé d'un coup : tout ou rien
    supprimer_fichier(chemin)  # Seulement après la base : suppression du fichier original
    supprimer_fichiers_derives(document_id)  # Suppression du texte et des images dérivés
    return {"message": "Document supprimé.", "id": document_id}  # Confirmation


def modifier_document(document_id: int, modifs: DocumentUpdate, db: Session) -> Document:  # Modifie le nom ou la catégorie
    document = trouver_document(document_id, db)  # On vérifie qu'il existe
    changements = modifs.model_dump(exclude_unset=True)  # Uniquement les champs réellement envoyés
    if changements.get("nom_original"):  # Nouveau nom envoyé
        document.nom_original = changements["nom_original"]  # Nom affiché (le fichier sur le disque garde son nom unique)
    if changements.get("categorie"):  # Nouvelle catégorie envoyée
        document.categorie = changements["categorie"]  # On l'enregistre
        classification = db.query(Classification).filter(Classification.document_id == document_id).first()  # Classification existante ?
        if classification is not None:  # Le document était déjà classé
            classification.categorie_declaree = document.categorie  # On met à jour la catégorie déclarée
            classification.concordance = (classification.type_document == document.categorie)  # On recalcule l'accord
    db.commit()  # Validation en base
    db.refresh(document)  # Rechargement
    return document  # On renvoie le document modifié


def remplacer_fichier(document_id: int, fichier: UploadFile, db: Session) -> Document:  # Remplace le fichier d'un document
    document = trouver_document(document_id, db)  # On vérifie qu'il existe
    nom_stocke, chemin, extension, taille, format_detecte, empreinte = sauvegarder_fichier(fichier, db, document_id)  # Validation, refus si le contenu existe déjà ailleurs, sauvegarde
    ancien_chemin = Path(document.chemin)  # On retient l'ancien fichier
    try:  # On protège les écritures en base
        supprimer_resultats(document_id, db)  # Tous les résultats deviennent faux
        document.nom_original = fichier.filename  # Nouveau nom d'origine
        document.nom_stocke = nom_stocke  # Nouveau nom unique
        document.chemin = str(chemin)  # Nouveau chemin
        document.extension = extension  # Nouvelle extension
        document.taille_octets = taille  # Nouvelle taille
        document.format_detecte = format_detecte  # Nouveau format
        document.empreinte = empreinte  # Nouvelle empreinte
        document.statut = "importe"  # Retour au statut initial : tout est à refaire
        db.commit()  # Validation en base
    except Exception:  # Si la base échoue
        db.rollback()  # On annule
        supprimer_fichier(chemin)  # On supprime le nouveau fichier devenu orphelin
        raise  # On relance l'erreur
    supprimer_fichier(ancien_chemin)  # Après la base : suppression de l'ancien fichier
    supprimer_fichiers_derives(document_id)  # Suppression de l'ancien texte et des anciennes images
    db.refresh(document)  # Rechargement
    return document  # On renvoie le document mis à jour


def corriger_extraction(document_id: int, corrections: ExtractionUpdate, db: Session) -> Extraction:  # Corrige ou saisit les champs à la main
    document = trouver_document(document_id, db)  # On vérifie que le document existe
    donnees = corrections.model_dump(exclude_unset=True)  # Uniquement les champs réellement envoyés
    if not donnees:  # Rien à corriger
        raise HTTPException(status_code=400, detail="Aucune correction envoyée.")  # Refus

    if donnees.get("siret") is not None:  # Un SIRET a été envoyé
        siret = re.sub(r"\D", "", donnees["siret"])  # On garde uniquement les chiffres
        if len(siret) != 14 or not luhn_valide(siret):  # 14 chiffres et clé de contrôle correcte ?
            raise HTTPException(status_code=422, detail="SIRET invalide (14 chiffres, clé de contrôle incorrecte).")  # Refus
        donnees["siret"] = siret  # SIRET nettoyé

    extraction = db.query(Extraction).filter(Extraction.document_id == document_id).first()  # Extraction existante ?
    if extraction is None:  # Aucune extraction : saisie entièrement manuelle (utile si l'OCR a échoué)
        extraction = Extraction(document_id=document_id, methode="manuel")  # Nouvelle ligne, méthode "manuel"
        db.add(extraction)  # Ajout à la session
    for champ, valeur in donnees.items():  # Pour chaque correction
        setattr(extraction, champ, valeur)  # On l'applique
    extraction.corrige_manuellement = True  # On protège ces corrections contre l'écrasement
    if document.statut == "importe":  # Document sans extraction jusque-là
        document.statut = "extrait"  # Il passe au statut "extrait"
    db.commit()  # Validation en base

    reclasser_si_existe(document_id, db)  # Recalcul automatique : classification, imputation, écriture
    recontroler_si_existe(document_id, db)  # Recalcul automatique du contrôle
    db.refresh(extraction)  # Rechargement
    return extraction  # On renvoie l'extraction corrigée