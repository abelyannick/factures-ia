from datetime import datetime  # Date de la décision

from fastapi import HTTPException  # Erreurs HTTP
from sqlalchemy.orm import Session  # Session de base de données

from app.config import settings  # Paramètres (séparation des tâches)
from app.models.controle import Controle  # Table des contrôles
from app.models.document import Document  # Table des documents
from app.models.ecriture import Ecriture  # Table des écritures
from app.models.extraction import Extraction  # Table des extractions
from app.models.validation import Validation  # Table des validations
from app.schemas.validation import ValidationIn  # Données envoyées par le comptable
from app.services.historique import journaliser  # Journal des traitements


def valider_document(document_id: int, donnees: ValidationIn, db: Session) -> Validation:  # Enregistre la décision du comptable connecté
    acteur = db.info.get("utilisateur")  # Utilisateur authentifié de la requête
    if acteur is None:  # Ne devrait jamais arriver (la route est protégée)
        raise HTTPException(status_code=401, detail="Authentification requise.")  # Refus
    validateur = acteur["nom"]  # Le validateur est l'identité authentifiée, pas un texte saisi

    document = db.query(Document).filter(Document.id == document_id).first()  # Le document
    if document is None:  # Introuvable
        raise HTTPException(status_code=404, detail="Document introuvable.")  # Erreur 404
    extraction = db.query(Extraction).filter(Extraction.document_id == document_id).first()  # Son extraction
    if extraction is None:  # Pas extrait
        raise HTTPException(status_code=409, detail="Lance d'abord l'extraction.")  # Erreur 409
    ecriture = db.query(Ecriture).filter(Ecriture.document_id == document_id).first()  # Son écriture proposée
    controle = db.query(Controle).filter(Controle.document_id == document_id).first()  # Son dernier contrôle

    if settings.INTERDIRE_AUTO_VALIDATION and donnees.decision == "validee" and document.importe_par == validateur:  # Principe des 4 yeux
        raise HTTPException(status_code=403, detail="Séparation des tâches : tu as importé ce document, un autre utilisateur doit le valider.")  # Refus
    if donnees.decision == "rejetee" and not donnees.commentaire:  # Rejet sans explication
        raise HTTPException(status_code=422, detail="Un commentaire est obligatoire pour rejeter un document.")  # Refus
    if donnees.decision == "validee":  # Validation
        if ecriture is None:  # Rien à valider
            raise HTTPException(status_code=409, detail="Génère d'abord l'écriture comptable à valider.")  # Erreur 409
        if controle is None:  # Contrôle non fait
            raise HTTPException(status_code=409, detail="Lance d'abord le contrôle de cohérence (Brique 5).")  # Erreur 409
        if controle.nb_erreurs > 0 and not donnees.commentaire:  # Document en anomalie validé sans justification
            raise HTTPException(status_code=422, detail=f"Ce document a {controle.nb_erreurs} erreur(s) de contrôle : un commentaire est obligatoire pour le valider.")  # Refus

    validation = db.query(Validation).filter(Validation.document_id == document_id).first()  # Décision existante ?
    if validation is None:  # Première décision
        validation = Validation(document_id=document_id)  # Nouvelle ligne
        db.add(validation)  # Ajout à la session
    validation.decision = donnees.decision  # validee ou rejetee
    validation.validateur = validateur  # Identité authentifiée
    validation.commentaire = donnees.commentaire  # Commentaire
    validation.nb_erreurs_controle = controle.nb_erreurs if controle else None  # Photo des erreurs à cet instant
    validation.nb_avertissements_controle = controle.nb_avertissements if controle else None  # Photo des avertissements
    validation.confiance_globale = controle.confiance_globale if controle else None  # Photo de la confiance
    validation.date_validation = datetime.now()  # Date de la décision

    if ecriture is not None:  # Une écriture existe
        ecriture.statut = "validee" if donnees.decision == "validee" else "rejetee"  # L'écriture suit la décision
    document.statut = "valide" if donnees.decision == "validee" else "rejete"  # Le document aussi

    mot = "validé" if donnees.decision == "validee" else "rejeté"  # Mot pour le journal
    complement = f" — {donnees.commentaire}" if donnees.commentaire else ""  # Commentaire éventuel
    journaliser(db, document_id, "validation", f"Document {mot} par {validateur}{complement}", commit=False)  # Journal
    db.commit()  # Tout est validé d'un coup
    db.refresh(validation)  # Rechargement
    return validation  # On renvoie la décision