import re  # Expressions régulières : recherche de motifs dans le texte
from datetime import date  # Type date
from decimal import Decimal, InvalidOperation  # Nombres décimaux exacts (indispensable en comptabilité)
from pathlib import Path  # Chemins
from typing import Optional  # Valeur possiblement absente

from fastapi import HTTPException  # Erreurs HTTP
from sqlalchemy.orm import Session  # Session de base de données

from app.config import settings  # Paramètres
from app.models.document import Document  # Table des documents
from app.models.extraction import Extraction  # Table des extractions
from app.services.ocr import obtenir_texte  # Récupération du texte (natif ou OCR)

# ---------- MOTIFS DE RECHERCHE (regex) ----------
MONTANT = r"(\d{1,3}(?:[ .]\d{3})+[.,]\d{2}|\d+[.,]\d{2})(?!\d)(?![ \t]*%)"  # Un montant : "1 234,56" ou "1234.56" (jamais suivi de % : ce serait un taux)
SEPARATEUR = r"[^\d\n]{0,40}?(?:\d{1,2}(?:[.,]\d{1,2})?[ \t]*%[^\d\n]{0,20}?)?"  # Texte entre le libellé et le montant (":", "€", "20 %"...)

LIBELLES_HT = [r"(?:total|montant|sous[- ]?total|net)[ \t]*(?:h\.?[ \t]?t\.?|hors[ \t]*taxes?)"]  # "Total HT", "Montant H.T.", "Net hors taxes"...
LIBELLES_TVA = [  # Libellés du montant de TVA, du plus précis au plus général
    r"(?:total|montant)[ \t]*(?:de[ \t]*la[ \t]*)?t\.?v\.?a\.?",  # "Total TVA", "Montant de la TVA"
    r"\bt\.?v\.?a\b\.?",  # "TVA 20 % : 200,00" (libellé seul)
]
LIBELLES_TTC = [  # Libellés du montant TTC
    r"(?:(?:total|montant|net)[ \t]*(?:t\.?t\.?c\.?|toutes[ \t]*taxes[ \t]*comprises)|net[ \t]*[àa][ \t]*payer|total[ \t]*[àa][ \t]*payer)"  # "Total TTC", "Net à payer"...
]

RE_TAUX_TVA = re.compile(r"\bt\.?v\.?a\b\.?[^\d\n]{0,15}?(\d{1,2}(?:[.,]\d{1,2})?)[ \t]*%", re.IGNORECASE)  # "TVA 20 %", "TVA (5,5%)"

RE_NUMERO_FACTURE = re.compile(  # "Facture N° FA-2025-001", "Invoice: 2025/17"...
    r"(?:facture|invoice|avoir|devis)[ \t]*(?:n[°º]|no\.?|num[ée]ro|number|#)?[ \t]*[:\-]?[ \t]*([A-Z0-9][A-Z0-9\-/_.]*)",
    re.IGNORECASE,
)
RE_NUMERO_LIGNE_SUIVANTE = re.compile(  # Libellé seul sur une ligne, numéro sur la ligne suivante
    r"(?:n[°º]|num[ée]ro)[ \t]*(?:de[ \t]*)?(?:facture|avoir|devis)[ \t]*:?[ \t]*\n[ \t]*([A-Z0-9][A-Z0-9\-/_.]*)",
    re.IGNORECASE,
)
RE_NUMERO_SIMPLE = re.compile(r"n[°º][ \t]*:?[ \t]*([A-Z0-9][A-Z0-9\-/_.]*)", re.IGNORECASE)  # "N° 12345" seul (dernier recours)
RE_FORME_DATE = re.compile(r"\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}")  # Pour ne pas confondre une date avec un numéro

RE_SIRET = re.compile(r"(?<!\d)(\d{3}[ .]?\d{3}[ .]?\d{3}[ .]?\d{5})(?!\d)")  # 14 chiffres, avec ou sans espaces (3-3-3-5)
RE_TVA_INTRACOM = re.compile(r"(?<![A-Z])FR[ ]?\d{2}[ ]?\d{3}[ ]?\d{3}[ ]?\d{3}(?!\d)", re.IGNORECASE)  # TVA française : FR + 11 chiffres

