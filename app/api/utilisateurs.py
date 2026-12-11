from typing import List  # Type "liste de..."

from fastapi import APIRouter, Depends, HTTPException  # Outils FastAPI
from sqlalchemy.orm import Session  # Type de session

from app.database import get_db  # Fournisseur de session
from app.models.utilisateur import Utilisateur  # Table des utilisateurs
from app.schemas.auth import UtilisateurCreationIn, UtilisateurModificationIn, UtilisateurOut  # Formats d'entrée et de sortie
from app.services.auth import exiger_role, utilisateur_courant  # Contrôle d'accès
from app.services.historique import journaliser  # Journal d'audit
from app.services.securite import hacher_mot_de_passe, verifier_politique  # Outils de sécurité

router = APIRouter(prefix="/utilisateurs", tags=["Administration"], dependencies=[Depends(exiger_role("admin"))])  # Toutes ces routes exigent le rôle admin


@router.get("/", response_model=List[UtilisateurOut])  # GET /utilisateurs/ : liste des comptes
def lister(db: Session = Depends(get_db)):
    return db.query(Utilisateur).order_by(Utilisateur.id).all()  # Tous les comptes


@router.post("/", response_model=UtilisateurOut, status_code=201)  # POST /utilisateurs/ : créer un compte
def creer(donnees: UtilisateurCreationIn, db: Session = Depends(get_db)):
    if db.query(Utilisateur).filter(Utilisateur.nom_utilisateur == donnees.nom_utilisateur).first():  # Identifiant déjà pris
        raise HTTPException(status_code=409, detail="Cet identifiant existe déjà.")  # Refus
    verifier_politique(donnees.mot_de_passe_temporaire, donnees.nom_utilisateur)  # Politique de mot de passe
    utilisateur = Utilisateur(  # Nouveau compte
        nom_utilisateur=donnees.nom_utilisateur, nom_complet=donnees.nom_complet,
        mot_de_passe_hash=hacher_mot_de_passe(donnees.mot_de_passe_temporaire),  # Seul le hash est conservé
        role=donnees.role, actif=True, mdp_a_changer=True,  # Changement obligatoire à la première connexion
    )
    db.add(utilisateur)  # Ajout à la session
    journaliser(db, None, "utilisateur", f"Utilisateur « {donnees.nom_utilisateur} » créé avec le rôle {donnees.role}")  # Journal (valide aussi la création)
    db.refresh(utilisateur)  # Rechargement
    return utilisateur  # Compte créé


@router.patch("/{utilisateur_id}", response_model=UtilisateurOut)  # PATCH /utilisateurs/3 : modifier un compte
def modifier(utilisateur_id: int, donnees: UtilisateurModificationIn, admin: Utilisateur = Depends(utilisateur_courant), db: Session = Depends(get_db)):
    cible = db.query(Utilisateur).filter(Utilisateur.id == utilisateur_id).first()  # Compte visé
    if cible is None:  # Introuvable
        raise HTTPException(status_code=404, detail="Utilisateur introuvable.")  # Erreur 404
    changements = donnees.model_dump(exclude_unset=True)  # Uniquement les champs envoyés
    if cible.id == admin.id and (changements.get("actif") is False or changements.get("role") not in (None, "admin")):  # Auto-sabotage
        raise HTTPException(status_code=409, detail="Tu ne peux pas te désactiver ni retirer ton propre rôle d'administrateur.")  # Refus
    notes, revoquer = [], False  # Résumé des changements ; faut-il révoquer les jetons ?
    if changements.get("role") and changements["role"] != cible.role:  # Changement de rôle
        notes.append(f"rôle {cible.role} → {changements['role']}")  # On note
        cible.role, revoquer = changements["role"], True  # Application ; les droits changent donc les jetons sont révoqués
    if changements.get("actif") is not None and changements["actif"] != cible.actif:  # Activation / désactivation
        notes.append("compte activé" if changements["actif"] else "compte désactivé")  # On note
        cible.actif, revoquer = changements["actif"], True  # Application
    if "nom_complet" in changements and changements["nom_complet"] != cible.nom_complet:  # Nom modifié
        cible.nom_complet = changements["nom_complet"]  # Application
        notes.append("nom modifié")  # On note
    if changements.get("deverrouiller"):  # Levée du verrouillage
        cible.verrouille_jusqua, cible.echecs_consecutifs = None, 0  # Application
        notes.append("compte déverrouillé")  # On note
    if changements.get("nouveau_mot_de_passe"):  # Réinitialisation du mot de passe
        verifier_politique(changements["nouveau_mot_de_passe"], cible.nom_utilisateur)  # Politique de mot de passe
        cible.mot_de_passe_hash = hacher_mot_de_passe(changements["nouveau_mot_de_passe"])  # Nouveau hash
        cible.mdp_a_changer, revoquer = True, True  # Changement obligatoire à la prochaine connexion
        notes.append("mot de passe réinitialisé")  # On note (jamais la valeur)
    if not notes:  # Rien n'a changé
        raise HTTPException(status_code=400, detail="Aucune modification.")  # Refus
    if revoquer:  # Droits ou accès modifiés
        cible.version_token += 1  # Ses sessions en cours sont coupées
    journaliser(db, None, "utilisateur", f"Utilisateur « {cible.nom_utilisateur} » : " + " ; ".join(notes))  # Journal (valide aussi les modifications)
    db.refresh(cible)  # Rechargement
    return cible  # Compte modifié