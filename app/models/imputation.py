from datetime import datetime  # Pour la date d'imputation

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text  # Types de colonnes SQL

from app.database import Base  # Classe mère des modèles
from app.models.classification import SEUIL_CONFIANCE  # Même seuil de validation que la classification


class Imputation(Base):  # Cette classe = la table "imputations"
    __tablename__ = "imputations"  # Nom réel de la table

    id = Column(Integer, primary_key=True, index=True)  # Identifiant unique
    document_id = Column(Integer, ForeignKey("documents.id"), nullable=False, unique=True, index=True)  # Lien vers le document (1 imputation par document)
    type_operation = Column(String(20))  # achat, vente, avoir_achat, avoir_vente, achat_comptant, vente_comptant
    sens = Column(String(10))  # achat ou vente (sens retenu)
    sens_impose = Column(String(10))  # Sens imposé par l'utilisateur (vide si automatique)
    compte_principal = Column(String(10))  # Compte de charge, de produit ou d'immobilisation
    libelle_principal = Column(String(150))  # Libellé de ce compte
    compte_tva = Column(String(10))  # Compte de TVA (vide si pas de TVA)
    libelle_tva = Column(String(150))  # Libellé du compte de TVA
    compte_tiers = Column(String(10))  # 401, 411, 512 ou 530
    libelle_tiers = Column(String(150))  # Libellé du compte de tiers
    tiers_nom = Column(String(150))  # Nom du fournisseur ou du client
    tiers_auxiliaire = Column(String(20))  # Compte auxiliaire, ex. 401DUPONT
    methode = Column(String(10))  # regles, ia ou defaut
    confiance = Column(Float)  # Confiance globale (0 à 1)
    raisons = Column(Text)  # Explication de la décision, une raison par ligne
    date_imputation = Column(DateTime, default=datetime.now)  # Date et heure de l'imputation

    @property  # Propriété calculée (pas stockée en base)
    def a_valider(self):  # Vrai si un humain doit vérifier
        return self.confiance is None or self.confiance < SEUIL_CONFIANCE  # Confiance sous 70 % (ou inconnue)