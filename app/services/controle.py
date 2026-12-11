import hashlib  # Empreinte SHA-256 des fichiers (détection de fichiers identiques)
import json  # Stockage de la liste d'anomalies en texte
import re  # Expressions régulières
from collections import Counter  # Compte les occurrences (taux de TVA habituel)
from datetime import date, timedelta  # Dates
from decimal import ROUND_HALF_UP, Decimal  # Nombres décimaux exacts et arrondi comptable
from difflib import SequenceMatcher  # Similarité entre deux textes (noms de fournisseurs mal lus)
from pathlib import Path  # Chemins
from statistics import median  # Médiane (statistique robuste)
from typing import Optional  # Valeur possiblement absente

from fastapi import HTTPException  # Erreurs HTTP
from sqlalchemy.orm import Session  # Session de base de données

from app.config import settings  # Paramètres (seuil de montant élevé)
from app.models.classification import Classification  # Table des classifications
from app.models.controle import Controle  # Table des contrôles
from app.models.document import Document  # Table des documents
from app.models.extraction import Extraction  # Table des extractions
from app.models.imputation import Imputation  # Table des imputations
from app.models.validation import Validation  # Pour exclure les documents rejetés de l'historique
from app.services.classification import normaliser  # Normalisation de texte
from app.services.ecritures import est_equilibree, generer_lignes  # Lignes d'écriture et équilibre

TOLERANCE = Decimal("0.02")  # Écart accepté sur les calculs (arrondis)
CENTIME = Decimal("0.01")  # Précision d'un montant
TAUX_LEGAUX = {Decimal("0"), Decimal("2.1"), Decimal("5.5"), Decimal("10"), Decimal("20")}  # Taux de TVA de la France métropolitaine
SEUIL_OCR = 70  # Confiance OCR minimale acceptable (en %)
MIN_HISTORIQUE = 25  # Nombre minimal de factures du même fournisseur pour juger un montant (mettre 5 pour les tests et la démo)
SEUIL_ECART_ROBUSTE = 4  # Score au-delà duquel un montant est jugé inhabituel

CHAMPS_FACTURE = ["numero_facture", "date_facture", "fournisseur", "siret", "montant_ht", "montant_tva", "montant_ttc"]  # Champs attendus sur une facture
CHAMPS_RECU = ["date_facture", "fournisseur", "montant_ttc"]  # Champs attendus sur un reçu
BLOQUANTS_FACTURE = ["numero_facture", "date_facture", "fournisseur", "montant_ht", "montant_tva", "montant_ttc"]  # Champs dont l'absence est une erreur (facture)
LIBELLES_CHAMPS = {  # Noms lisibles des champs
    "numero_facture": "numéro de facture", "date_facture": "date", "fournisseur": "fournisseur", "siret": "SIRET",
    "montant_ht": "montant HT", "montant_tva": "montant de TVA", "montant_ttc": "montant TTC",
}


def anomalie(code: str, categorie: str, severite: str, message: str) -> dict:  # Construit une anomalie
    return {"code": code, "categorie": categorie, "severite": severite, "message": message}  # Dictionnaire décrivant l'anomalie


# ---------- C : CALCULS ----------
def controler_calculs(extraction: Extraction) -> list:  # Vérifie HT, TVA, TTC et taux
    ht, tva, ttc, taux = extraction.montant_ht, extraction.montant_tva, extraction.montant_ttc, extraction.taux_tva  # Valeurs à contrôler
    resultats = []  # Anomalies trouvées
    if ht is not None and tva is not None and ttc is not None:  # Les trois montants sont connus
        ecart = abs(ht + tva - ttc)  # Écart entre HT + TVA et TTC
        if ecart > TOLERANCE:  # Écart important
            resultats.append(anomalie("C1", "calculs", "erreur", f"HT ({ht}) + TVA ({tva}) = {ht + tva} ≠ TTC ({ttc}) : écart de {ecart} €"))  # Erreur
        elif ecart > 0:  # Petit écart
            resultats.append(anomalie("C1", "calculs", "avertissement", f"Écart d'arrondi de {ecart} € entre HT + TVA et TTC"))  # Avertissement
    else:  # Un montant manque
        resultats.append(anomalie("C1", "calculs", "info", "HT + TVA = TTC non vérifiable : un montant manque"))  # Information
    if ht is not None and tva is not None and taux is not None:  # Contrôle TVA = HT × taux
        attendu = (ht * taux / Decimal("100")).quantize(CENTIME, rounding=ROUND_HALF_UP)  # TVA théorique arrondie au centime
        if abs(attendu - tva) > TOLERANCE:  # Écart avec la TVA lue
            resultats.append(anomalie("C2", "calculs", "avertissement", f"TVA ({tva}) ≠ HT × taux ({ht} × {taux} % = {attendu}) : facture à plusieurs taux ?"))  # Avertissement
    if taux is not None and taux not in TAUX_LEGAUX:  # Taux inhabituel
        resultats.append(anomalie("C3", "calculs", "avertissement", f"Taux de TVA inhabituel ({taux} %) : taux courants 20, 10, 5.5, 2.1 et 0"))  # Avertissement
    return resultats  # Anomalies de calcul


