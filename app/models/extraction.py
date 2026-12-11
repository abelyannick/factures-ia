from datetime import datetime  # Pour la date d'extraction

from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, Numeric, String, Text  # Types de colonnes SQL
from app.database import Base  # Classe mère des modèles

CHAMPS_OBLIGATOIRES = [  # Champs qu'on s'attend à trouver sur une facture
    "numero_facture", "date_facture", "fournisseur", "siret",
    "montant_ht", "montant_tva", "montant_ttc",
]


class Extraction(Base):  # Cette classe = la table "extractions"
    __tablename__ = "extractions"  # Nom réel de la table

    id = Column(Integer, primary_key=True, index=True)  # Identifiant unique
    document_id = Column(Integer, ForeignKey("documents.id"), nullable=False, unique=True, index=True)  # Lien vers le document (1 extraction par document)
    methode = Column(String(20))  # "texte_natif" ou "ocr"
    confiance_ocr = Column(Float)  # Confiance moyenne de Tesseract (0 à 100), vide pour un PDF natif
    numero_facture = Column(String(60))  # Numéro de facture
    date_facture = Column(Date)  # Date de la facture
    fournisseur = Column(String(150))  # Nom du fournisseur
    siret = Column(String(14))  # SIRET retenu (14 chiffres)
    sirets_detectes = Column(String(200))  # Tous les SIRET valides trouvés (utile pour la Brique 3)
    tva_intracom = Column(String(20))  # Numéro de TVA intracommunautaire
    montant_ht = Column(Numeric(12, 2))  # Montant hors taxes (Numeric = précis, sans erreur d'arrondi)
    montant_tva = Column(Numeric(12, 2))  # Montant de TVA
    montant_ttc = Column(Numeric(12, 2))  # Montant toutes taxes comprises
    taux_tva = Column(Numeric(5, 2))  # Taux de TVA en %
    devise = Column(String(3), default="EUR")  # Devise
    chemin_texte = Column(String)  # Chemin du fichier .txt contenant le texte brut
    texte_brut = Column(Text)  # Texte brut complet (pour déboguer et améliorer l'extraction)
    corrige_manuellement = Column(Boolean, default=False)  # Vrai si un humain a corrigé les champs (protège contre l'écrasement)
    date_extraction = Column(DateTime, default=datetime.now)  # Date et heure de l'extraction

    @property  # Propriété calculée : n'existe pas en base, elle est calculée à la demande
    def champs_manquants(self):  # Liste des champs obligatoires non trouvés
        return [c for c in CHAMPS_OBLIGATOIRES if getattr(self, c) is None]  # On garde ceux qui valent None