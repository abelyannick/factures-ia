from datetime import datetime  # Type date/heure
from typing import Literal, Optional  # Valeurs imposées et valeur optionnelle

from pydantic import BaseModel, ConfigDict, Field  # Modèle de validation et contraintes


class ValidationIn(BaseModel):  # Ce que le comptable envoie
    model_config = ConfigDict(str_strip_whitespace=True)  # Supprime les espaces autour des textes

    decision: Literal["validee", "rejetee"]  # Décision (deux valeurs possibles)
    commentaire: Optional[str] = Field(default=None, max_length=1000)  # Commentaire (facultatif, parfois exigé)


class ValidationOut(BaseModel):  # Ce que l'API renvoie
    model_config = ConfigDict(from_attributes=True)  # Conversion depuis un objet SQLAlchemy

    id: int  # Identifiant
    document_id: int  # Document concerné
    decision: str  # validee ou rejetee
    validateur: str  # Compte qui a décidé (identité authentifiée)
    commentaire: Optional[str] = None  # Commentaire
    nb_erreurs_controle: Optional[int] = None  # Erreurs de contrôle à ce moment-là
    nb_avertissements_controle: Optional[int] = None  # Avertissements à ce moment-là
    confiance_globale: Optional[float] = None  # Confiance globale à ce moment-là
    date_validation: datetime  # Date de la décision