# ---------- M : MENTIONS OBLIGATOIRES ----------
def controler_mentions(extraction: Extraction, nature: str, sens: Optional[str], texte_norm: str) -> list:  # Vérifie les informations obligatoires
    resultats = []  # Anomalies trouvées
    bloquants = ["date_facture", "fournisseur", "montant_ttc"] if nature == "recu" else BLOQUANTS_FACTURE  # Champs exigés selon la nature
    for champ in bloquants:  # Pour chaque champ exigé
        if getattr(extraction, champ) is None:  # Champ absent
            resultats.append(anomalie("M1", "mentions", "erreur", f"Champ obligatoire manquant : {LIBELLES_CHAMPS[champ]}"))  # Erreur
    if nature in ("facture", "avoir") and extraction.siret is None:  # SIRET absent d'une facture
        resultats.append(anomalie("M1", "mentions", "avertissement", "SIRET du fournisseur non trouvé"))  # Avertissement
    jour = extraction.date_facture  # Date de la facture
    if jour is not None:  # Date connue
        if jour > date.today():  # Date dans le futur
            resultats.append(anomalie("M2", "mentions", "erreur", f"Date dans le futur ({jour})"))  # Erreur
        elif jour < date.today() - timedelta(days=3650):  # Date très ancienne
            resultats.append(anomalie("M2", "mentions", "avertissement", f"Date de plus de 10 ans ({jour})"))  # Avertissement
    if nature in ("facture", "avoir") and extraction.montant_tva is not None and extraction.montant_tva > 0 and not extraction.tva_intracom:  # TVA facturée sans numéro de TVA
        resultats.append(anomalie("M4", "mentions", "avertissement", "TVA facturée mais numéro de TVA intracommunautaire non trouvé"))  # Avertissement
    if nature == "facture" and sens == "vente" and not re.search(r"penalite|indemnite forfaitaire", texte_norm):  # Facture émise sans pénalités de retard
        resultats.append(anomalie("M5", "mentions", "avertissement", "Facture émise : mention des pénalités de retard (et de l'indemnité forfaitaire de 40 €) non trouvée"))  # Avertissement
    return resultats  # Anomalies de mentions


# ---------- D : DOUBLONS ----------
def empreinte(chemin: Path) -> Optional[str]:  # Empreinte SHA-256 d'un fichier
    try:  # Le fichier peut avoir disparu
        h = hashlib.sha256()  # Objet de calcul de l'empreinte
        with open(chemin, "rb") as fichier:  # Ouverture en lecture binaire
            for bloc in iter(lambda: fichier.read(1024 * 1024), b""):  # Lecture par blocs de 1 Mo
                h.update(bloc)  # Ajout du bloc au calcul
        return h.hexdigest()  # Empreinte sous forme de texte
    except OSError:  # Fichier illisible
        return None  # Pas d'empreinte


def normaliser_numero(numero: Optional[str]) -> str:  # Numéro de facture sans ponctuation ni casse
    return re.sub(r"[^a-z0-9]", "", (numero or "").lower())  # "FA-2025/001" -> "fa2025001"


def meme_fournisseur(a: Extraction, b: Extraction) -> bool:  # Deux extractions concernent-elles le même fournisseur ?
    if a.siret and b.siret:  # Les deux ont un SIRET
        return a.siret == b.siret  # On compare les SIRET
    na, nb = normaliser(a.fournisseur or ""), normaliser(b.fournisseur or "")  # Sinon on compare les noms normalisés
    if not na or not nb:  # Un nom manque
        return False  # Impossible de conclure
    return na == nb or SequenceMatcher(None, na, nb).ratio() >= 0.90  # Identiques, ou très proches (faute de lecture OCR)


