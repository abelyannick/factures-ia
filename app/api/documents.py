from pathlib import Path  # Chemins
from typing import List, Literal, Optional  # Types : liste, valeurs imposées, valeur optionnelle

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile  # Outils FastAPI
from fastapi.responses import FileResponse  # Pour renvoyer un fichier à télécharger
from sqlalchemy.orm import Session  # Type de session

from app.services.auth import controle_acces  # Contrôle d'accès selon le rôle
from app.database import get_db  # Fournisseur de session
from app.models.classification import Classification  # Table des classifications
from app.models.controle import Controle  # Table des contrôles
from app.models.document import Document  # Table des documents
from app.models.ecriture import Ecriture  # Table des écritures
from app.models.extraction import Extraction  # Table des extractions
from app.models.historique import Historique  # Table du journal
from app.models.imputation import Imputation  # Table des imputations
from app.models.validation import Validation  # Table des validations
from app.schemas.classification import ClassificationOut  # Réponse d'une classification
from app.schemas.controle import ControleOut, EcritureOut  # Réponses : contrôle et écriture prévisionnelle
from app.schemas.document import DocumentOut, DocumentUpdate  # Réponse et modifications d'un document
from app.schemas.dossier import DossierOut  # Réponse du dossier complet
from app.schemas.ecriture import EcritureStockeeOut  # Réponse d'une écriture enregistrée
from app.schemas.extraction import ExtractionOut, ExtractionUpdate  # Réponse et corrections d'une extraction
from app.schemas.historique import HistoriqueOut  # Réponse d'une ligne de journal
from app.schemas.imputation import ImputationOut  # Réponse d'une imputation
from app.schemas.validation import ValidationIn, ValidationOut  # Entrée et réponse d'une validation
from app.services.classification import classifier_document  # Logique de classification
from app.services.controle import controler_document  # Logique de contrôle
from app.services.dossier import construire_dossier  # Dossier complet
from app.services.ecritures import previsualiser_ecriture, regenerer_ecriture_si_existe, sauvegarder_ecriture  # Logique d'écriture
from app.services.extraction import extraire_document  # Logique d'extraction
from app.services.gestion_documents import (  # Logique de gestion
    corriger_extraction, modifier_document, recontroler_si_existe, reclasser_si_existe, remplacer_fichier, supprimer_document,
)
from app.services.historique import journaliser, tracer  # Journal des traitements
from app.services.import_documents import importer_document  # Logique d'import
from app.services.imputation import imputer_document  # Logique d'imputation
from app.services.validation import valider_document  # Logique de validation

router = APIRouter(prefix="/documents", tags=["Documents"], dependencies=[Depends(controle_acces)])  # Connexion obligatoire sur toutes les routes ; rôle exigé selon la méthode

def lire_ou_404(db: Session, modele, document_id: int, message: str):  # Lit la ligne liée à un document, ou erreur 404
    objet = db.query(modele).filter(modele.document_id == document_id).first()  # Recherche
    if objet is None:  # Rien trouvé
        raise HTTPException(status_code=404, detail=message)  # Erreur 404
    return objet  # Sinon on le renvoie


# ---------- DOCUMENT ----------
@router.post("/import", response_model=DocumentOut)  # POST /documents/import
def importer(fichier: UploadFile = File(...), categorie: str = Form("facture"), db: Session = Depends(get_db)):
    with tracer(db, None, "import", nom=fichier.filename):  # Les refus (doublon, format...) sont journalisés
        document = importer_document(fichier, categorie, db)  # Import
    journaliser(db, document.id, "import", f"Importé ({document.format_detecte}, catégorie {document.categorie}, {document.taille_octets} octets)")  # Journal
    return document  # On renvoie le document


@router.get("/", response_model=List[DocumentOut])  # GET /documents/
def lister(db: Session = Depends(get_db)):
    return db.query(Document).order_by(Document.date_import.desc()).all()  # Du plus récent au plus ancien


@router.get("/{document_id}", response_model=DocumentOut)  # GET /documents/3
def detail(document_id: int, db: Session = Depends(get_db)):
    document = db.query(Document).filter(Document.id == document_id).first()  # Recherche par id
    if document is None:  # Introuvable
        raise HTTPException(status_code=404, detail="Document introuvable.")  # Erreur 404
    return document  # Sinon on le renvoie


@router.patch("/{document_id}", response_model=DocumentOut)  # PATCH /documents/3 : modifier nom ou catégorie
def modifier(document_id: int, modifs: DocumentUpdate, db: Session = Depends(get_db)):
    with tracer(db, document_id, "modification"):  # Journal des échecs
        document = modifier_document(document_id, modifs, db)  # Modification
    journaliser(db, document_id, "modification", "Infos modifiées : " + ", ".join(modifs.model_dump(exclude_unset=True)))  # Journal
    return document  # On renvoie le document


