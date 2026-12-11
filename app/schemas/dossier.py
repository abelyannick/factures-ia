from typing import List, Optional  # Liste et valeur optionnelle

from pydantic import BaseModel, ConfigDict  # Modèle de validation

from app.schemas.classification import ClassificationOut  # Réponse d'une classification
from app.schemas.controle import ControleOut  # Réponse d'un contrôle
from app.schemas.document import DocumentOut  # Réponse d'un document
from app.schemas.ecriture import EcritureStockeeOut  # Réponse d'une écriture
from app.schemas.extraction import ExtractionOut  # Réponse d'une extraction
from app.schemas.historique import HistoriqueOut  # Réponse d'une ligne de journal
from app.schemas.imputation import ImputationOut  # Réponse d'une imputation
from app.schemas.validation import ValidationOut  # Réponse d'une validation


class DossierOut(BaseModel):  # Le dossier complet d'une facture
    model_config = ConfigDict(from_attributes=True)  # Conversion depuis des objets SQLAlchemy

    document: DocumentOut  # Le document (fichier original)
    extraction: Optional[ExtractionOut] = None  # Informations extraites
    classification: Optional[ClassificationOut] = None  # Type du document
    imputation: Optional[ImputationOut] = None  # Comptes proposés
    controle: Optional[ControleOut] = None  # Résultat des contrôles automatiques
    ecriture: Optional[EcritureStockeeOut] = None  # Écriture proposée
    validation: Optional[ValidationOut] = None  # Décision du comptable
    historique: List[HistoriqueOut] = []  # Journal du document (du plus récent au plus ancien)
    fichier_integre: Optional[bool] = None  # Le fichier original est-il intact ?