from decimal import Decimal  # Nombres décimaux exacts
from typing import Optional  # Valeur possiblement absente

from fastapi import HTTPException  # Erreurs HTTP
from sqlalchemy.orm import Session  # Session de base de données

from app.models.classification import Classification  # Table des classifications
from app.models.document import Document  # Table des documents
from app.models.ecriture import Ecriture, LigneEcriture  # Tables des écritures
from app.models.extraction import Extraction  # Table des extractions
from app.models.imputation import Imputation  # Table des imputations
from app.models.validation import Validation  # Table des validations
from app.services.historique import journaliser  # Journal des traitements

ZERO = Decimal("0.00")  # Zéro avec 2 décimales
LIBELLES_NATURE = {"facture": "Facture", "avoir": "Avoir", "recu": "Reçu"}  # Début du libellé selon la nature


def ligne(compte: str, libelle: Optional[str], montant: Decimal, au_debit: bool) -> dict:  # Construit une ligne d'écriture
    return {  # Dictionnaire décrivant la ligne
        "compte": compte,  # Numéro de compte
        "libelle": libelle,  # Libellé du compte
        "debit": montant if au_debit else ZERO,  # Montant au débit, ou zéro
        "credit": ZERO if au_debit else montant,  # Montant au crédit, ou zéro
    }


def generer_lignes(imputation: Imputation, extraction: Extraction, nature: str) -> Optional[list]:  # Lignes de l'écriture, ou rien si les montants manquent
    ht = abs(extraction.montant_ht) if extraction.montant_ht is not None else None  # Valeur absolue : le sens de l'avoir est géré par charge_au_debit  # Montant hors taxes
    ttc = abs(extraction.montant_ttc) if extraction.montant_ttc is not None else None  # Un avoir saisi en négatif ne doit pas être inversé deux fois  # Montant toutes taxes comprises
    if ht is None or ttc is None:  # Montants incomplets
        return None  # Impossible de construire l'écriture
    tva = abs(extraction.montant_tva) if extraction.montant_tva is not None else ZERO  # TVA absente = zéro
    est_avoir = (nature == "avoir")  # Un avoir inverse le sens de l'écriture
    charge_au_debit = (imputation.sens == "achat") != est_avoir  # Achat normal ou avoir de vente : charge au débit
    lignes = [ligne(imputation.compte_principal, imputation.libelle_principal, ht, charge_au_debit)]  # Ligne 1 : charge ou produit (HT)
    if imputation.compte_tva and tva != 0:  # Ligne 2 : TVA, seulement s'il y en a
        lignes.append(ligne(imputation.compte_tva, imputation.libelle_tva, tva, charge_au_debit))  # TVA dans le même sens que la charge
    lignes.append(ligne(imputation.tiers_auxiliaire or imputation.compte_tiers, imputation.libelle_tiers, ttc, not charge_au_debit))  # Ligne 3 : tiers ou trésorerie (TTC), sens opposé
    return lignes  # Lignes de l'écriture


def totaux(lignes: list):  # Calcule le total des débits et des crédits
    debit = sum((l["debit"] for l in lignes), ZERO)  # Somme des débits
    credit = sum((l["credit"] for l in lignes), ZERO)  # Somme des crédits
    return debit, credit  # Les deux totaux


def est_equilibree(lignes: list):  # Vérifie que débit = crédit
    debit, credit = totaux(lignes)  # Totaux
    return debit == credit, debit, credit  # Résultat, puis les deux totaux


def charger_sources(document_id: int, db: Session):  # Rassemble les données nécessaires à l'écriture
    document = db.query(Document).filter(Document.id == document_id).first()  # Le document
    if document is None:  # Introuvable
        raise HTTPException(status_code=404, detail="Document introuvable.")  # Erreur 404
    extraction = db.query(Extraction).filter(Extraction.document_id == document_id).first()  # Son extraction
    classification = db.query(Classification).filter(Classification.document_id == document_id).first()  # Sa classification
    imputation = db.query(Imputation).filter(Imputation.document_id == document_id).first()  # Son imputation
    if extraction is None or classification is None or imputation is None:  # Une étape manque
        raise HTTPException(status_code=409, detail="Il faut d'abord l'extraction, la classification et l'imputation.")  # Erreur 409
    return document, extraction, classification, imputation  # Tout est là


def previsualiser_ecriture(document_id: int, db: Session) -> dict:  # Écriture prévisionnelle (non enregistrée)
    _, extraction, classification, imputation = charger_sources(document_id, db)  # Données sources
    lignes = generer_lignes(imputation, extraction, classification.type_document)  # Construction des lignes
    if lignes is None:  # Montants incomplets
        raise HTTPException(status_code=409, detail="Montant HT ou TTC manquant : écriture impossible.")  # Erreur 409
    equilibree, debit, credit = est_equilibree(lignes)  # Contrôle d'équilibre
    return {"lignes": lignes, "total_debit": debit, "total_credit": credit, "equilibree": equilibree}  # Résultat complet