def controler_doublons(document: Document, extraction: Extraction, db: Session) -> list:  # Cherche les doublons parmi les autres documents
    resultats = []  # Anomalies trouvées
    autres = (  # Tous les autres documents déjà extraits
        db.query(Extraction, Document)
        .join(Document, Document.id == Extraction.document_id)
        .filter(Extraction.document_id != document.id)
        .all()
    )
    mon_empreinte = None  # Empreinte de ce document (calculée si nécessaire)
    for autre_ext, autre_doc in autres:  # Pour chaque autre document
        severite, force, regle = None, None, None  # Résultat de la comparaison
        if autre_doc.taille_octets == document.taille_octets:  # Même taille : on compare les empreintes
            if mon_empreinte is None:  # Pas encore calculée
                mon_empreinte = empreinte(Path(document.chemin))  # Calcul
            autre_empreinte = empreinte(Path(autre_doc.chemin))  # Empreinte de l'autre fichier
            if mon_empreinte and mon_empreinte == autre_empreinte:  # Fichiers strictement identiques
                severite, force, regle = "erreur", "certain", "fichier identique (même empreinte SHA-256)"  # Doublon certain
        if severite is None and meme_fournisseur(extraction, autre_ext):  # Même fournisseur
            n1, n2 = normaliser_numero(extraction.numero_facture), normaliser_numero(autre_ext.numero_facture)  # Numéros normalisés
            if n1 and n1 == n2:  # Même numéro de facture
                severite, force, regle = "erreur", "probable", f"même fournisseur et même numéro de facture ({extraction.numero_facture})"  # Doublon probable
            elif extraction.date_facture and autre_ext.date_facture and abs((extraction.date_facture - autre_ext.date_facture).days) <= 7 and extraction.montant_ttc is not None and extraction.montant_ttc == autre_ext.montant_ttc:  # Même TTC à 7 jours d'écart ou moins
                severite, force, regle = "avertissement", "possible", "même fournisseur, même montant TTC, à 7 jours d'écart ou moins"  # Doublon possible
        if severite:  # Un doublon a été trouvé
            resultats.append(anomalie("D1", "doublons", severite, f"Doublon {force} du document #{autre_doc.id} « {autre_doc.nom_original} » : {regle}"))  # On note
    return resultats  # Anomalies de doublons


# ---------- A : MONTANTS ET TAUX INHABITUELS ----------
def historique_meme_fournisseur(document: Document, extraction: Extraction, nature: str, db: Session) -> list:  # Extractions comparables du même fournisseur
    lignes = (  # Toutes les extractions, avec leur classification et leur éventuelle décision
        db.query(Extraction, Classification, Validation)
        .outerjoin(Classification, Classification.document_id == Extraction.document_id)
        .outerjoin(Validation, Validation.document_id == Extraction.document_id)
        .filter(Extraction.document_id != document.id)
        .all()
    )
    return [  # On ne garde que les documents comparables
        e for e, c, v in lignes
        if (v is None or v.decision != "rejetee")  # Les documents rejetés ne servent pas de référence
        and c is not None and c.type_document == nature  # Même nature (facture avec facture, avoir avec avoir)
        and meme_fournisseur(extraction, e)  # Même fournisseur
    ]


def score_robuste(valeur: float, echantillon: list):  # Score robuste d'une valeur par rapport à un échantillon
    centre = median(echantillon)  # Médiane de l'échantillon
    mad = median([abs(x - centre) for x in echantillon])  # Écart absolu médian
    if mad == 0:  # Tous les montants sont (presque) identiques
        return centre, None  # Score indéfini
    return centre, 0.6745 * (valeur - centre) / mad  # Score robuste (équivalent d'un z-score)


