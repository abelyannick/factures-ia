# Factures IA : traitement intelligent des factures

Application locale qui **lit** des factures (PDF, scans, photos), les **classe**, propose l'**imputation comptable** (Plan comptable général), **contrôle** leur cohérence et prépare l'**écriture** soumise à la **validation d'un comptable**. Tout est tracé, et chaque résultat d'IA porte un score de confiance.

Projet personnel (Data Science & IA).

## Le problème

Le traitement des factures est chronophage et source d'erreurs : lecture, saisie, extraction des montants, vérification, imputation, préparation des écritures. Ce projet automatise ces étapes **en gardant l'humain dans la boucle**.

## Fonctionnement

```mermaid
flowchart LR
    A[Import] --> B[Extraction OCR] --> C[Classification] --> D[Imputation] --> E[Contrôle] --> F[Écriture] --> G[Validation]
    H[(PostgreSQL)] --- A
    H --- G
    G --> I[Power BI]
```

| Étape : Ce que fait l'application 
| 1. Import : PDF natif, PDF scanné, JPG, PNG ; refus d'un fichier déjà importé (empreinte SHA-256) ; modification, remplacement, suppression 
| 2. Extraction :  Texte natif ou OCR Tesseract (après nettoyage d'image OpenCV) ; numéro, date, fournisseur, SIRET, TVA intracommunautaire, HT, TVA, TTC ; correction manuelle possible 
| 3. Classification :  Facture fournisseur ou client, devis, avoir, reçu ; le sens vient de la position de l'entreprise dans le document 
| 4. Imputation : Comptes du PCG par règles, **LLM local (Ollama)** uniquement quand les règles hésitent, parmi une liste imposée ;  
| 5. Contrôle : HT + TVA = TTC, taux de TVA, mentions obligatoires, doublons, équilibre débit/crédit, scores de confiance 
| 6. Stockage et validation : Écriture enregistrée, décision du comptable, dossier complet, historique, intégrité du fichier original 

## Choix de conception

- **IA locale et encadrée** : les factures ne quittent jamais la machine ; le LLM ne choisit que dans une liste de comptes, sa réponse est vérifiée, et les montants ne viennent jamais de lui.
- **Scores de confiance** : le score global est celui du maillon le plus faible ; sous 70 %, validation humaine.
- **Traçabilité** : auteur et adresse IP de chaque action ; journal à chaîne d'empreintes SHA-256 qui détecte toute modification.
- **Explicabilité** : chaque décision de classification et d'imputation est accompagnée de ses raisons.

## Sécurité

Authentification par jeton JWT, mots de passe hachés (scrypt), trois rôles (lecteur, comptable, admin), verrouillage après 5 échecs, mot de passe provisoire à changer, séparation des tâches optionnelle, compte de lecture seule pour Power BI.

## Stack technique

Python · FastAPI · SQLAlchemy · PostgreSQL · Tesseract OCR · OpenCV · PyMuPDF · Ollama (llama3.2) · Streamlit · Power BI

## Installation (Windows 11)

Prérequis : Python 3.11 ou plus, PostgreSQL, [Tesseract](https://github.com/UB-Mannheim/tesseract/wiki) (avec la langue française), [Ollama](https://ollama.com).

```powershell
git clone https://github.com/TON-COMPTE/factures-ia.git
cd factures-ia
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
ollama pull llama3.2
psql -U postgres -c "CREATE DATABASE factures_db;"
copy .env.example .env
```

Édite `.env` (voir les commentaires dans le fichier), puis crée le premier administrateur et lance l'application dans deux terminaux :

```powershell
python -m scripts.creer_admin
uvicorn app.main:app --reload
streamlit run ui\streamlit_app.py --server.address 127.0.0.1
```

Les tables sont créées automatiquement au premier démarrage. Interface : http://localhost:8501 · Documentation de l'API : http://127.0.0.1:8000/docs

## Tableau de bord Power BI

`sql/vues_powerbi.sql` crée un schéma `bi` en lecture seule. Le modèle et les mesures DAX sont décrits dans [docs/powerbi.md](docs/powerbi.md).

## Structure du dépôt

```
app/
  api/        routes FastAPI
  models/     tables SQLAlchemy
  schemas/    formats d'entrée et de sortie (Pydantic)
  services/   logique métier (ocr, extraction, classification, imputation, controle, ecritures, validation, auth...)
ui/           interface Streamlit
scripts/      création du premier administrateur
sql/          vues pour Power BI
ressources/   plan comptable (CSV)
```

## Limites connues

- Une seule entreprise gérée ; un compte principal par facture ; TVA de la France métropolitaine uniquement.
- Pas de HTTPS ni de double authentification (usage local).
- La précision de l'extraction n'est pas encore mesurée sur un jeu annoté.

## Feuille de route

- [x] Import, extraction OCR, classification, imputation, contrôle, validation
- [x] Authentification, rôles, journal d'audit infalsifiable
- [ ] Détection d'anomalies statistiques (montants et taux de TVA inhabituels) *(en cours)*
- [ ] Tableau de bord Power BI *(en cours)*
- [ ] Pipeline ETL/ELT, orchestration Apache Airflow, transformations dbt *(prévu)*
- [ ] Tests automatisés et mesure de précision sur un échantillon annoté


## Auteur

Yannick Freddy · quenumfreddy@yahoo.com