def choisir_journal(imputation: Imputation, nature: str) -> str:  # Journal comptable de l'écriture
    if nature == "recu":  # Paiement immédiat
        return "CAI" if imputation.compte_tiers in ("53", "530") else "BQ"  # Caisse ou banque
    return "ACH" if imputation.sens == "achat" else "VEN"  # Journal des achats ou des ventes


def supprimer_ecriture(document_id: int, db: Session):  # Supprime l'écriture, ses lignes et la validation associée (sans valider la transaction)
    ids = [i for (i,) in db.query(Ecriture.id).filter(Ecriture.document_id == document_id).all()]  # Identifiants des écritures du document
    if ids:  # Il y en a
        db.query(LigneEcriture).filter(LigneEcriture.ecriture_id.in_(ids)).delete(synchronize_session=False)  # D'abord les lignes
        db.query(Ecriture).filter(Ecriture.id.in_(ids)).delete(synchronize_session=False)  # Ensuite l'écriture
    db.query(Validation).filter(Validation.document_id == document_id).delete(synchronize_session=False)  # Une validation sans écriture n'a plus de sens


def sauvegarder_ecriture(document_id: int, db: Session) -> Ecriture:  # Génère l'écriture et l'enregistre en base
    document, extraction, classification, imputation = charger_sources(document_id, db)  # Données sources
    nature = classification.type_document  # facture, avoir ou recu
    if extraction.date_facture is None:  # Une écriture a besoin d'une date
        raise HTTPException(status_code=409, detail="Date de facture manquante : corrige l'extraction avant de générer l'écriture.")  # Erreur 409
    lignes = generer_lignes(imputation, extraction, nature)  # Construction des lignes
    if lignes is None:  # Montants incomplets
        raise HTTPException(status_code=409, detail="Montant HT ou TTC manquant : écriture impossible.")  # Erreur 409
    equilibree, debit, credit = est_equilibree(lignes)  # Contrôle d'équilibre

    ecriture = db.query(Ecriture).filter(Ecriture.document_id == document_id).first()  # Écriture existante ?
    if ecriture is None:  # Première génération
        ecriture = Ecriture(document_id=document_id)  # Nouvelle écriture
        db.add(ecriture)  # Ajout à la session
        db.flush()  # On obtient son identifiant sans valider
    else:  # Régénération
        db.query(LigneEcriture).filter(LigneEcriture.ecriture_id == ecriture.id).delete(synchronize_session=False)  # On efface les anciennes lignes

    tiers = imputation.tiers_nom or extraction.fournisseur  # Nom du tiers pour le libellé
    morceaux = [LIBELLES_NATURE.get(nature, "Pièce"), extraction.numero_facture, tiers]  # Éléments du libellé
    ecriture.journal = choisir_journal(imputation, nature)  # Journal
    ecriture.date_ecriture = extraction.date_facture  # Date de la facture
    ecriture.libelle = " ".join(m for m in morceaux if m)[:200]  # Libellé : "Facture FA-2025-001 SARL Dupont..."
    ecriture.reference = extraction.numero_facture  # Référence de la pièce
    ecriture.total_debit = debit  # Total des débits
    ecriture.total_credit = credit  # Total des crédits
    ecriture.equilibree = equilibree  # Équilibre
    ecriture.statut = "proposee"  # Toute nouvelle proposition repart de "proposee"
    for ordre, l in enumerate(lignes, start=1):  # Pour chaque ligne
        db.add(LigneEcriture(ecriture_id=ecriture.id, ordre=ordre, compte=l["compte"], libelle=l["libelle"], debit=l["debit"], credit=l["credit"]))  # On l'enregistre

    validation = db.query(Validation).filter(Validation.document_id == document_id).first()  # Validation humaine existante ?
    if validation is not None:  # Le comptable avait validé ou rejeté
        db.delete(validation)  # La nouvelle proposition annule cette décision
        journaliser(db, document_id, "validation_annulee", "Écriture recalculée : la décision précédente du comptable est annulée", commit=False)  # On le note

    document.statut = "ecriture"  # Le document passe au statut "ecriture"
    suffixe = "" if equilibree else " (DÉSÉQUILIBRÉE)"  # Alerte éventuelle
    journaliser(db, document_id, "ecriture", f"Écriture {ecriture.journal} proposée : {len(lignes)} lignes, débit {debit} / crédit {credit}{suffixe}", commit=False)  # Journal
    db.commit()  # Tout est validé d'un coup
    db.refresh(ecriture)  # Rechargement (avec ses lignes)
    return ecriture  # On renvoie l'écriture


def regenerer_ecriture_si_existe(document_id: int, db: Session):  # Recalcule l'écriture si elle existait déjà
    existe = db.query(Ecriture).filter(Ecriture.document_id == document_id).first()  # Écriture actuelle ?
    if existe is None:  # Pas d'écriture
        return  # Rien à faire
    try:  # Le recalcul peut devenir impossible
        sauvegarder_ecriture(document_id, db)  # On la régénère
    except HTTPException as erreur:  # Ex. montant ou date manquant
        db.rollback()  # On annule
        supprimer_ecriture(document_id, db)  # L'ancienne écriture n'est plus valable
        db.commit()  # Validation
        journaliser(db, document_id, "ecriture", f"Écriture supprimée : {erreur.detail}", succes=False)  # On le note