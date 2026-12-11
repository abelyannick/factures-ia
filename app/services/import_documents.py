import hashlib  # Calcul de l'empreinte SHA-256 d'un fichier
import uuid  # Pour générer des noms de fichiers uniques
from pathlib import Path  # Manipulation de chemins
from typing import Optional  # Valeur possiblement absente

import pymupdf  # PyMuPDF : lit les PDF et en extrait le texte
from fastapi import HTTPException, UploadFile  # Erreurs HTTP et type du fichier reçu
from PIL import Image  # Pillow : sert à vérifier qu'une image est valide
from sqlalchemy.exc import IntegrityError  # Erreur levée si la base refuse un doublon
from sqlalchemy.orm import Session  # Type d'une session de base de données

from app.config import settings  # Paramètres (dossier de stockage, taille max)
from app.models.document import Document  # Notre table SQL

EXTENSIONS_IMAGES = {".jpg", ".jpeg", ".png"}  # Extensions d'images acceptées
EXTENSIONS_AUTORISEES = EXTENSIONS_IMAGES | {".pdf"}  # Toutes les extensions acceptées
CATEGORIES_AUTORISEES = {"facture", "avoir", "devis", "recu", "autre"}  # Types de documents acceptés
SEUIL_CARACTERES = 50  # En dessous de 50 caractères de texte, on considère le PDF comme scanné


def detecter_format(chemin: Path) -> str:  # Détermine le format réel du fichier déjà sauvegardé
    if chemin.suffix.lower() in EXTENSIONS_IMAGES:  # Si c'est une image
        with Image.open(chemin) as image:  # On tente de l'ouvrir
            image.verify()  # Lève une erreur si l'image est corrompue
        return "image"  # Format détecté : image
    with pymupdf.open(chemin) as pdf:  # Sinon c'est un PDF : on l'ouvre
        texte = "".join(page.get_text() for page in pdf)  # On assemble le texte de toutes les pages
    if len(texte.strip()) >= SEUIL_CARACTERES:  # Assez de texte sélectionnable
        return "pdf_natif"  # PDF natif
    return "pdf_scanne"  # Sinon : PDF fait d'images, il faudra de l'OCR


def completer_empreintes(db: Session):  # Calcule l'empreinte des anciens documents qui n'en ont pas encore
    sans_empreinte = db.query(Document).filter(Document.empreinte.is_(None)).order_by(Document.id).all()  # Documents sans empreinte (du plus ancien au plus récent)
    if not sans_empreinte:  # Tous les documents ont déjà une empreinte
        return  # Rien à faire
    deja_prises = {e for (e,) in db.query(Document.empreinte).filter(Document.empreinte.isnot(None)).all()}  # Empreintes déjà enregistrées
    for document in sans_empreinte:  # Pour chaque ancien document
        try:  # Le fichier peut avoir disparu
            empreinte = hashlib.sha256(Path(document.chemin).read_bytes()).hexdigest()  # Empreinte calculée depuis le fichier sur le disque
        except OSError:  # Fichier introuvable ou illisible
            continue  # On passe au suivant
        if empreinte in deja_prises:  # Doublon historique (importé deux fois avant cette règle)
            continue  # On laisse vide : le plus ancien garde l'empreinte
        document.empreinte = empreinte  # On enregistre l'empreinte
        deja_prises.add(empreinte)  # On la marque comme prise
    db.commit()  # Validation en base


def verifier_doublon(empreinte: str, db: Session, ignorer_id: Optional[int] = None):  # Refuse un fichier déjà importé
    completer_empreintes(db)  # On s'assure que les anciens documents ont leur empreinte
    existant = db.query(Document).filter(Document.empreinte == empreinte).first()  # Un document a-t-il déjà ce contenu ?
    if existant is None:  # Fichier nouveau
        return  # Tout est bon
    if existant.id == ignorer_id:  # Remplacement par le fichier qu'a déjà ce document
        raise HTTPException(status_code=409, detail="C'est déjà le fichier actuel de ce document.")  # Refus
    raise HTTPException(  # Fichier déjà présent dans un autre document
        status_code=409,
        detail=f"Ce fichier a déjà été importé (document #{existant.id} « {existant.nom_original} »). Un même fichier ne peut être importé qu'une seule fois.",
    )


