from datetime import datetime, timedelta  # Dates (verrouillage)
from typing import Optional  # Valeur possiblement absente

from fastapi import Depends, HTTPException, Request  # Outils FastAPI
from fastapi.security import OAuth2PasswordBearer  # Lecture du jeton dans l'en-tête Authorization
from sqlalchemy.orm import Session  # Session de base de données

from app.config import settings  # Paramètres
from app.database import get_db  # Fournisseur de session
from app.models.utilisateur import Utilisateur  # Table des utilisateurs
from app.services.historique import journaliser  # Journal d'audit
from app.services.securite import HASH_BIDON, lire_jeton, verifier_mot_de_passe  # Outils de sécurité

oauth2 = OAuth2PasswordBearer(tokenUrl="/auth/connexion", auto_error=False)  # On gère nous-mêmes le message d'erreur
NIVEAUX = {"lecteur": 1, "comptable": 2, "admin": 3}  # Hiérarchie des rôles
POLITIQUE = {"GET": "lecteur", "POST": "comptable", "PUT": "comptable", "PATCH": "comptable", "DELETE": "admin"}  # Rôle minimal selon la méthode HTTP
ROUTES_MDP = {"/auth/moi", "/auth/mot-de-passe", "/auth/deconnexion"}  # Routes autorisées même si le mot de passe doit être changé
MESSAGE_GENERIQUE = "Identifiant ou mot de passe incorrect."  # Même message pour tous les échecs (pas d'indice pour un attaquant)