@router.put("/{document_id}/fichier", response_model=DocumentOut)  # PUT /documents/3/fichier : remplacer le fichier
def remplacer(document_id: int, fichier: UploadFile = File(...), db: Session = Depends(get_db)):
    with tracer(db, document_id, "remplacement"):  # Journal des échecs
        document = remplacer_fichier(document_id, fichier, db)  # Remplacement
    journaliser(db, document_id, "remplacement", f"Fichier remplacé par « {fichier.filename} » ({document.format_detecte}) : tous les résultats ont été supprimés")  # Journal
    return document  # On renvoie le document


@router.delete("/{document_id}")  # DELETE /documents/3 : supprimer
def supprimer(document_id: int, db: Session = Depends(get_db)):
    document = db.query(Document).filter(Document.id == document_id).first()  # On retient le nom avant suppression
    nom = document.nom_original if document else None  # Nom du document
    with tracer(db, document_id, "suppression"):  # Journal des échecs
        resultat = supprimer_document(document_id, db)  # Suppression
    journaliser(db, document_id, "suppression", "Document supprimé avec tous ses résultats", nom=nom)  # Journal (le nom est conservé)
    return resultat  # Confirmation


@router.get("/{document_id}/fichier")  # GET /documents/3/fichier : télécharger l'original
def telecharger(document_id: int, db: Session = Depends(get_db)):
    document = db.query(Document).filter(Document.id == document_id).first()  # Recherche par id
    if document is None:  # Introuvable
        raise HTTPException(status_code=404, detail="Document introuvable.")  # Erreur 404
    chemin = Path(document.chemin)  # Chemin du fichier original
    if not chemin.exists():  # Fichier disparu du disque
        raise HTTPException(status_code=404, detail="Fichier original introuvable sur le disque.")  # Erreur 404
    journaliser(db, document_id, "telechargement", "Fichier original téléchargé")  # Journal : qui a téléchargé l'original (était placé après le raise : jamais exécuté)
    return FileResponse(chemin, filename=document.nom_original)  # Envoi du fichier sous son nom d'origine


# ---------- EXTRACTION ----------
@router.post("/{document_id}/extraire", response_model=ExtractionOut)  # POST /documents/3/extraire
def extraire(document_id: int, forcer: bool = False, db: Session = Depends(get_db)):  # forcer=true écrase les corrections manuelles
    with tracer(db, document_id, "extraction"):  # Journal des échecs
        extraction = extraire_document(document_id, db, forcer)  # Extraction
        reclasser_si_existe(document_id, db)  # Recalcul automatique : classification, imputation, écriture
        recontroler_si_existe(document_id, db)  # Recalcul automatique du contrôle
    db.refresh(extraction)  # Rechargement de l'extraction
    journaliser(db, document_id, "extraction", f"Extraction par {extraction.methode} : {len(extraction.champs_manquants)} champ(s) manquant(s)")  # Journal
    return extraction  # On la renvoie


@router.get("/{document_id}/extraction", response_model=ExtractionOut)  # GET /documents/3/extraction
def lire_extraction(document_id: int, db: Session = Depends(get_db)):
    return lire_ou_404(db, Extraction, document_id, "Aucune extraction pour ce document.")  # Lecture


@router.patch("/{document_id}/extraction", response_model=ExtractionOut)  # PATCH /documents/3/extraction : corriger les champs
def corriger(document_id: int, corrections: ExtractionUpdate, db: Session = Depends(get_db)):
    with tracer(db, document_id, "correction"):  # Journal des échecs
        extraction = corriger_extraction(document_id, corrections, db)  # Correction
    journaliser(db, document_id, "correction", "Champs corrigés à la main : " + ", ".join(corrections.model_dump(exclude_unset=True)))  # Journal
    return extraction  # On la renvoie


# ---------- CLASSIFICATION ----------
@router.post("/{document_id}/classifier", response_model=ClassificationOut)  # POST /documents/3/classifier
def classifier(document_id: int, db: Session = Depends(get_db)):
    with tracer(db, document_id, "classification"):  # Journal des échecs
        classification = classifier_document(document_id, db)  # Classification
    journaliser(db, document_id, "classification", f"{classification.type_final} (confiance {round(classification.confiance * 100)} %)")  # Journal
    return classification  # On la renvoie


