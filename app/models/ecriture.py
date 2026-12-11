from datetime import datetime  # Pour la date de création

from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Integer, Numeric, String  # Types de colonnes SQL
from sqlalchemy.orm import relationship  # Lien entre une écriture et ses lignes

from app.database import Base  # Classe mère des modèles


class Ecriture(Base):  # Cette classe = la table "ecritures" (en-tête de l'écriture)
    __tablename__ = "ecritures"  # Nom réel de la table

    id = Column(Integer, primary_key=True, index=True)  # Identifiant unique
    document_id = Column(Integer, ForeignKey("documents.id"), nullable=False, unique=True, index=True)  # Document d'origine (1 écriture par document)
    journal = Column(String(5))  # ACH (achats), VEN (ventes), BQ (banque) ou CAI (caisse)
    date_ecriture = Column(Date)  # Date de l'écriture (date de la facture)
    libelle = Column(String(200))  # Libellé de l'écriture
    reference = Column(String(60))  # Référence de la pièce (numéro de facture)
    total_debit = Column(Numeric(12, 2))  # Total des débits
    total_credit = Column(Numeric(12, 2))  # Total des crédits
    equilibree = Column(Boolean)  # Débit = crédit ?
    statut = Column(String(15), default="proposee")  # proposee, validee ou rejetee
    date_creation = Column(DateTime, default=datetime.now)  # Date et heure de création

    lignes = relationship("LigneEcriture", order_by="LigneEcriture.ordre", lazy="selectin")  # Lignes de l'écriture, chargées automatiquement


class LigneEcriture(Base):  # Cette classe = la table "lignes_ecriture"
    __tablename__ = "lignes_ecriture"  # Nom réel de la table

    id = Column(Integer, primary_key=True, index=True)  # Identifiant unique
    ecriture_id = Column(Integer, ForeignKey("ecritures.id"), nullable=False, index=True)  # Écriture parente
    ordre = Column(Integer)  # Position de la ligne dans l'écriture
    compte = Column(String(20))  # Numéro de compte (ou compte auxiliaire)
    libelle = Column(String(150))  # Libellé du compte
    debit = Column(Numeric(12, 2))  # Montant au débit
    credit = Column(Numeric(12, 2))  # Montant au crédit