MOIS = {  # Noms de mois français -> numéro
    "janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
    "juillet": 7, "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12,
}
RE_DATE_NUM = re.compile(r"(?<!\d)(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})(?!\d)")  # 15/01/2025, 15-01-2025, 15.01.2025
RE_DATE_TXT = re.compile(  # 15 janvier 2025
    r"(?<!\d)(\d{1,2})(?:er)?[ \t]+(janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre)[ \t]+(\d{4})",
    re.IGNORECASE,
)
RE_EXCLUSION_DATE = re.compile(r"[ée]ch[ée]ance|livraison|paiement|r[èe]glement|limite", re.IGNORECASE)  # Dates à ignorer (échéance...)

RE_FORME_JURIDIQUE = re.compile(r"\b(?:SARL|SAS|SASU|EURL|SA|SCI|SNC|SELARL|SCOP|EI)\b")  # Formes juridiques (en majuscules)
RE_LIGNE_CLIENT = re.compile(r"client|destinataire|factur[ée]e?[ \t]*[àa]|livr[ée]e?[ \t]*[àa]", re.IGNORECASE)  # Lignes qui parlent du client
RE_MOTS_IGNORES = re.compile(r"facture|invoice|devis|avoir|date|n°|page|t[ée]l|e-?mail|@|www|http|client|siret|siren|tva|iban|bic|adresse", re.IGNORECASE)  # Lignes à écarter pour le nom
RE_FIN_NOM = re.compile(r"\s+(?:au\s+capital|capital|RCS|SIRET|SIREN)\b|\||\s-\s", re.IGNORECASE)  # Où couper le nom ("SARL X au capital de...")


# ---------- FONCTIONS UTILITAIRES ----------
def luhn_valide(nombre: str) -> bool:  # Vérifie la clé de contrôle d'un SIRET (algorithme de Luhn)
    somme = 0  # Total des chiffres
    for i, chiffre in enumerate(reversed(nombre)):  # On lit de droite à gauche
        n = int(chiffre)  # Chiffre courant
        if i % 2 == 1:  # Un chiffre sur deux...
            n *= 2  # ...est doublé
            if n > 9:  # Si le résultat dépasse 9
                n -= 9  # On retire 9
        somme += n  # On ajoute au total
    return somme % 10 == 0  # Valide si le total est un multiple de 10


def convertir_montant(chaine: str) -> Optional[Decimal]:  # Transforme "1 234,56" en Decimal("1234.56")
    nettoye = chaine.replace("\u00a0", "").replace(" ", "")  # On enlève les espaces (normaux et insécables)
    if nettoye.rfind(",") > nettoye.rfind("."):  # Si la dernière virgule est après le dernier point
        nettoye = nettoye.replace(".", "").replace(",", ".")  # Format français : "1.234,56" -> "1234.56"
    else:  # Sinon format anglais
        nettoye = nettoye.replace(",", "")  # "1,234.56" -> "1234.56"
    try:  # On tente la conversion
        return Decimal(nettoye).quantize(Decimal("0.01"))  # Décimal arrondi à 2 chiffres
    except InvalidOperation:  # Si ce n'est pas un nombre
        return None  # On renvoie "rien"


def trouver_montant(texte: str, libelles: list) -> Optional[Decimal]:  # Cherche le montant qui suit un libellé
    for libelle in libelles:  # On essaie les libellés dans l'ordre
        motif = re.compile(libelle + SEPARATEUR + MONTANT, re.IGNORECASE)  # Libellé + séparateur + montant
        trouves = motif.findall(texte)  # Toutes les correspondances
        if trouves:  # S'il y en a
            return convertir_montant(trouves[-1])  # On prend la dernière : les totaux sont en bas de facture
    return None  # Rien trouvé


def trouver_taux_tva(texte: str) -> Optional[Decimal]:  # Cherche le taux de TVA
    correspondance = RE_TAUX_TVA.search(texte)  # Première correspondance "TVA ... xx %"
    if correspondance:  # Si trouvée
        return Decimal(correspondance.group(1).replace(",", "."))  # "5,5" -> Decimal("5.5")
    return None  # Sinon rien


