from datetime import datetime  # Type date/heure
from typing import Literal, Optional  # Valeurs imposées et valeur optionnelle

from pydantic import BaseModel, ConfigDict, Field  # Modèle de validation et contraintes

Role = Literal["lecteur", "comptable", "admin"]  # Les trois rôles possibles


class UtilisateurOut(BaseModel):  # Ce que l'API renvoie sur un utilisateur (jamais le mot de passe)
    model_config = ConfigDict(from_attributes=True)  # Conversion depuis un objet SQLAlchemy

    id: int  # Identifiant
    nom_utilisateur: str  # Identifiant de connexion
    nom_complet: Optional[str] = None  # Nom affiché
    role: str  # Rôle
    actif: bool  # Compte actif ?
    mdp_a_changer: bool  # Doit changer son mot de passe ?
    verrouille_jusqua: Optional[datetime] = None  # Fin de verrouillage
    derniere_connexion: Optional[datetime] = None  # Dernière connexion
    date_creation: Optional[datetime] = None  # Création du compte


class JetonOut(BaseModel):  # Réponse à une connexion réussie
    access_token: str  # Le jeton de session
    token_type: str  # Toujours "bearer"
    expires_in_minutes: int  # Durée de validité
    utilisateur: UtilisateurOut  # L'utilisateur connecté


class ChangerMotDePasseIn(BaseModel):  # Demande de changement de mot de passe
    ancien_mot_de_passe: str = Field(max_length=128)  # Mot de passe actuel
    nouveau_mot_de_passe: str = Field(max_length=128)  # Nouveau mot de passe (politique contrôlée dans le service)


class UtilisateurCreationIn(BaseModel):  # Création d'un utilisateur par l'administrateur
    model_config = ConfigDict(str_strip_whitespace=True)  # Supprime les espaces autour des textes

    nom_utilisateur: str = Field(pattern=r"^[a-z0-9._-]{3,50}$")  # 3 à 50 caractères : minuscules, chiffres, . _ -
    nom_complet: Optional[str] = Field(default=None, max_length=100)  # Nom affiché
    role: Role = "lecteur"  # Rôle (lecteur par défaut : le moins de droits)
    mot_de_passe_temporaire: str = Field(max_length=128)  # Mot de passe provisoire


class UtilisateurModificationIn(BaseModel):  # Modification d'un utilisateur par l'administrateur
    model_config = ConfigDict(str_strip_whitespace=True)  # Supprime les espaces autour des textes

    nom_complet: Optional[str] = Field(default=None, max_length=100)  # Nouveau nom affiché
    role: Optional[Role] = None  # Nouveau rôle
    actif: Optional[bool] = None  # Activer ou désactiver
    deverrouiller: bool = False  # Lever un verrouillage
    nouveau_mot_de_passe: Optional[str] = Field(default=None, max_length=128)  # Réinitialiser le mot de passe (provisoire)


class VerificationChaineOut(BaseModel):  # Résultat du contrôle d'intégrité du journal
    integre: bool  # La chaîne est-elle intacte ?
    lignes_verifiees: int  # Lignes protégées contrôlées
    lignes_anterieures_non_protegees: int  # Anciennes lignes sans empreinte
    premiere_anomalie_id: Optional[int] = None  # Première ligne suspecte
    message: str  # Explication
    derniere_empreinte: Optional[str] = None  # À noter ailleurs pour détecter une suppression en fin de journal