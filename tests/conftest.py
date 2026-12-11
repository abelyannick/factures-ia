import os  # Variables d'environnement
import sys  # Chemin d'import
from pathlib import Path  # Chemins

RACINE = Path(__file__).resolve().parents[1]  # Dossier factures-ia/
sys.path.insert(0, str(RACINE))  # Pour "import app"
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")  # Pas besoin de PostgreSQL pour les tests
os.environ.setdefault("JWT_SECRET", "secret-de-test-secret-de-test-0000")  # Secret factice de 32+ caractères
os.environ["IA_ACTIVE"] = "false"  # Les tests ne dépendent pas d'Ollama
os.environ["OLLAMA_HOST"] = "http://127.0.0.1:9"  # Port fermé : si l'IA est appelée, elle échoue proprement
