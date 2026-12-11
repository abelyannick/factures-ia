from datetime import date, datetime  # Types date et date/heure
from typing import List, Optional  # Liste et valeur optionnelle

from pydantic import BaseModel, ConfigDict  # Modèle de validation


class LigneStockeeOut(BaseModel):  # Une ligne d'écriture enregistrée
    model_config = ConfigDict(from_attributes=True)  # Conversion depuis un objet SQLAlchemy

    ordre: int  # Position de la ligne
    compte: str  # Numéro de compte
    libelle: Optional[str] = None  # Libellé du compte
    debit: float  # Montant au débit
    credit: float  # Montant au crédit


class EcritureStockeeOut(BaseModel):  # Une écriture enregistrée avec ses lignes
    model_config = ConfigDict(from_attributes=True)  # Conversion depuis un objet SQLAlchemy

    id: int  # Identifiant
    document_id: int  # Document d'origine
    journal: str  # ACH, VEN, BQ ou CAI
    date_ecriture: date  # Date de l'écriture
    libelle: str  # Libellé
    reference: Optional[str] = None  # Numéro de facture
    total_debit: float  # Total des débits
    total_credit: float  # Total des crédits
    equilibree: bool  # Débit = crédit ?
    statut: str  # proposee, validee ou rejetee
    date_creation: datetime  # Date de création
    lignes: List[LigneStockeeOut] = []  # Lignes de l'écriture