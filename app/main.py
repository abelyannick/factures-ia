from fastapi import FastAPI, Request  # Framework de l'API et type d'une requête

from app.api import auth, documents, historique, utilisateurs  # Nos routes
from app.database import Base, engine  # Base des modèles et moteur PostgreSQL
from app.models import classification as classification_model  # Table classifications
from app.models import controle as controle_model  # Table controles
from app.models import document as document_model  # Table documents
from app.models import ecriture as ecriture_model  # Tables ecritures et lignes_ecriture
from app.models import extraction as extraction_model  # Table extractions
from app.models import historique as historique_model  # Table historique
from app.models import imputation as imputation_model  # Table imputations
from app.models import utilisateur as utilisateur_model  # Table utilisateurs
from app.models import validation as validation_model  # Table validations

Base.metadata.create_all(bind=engine)  # Crée les tables manquantes

app = FastAPI(title="Factures IA")  # Création de l'application


@app.middleware("http")  # Exécuté pour chaque réponse
async def entetes_securite(request: Request, call_next):  # Ajoute des en-têtes de sécurité
    reponse = await call_next(request)  # Traitement normal de la requête
    reponse.headers["X-Content-Type-Options"] = "nosniff"  # Le navigateur ne devine pas le type des fichiers
    reponse.headers["X-Frame-Options"] = "DENY"  # Interdit d'afficher l'API dans une page tierce
    reponse.headers["Cache-Control"] = "no-store"  # Rien n'est conservé en cache (documents confidentiels)
    reponse.headers["Referrer-Policy"] = "no-referrer"  # Aucune information de provenance transmise
    return reponse  # Réponse enrichie


app.include_router(auth.router)  # Connexion, profil, mot de passe
app.include_router(utilisateurs.router)  # Administration des comptes
app.include_router(documents.router)  # Routes des documents
app.include_router(historique.router)  # Journal global et contrôle d'intégrité


@app.get("/")  # Route de test (publique, sans donnée)
def accueil():
    return {"statut": "ok"}  # Réponse simple pour vérifier que l'API tourne