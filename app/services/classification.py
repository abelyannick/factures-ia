import re  # Expressions régulières
import unicodedata  # Pour retirer les accents
from fastapi import HTTPException  # Erreurs HTTP
from sqlalchemy.orm import Session  # Session de base de données

from app.config import settings  # Paramètres (identité de l'entreprise)
from app.models.classification import Classification  # Table des classifications
from app.models.document import Document  # Table des documents
from app.models.extraction import Extraction  # Table des extractions (Brique 2)
from app.services.extraction import luhn_valide  # Contrôle de clé d'un SIRET

SEUIL_NATURE = 3  # Score minimal pour affirmer une nature (sinon "autre")
FORMES_JURIDIQUES = {"sarl", "sas", "sasu", "eurl", "sa", "sci", "snc", "selarl",
             "scop", "ei", "ets", "etablissements", "societe"}  # Mots ignorés dans le nom de l'entreprise


def regex(expression: str):  # Raccourci : compile un motif insensible à la casse
    return re.compile(expression, re.IGNORECASE | re.MULTILINE)  # MULTILINE : ^ et $ valent pour chaque ligne


# ---------- INDICES PAR NATURE : (motif, poids) ----------
NATURES = {
    "avoir": [  # Indices d'un avoir
        (regex(r"\bfacture\s+d['’]?\s?avoir\b"), 6),  # "Facture d'avoir"
        (regex(r"\bavoir\s*(?:n[°º]|num[ée]ro|:)"), 6),  # "Avoir n° 12"
        (regex(r"\bnote\s+de\s+cr[ée]dit\b"), 6),  # "Note de crédit"
        (regex(r"\bcredit\s+note\b"), 6),  # "Credit note"
        (regex(r"^\s*avoir\s*$"), 6),  # Une ligne contenant uniquement "AVOIR"
    ],
    "devis": [  # Indices d'un devis
        (regex(r"\bdevis\b"), 4),  # Le mot "devis"
        (regex(r"bon\s+pour\s+accord"), 4),  # "Bon pour accord" (signature du client)
        (regex(r"proposition\s+commerciale|offre\s+de\s+prix"), 3),  # Autres intitulés
        (regex(r"validit[ée]|valable\s+jusqu"), 2),  # Durée de validité de l'offre
    ],
    "facture": [  # Indices d'une facture
        (regex(r"\bfacture\b"), 3),  # Le mot "facture"
        (regex(r"\binvoice\b"), 3),  # Version anglaise
        (regex(r"net\s+[àa]\s+payer"), 1),  # "Net à payer"
        (regex(r"[ée]ch[ée]ance"), 1),  # Échéance de paiement
    ],
    "recu": [  # Indices d'un reçu / ticket
        (regex(r"\bre[çc]u\b"), 3),  # "Reçu"
        (regex(r"\bticket\b"), 3),  # "Ticket de caisse"
        (regex(r"\bquittance\b"), 3),  # "Quittance"
        (regex(r"justificatif\s+de\s+paiement"), 3),  # Justificatif de paiement
        (regex(r"acquitt[ée]e?"), 2),  # "Acquittée"
        (regex(r"\bcarte\s+(?:bancaire|bleue)\b|\bsans\s+contact\b|\besp[èe]ces\b"), 1),  # Moyens de paiement typiques d'un ticket
    ],
}

RE_ROLE_DESTINATAIRE = regex(r"client|destinataire|factur[ée]e?\s*[àa]|adress[ée]e?\s*[àa]|livr[ée]e?\s*[àa]|bill\s*to|ship\s*to|acheteur")  # Mots qui introduisent le client
RE_ROLE_EMETTEUR = regex(r"fournisseur|[ée]metteur|vendeur|prestataire|exp[ée]diteur|si[èe]ge\s+social|\bRCS\b|au\s+capital")  # Mots qui introduisent l'émetteur (mentions légales)