def controler_anomalies_statistiques(document: Document, extraction: Extraction, nature: str, db: Session) -> list:  # Montants et taux inhabituels
    resultats = []  # Anomalies trouvées
    ht = extraction.montant_ht  # Montant hors taxes
    if ht is not None and ht >= settings.SEUIL_MONTANT_ELEVE:  # Montant élevé
        resultats.append(anomalie("A3", "anomalies", "avertissement", f"Montant élevé ({ht} € HT, seuil {settings.SEUIL_MONTANT_ELEVE} €) : validation renforcée recommandée"))  # Avertissement

    historique = historique_meme_fournisseur(document, extraction, nature, db)  # Documents comparables
    montants = [float(e.montant_ht) for e in historique if e.montant_ht is not None]  # Leurs montants HT
    if ht is not None:  # Le montant est connu
        if len(montants) < MIN_HISTORIQUE:  # Pas assez d'historique
            resultats.append(anomalie("A1", "anomalies", "info", f"Historique insuffisant pour juger le montant ({len(montants)} facture(s) comparable(s), {MIN_HISTORIQUE} nécessaires)"))  # Information
        else:  # Assez d'historique
            centre, score = score_robuste(float(ht), montants)  # Score du montant
            if score is None:  # Fournisseur au montant toujours identique
                if centre > 0 and abs(float(ht) - centre) / centre > 0.20:  # Écart de plus de 20 %
                    resultats.append(anomalie("A1", "anomalies", "avertissement", f"Montant HT inhabituel : {ht} € alors que ce fournisseur facture toujours {centre:.2f} €"))  # Avertissement
            elif abs(score) > SEUIL_ECART_ROBUSTE:  # Score trop éloigné
                direction = "supérieur" if score > 0 else "inférieur"  # Direction de l'écart
                resultats.append(anomalie("A1", "anomalies", "avertissement", f"Montant HT inhabituel pour ce fournisseur : {ht} € ({direction} à la médiane de {centre:.2f} €, score {score:.1f}, seuil {SEUIL_ECART_ROBUSTE})"))  # Avertissement

    taux_passes = [e.taux_tva for e in historique if e.taux_tva is not None]  # Taux de TVA des factures précédentes
    if extraction.taux_tva is not None and len(taux_passes) >= 3:  # Assez d'historique
        habituel, n = Counter(taux_passes).most_common(1)[0]  # Taux le plus fréquent et sa fréquence
        if habituel != extraction.taux_tva and n / len(taux_passes) >= 0.8:  # Habitude très marquée et taux différent
            resultats.append(anomalie("A2", "anomalies", "avertissement", f"Taux de TVA ({extraction.taux_tva} %) différent de l'habitude de ce fournisseur ({habituel} % sur {n} des {len(taux_passes)} factures)"))  # Avertissement
    return resultats  # Anomalies détectées


# ---------- E : ÉQUILIBRE DE L'ÉCRITURE ----------
def controler_ecriture(imputation: Optional[Imputation], extraction: Extraction, nature: str) -> list:  # Vérifie débit = crédit
    if imputation is None:  # Pas d'imputation
        return [anomalie("E1", "ecriture", "info", "Aucune imputation : équilibre de l'écriture non vérifié")]  # Information
    lignes = generer_lignes(imputation, extraction, nature)  # Construction de l'écriture
    if lignes is None:  # Montants incomplets
        return [anomalie("E1", "ecriture", "info", "Montants incomplets : écriture non évaluable")]  # Information
    equilibree, debit, credit = est_equilibree(lignes)  # Contrôle d'équilibre
    if equilibree:  # Tout est bon
        return []  # Aucune anomalie
    ecart = abs(debit - credit)  # Écart entre débit et crédit
    severite = "avertissement" if ecart <= TOLERANCE else "erreur"  # Petit écart = arrondi à régulariser
    return [anomalie("E1", "ecriture", severite, f"Écriture déséquilibrée : débit {debit} ≠ crédit {credit} (écart de {ecart} €)")]  # Anomalie


# ---------- F : CONFIANCE ----------
def controler_confiance(extraction: Extraction, classification: Optional[Classification], imputation: Optional[Imputation]) -> list:  # Signale les maillons peu fiables
    resultats = []  # Anomalies trouvées
    if extraction.methode == "ocr" and extraction.confiance_ocr is not None and extraction.confiance_ocr < SEUIL_OCR:  # OCR peu fiable
        resultats.append(anomalie("F1", "confiance", "avertissement", f"Confiance OCR faible ({extraction.confiance_ocr} %) : relis les champs extraits"))  # Avertissement
    if classification is not None and classification.a_valider:  # Classification douteuse
        resultats.append(anomalie("F2", "confiance", "avertissement", f"Classification à valider (confiance {round(classification.confiance * 100)} %)"))  # Avertissement
    if imputation is not None and imputation.a_valider:  # Imputation douteuse
        resultats.append(anomalie("F3", "confiance", "avertissement", f"Imputation à valider (confiance {round(imputation.confiance * 100)} %, méthode {imputation.methode})"))  # Avertissement
    return resultats  # Anomalies de confiance


