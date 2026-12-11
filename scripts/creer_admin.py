import getpass  # Saisie du mot de passe sans l'afficher
import re  # Expressions régulières

from fastapi import HTTPException  # Pour récupérer le message de la politique de mot de passe

from app.database import Base, SessionLocal, engine  # Accès à la base
from app.models.utilisateur import Utilisateur  # Table des utilisateurs
from app.services.historique import journaliser  # Journal d'audit
from app.services.securite import hacher_mot_de_passe, verifier_politique  # Outils de sécurité


def main():  # Crée le premier administrateur
    Base.metadata.create_all(bind=engine)  # On s'assure que la table existe
    db = SessionLocal()  # Session de base de données
    try:  # On referme toujours la session
        if db.query(Utilisateur).filter(Utilisateur.role == "admin", Utilisateur.actif.is_(True)).first():  # Un admin existe déjà
            print("Un administrateur actif existe déjà : crée les autres comptes depuis l'application.")  # Refus
            return  # Fin
        nom = input("Identifiant de l'administrateur (minuscules, chiffres, . _ -) : ").strip().lower()  # Saisie de l'identifiant
        if not re.fullmatch(r"[a-z0-9._-]{3,50}", nom):  # Format invalide
            print("Identifiant invalide (3 à 50 caractères : minuscules, chiffres, . _ -).")  # Message
            return  # Fin
        nom_complet = input("Nom complet : ").strip()  # Saisie du nom
        mot_de_passe = getpass.getpass("Mot de passe : ")  # Saisie masquée
        if mot_de_passe != getpass.getpass("Confirme le mot de passe : "):  # Confirmation différente
            print("Les deux mots de passe sont différents.")  # Message
            return  # Fin
        try:  # Politique de mot de passe
            verifier_politique(mot_de_passe, nom)  # Contrôle
        except HTTPException as erreur:  # Mot de passe trop faible
            print(erreur.detail)  # Message
            return  # Fin
        admin = Utilisateur(  # Nouveau compte administrateur
            nom_utilisateur=nom, nom_complet=nom_complet or None,
            mot_de_passe_hash=hacher_mot_de_passe(mot_de_passe),  # Seul le hash est conservé
            role="admin", actif=True, mdp_a_changer=False,  # Le mot de passe vient d'être choisi par son propriétaire
        )
        db.add(admin)  # Ajout à la session
        db.commit()  # Validation
        db.refresh(admin)  # Rechargement
        journaliser(db, None, "utilisateur", f"Administrateur initial « {nom} » créé (script d'installation)", utilisateur={"id": admin.id, "nom": nom})  # Journal
        print(f"Administrateur « {nom} » créé.")  # Confirmation
    finally:  # Quoi qu'il arrive
        db.close()  # On referme la session


if __name__ == "__main__":  # Exécuté uniquement quand on lance le script
    main()  # Lancement