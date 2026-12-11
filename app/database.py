from sqlalchemy import create_engine  # Crée la connexion à la base de données
from sqlalchemy.orm import declarative_base, sessionmaker  # Outils ORM (tables Python <-> tables SQL)

from app.config import settings  # On récupère l'adresse de la base depuis la config

engine = create_engine(settings.DATABASE_URL)  # Le "moteur" qui parle à PostgreSQL
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)  # Fabrique de sessions (une session = une conversation avec la base)
Base = declarative_base()  # Classe mère de tous nos modèles de tables


def get_db():  # Fonction fournie à FastAPI pour obtenir une session par requête
    db = SessionLocal()  # On ouvre une session
    try:  # Bloc protégé
        yield db  # On donne la session à la route qui en a besoin
    finally:  # Quoi qu'il arrive (succès ou erreur)...
        db.close()  # ...on referme la session pour libérer la connexion