# ---------- FONCTIONS UTILITAIRES ----------
def normaliser(texte: str) -> str:  # Texte en minuscules, sans accents ni ponctuation
    sans_accents = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()  # "É" devient "E"
    return re.sub(r"[^a-z0-9]+", " ", sans_accents.lower()).strip()  # Tout ce qui n'est pas lettre ou chiffre devient un espace


def jetons_distinctifs(nom: str) -> set:  # Mots caractéristiques d'un nom d'entreprise
    return {mot for mot in normaliser(nom).split() if mot not in FORMES_JURIDIQUES}  # "SAS Martin" -> {"martin"}


def charger_entreprise():  # Lit et valide l'identité de TON entreprise (.env)
    nom = settings.ENTREPRISE_NOM.strip()  # Nom saisi
    siret = re.sub(r"\D", "", settings.ENTREPRISE_SIRET)  # SIRET réduit à ses chiffres
    if not nom or not siret:  # Un des deux manque
        raise HTTPException(status_code=400, detail="Renseigne ENTREPRISE_NOM et ENTREPRISE_SIRET dans .env, puis relance l'API.")  # Message clair
    if len(siret) != 14 or not luhn_valide(siret):  # SIRET mal formé
        raise HTTPException(status_code=400, detail="ENTREPRISE_SIRET invalide (14 chiffres, clé de contrôle incorrecte).")  # Message clair
    jetons = jetons_distinctifs(nom)  # Mots caractéristiques du nom
    if not jetons:  # Le nom ne contient que des formes juridiques
        raise HTTPException(status_code=400, detail="ENTREPRISE_NOM trop générique.")  # Message clair
    return siret[:9], jetons  # On renvoie le SIREN (9 premiers chiffres) et les mots du nom


def ligne_concerne_entreprise(ligne: str, siren: str, jetons_nom: set) -> bool:  # Cette ligne parle-t-elle de ton entreprise ?
    if siren in re.sub(r"\D", "", ligne):  # Le SIREN apparaît (dans un SIRET ou un numéro de TVA)
        return True  # Oui
    return jetons_nom <= set(normaliser(ligne).split())  # Ou tous les mots du nom sont présents dans la ligne


def role_autour(lignes: list, i: int):  # Rôle (destinataire / émetteur) du bloc où se trouve la ligne i
    for k in range(i, max(-1, i - 5), -1):  # On remonte de la ligne i jusqu'à 4 lignes avant
        if RE_ROLE_DESTINATAIRE.search(lignes[k]):  # Mot du type "Client :" trouvé
            return "destinataire"  # Ton entreprise est dans le bloc client
        if RE_ROLE_EMETTEUR.search(lignes[k]):  # Mot du type "RCS", "au capital"
            return "emetteur"  # Ton entreprise est dans le bloc émetteur
    return None  # Aucun indice de rôle


