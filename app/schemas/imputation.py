from datetime import datetime  # Type date/heure
from typing import Optional  # Valeur possiblement absente

from pydantic import BaseModel, ConfigDict  # Modèle de validation


class ImputationOut(BaseModel):  # Ce que l'API renvoie après une imputation
    model_config = ConfigDict(from_attributes=True)  # Conversion depuis un objet SQLAlchemy

    id: int  # Identifiant
    document_id: int  # Document concerné
    type_operation: str  # Type d'opération
    sens: str  # achat ou vente
    sens_impose: Optional[str] = None  # Sens imposé, s'il y en a un
    compte_principal: str  # Compte de charge / produit / immobilisation
    libelle_principal: Optional[str] = None  # Son libellé
    compte_tva: Optional[str] = None  # Compte de TVA
    libelle_tva: Optional[str] = None  # Son libellé
    compte_tiers: str  # Compte de tiers
    libelle_tiers: Optional[str] = None  # Son libellé
    tiers_nom: Optional[str] = None  # Nom du tiers
    tiers_auxiliaire: Optional[str] = None  # Compte auxiliaire
    methode: str  # regles, ia ou defaut
    confiance: float  # Confiance globale
    a_valider: bool  # Doit être vérifié par un humain
    raisons: Optional[str] = None  # Explication de la décision
    date_imputation: datetime  # Date de l'imputation