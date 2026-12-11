import json  # Pour relire la liste d'anomalies stockée en texte
from datetime import datetime  # Pour la date du contrôle

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text  # Types de colonnes SQL

from app.database import Base  # Classe mère des modèles
from app.models.classification import SEUIL_CONFIANCE  # Même seuil de validation que les autres briques


class Controle(Base):  # Cette classe = la table "controles"
    __tablename__ = "controles"  # Nom réel de la table

    id = Column(Integer, primary_key=True, index=True)  # Identifiant unique
    document_id = Column(Integer, ForeignKey("documents.id"), nullable=False, unique=True, index=True)  # Lien vers le document (1 contrôle par document)
    statut = Column(String(20))  # conforme, avertissements ou anomalies
    nb_erreurs = Column(Integer, default=0)  # Nombre d'erreurs
    nb_avertissements = Column(Integer, default=0)  # Nombre d'avertissements
    confiance_extraction = Column(Float)  # Confiance sur l'extraction (0 à 1)
    confiance_imputation = Column(Float)  # Confiance sur l'imputation (vide si pas d'imputation)
    confiance_globale = Column(Float)  # Confiance globale (la plus faible)
    niveau = Column(String(10))  # élevé, moyen ou faible
    resultats = Column(Text)  # Liste des anomalies au format JSON
    date_controle = Column(DateTime, default=datetime.now)  # Date et heure du contrôle

    @property  # Propriété calculée (pas stockée en base)
    def anomalies(self):  # Liste d'anomalies relue depuis le JSON
        return json.loads(self.resultats or "[]")  # Texte JSON -> liste de dictionnaires

    @property  # Propriété calculée
    def a_valider(self):  # Vrai si un humain doit vérifier
        return self.nb_erreurs > 0 or self.confiance_globale < SEUIL_CONFIANCE  # Une erreur, ou une confiance sous 70 %