# ---------- DÉTECTION DE LA NATURE ----------
def detecter_nature(texte: str, categorie_declaree: str):  # Renvoie (nature, confiance, raisons)
    lignes = [l for l in texte.split("\n") if l.strip()]  # Lignes non vides
    entete = "\n".join(lignes[:12])  # Les 12 premières lignes = zone du titre
    scores = {}  # Score de chaque nature
    raisons = []  # Explications
    for nature, indices in NATURES.items():  # Pour chaque nature possible
        score = 0  # Score de départ
        for motif, poids in indices:  # Pour chaque indice
            dans_entete = motif.search(entete)  # Présent dans l'en-tête ?
            dans_texte = motif.search(texte)  # Présent ailleurs dans le texte ?
            if dans_entete:  # Dans l'en-tête : poids doublé
                score += poids * 2  # On ajoute
                raisons.append(f"« {dans_entete.group(0).strip()} » dans l'en-tête → {nature} (+{poids * 2})")  # On note la raison
            elif dans_texte:  # Ailleurs dans le document : poids normal
                score += poids  # On ajoute
                raisons.append(f"« {dans_texte.group(0).strip()} » dans le texte → {nature} (+{poids})")  # On note la raison
        scores[nature] = score  # On enregistre le score de cette nature

    meilleur = max(scores, key=scores.get)  # Nature au score le plus élevé
    classement = sorted(scores.values(), reverse=True)  # Scores du plus grand au plus petit
    score_max, score_second = classement[0], classement[1]  # Le meilleur et le deuxième

    if score_max < SEUIL_NATURE:  # Aucun indice net
        if categorie_declaree in ("facture", "avoir", "devis", "recu"):  # L'utilisateur avait choisi un type précis
            raisons.append("Aucun indice net dans le texte : catégorie choisie à l'import conservée")  # On note
            return categorie_declaree, 0.5, raisons  # On la garde avec une confiance moyenne
        raisons.append("Aucun indice net dans le texte : type « autre »")  # On note
        return "autre", 0.3, raisons  # Type autre, confiance faible

    confiance = round(score_max / (score_max + score_second) * min(1.0, score_max / 6), 2)  # Confiance = écart avec le 2e × force des indices
    return meilleur, confiance, raisons  # Résultat


# ---------- DÉTECTION DU SENS (ACHAT / VENTE) ----------
def detecter_sens(lignes: list, extraction: Extraction, siren: str, jetons_nom: set):  # Renvoie (sens, confiance, raisons)
    positions = [i for i, l in enumerate(lignes) if ligne_concerne_entreprise(l, siren, jetons_nom)]  # Lignes où ton entreprise apparaît
    if not positions:  # Elle n'apparaît nulle part
        return "inconnu", 0.0, ["Ton entreprise n'apparaît pas dans le document : sens indéterminé"]  # On ne peut pas décider

    achat, vente, raisons = 0, 0, []  # Scores et explications
    roles = {role_autour(lignes, i) for i in positions}  # Rôles trouvés autour de chaque apparition

    if "destinataire" in roles:  # Ton entreprise est dans un bloc client
        achat += 3  # Indice fort d'achat
        raisons.append("Ton entreprise est citée dans un bloc client/destinataire → achat (+3)")  # On note
    if "emetteur" in roles:  # Ton entreprise est dans un bloc émetteur
        vente += 2  # Indice de vente
        raisons.append("Ton entreprise est citée dans un bloc émetteur (RCS, capital...) → vente (+2)")  # On note

    fournisseur = extraction.fournisseur  # Émetteur deviné à la Brique 2
    if fournisseur:  # S'il existe
        if jetons_nom <= set(normaliser(fournisseur).split()):  # C'est ton entreprise
            vente += 3  # Tu es l'émetteur : vente
            raisons.append(f"Le fournisseur détecté ({fournisseur}) est ton entreprise → vente (+3)")  # On note
        else:  # C'est quelqu'un d'autre, mais tu es citée
            achat += 2  # Tu es donc destinataire : achat
            raisons.append(f"Le fournisseur détecté ({fournisseur}) n'est pas ton entreprise, mais elle est citée → achat (+2)")  # On note

    sirens = []  # SIREN distincts dans l'ordre d'apparition
    for siret in (extraction.sirets_detectes or "").split(","):  # Chaque SIRET trouvé à la Brique 2
        if siret and siret[:9] not in sirens:  # Nouveau SIREN
            sirens.append(siret[:9])  # On l'ajoute
    if len(sirens) >= 2 and siren in sirens:  # Plusieurs entreprises, dont la tienne
        if sirens[0] == siren:  # Tu apparais en premier (en-tête = émetteur)
            vente += 1  # Petit indice de vente
            raisons.append("Ton SIRET apparaît en premier dans le document → vente (+1)")  # On note
        else:  # Tu apparais après l'autre entreprise
            achat += 1  # Petit indice d'achat
            raisons.append("Le SIRET d'une autre entreprise apparaît avant le tien → achat (+1)")  # On note

    gagnant = max(achat, vente)  # Score le plus élevé
    if abs(achat - vente) < 2:  # Écart trop faible
        raisons.append("Indices insuffisants ou contradictoires : sens indéterminé")  # On note
        return "inconnu", 0.3, raisons  # On préfère ne pas trancher
    sens = "achat" if achat > vente else "vente"  # Le sens qui l'emporte
    confiance = round(gagnant / (achat + vente) * min(1.0, gagnant / 4), 2)  # Confiance = part du gagnant × force des indices
    return sens, confiance, raisons  # Résultat


