from pathlib import Path  # Pour manipuler des chemins de fichiers proprement sous Windows
from pydantic_settings import BaseSettings  # Classe qui lit automatiquement le fichier .env
from pydantic import field_validator  # Pour contrôler la valeur du secret au démarrage


class Settings(BaseSettings):  # Regroupe tous les paramètres de l'application
    DATABASE_URL: str  # Adresse de connexion PostgreSQL (obligatoire, lue dans .env)
    TESSERACT_CMD: str = ""  # Chemin de tesseract.exe (lu dans .env)
    OLLAMA_MODEL: str = "llama3.2"  # Modèle IA local (servira plus tard)
    DOSSIER_RAW: Path = Path("data/raw")  # Dossier des factures importées
    DOSSIER_PROCESSED: Path = Path("data/processed")  # Dossier des textes extraits et images nettoyées
    TAILLE_MAX_MO: int = 20  # Taille maximale autorisée par fichier, en Mo
    OCR_LANGUES: str = "fra+eng"  # Langues utilisées par Tesseract : français + anglais
    OCR_PSM: int = 6  # Mode de lecture Tesseract : 6 = bloc de texte uniforme (garde "libellé + montant" sur la même ligne)
    OCR_DPI: int = 300  # Résolution de conversion des PDF scannés en images (300 = bon compromis)
    MAX_PAGES_OCR: int = 5  # Nombre maximal de pages analysées par OCR (limite le temps de traitement)
    ENTREPRISE_NOM: str = ""  # Nom de TON entreprise (celle qui utilise l'application)
    ENTREPRISE_SIRET: str = ""  # SIRET de ton entreprise (14 chiffres)
    PLAN_COMPTABLE: Path = Path("ressources/plan_comptable.csv")  # Plan comptable général officiel (numéros + libellés)
    MOTS_CLES_COMPTES: Path = Path("ressources/mots_cles_comptes.csv")  # Règles d'imputation : comptes imputables + mots-clés
    OLLAMA_HOST: str = "http://127.0.0.1:11434"  # Adresse du serveur Ollama local
    IA_ACTIVE: bool = True  # Mettre False pour désactiver l'IA (règles seules)
    IA_TIMEOUT_S: int = 120  # Temps maximal d'attente de l'IA, en secondes (était collé dans le commentaire ci-dessus : l'attribut n'existait pas)
    JWT_SECRET: str  # Secret de signature des jetons (obligatoire, lu dans .env)
    JWT_DUREE_MIN: int = 60  # Durée de validité d'une session, en minutes
    MAX_TENTATIVES_CONNEXION: int = 5  # Échecs consécutifs avant verrouillage du compte
    VERROUILLAGE_MIN: int = 15  # Durée du verrouillage, en minutes
    INTERDIRE_AUTO_VALIDATION: bool = False  # True : celui qui a importé un document ne peut pas le valider
    SEUIL_MONTANT_ELEVE: int = 10000  # Montant HT à partir duquel une validation renforcée est recommandée

    @field_validator("JWT_SECRET")  # Contrôle exécuté au démarrage de l'application
    @classmethod
    def secret_assez_long(cls, valeur: str) -> str:  # Refuse un secret trop court
        if len(valeur) < 32:  # Moins de 32 caractères
            raise ValueError("JWT_SECRET doit faire au moins 32 caractères")  # L'application ne démarre pas
        return valeur  # Secret accepté
    
    model_config = {"env_file": ".env", "extra": "ignore"}  # Lit .env et ignore les clés inconnues



settings = Settings()  # Objet unique importé partout dans le projet