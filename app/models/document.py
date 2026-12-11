from datetime import datetime  # Pour enregistrer la date d'import

from sqlalchemy import Column, DateTime, Integer, String  # Types de colonnes SQL

from app.database import Base  # Classe mère commune à tous les modèles


class Document(Base):  # Cette classe = une table "documents" dans PostgreSQL
    __tablename__ = "documents"  # Nom réel de la table en base

    id = Column(Integer, primary_key=True, index=True)  # Identifiant unique, auto-incrémenté
    nom_original = Column(String, nullable=False)  # Nom du fichier tel que l'utilisateur l'a envoyé
    nom_stocke = Column(String, nullable=False, unique=True)  # Nom unique généré, évite les doublons de noms
    chemin = Column(String, nullable=False)  # Chemin du fichier sur le disque
    extension = Column(String(10), nullable=False)  # .pdf, .jpg, .png...
    taille_octets = Column(Integer, nullable=False)  # Taille du fichier en octets
    format_detecte = Column(String(20), nullable=False)  # pdf_natif, pdf_scanne ou image
    categorie = Column(String(20), nullable=False)  # facture, avoir, devis, recu, autre
    empreinte = Column(String(64), unique=True, index=True)  # Empreinte SHA-256 du contenu : interdit d'importer deux fois le même fichier
    importe_par = Column(String(80))  # Nom de l'utilisateur qui a importé le document
    statut = Column(String(20), default="importe")  # Étape de traitement (évoluera dans les briques suivantes)
    date_import = Column(DateTime, default=datetime.now)  # Date et heure d'import, remplies automatiquement