def type_final(nature: str, sens: str) -> str:  # Combine nature et sens en un libellé final
    if nature == "facture":  # Pour une facture, le sens fait la différence
        return {"achat": "facture_fournisseur", "vente": "facture_client"}.get(sens, "facture_a_qualifier")  # Fournisseur, client, ou à qualifier
    return nature  # Pour les autres natures : avoir, devis, recu, autre


# ---------- FONCTION PRINCIPALE ----------
def classifier_document(document_id: int, db: Session) -> Classification:  # Classe un document et enregistre le résultat
    siren, jetons_nom = charger_entreprise()  # Identité de ton entreprise (erreur claire si mal configurée)

    document = db.query(Document).filter(Document.id == document_id).first()  # On cherche le document
    if document is None:  # Introuvable
        raise HTTPException(status_code=404, detail="Document introuvable.")  # Erreur 404
    extraction = db.query(Extraction).filter(Extraction.document_id == document_id).first()  # Son extraction (Brique 2)
    if extraction is None:  # Pas encore extrait
        raise HTTPException(status_code=409, detail="Lance d'abord l'extraction de ce document (Brique 2).")  # Erreur 409

    texte = (extraction.texte_brut or "").replace("\u00a0", " ")  # Texte brut, espaces insécables normalisés
    lignes = [l for l in texte.split("\n") if l.strip()]  # Lignes non vides

    nature, conf_nature, raisons = detecter_nature(texte, document.categorie)  # Nature du document
    if nature == "autre":  # Document non identifié
        sens, conf_sens, raisons_sens = "inconnu", 0.0, ["Type « autre » : le sens achat/vente n'est pas recherché"]  # Pas de recherche du sens
    else:  # Document identifié
        sens, conf_sens, raisons_sens = detecter_sens(lignes, extraction, siren, jetons_nom)  # Sens achat / vente
        if nature == "recu" and sens == "inconnu":  # Un reçu sans destinataire
            sens, conf_sens = "achat", 0.5  # C'est presque toujours une dépense
            raisons_sens.append("Un reçu correspond presque toujours à une dépense : sens « achat » par défaut (0.5)")  # On note

    confiance = conf_nature if nature == "autre" else min(conf_nature, conf_sens)  # Confiance globale = maillon le plus faible

    classification = db.query(Classification).filter(Classification.document_id == document_id).first()  # Classification existante ?
    if classification is None:  # Première classification
        classification = Classification(document_id=document_id)  # Nouvelle ligne
        db.add(classification)  # Ajout à la session
    classification.categorie_declaree = document.categorie  # Catégorie choisie à l'import
    classification.type_document = nature  # Nature détectée
    classification.sens = sens  # Sens
    classification.type_final = type_final(nature, sens)  # Libellé final
    classification.confiance_nature = conf_nature  # Confiance nature
    classification.confiance_sens = conf_sens  # Confiance sens
    classification.confiance = confiance  # Confiance globale
    classification.concordance = (nature == document.categorie)  # Accord avec la catégorie choisie
    classification.raisons = "\n".join(raisons + raisons_sens)  # Toutes les raisons, une par ligne

    document.statut = "classe"  # Le document passe au statut "classe"
    db.commit()  # On valide en base
    db.refresh(classification)  # On recharge l'objet
    return classification  # On le renvoie