def sauvegarder_fichier(fichier: UploadFile, db: Session, ignorer_id: Optional[int] = None):  # Valide le fichier, vérifie qu'il est nouveau, l'écrit dans data/raw
    extension = Path(fichier.filename).suffix.lower()  # Extension du fichier envoyé
    if extension not in EXTENSIONS_AUTORISEES:  # Extension non autorisée ?
        raise HTTPException(status_code=400, detail="Format non accepté (PDF, JPG, PNG uniquement).")  # Refus

    contenu = fichier.file.read()  # Contenu du fichier en octets
    if len(contenu) == 0:  # Fichier vide ?
        raise HTTPException(status_code=400, detail="Le fichier est vide.")  # Refus
    if len(contenu) > settings.TAILLE_MAX_MO * 1024 * 1024:  # Fichier trop gros ?
        raise HTTPException(status_code=413, detail=f"Fichier trop volumineux (max {settings.TAILLE_MAX_MO} Mo).")  # Refus

    empreinte = hashlib.sha256(contenu).hexdigest()  # Empreinte unique du contenu (64 caractères)
    verifier_doublon(empreinte, db, ignorer_id)  # Refus immédiat si ce contenu existe déjà (avant d'écrire quoi que ce soit)

    settings.DOSSIER_RAW.mkdir(parents=True, exist_ok=True)  # On crée data/raw si besoin
    nom_stocke = f"{uuid.uuid4().hex}{extension}"  # Nom unique sur le disque
    chemin = settings.DOSSIER_RAW / nom_stocke  # Chemin complet
    chemin.write_bytes(contenu)  # On écrit le fichier

    try:  # On tente de détecter le format réel
        format_detecte = detecter_format(chemin)  # pdf_natif, pdf_scanne ou image
    except Exception:  # Fichier illisible ou corrompu
        chemin.unlink(missing_ok=True)  # On supprime ce qu'on vient d'écrire
        raise HTTPException(status_code=400, detail="Fichier illisible ou corrompu.")  # Refus
    return nom_stocke, chemin, extension, len(contenu), format_detecte, empreinte  # Tout ce qu'il faut pour la base


def importer_document(fichier: UploadFile, categorie: str, db: Session) -> Document:  # Import d'un nouveau document
    categorie = categorie.lower()  # Catégorie en minuscules
    if categorie not in CATEGORIES_AUTORISEES:  # Catégorie inconnue ?
        raise HTTPException(status_code=400, detail="Catégorie invalide.")  # Refus

    nom_stocke, chemin, extension, taille, format_detecte, empreinte = sauvegarder_fichier(fichier, db)  # Validation, contrôle du doublon et sauvegarde

    document = Document(  # Ligne à insérer dans la table
        nom_original=fichier.filename,  # Nom d'origine
        nom_stocke=nom_stocke,  # Nom unique sur le disque
        chemin=str(chemin),  # Chemin en texte
        extension=extension,  # Extension
        taille_octets=taille,  # Taille
        format_detecte=format_detecte,  # Format détecté
        categorie=categorie,  # Catégorie choisie
        empreinte=empreinte,  # Empreinte du contenu
    )
    try:  # On protège l'écriture en base
        db.add(document)  # Ajout à la session
        db.commit()  # Validation : la ligne est écrite
    except IntegrityError:  # La base a refusé : un autre import identique vient d'aboutir
        db.rollback()  # On annule
        chemin.unlink(missing_ok=True)  # On supprime le fichier devenu orphelin
        raise HTTPException(status_code=409, detail="Ce fichier vient d'être importé : un même fichier ne peut être importé qu'une seule fois.")  # Refus
    except Exception:  # Autre erreur de base
        db.rollback()  # On annule
        chemin.unlink(missing_ok=True)  # On supprime le fichier devenu orphelin
        raise  # On relance l'erreur
    db.refresh(document)  # Rechargement (id et date générés)
    return document  # On renvoie le document créé