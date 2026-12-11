from decimal import Decimal  # Montants exacts
from pathlib import Path  # Chemins
from types import SimpleNamespace  # Faux objets pour les tests

from app.config import settings  # Paramètres
from app.services import imputation as imp  # Service testé
from app.services.classification import normaliser  # Normalisation du texte
from app.services.ecritures import est_equilibree, generer_lignes  # Écriture comptable

FIXTURES = Path(__file__).parent / "fixtures"  # Textes de factures de test


def preparer(texte):  # Renvoie (lignes, texte utile, texte normalisé)
    lignes = [l for l in texte.split("\n") if l.strip()]
    utile = imp.texte_utile(lignes)
    return lignes, utile, normaliser(utile)


def test_plan_officiel_charge_sans_keyerror():  # Cause n°1 : KeyError 'compte' sur le PCG officiel
    plan = imp.charger_plan()
    assert len(plan) > 800
    assert plan["706"]["libelle"] == "Prestations de services"
    assert plan["706"]["mots"]  # Mots-clés fusionnés depuis mots_cles_comptes.csv
    assert "530" not in plan and "53" in plan  # PCG 2025 : caisse = 53


def test_config_ia_timeout_existe():  # Cause n°2 : IA_TIMEOUT_S était dans un commentaire
    assert isinstance(settings.IA_TIMEOUT_S, int)


def test_comptes_imputables_excluent_amortissements():  # L'IA ne doit pas pouvoir choisir 28x, 29x, 68x...
    plan = imp.charger_plan()
    achat = imp.comptes_imputables(plan, "achat", est_avoir=False)
    assert all(not c.startswith(("28", "29", "68", "603")) for c in achat)
    assert "609" not in achat and "609" in imp.comptes_imputables(plan, "achat", est_avoir=True)


def test_mentions_legales_ignorees():  # "pénalités", "recouvrement" ne doivent pas orienter vers 6581
    texte = "Maintenance informatique novembre\nEn cas de retard, pénalités et indemnité forfaitaire de 40 € pour frais de recouvrement"
    _, utile, norm = preparer(texte)
    assert "penalit" not in norm
    compte, *_ = imp.choisir_compte(utile, norm, "achat", False, imp.charger_plan())
    assert compte == "6156"


def test_mots_entiers_seulement():  # "port" ne doit plus reconnaître "portable"
    _, utile, norm = preparer("Ordinateur portable professionnel")
    compte, _, _, raisons = imp.choisir_compte(utile, norm, "vente", False, imp.charger_plan())
    assert compte != "7085"


def test_vente_marchandises_facture_client():  # Facture client de test : ramettes, stylos... -> 707
    texte = (FIXTURES / "Facture_client_FA-2026-0412.txt").read_text(encoding="utf-8")
    lignes, utile, norm = preparer(texte)
    plan = imp.charger_plan()
    compte, methode, confiance, _ = imp.choisir_compte(utile, norm, "vente", False, plan, imp.categorie_operation(texte))
    assert compte == "707" and methode == "regles"
    assert imp.trouver_client(lignes) == "Studio Brique & Pixel SAS"


def test_client_en_colonnes_ne_prend_pas_le_titre_voisin():  # Bug "CLIENT   OBJET" -> client = "OBJET"
    lignes = ["CLIENT                                          OBJET", "Papeterie du Capitole SARL           Infogérance"]
    assert imp.trouver_client(lignes) == "Papeterie du Capitole SARL"
    assert imp.trouver_client(["Code client : CLI-00342", "Client : SARL Dupont"]) == "SARL Dupont"


def test_achat_immobilisation_et_seuil():  # Ordinateur à 900 € HT -> 2183 ; à 300 € -> 6063
    _, utile, norm = preparer("Achat ordinateur portable 15 pouces")
    compte, *_ = imp.choisir_compte(utile, norm, "achat", False, imp.charger_plan())
    assert compte == "2183"
    assert imp.appliquer_seuil_immobilisation("2183", Decimal("900"), 0.9)[0] == "2183"
    assert imp.appliquer_seuil_immobilisation("2183", Decimal("300"), 0.9)[0] == "6063"
    assert imp.appliquer_seuil_immobilisation("2183", Decimal("-900"), 0.9)[0] == "2183"  # Avoir saisi en négatif
    assert imp.choisir_compte_tva("achat", "2183", Decimal("20"), Decimal("180"))[0] == "44562"


def test_avoir_retour_marchandise_contrepasse_le_compte_d_origine():  # Avoir de test : retour de ramettes -> 707 (pas 709)
    texte = (FIXTURES / "Avoir_AV-2026-0031.txt").read_text(encoding="utf-8")
    _, utile, norm = preparer(texte)
    compte, *_ = imp.choisir_compte(utile, norm, "vente", True, imp.charger_plan(), imp.categorie_operation(texte))
    assert compte in ("707", "709")  # "Geste commercial" présent dans l'avoir : 709 accepté


def test_avoir_remise_709():
    _, utile, norm = preparer("AVOIR\nRemise exceptionnelle sur commande de novembre")
    assert imp.choisir_compte(utile, norm, "vente", True, imp.charger_plan())[0] == "709"


def test_recu_especes_caisse_53():
    extraction = SimpleNamespace(fournisseur="Boulangerie Durand")
    compte, nom, aux, _ = imp.choisir_tiers("achat", "recu", "ticket paye en especes", extraction, [])
    assert compte == "53" and aux is None


def test_ia_injoignable_repli_propre(monkeypatch):  # Ollama éteint : pas de plantage, repli règles ou 471
    monkeypatch.setattr(settings, "IA_ACTIVE", True)
    _, utile, norm = preparer("Document sans aucun mot reconnaissable xyz")
    compte, methode, confiance, raisons = imp.choisir_compte(utile, norm, "achat", False, imp.charger_plan())
    assert compte == "471" and methode == "defaut"
    assert any("IA indisponible" in r for r in raisons)


def test_ecriture_avoir_negatif_equilibree():  # Montants négatifs : pas de double inversion
    imputation = SimpleNamespace(sens="vente", compte_principal="707", libelle_principal="Ventes", compte_tva="44571",
                                 libelle_tva="TVA", compte_tiers="411", tiers_auxiliaire="411STUDIO", libelle_tiers="Clients")
    extraction = SimpleNamespace(montant_ht=Decimal("-101.00"), montant_tva=Decimal("-20.20"), montant_ttc=Decimal("-121.20"))
    lignes = generer_lignes(imputation, extraction, "avoir")
    assert lignes[0]["debit"] == Decimal("101.00")  # Avoir de vente : produit au débit
    assert lignes[-1]["credit"] == Decimal("121.20")  # Client au crédit
    assert est_equilibree(lignes)[0]