def trouver_numero_facture(texte: str) -> Optional[str]:  # Cherche le numéro de facture
    for motif in (RE_NUMERO_FACTURE, RE_NUMERO_LIGNE_SUIVANTE, RE_NUMERO_SIMPLE):  # Du motif le plus fiable au moins fiable
        for candidat in motif.findall(texte):  # Chaque candidat trouvé
            candidat = candidat.strip(".-/_")  # On enlève la ponctuation en bout
            if any(c.isdigit() for c in candidat) and not RE_FORME_DATE.fullmatch(candidat):  # Un vrai numéro contient un chiffre et n'est pas une date
                return candidat  # On retient le premier valide
    return None  # Rien trouvé


def construire_date(jour: str, mois: str, annee: str) -> Optional[date]:  # Construit un objet date sans planter
    try:  # On tente
        return date(int(annee), int(mois), int(jour))  # Date valide
    except ValueError:  # Ex. 31/02/2025
        return None  # Date impossible


def date_dans_ligne(ligne: str) -> Optional[date]:  # Cherche la première date d'une ligne
    ligne = RE_EXCLUSION_DATE.split(ligne)[0]  # On coupe au premier mot "échéance/livraison..." : ce qui suit ne nous intéresse pas
    candidats = []  # Liste de (position, date)
    for m in RE_DATE_NUM.finditer(ligne):  # Dates au format numérique
        d = construire_date(m.group(1), m.group(2), m.group(3))  # Jour, mois, année
        if d:  # Si valide
            candidats.append((m.start(), d))  # On note sa position
    for m in RE_DATE_TXT.finditer(ligne):  # Dates écrites en toutes lettres
        mois = MOIS[m.group(2).lower()]  # Nom du mois -> numéro
        d = construire_date(m.group(1), str(mois), m.group(3))  # Construction
        if d:  # Si valide
            candidats.append((m.start(), d))  # On note sa position
    return min(candidats)[1] if candidats else None  # La date qui apparaît en premier dans la ligne


def trouver_date(lignes: list) -> Optional[date]:  # Cherche la date de facture
    for priorite in (re.compile(r"date", re.IGNORECASE), re.compile(r"facture|invoice|avoir|devis", re.IGNORECASE)):  # D'abord les lignes "Date...", puis "Facture ... du ..."
        for ligne in lignes:  # Pour chaque ligne
            if priorite.search(ligne):  # Si elle contient le mot clé
                d = date_dans_ligne(ligne)  # On cherche une date dedans
                if d:  # Si trouvée
                    return d  # C'est la date de facture
    for ligne in lignes:  # Dernier recours : n'importe quelle ligne
        d = date_dans_ligne(ligne)  # On cherche une date
        if d:  # Si trouvée
            return d  # On la retient
    return None  # Aucune date


def trouver_sirets(texte: str) -> list:  # Liste des SIRET valides du document
    sirets = []  # Résultat
    for brut in RE_SIRET.findall(texte):  # Chaque suite de 14 chiffres trouvée
        chiffres = re.sub(r"\D", "", brut)  # On garde uniquement les chiffres
        if luhn_valide(chiffres) and chiffres not in sirets:  # Valide et pas déjà vu
            sirets.append(chiffres)  # On l'ajoute
    return sirets  # Liste finale (le premier est retenu comme SIRET principal)


def trouver_fournisseur(lignes: list) -> Optional[str]:  # Devine le nom du fournisseur (haut de facture)
    for ligne in lignes[:25]:  # On regarde les 25 premières lignes
        if RE_FORME_JURIDIQUE.search(ligne) and not RE_LIGNE_CLIENT.search(ligne):  # Une forme juridique (SARL, SAS...) hors lignes "client"
            return RE_FIN_NOM.split(ligne.strip())[0].strip()[:150]  # On coupe avant "au capital de..." et on limite à 150 caractères
    for ligne in lignes[:15]:  # Sinon : première ligne "plausible" du haut
        ligne = ligne.strip()  # On nettoie les espaces
        if 3 <= len(ligne) <= 60 and not RE_MOTS_IGNORES.search(ligne):  # Longueur raisonnable, sans mot-clé de facture
            if sum(c.isalpha() for c in ligne) / len(ligne) >= 0.6:  # Au moins 60 % de lettres (pas une suite de chiffres)
                return ligne  # On la retient
    return None  # Rien de plausible


