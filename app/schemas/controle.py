from datetime import datetime  # Type date/heure
from typing import List, Optional  # Liste et valeur optionnelle

from pydantic import BaseModel, ConfigDict  # Modèle de validation


class AnomalieOut(BaseModel):  # Une anomalie détectée
    code: str  # Code du contrôle (C1, M1, D1...)
    categorie: str  # calculs, mentions, doublons, ecriture ou confiance
    severite: str  # erreur, avertissement ou info
    message: str  # Explication lisible


class ControleOut(BaseModel):  # Ce que l'API renvoie après un contrôle
    model_config = ConfigDict(from_attributes=True)  # Conversion depuis un objet SQLAlchemy

    id: int  # Identifiant
    document_id: int  # Document concerné
    statut: str  # conforme, avertissements ou anomalies
    nb_erreurs: int  # Nombre d'erreurs
    nb_avertissements: int  # Nombre d'avertissements
    confiance_extraction: float  # Confiance sur l'extraction
    confiance_imputation: Optional[float] = None  # Confiance sur l'imputation
    confiance_globale: float  # Confiance globale
    niveau: str  # élevé, moyen ou faible
    a_valider: bool  # Doit être vérifié par un humain
    anomalies: List[AnomalieOut] = []  # Liste des anomalies
    date_controle: datetime  # Date du contrôle


class LigneEcritureOut(BaseModel):  # Une ligne d'écriture
    compte: str  # Numéro de compte (ou compte auxiliaire)
    libelle: Optional[str] = None  # Libellé du compte
    debit: float  # Montant au débit
    credit: float  # Montant au crédit


class EcritureOut(BaseModel):  # Écriture prévisionnelle complète
    lignes: List[LigneEcritureOut]  # Lignes de l'écriture
    total_debit: float  # Total des débits
    total_credit: float  # Total des crédits
    equilibree: bool  # Débit = crédit ?