from datetime import datetime  # Pour les dates de création et de connexion

from sqlalchemy import Boolean, Column, DateTime, Integer, String  # Types de colonnes SQL

from app.database import Base  # Classe mère des modèles


class Utilisateur(Base):  # Cette classe = la table "utilisateurs"
    __tablename__ = "utilisateurs"  # Nom réel de la table

    id = Column(Integer, primary_key=True, index=True)  # Identifiant unique
    nom_utilisateur = Column(String(50), unique=True, nullable=False, index=True)  # Identifiant de connexion (minuscules)
    nom_complet = Column(String(100))  # Nom affiché
    mot_de_passe_hash = Column(String(300), nullable=False)  # Mot de passe haché (jamais en clair)
    role = Column(String(10), nullable=False, default="lecteur")  # lecteur, comptable ou admin
    actif = Column(Boolean, nullable=False, default=True)  # Compte actif ou désactivé
    mdp_a_changer = Column(Boolean, nullable=False, default=True)  # Doit changer son mot de passe à la prochaine connexion
    echecs_consecutifs = Column(Integer, nullable=False, default=0)  # Échecs de connexion d'affilée
    verrouille_jusqua = Column(DateTime)  # Fin du verrouillage (vide si non verrouillé)
    version_token = Column(Integer, nullable=False, default=1)  # Augmenté pour révoquer tous les jetons existants
    date_creation = Column(DateTime, default=datetime.now)  # Date de création du compte
    derniere_connexion = Column(DateTime)  # Dernière connexion réussie