def trouver_devise(texte: str) -> str:  # Devise de la facture
    if re.search(r"€|\beur\b|euros?", texte, re.IGNORECASE):  # Euro
        return "EUR"
    if re.search(r"\$|\busd\b", texte, re.IGNORECASE):  # Dollar
        return "USD"
    if re.search(r"£|\bgbp\b", texte, re.IGNORECASE):  # Livre sterling
        return "GBP"
    return "EUR"  # Par défaut : euro


# ---------- ANALYSE COMPLÈTE D'UN TEXTE ----------
def analyser_texte(texte: str) -> dict:  # Applique toutes les recherches et renvoie un dictionnaire
    texte = texte.replace("\u00a0", " ")  # Espaces insécables -> espaces normaux
    lignes = [l for l in texte.split("\n") if l.strip()]  # Liste des lignes non vides
    sirets = trouver_sirets(texte)  # SIRET valides
    tva = RE_TVA_INTRACOM.search(texte)  # TVA intracommunautaire
    return {  # Les clés correspondent aux colonnes de la table extractions
        "numero_facture": trouver_numero_facture(texte),
        "date_facture": trouver_date(lignes),
        "fournisseur": trouver_fournisseur(lignes),
        "siret": sirets[0] if sirets else None,  # Le premier SIRET valide
        "sirets_detectes": ",".join(sirets) or None,  # Tous, séparés par des virgules
        "tva_intracom": re.sub(r"\s", "", tva.group(0)).upper() if tva else None,  # Sans espaces, en majuscules
        "montant_ht": trouver_montant(texte, LIBELLES_HT),
        "montant_tva": trouver_montant(texte, LIBELLES_TVA),
        "montant_ttc": trouver_montant(texte, LIBELLES_TTC),
        "taux_tva": trouver_taux_tva(texte),
        "devise": trouver_devise(texte),
    }


# ---------- FONCTION PRINCIPALE ----------
def extraire_document(document_id: int, db: Session, forcer: bool = False) -> Extraction:  # Extrait et enregistre les informations d'un document
    document = db.query(Document).filter(Document.id == document_id).first()  # On cherche le document
    if document is None:  # Introuvable
        raise HTTPException(status_code=404, detail="Document introuvable.")  # Erreur 404
    chemin = Path(document.chemin)  # Chemin du fichier
    if not chemin.exists():  # Fichier supprimé du disque ?
        raise HTTPException(status_code=404, detail="Fichier introuvable sur le disque.")  # Erreur 404

    extraction = db.query(Extraction).filter(Extraction.document_id == document.id).first()  # Extraction déjà existante ?
    if extraction is not None and extraction.corrige_manuellement and not forcer:  # Elle a été corrigée à la main
        raise HTTPException(status_code=409, detail="Cette extraction a été corrigée à la main. Relance avec forcer=true pour l'écraser.")  # On protège le travail humain

    texte, methode, confiance = obtenir_texte(chemin, document.format_detecte, document.id)  # Texte natif ou OCR
    if not texte.strip():  # Aucun texte récupéré
        raise HTTPException(status_code=422, detail="Aucun texte exploitable détecté.")  # Erreur 422

    settings.DOSSIER_PROCESSED.mkdir(parents=True, exist_ok=True)  # On crée data/processed si besoin
    chemin_texte = settings.DOSSIER_PROCESSED / f"doc_{document.id}.txt"  # Fichier texte de sortie
    chemin_texte.write_text(texte, encoding="utf-8")  # On sauvegarde le texte

    donnees = analyser_texte(texte)  # Recherche de tous les champs

    if extraction is None:  # Première extraction de ce document
        extraction = Extraction(document_id=document.id)  # On crée une nouvelle ligne
        db.add(extraction)  # On l'ajoute à la session
    extraction.methode = methode  # Méthode utilisée
    extraction.confiance_ocr = confiance  # Confiance OCR
    extraction.chemin_texte = str(chemin_texte)  # Chemin du .txt
    extraction.texte_brut = texte  # Texte complet
    extraction.corrige_manuellement = False  # Les champs viennent de nouveau de la machine
    for champ, valeur in donnees.items():  # Pour chaque champ trouvé
        setattr(extraction, champ, valeur)  # On l'écrit dans l'objet

    document.statut = "extrait"  # Le document passe au statut "extrait"
    db.commit()  # On valide en base
    db.refresh(extraction)  # On recharge l'objet
    return extraction  # On le renvoie