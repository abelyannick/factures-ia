from datetime import datetime  # Pour la date de validation

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text  # Types de colonnes SQL

from app.database import Base  # Classe mère des modèles


class Validation(Base):  # Cette classe = la table "validations" (décision du comptable)
    __tablename__ = "validations"  # Nom réel de la table

    id = Column(Integer, primary_key=True, index=True)  # Identifiant unique
    document_id = Column(Integer, ForeignKey("documents.id"), nullable=False, unique=True, index=True)  # Document concerné (dernière décision)
    decision = Column(String(10))  # validee ou rejetee
    validateur = Column(String(80))  # Nom de la personne qui décide
    commentaire = Column(Text)  # Commentaire (obligatoire pour un rejet)
    nb_erreurs_controle = Column(Integer)  # Erreurs de contrôle au moment de la décision
    nb_avertissements_controle = Column(Integer)  # Avertissements au moment de la décision
    confiance_globale = Column(Float)  # Confiance globale au moment de la décision
    date_validation = Column(DateTime, default=datetime.now)  # Date et heure de la décision