@router.get("/{document_id}/classification", response_model=ClassificationOut)  # GET /documents/3/classification
def lire_classification(document_id: int, db: Session = Depends(get_db)):
    return lire_ou_404(db, Classification, document_id, "Aucune classification pour ce document.")  # Lecture


# ---------- IMPUTATION ----------
@router.post("/{document_id}/imputer", response_model=ImputationOut)  # POST /documents/3/imputer
def imputer(document_id: int, sens: Optional[Literal["achat", "vente"]] = None, db: Session = Depends(get_db)):  # sens : facultatif, impose achat ou vente
    with tracer(db, document_id, "imputation"):  # Journal des échecs
        imputation = imputer_document(document_id, db, sens)  # Imputation
        regenerer_ecriture_si_existe(document_id, db)  # L'écriture enregistrée suit la nouvelle imputation
    journaliser(db, document_id, "imputation", f"{imputation.compte_principal} / TVA {imputation.compte_tva or '—'} / tiers {imputation.compte_tiers} ({imputation.methode}, confiance {round(imputation.confiance * 100)} %)")  # Journal
    return imputation  # On la renvoie


@router.get("/{document_id}/imputation", response_model=ImputationOut)  # GET /documents/3/imputation
def lire_imputation(document_id: int, db: Session = Depends(get_db)):
    return lire_ou_404(db, Imputation, document_id, "Aucune imputation pour ce document.")  # Lecture


# ---------- CONTRÔLE ----------
@router.post("/{document_id}/controler", response_model=ControleOut)  # POST /documents/3/controler
def controler(document_id: int, db: Session = Depends(get_db)):
    with tracer(db, document_id, "controle"):  # Journal des échecs
        controle = controler_document(document_id, db)  # Contrôle
    journaliser(db, document_id, "controle", f"{controle.statut} : {controle.nb_erreurs} erreur(s), {controle.nb_avertissements} avertissement(s), confiance {round(controle.confiance_globale * 100)} %")  # Journal
    return controle  # On le renvoie


@router.get("/{document_id}/controle", response_model=ControleOut)  # GET /documents/3/controle
def lire_controle(document_id: int, db: Session = Depends(get_db)):
    return lire_ou_404(db, Controle, document_id, "Aucun contrôle pour ce document.")  # Lecture


# ---------- ÉCRITURE ----------
@router.get("/{document_id}/ecriture-previsionnelle", response_model=EcritureOut)  # GET /documents/3/ecriture-previsionnelle
def ecriture_previsionnelle(document_id: int, db: Session = Depends(get_db)):
    return previsualiser_ecriture(document_id, db)  # Calcul sans enregistrement


@router.post("/{document_id}/ecriture", response_model=EcritureStockeeOut)  # POST /documents/3/ecriture : génère et enregistre
def generer_ecriture(document_id: int, db: Session = Depends(get_db)):
    with tracer(db, document_id, "ecriture"):  # Journal des échecs (le succès est journalisé par le service)
        return sauvegarder_ecriture(document_id, db)  # Génération et enregistrement


@router.get("/{document_id}/ecriture", response_model=EcritureStockeeOut)  # GET /documents/3/ecriture : relit l'écriture enregistrée
def lire_ecriture(document_id: int, db: Session = Depends(get_db)):
    return lire_ou_404(db, Ecriture, document_id, "Aucune écriture enregistrée pour ce document.")  # Lecture


# ---------- VALIDATION, HISTORIQUE, DOSSIER ----------
@router.post("/{document_id}/valider", response_model=ValidationOut)  # POST /documents/3/valider
def valider(document_id: int, donnees: ValidationIn, db: Session = Depends(get_db)):
    with tracer(db, document_id, "validation"):  # Journal des échecs (le succès est journalisé par le service)
        return valider_document(document_id, donnees, db)  # Enregistrement de la décision


@router.get("/{document_id}/validation", response_model=ValidationOut)  # GET /documents/3/validation
def lire_validation(document_id: int, db: Session = Depends(get_db)):
    return lire_ou_404(db, Validation, document_id, "Aucune décision enregistrée pour ce document.")  # Lecture


@router.get("/{document_id}/historique", response_model=List[HistoriqueOut])  # GET /documents/3/historique
def historique_document(document_id: int, db: Session = Depends(get_db)):
    return db.query(Historique).filter(Historique.document_id == document_id).order_by(Historique.date_action.desc(), Historique.id.desc()).all()  # Du plus récent au plus ancien (fonctionne même après suppression)


@router.get("/{document_id}/dossier", response_model=DossierOut)  # GET /documents/3/dossier
def dossier(document_id: int, db: Session = Depends(get_db)):
    return construire_dossier(document_id, db)  # Tout ce qui concerne ce document