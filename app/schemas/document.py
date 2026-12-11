from datetime import datetime  # Type date/heure
from typing import Literal, Optional  # Literal = valeur limitée à une liste ; Optional = valeur possiblement absente

from pydantic import BaseModel, ConfigDict, Field  # Modèle de validation et contraintes de champs


class DocumentOut(BaseModel):  # Ce que l'API renvoie pour un document
    model_config = ConfigDict(from_attributes=True)  # Conversion depuis un objet SQLAlchemy

    id: int  # Identifiant du document
    nom_original: str  # Nom d'origine du fichier
    extension: str  # Extension du fichier
    taille_octets: int  # Taille en octets
    format_detecte: str  # pdf_natif, pdf_scanne ou image
    categorie: str  # facture, avoir, devis, recu, autre
    statut: str  # Statut de traitement
    date_import: datetime  # Date d'import
    importe_par: Optional[str] = None  # Qui a importé le document


class DocumentUpdate(BaseModel):  # Ce que l'utilisateur peut modifier sur un document
    model_config = ConfigDict(str_strip_whitespace=True)  # Supprime les espaces autour des textes reçus

    nom_original: Optional[str] = Field(default=None, min_length=1, max_length=255)  # Nouveau nom affiché (optionnel)
    categorie: Optional[Literal["facture", "avoir", "devis", "recu", "autre"]] = None  # Nouvelle catégorie (optionnelle, valeurs imposées)