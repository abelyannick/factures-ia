from fastapi import APIRouter, Depends, HTTPException, Request  # Outils FastAPI
from fastapi.security import OAuth2PasswordRequestForm  # Formulaire standard (username + password)
from sqlalchemy.orm import Session  # Type de session

from app.config import settings  # Paramètres
from app.database import get_db  # Fournisseur de session
from app.models.utilisateur import Utilisateur  # Table des utilisateurs
from app.schemas.auth import ChangerMotDePasseIn, JetonOut, UtilisateurOut  # Formats d'entrée et de sortie
from app.services.auth import authentifier, utilisateur_courant  # Connexion et identification
from app.services.historique import journaliser  # Journal d'audit
from app.services.securite import creer_jeton, hacher_mot_de_passe, verifier_mot_de_passe, verifier_politique  # Outils de sécurité

router = APIRouter(prefix="/auth", tags=["Authentification"])  # Groupe de routes préfixées par /auth


@router.post("/connexion", response_model=JetonOut)  # POST /auth/connexion : obtenir un jeton
def connexion(request: Request, formulaire: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    ip = request.client.host if request.client else None  # Adresse IP de l'appelant
    utilisateur = authentifier(formulaire.username, formulaire.password, ip, db)  # Vérification (erreur 401 ou 423 sinon)
    return {  # Réponse
        "access_token": creer_jeton(utilisateur), "token_type": "bearer",
        "expires_in_minutes": settings.JWT_DUREE_MIN, "utilisateur": utilisateur,
    }


@router.get("/moi", response_model=UtilisateurOut)  # GET /auth/moi : qui suis-je ?
def moi(utilisateur: Utilisateur = Depends(utilisateur_courant)):
    return utilisateur  # L'utilisateur connecté


@router.post("/deconnexion")  # POST /auth/deconnexion : révoque tous les jetons de l'utilisateur
def deconnexion(utilisateur: Utilisateur = Depends(utilisateur_courant), db: Session = Depends(get_db)):
    utilisateur.version_token += 1  # Tous les jetons émis jusqu'ici deviennent invalides
    journaliser(db, None, "deconnexion", "Déconnexion : jetons révoqués")  # Journal (valide aussi la modification)
    return {"message": "Déconnecté."}  # Confirmation


@router.post("/mot-de-passe")  # POST /auth/mot-de-passe : changer son mot de passe
def changer_mot_de_passe(donnees: ChangerMotDePasseIn, utilisateur: Utilisateur = Depends(utilisateur_courant), db: Session = Depends(get_db)):
    if not verifier_mot_de_passe(donnees.ancien_mot_de_passe, utilisateur.mot_de_passe_hash):  # Ancien mot de passe faux
        journaliser(db, None, "mot_de_passe", "Échec : ancien mot de passe incorrect", succes=False)  # Journal
        raise HTTPException(status_code=400, detail="Mot de passe actuel incorrect.")  # Refus (400 : la session reste valide)
    if donnees.nouveau_mot_de_passe == donnees.ancien_mot_de_passe:  # Identique à l'ancien
        raise HTTPException(status_code=422, detail="Le nouveau mot de passe doit être différent de l'ancien.")  # Refus
    verifier_politique(donnees.nouveau_mot_de_passe, utilisateur.nom_utilisateur)  # Politique de mot de passe
    utilisateur.mot_de_passe_hash = hacher_mot_de_passe(donnees.nouveau_mot_de_passe)  # Nouveau hash
    utilisateur.mdp_a_changer = False  # Plus de changement obligatoire
    utilisateur.version_token += 1  # Les anciens jetons sont révoqués
    journaliser(db, None, "mot_de_passe", "Mot de passe changé : jetons révoqués")  # Journal (valide aussi les modifications)
    return {"message": "Mot de passe changé : reconnecte-toi."}  # Confirmation