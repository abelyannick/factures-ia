from datetime import datetime  # Type date/heure
from typing import Optional  # Valeur possiblement absente

from pydantic import BaseModel, ConfigDict  # Modèle de validation


class ClassificationOut(BaseModel):  # Ce que l'API renvoie après une classification
    model_config = ConfigDict(from_attributes=True)  # Conversion depuis un objet SQLAlchemy

    id: int  # Identifiant
    document_id: int  # Document concerné
    categorie_declaree: Optional[str] = None  # Catégorie choisie à l'import
    type_document: str  # Nature détectée
    sens: str  # achat, vente ou inconnu
    type_final: str  # Type final
    confiance_nature: float  # Confiance sur la nature
    confiance_sens: float  # Confiance sur le sens
    confiance: float  # Confiance globale
    concordance: bool  # Accord avec la catégorie choisie
    a_valider: bool  # Doit être vérifié par un humain
    raisons: Optional[str] = None  # Explication de la décision
    date_classification: datetime  # Date de classification