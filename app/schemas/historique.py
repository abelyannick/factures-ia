from datetime import datetime  # Type date/heure
from typing import Optional  # Valeur optionnelle

from pydantic import BaseModel, ConfigDict  # Modèle de validation


class HistoriqueOut(BaseModel):  # Une ligne du journal
    model_config = ConfigDict(from_attributes=True)  # Conversion depuis un objet SQLAlchemy

    id: int  # Identifiant
    document_id: Optional[int] = None  # Document concerné (vide pour une connexion ou un import refusé)
    nom_document: Optional[str] = None  # Nom du document
    action: str  # Type d'action
    detail: Optional[str] = None  # Description
    succes: bool  # Réussite ou échec
    date_action: datetime  # Date et heure
    nom_utilisateur: Optional[str] = None  # Qui a agi
    adresse_ip: Optional[str] = None  # Depuis quelle adresse IP