def authentifier(nom: str, mot_de_passe: str, ip: Optional[str], db: Session) -> Utilisateur:  # Vérifie une connexion
    nom = (nom or "").strip().lower()[:50]  # Identifiant normalisé
    refus = HTTPException(status_code=401, detail=MESSAGE_GENERIQUE, headers={"WWW-Authenticate": "Bearer"})  # Refus standard
    utilisateur = db.query(Utilisateur).filter(Utilisateur.nom_utilisateur == nom).first()  # Recherche du compte
    if utilisateur is None:  # Identifiant inconnu
        verifier_mot_de_passe(mot_de_passe, HASH_BIDON)  # Même temps de calcul que pour un vrai compte
        journaliser(db, None, "connexion", f"Échec : identifiant inconnu « {nom} »", succes=False, utilisateur={}, ip=ip)  # Journal
        raise refus  # Refus

    acteur = {"id": utilisateur.id, "nom": utilisateur.nom_utilisateur}  # Auteur des lignes de journal suivantes
    maintenant = datetime.now()  # Heure actuelle
    if utilisateur.verrouille_jusqua and utilisateur.verrouille_jusqua > maintenant:  # Compte verrouillé
        minutes = int((utilisateur.verrouille_jusqua - maintenant).total_seconds() // 60) + 1  # Minutes restantes
        journaliser(db, None, "connexion", "Échec : compte verrouillé", succes=False, utilisateur=acteur, ip=ip)  # Journal
        raise HTTPException(status_code=423, detail=f"Compte temporairement verrouillé après trop d'échecs. Réessaie dans {minutes} minute(s).")  # Refus (le mot de passe n'est même pas testé)
    if not utilisateur.actif:  # Compte désactivé
        verifier_mot_de_passe(mot_de_passe, HASH_BIDON)  # Même temps de calcul
        journaliser(db, None, "connexion", "Échec : compte désactivé", succes=False, utilisateur=acteur, ip=ip)  # Journal
        raise refus  # Refus (message générique)

    if not verifier_mot_de_passe(mot_de_passe, utilisateur.mot_de_passe_hash):  # Mauvais mot de passe
        utilisateur.echecs_consecutifs = (utilisateur.echecs_consecutifs or 0) + 1  # Un échec de plus
        detail = f"Échec : mot de passe incorrect ({utilisateur.echecs_consecutifs}/{settings.MAX_TENTATIVES_CONNEXION})"  # Message de journal
        if utilisateur.echecs_consecutifs >= settings.MAX_TENTATIVES_CONNEXION:  # Seuil atteint
            utilisateur.verrouille_jusqua = maintenant + timedelta(minutes=settings.VERROUILLAGE_MIN)  # Verrouillage
            utilisateur.echecs_consecutifs = 0  # Compteur remis à zéro
            detail += f" → compte verrouillé {settings.VERROUILLAGE_MIN} min"  # On le note
        journaliser(db, None, "connexion", detail, succes=False, utilisateur=acteur, ip=ip)  # Journal (valide aussi le compteur)
        raise refus  # Refus

    utilisateur.echecs_consecutifs = 0  # Succès : compteur remis à zéro
    utilisateur.verrouille_jusqua = None  # Plus de verrouillage
    utilisateur.derniere_connexion = maintenant  # Date de connexion
    journaliser(db, None, "connexion", "Connexion réussie", utilisateur=acteur, ip=ip)  # Journal (valide aussi les modifications)
    return utilisateur  # Connexion acceptée


def utilisateur_courant(request: Request, jeton: Optional[str] = Depends(oauth2), db: Session = Depends(get_db)) -> Utilisateur:  # Identifie l'utilisateur de la requête
    erreur = HTTPException(status_code=401, detail="Session invalide ou expirée : reconnecte-toi.", headers={"WWW-Authenticate": "Bearer"})  # Refus standard
    charge = lire_jeton(jeton)  # Contrôle de la signature et de l'expiration
    if charge is None:  # Jeton absent ou invalide
        raise erreur  # Refus
    try:  # L'identifiant doit être un entier
        identifiant = int(charge["sub"])  # Identifiant de l'utilisateur
    except (KeyError, ValueError, TypeError):  # Jeton incohérent
        raise erreur  # Refus
    utilisateur = db.query(Utilisateur).filter(Utilisateur.id == identifiant).first()  # Le compte existe-t-il encore ?
    if utilisateur is None or not utilisateur.actif or charge.get("v") != utilisateur.version_token:  # Inconnu, désactivé ou jeton révoqué
        raise erreur  # Refus
    if utilisateur.mdp_a_changer and request.url.path not in ROUTES_MDP:  # Mot de passe provisoire
        raise HTTPException(status_code=403, detail="Tu dois d'abord changer ton mot de passe.")  # Refus
    db.info["utilisateur"] = {"id": utilisateur.id, "nom": utilisateur.nom_utilisateur, "role": utilisateur.role}  # Mémorisé dans la session : le journal saura qui agit
    db.info["ip"] = request.client.host if request.client else None  # Adresse IP de l'appelant
    return utilisateur  # Utilisateur identifié


def verifier_role(request: Request, utilisateur: Utilisateur, db: Session, requis: str):  # Contrôle le rôle minimal
    if NIVEAUX[utilisateur.role] < NIVEAUX[requis]:  # Rôle insuffisant
        journaliser(db, None, "acces_refuse", f"{request.method} {request.url.path} : rôle « {utilisateur.role} » insuffisant (« {requis} » requis)", succes=False)  # Journal
        raise HTTPException(status_code=403, detail=f"Droits insuffisants : le rôle « {requis} » est requis.")  # Refus


def controle_acces(request: Request, utilisateur: Utilisateur = Depends(utilisateur_courant), db: Session = Depends(get_db)) -> Utilisateur:  # Contrôle selon la méthode HTTP (lecture / écriture / suppression)
    verifier_role(request, utilisateur, db, POLITIQUE.get(request.method, "admin"))  # Méthode inconnue = admin
    return utilisateur  # Accès accordé


def exiger_role(role_min: str):  # Fabrique une dépendance qui exige un rôle précis
    def verification(request: Request, utilisateur: Utilisateur = Depends(utilisateur_courant), db: Session = Depends(get_db)) -> Utilisateur:  # Dépendance générée
        verifier_role(request, utilisateur, db, role_min)  # Contrôle du rôle
        return utilisateur  # Accès accordé
    return verification  # On renvoie la dépendance