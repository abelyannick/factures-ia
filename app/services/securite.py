import base64  # Encodage texte des octets (sel, empreinte)
import hashlib  # scrypt : hachage de mots de passe (module standard)
import hmac  # Comparaison à temps constant
import os  # Génération d'aléa sécurisé
import re  # Expressions régulières
from datetime import datetime, timedelta, timezone  # Dates (UTC pour les jetons)
from typing import Optional  # Valeur possiblement absente

import jwt  # PyJWT : création et lecture des jetons
from fastapi import HTTPException  # Erreurs HTTP

from app.config import settings  # Paramètres (secret, durée)

N_SCRYPT, R_SCRYPT, P_SCRYPT = 2 ** 14, 8, 1  # Coût du hachage : volontairement lent pour freiner la force brute
ALGORITHME_JWT = "HS256"  # Algorithme de signature des jetons


def _b64(octets: bytes) -> str:  # Octets -> texte
    return base64.b64encode(octets).decode("ascii")  # Encodage base64


def hacher_mot_de_passe(mot_de_passe: str) -> str:  # Produit le hash à stocker
    sel = os.urandom(16)  # Sel aléatoire unique à ce mot de passe
    empreinte = hashlib.scrypt(mot_de_passe.encode("utf-8"), salt=sel, n=N_SCRYPT, r=R_SCRYPT, p=P_SCRYPT, dklen=32)  # Hachage scrypt
    return f"scrypt${N_SCRYPT}${R_SCRYPT}${P_SCRYPT}${_b64(sel)}${_b64(empreinte)}"  # Format : algo, paramètres, sel, empreinte


def verifier_mot_de_passe(mot_de_passe: str, hash_stocke: str) -> bool:  # Compare un mot de passe saisi au hash stocké
    try:  # Un hash mal formé ne doit jamais faire planter la connexion
        algo, n, r, p, sel, attendu = hash_stocke.split("$")  # On découpe le hash stocké
        if algo != "scrypt":  # Algorithme inconnu
            return False  # Refus
        attendu_octets = base64.b64decode(attendu)  # Empreinte attendue
        calcule = hashlib.scrypt(mot_de_passe.encode("utf-8"), salt=base64.b64decode(sel), n=int(n), r=int(r), p=int(p), dklen=len(attendu_octets))  # Même calcul avec le mot de passe saisi
    except (ValueError, TypeError):  # Hash corrompu
        return False  # Refus
    return hmac.compare_digest(calcule, attendu_octets)  # Comparaison à temps constant (pas de fuite par le temps de réponse)


HASH_BIDON = hacher_mot_de_passe("mot-de-passe-bidon-pour-egaliser-les-temps-de-reponse")  # Sert à ne pas révéler qu'un identifiant n'existe pas


def verifier_politique(mot_de_passe: str, nom_utilisateur: str):  # Refuse un mot de passe trop faible
    erreurs = []  # Problèmes trouvés
    if len(mot_de_passe) < 10:  # Trop court
        erreurs.append("10 caractères minimum")
    if len(mot_de_passe) > 128:  # Trop long (protection contre les abus)
        erreurs.append("128 caractères maximum")
    if not re.search(r"[A-Za-z]", mot_de_passe) or not re.search(r"\d", mot_de_passe):  # Il faut au moins une lettre et un chiffre
        erreurs.append("au moins une lettre et un chiffre")
    if nom_utilisateur and nom_utilisateur.lower() in mot_de_passe.lower():  # Contient l'identifiant
        erreurs.append("ne doit pas contenir l'identifiant")
    if erreurs:  # Au moins un problème
        raise HTTPException(status_code=422, detail="Mot de passe refusé : " + " ; ".join(erreurs) + ".")  # Refus


def creer_jeton(utilisateur) -> str:  # Crée un jeton de session signé
    maintenant = datetime.now(timezone.utc)  # Heure actuelle (UTC)
    charge = {  # Contenu du jeton
        "sub": str(utilisateur.id),  # Identité : identifiant de l'utilisateur
        "v": utilisateur.version_token,  # Version : permet la révocation
        "iat": maintenant,  # Date d'émission
        "exp": maintenant + timedelta(minutes=settings.JWT_DUREE_MIN),  # Date d'expiration
    }
    return jwt.encode(charge, settings.JWT_SECRET, algorithm=ALGORITHME_JWT)  # Signature avec le secret


def lire_jeton(jeton: Optional[str]) -> Optional[dict]:  # Vérifie un jeton ; renvoie son contenu ou rien
    if not jeton:  # Pas de jeton
        return None  # Refus
    try:  # Signature et expiration contrôlées
        return jwt.decode(jeton, settings.JWT_SECRET, algorithms=[ALGORITHME_JWT])  # Un seul algorithme accepté (évite les jetons forgés)
    except jwt.PyJWTError:  # Jeton falsifié, expiré ou mal formé
        return None  # Refus