from typing import List, Optional  # Liste et valeur optionnelle

from fastapi import APIRouter, Depends  # Outils FastAPI
from sqlalchemy.orm import Session  # Type de session

from app.database import get_db  # Fournisseur de session
from app.models.historique import Historique  # Table du journal
from app.schemas.auth import VerificationChaineOut  # Format du contrôle d'intégrité
from app.schemas.historique import HistoriqueOut  # Format de réponse
from app.services.auth import exiger_role  # Contrôle d'accès
from app.services.historique import verifier_chaine  # Contrôle d'intégrité du journal

router = APIRouter(prefix="/historique", tags=["Historique"], dependencies=[Depends(exiger_role("admin"))])  # Journal global réservé à l'administrateur


@router.get("/verification", response_model=VerificationChaineOut)  # GET /historique/verification : le journal a-t-il été falsifié ?
def verification(db: Session = Depends(get_db)):
    return verifier_chaine(db)  # Contrôle de toute la chaîne


@router.get("/", response_model=List[HistoriqueOut])  # GET /historique/ : journal de tous les documents
def journal(limite: int = 100, action: Optional[str] = None, db: Session = Depends(get_db)):  # limite : nombre de lignes ; action : filtre facultatif
    requete = db.query(Historique)  # Toutes les lignes du journal
    if action:  # Filtre demandé
        requete = requete.filter(Historique.action == action)  # On garde une seule sorte d'action
    return requete.order_by(Historique.date_action.desc(), Historique.id.desc()).limit(min(limite, 1000)).all()  # Du plus récent au plus ancien (1000 au maximum)