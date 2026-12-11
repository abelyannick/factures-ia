from datetime import datetime  # Pour la date de classification

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text  # Types de colonnes SQL

from app.database import Base  # Classe mère des modèles

SEUIL_CONFIANCE = 0.7  # En dessous de 70 % de confiance, l'humain doit valider


class Classification(Base):  # Cette classe = la table "classifications"
    __tablename__ = "classifications"  # Nom réel de la table

    id = Column(Integer, primary_key=True, index=True)  # Identifiant unique
    document_id = Column(Integer, ForeignKey("documents.id"), nullable=False, unique=True, index=True)  # Lien vers le document (1 classification par document)
    categorie_declaree = Column(String(20))  # Catégorie choisie par l'utilisateur à l'import
    type_document = Column(String(20))  # Nature détectée : facture, avoir, devis, recu, autre
    sens = Column(String(10))  # achat, vente ou inconnu
    type_final = Column(String(30))  # facture_fournisseur, facture_client, devis, avoir, recu, autre...
    confiance_nature = Column(Float)  # Confiance sur la nature (0 à 1)
    confiance_sens = Column(Float)  # Confiance sur le sens (0 à 1)
    confiance = Column(Float)  # Confiance globale (la plus faible des deux)
    concordance = Column(Boolean)  # La nature détectée correspond-elle à la catégorie choisie ?
    raisons = Column(Text)  # Explication de la décision, une raison par ligne
    date_classification = Column(DateTime, default=datetime.now)  # Date et heure de la classification

    @property  # Propriété calculée (pas stockée en base)
    def a_valider(self):  # Vrai si un humain doit vérifier
        return self.confiance < SEUIL_CONFIANCE or not self.concordance  # Confiance faible OU désaccord avec la catégorie choisie