import hashlib  # Empreinte SHA-256
from pathlib import Path  # Chemins

from fastapi import HTTPException  # Erreurs HTTP
from sqlalchemy.orm import Session  # Session de base de données

from app.models.classification import Classification  # Table des classifications
from app.models.controle import Controle  # Table des contrôles
from app.models.document import Document  # Table des documents
from app.models.ecriture import Ecriture  # Table des écritures
from app.models.extraction import Extraction  # Table des extractions
from app.models.historique import Historique  # Table du journal
from app.models.imputation import Imputation  # Table des imputations
from app.models.validation import Validation  # Table des validations


def verifier_integrite(document: Document):  # Le fichier original est-il intact ?
    if not document.empreinte:  # Pas d'empreinte enregistrée
        return None  # Non vérifiable
    try:  # Le fichier peut avoir disparu
        actuelle = hashlib.sha256(Path(document.chemin).read_bytes()).hexdigest()  # Empreinte actuelle du fichier
    except OSError:  # Fichier introuvable
        return False  # Considéré comme altéré
    return actuelle == document.empreinte  # Identique à l'empreinte d'origine ?


def construire_dossier(document_id: int, db: Session) -> dict:  # Rassemble tout ce qui concerne un document
    document = db.query(Document).filter(Document.id == document_id).first()  # Le document
    if document is None:  # Introuvable
        raise HTTPException(status_code=404, detail="Document introuvable.")  # Erreur 404

    def unique(modele):  # Petite fonction : cherche la ligne d'une table liée à ce document
        return db.query(modele).filter(modele.document_id == document_id).first()  # Première ligne trouvée, ou rien

    historique = db.query(Historique).filter(Historique.document_id == document_id).order_by(Historique.date_action.desc(), Historique.id.desc()).all()  # Journal du plus récent au plus ancien
    return {  # Dossier complet
        "document": document,
        "extraction": unique(Extraction),
        "classification": unique(Classification),
        "imputation": unique(Imputation),
        "controle": unique(Controle),
        "ecriture": unique(Ecriture),
        "validation": unique(Validation),
        "historique": historique,
        "fichier_integre": verifier_integrite(document),
    }