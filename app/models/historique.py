from datetime import datetime  # Pour la date de l'action

from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text  # Types de colonnes SQL

from app.database import Base  # Classe mère des modèles


class Historique(Base):  # Cette classe = la table "historique" (journal d'audit)
    __tablename__ = "historique"  # Nom réel de la table

    id = Column(Integer, primary_key=True, index=True)  # Identifiant unique
    document_id = Column(Integer, index=True)  # Document concerné (volontairement SANS clé étrangère : le journal survit à la suppression)
    nom_document = Column(String(255))  # Nom du document au moment de l'action (copie conservée)
    action = Column(String(30))  # import, extraction, connexion, validation...
    detail = Column(Text)  # Description de ce qui s'est passé
    succes = Column(Boolean, default=True)  # L'action a-t-elle réussi ?
    date_action = Column(DateTime, default=datetime.now, index=True)  # Date et heure de l'action
    utilisateur_id = Column(Integer)  # Qui a agi (identifiant)
    nom_utilisateur = Column(String(80))  # Qui a agi (nom conservé même si le compte disparaît)
    adresse_ip = Column(String(45))  # Depuis quelle adresse IP
    empreinte_precedente = Column(String(64))  # Empreinte de la ligne précédente (maillon de la chaîne)
    empreinte = Column(String(64))  # Empreinte de cette ligne (calculée avec la précédente)