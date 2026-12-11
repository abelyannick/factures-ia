from datetime import date, datetime  # Types date et date/heure
from decimal import Decimal  # Nombres décimaux exacts
from typing import List, Optional  # Optional = valeur possiblement absente

from pydantic import BaseModel, ConfigDict, Field  # Modèle de validation et contraintes de champs


class ExtractionOut(BaseModel):  # Ce que l'API renvoie pour une extraction
    model_config = ConfigDict(from_attributes=True)  # Conversion depuis un objet SQLAlchemy

    id: int  # Identifiant de l'extraction
    document_id: int  # Document concerné
    methode: Optional[str] = None  # texte_natif, ocr ou manuel
    confiance_ocr: Optional[float] = None  # Confiance OCR moyenne
    corrige_manuellement: bool = False  # Corrigée à la main ?
    numero_facture: Optional[str] = None  # Numéro de facture
    date_facture: Optional[date] = None  # Date de facture
    fournisseur: Optional[str] = None  # Nom du fournisseur
    siret: Optional[str] = None  # SIRET retenu
    sirets_detectes: Optional[str] = None  # Tous les SIRET trouvés
    tva_intracom: Optional[str] = None  # TVA intracommunautaire
    montant_ht: Optional[float] = None  # Montant HT
    montant_tva: Optional[float] = None  # Montant TVA
    montant_ttc: Optional[float] = None  # Montant TTC
    taux_tva: Optional[float] = None  # Taux de TVA
    devise: Optional[str] = None  # Devise
    texte_brut: Optional[str] = None  # Texte brut complet
    champs_manquants: List[str] = []  # Champs obligatoires non renseignés
    date_extraction: datetime  # Date de l'extraction


class ExtractionUpdate(BaseModel):  # Champs que l'utilisateur peut corriger (tous optionnels)
    model_config = ConfigDict(str_strip_whitespace=True)  # Supprime les espaces autour des textes

    numero_facture: Optional[str] = Field(default=None, max_length=60)  # Numéro de facture
    date_facture: Optional[date] = None  # Date (format AAAA-MM-JJ)
    fournisseur: Optional[str] = Field(default=None, max_length=150)  # Nom du fournisseur
    siret: Optional[str] = None  # SIRET (contrôlé dans le service)
    tva_intracom: Optional[str] = Field(default=None, max_length=20)  # TVA intracommunautaire
    montant_ht: Optional[Decimal] = Field(default=None, ge=0)  # Montant HT (positif ou nul)
    montant_tva: Optional[Decimal] = Field(default=None, ge=0)  # Montant TVA (positif ou nul)
    montant_ttc: Optional[Decimal] = Field(default=None, ge=0)  # Montant TTC (positif ou nul)
    taux_tva: Optional[Decimal] = Field(default=None, ge=0, le=100)  # Taux de TVA entre 0 et 100
    devise: Optional[str] = Field(default=None, min_length=3, max_length=3)  # Code devise sur 3 lettres (EUR...)