# ---------- FONCTION PRINCIPALE ----------
def controler_document(document_id: int, db: Session) -> Controle:  # Contrôle complet d'un document
    document = db.query(Document).filter(Document.id == document_id).first()  # On cherche le document
    if document is None:  # Introuvable
        raise HTTPException(status_code=404, detail="Document introuvable.")  # Erreur 404
    extraction = db.query(Extraction).filter(Extraction.document_id == document_id).first()  # Son extraction
    if extraction is None:  # Pas encore extrait
        raise HTTPException(status_code=409, detail="Lance d'abord l'extraction (Brique 2).")  # Erreur 409
    classification = db.query(Classification).filter(Classification.document_id == document_id).first()  # Sa classification (facultative)
    imputation = db.query(Imputation).filter(Imputation.document_id == document_id).first()  # Son imputation (facultative)

    nature = classification.type_document if classification else document.categorie  # Nature détectée, sinon catégorie choisie à l'import
    sens = classification.sens if classification else None  # Sens détecté (si connu)
    texte_norm = normaliser(extraction.texte_brut or "")  # Texte sans accents ni majuscules

    anomalies = []  # Toutes les anomalies
    anomalies += controler_calculs(extraction)  # C : calculs
    anomalies += controler_mentions(extraction, nature, sens, texte_norm)  # M : mentions obligatoires
    anomalies += controler_doublons(document, extraction, db)  # D : doublons
    anomalies += controler_anomalies_statistiques(document, extraction, nature, db)  # A : montants et taux inhabituels
    anomalies += controler_ecriture(imputation, extraction, nature)  # E : équilibre
    anomalies += controler_confiance(extraction, classification, imputation)  # F : confiance

    nb_erreurs = sum(1 for a in anomalies if a["severite"] == "erreur")  # Nombre d'erreurs
    nb_avertissements = sum(1 for a in anomalies if a["severite"] == "avertissement")  # Nombre d'avertissements

    attendus = CHAMPS_RECU if nature == "recu" else CHAMPS_FACTURE  # Champs attendus selon la nature
    trouves = sum(1 for c in attendus if getattr(extraction, c) is not None)  # Champs effectivement trouvés
    completude = trouves / len(attendus)  # Part des champs trouvés (0 à 1)
    if extraction.methode == "ocr" and extraction.confiance_ocr:  # Texte lu par OCR
        facteur_ocr = min(1.0, extraction.confiance_ocr / 90)  # 90 % de confiance OCR ou plus = pas de pénalité
    else:  # PDF natif ou saisie manuelle
        facteur_ocr = 1.0  # Pas de pénalité
    erreurs_calcul = sum(1 for a in anomalies if a["categorie"] == "calculs" and a["severite"] == "erreur")  # Erreurs de calcul
    avert_calcul = sum(1 for a in anomalies if a["categorie"] == "calculs" and a["severite"] == "avertissement")  # Avertissements de calcul
    confiance_extraction = round(completude * facteur_ocr * (0.6 ** erreurs_calcul) * (0.9 ** avert_calcul), 2)  # Score d'extraction

    confiance_imputation = imputation.confiance if imputation else None  # Score d'imputation (déjà plafonné par la classification)
    valeurs = [confiance_extraction]  # Scores à comparer
    if classification:  # Une classification existe
        valeurs.append(classification.confiance)  # On l'ajoute
    if imputation:  # Une imputation existe
        valeurs.append(imputation.confiance)  # On l'ajoute
    confiance_globale = round(min(valeurs), 2)  # Le maillon le plus faible fixe la confiance globale

    if confiance_globale >= 0.8:  # Confiance forte
        niveau = "élevé"
    elif confiance_globale >= 0.6:  # Confiance moyenne
        niveau = "moyen"
    else:  # Confiance faible
        niveau = "faible"
    if nb_erreurs > 0:  # Au moins une erreur
        statut = "anomalies"
    elif nb_avertissements > 0:  # Seulement des avertissements
        statut = "avertissements"
    else:  # Rien à signaler
        statut = "conforme"

    controle = db.query(Controle).filter(Controle.document_id == document_id).first()  # Contrôle existant ?
    if controle is None:  # Premier contrôle
        controle = Controle(document_id=document_id)  # Nouvelle ligne
        db.add(controle)  # Ajout à la session
    controle.statut = statut  # Statut
    controle.nb_erreurs = nb_erreurs  # Nombre d'erreurs
    controle.nb_avertissements = nb_avertissements  # Nombre d'avertissements
    controle.confiance_extraction = confiance_extraction  # Confiance extraction
    controle.confiance_imputation = confiance_imputation  # Confiance imputation
    controle.confiance_globale = confiance_globale  # Confiance globale
    controle.niveau = niveau  # Niveau
    controle.resultats = json.dumps(anomalies, ensure_ascii=False)  # Anomalies en JSON (accents conservés)
    db.commit()  # Validation en base
    db.refresh(controle)  # Rechargement
    return controle  # On renvoie le contrôle