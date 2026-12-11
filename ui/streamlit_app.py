import pandas as pd  # Pour afficher les listes sous forme de tableau
import requests as _requests  # Bibliothèque HTTP d'origine (renommée)
import streamlit as st  # Framework d'interface web


class _ClientAuthentifie:  # Remplace "requests" : ajoute le jeton de connexion à chaque appel
    exceptions = _requests.exceptions  # Garde l'accès à requests.exceptions.ConnectionError

    def _appel(self, methode, url, **options):  # Envoie une requête HTTP avec le jeton
        jeton = st.session_state.get("jeton")  # Jeton de la session de connexion
        if jeton:  # Utilisateur connecté
            options.setdefault("headers", {})["Authorization"] = f"Bearer {jeton}"  # Jeton ajouté à la requête
        reponse = _requests.request(methode, url, **options)  # Envoi
        if reponse.status_code == 401 and jeton:  # Jeton expiré ou révoqué
            st.session_state.pop("jeton", None)  # On oublie le jeton
            st.session_state.pop("utilisateur", None)  # On oublie l'utilisateur
            st.session_state["message_connexion"] = "Session expirée ou révoquée : reconnecte-toi."  # Message
            st.rerun()  # Retour à l'écran de connexion
        return reponse  # Réponse normale

    def get(self, url, **options):  # Requête GET
        return self._appel("GET", url, **options)

    def post(self, url, **options):  # Requête POST
        return self._appel("POST", url, **options)

    def put(self, url, **options):  # Requête PUT
        return self._appel("PUT", url, **options)

    def patch(self, url, **options):  # Requête PATCH
        return self._appel("PATCH", url, **options)

    def delete(self, url, **options):  # Requête DELETE
        return self._appel("DELETE", url, **options)


requests = _ClientAuthentifie()  # Le reste du fichier utilise "requests" comme avant

API_URL = "http://127.0.0.1:8000"  # Adresse de l'API locale
CATEGORIES = ["facture", "avoir", "devis", "recu", "autre"]  # Types de documents proposés

st.set_page_config(page_title="Factures IA", page_icon=" ", layout="wide")  # Doit être la toute première commande Streamlit


# ==================== CONNEXION ET IDENTITÉ ====================
if "jeton" not in st.session_state:  # Personne n'est connecté
    st.title("Factures IA : connexion")  # Titre
    if "message_connexion" in st.session_state:  # Message laissé par une déconnexion
        st.warning(st.session_state.pop("message_connexion"))  # On l'affiche une seule fois
    with st.form("form_connexion"):  # Formulaire de connexion
        identifiant = st.text_input("Identifiant")  # Champ identifiant
        mot_de_passe = st.text_input("Mot de passe", type="password")  # Champ masqué
        connexion = st.form_submit_button("Se connecter")  # Bouton
    if connexion:  # Au clic
        try:  # On protège l'appel réseau
            rep = requests.post(f"{API_URL}/auth/connexion", data={"username": identifiant, "password": mot_de_passe}, timeout=30)  # Demande de jeton
        except requests.exceptions.ConnectionError:  # API non lancée
            st.error("API injoignable. Lance d'abord uvicorn.")  # Message
            st.stop()  # Arrêt
        if rep.status_code == 200:  # Connexion réussie
            st.session_state["jeton"] = rep.json()["access_token"]  # On garde le jeton (en mémoire de la session uniquement)
            st.session_state["utilisateur"] = rep.json()["utilisateur"]  # On garde l'utilisateur
            st.rerun()  # On affiche l'application
        else:  # Connexion refusée
            st.error(rep.json().get("detail", "Connexion refusée."))  # Message de l'API
    st.stop()  # Rien d'autre n'est affiché tant qu'on n'est pas connecté

try:  # Contrôle à chaque affichage : le jeton est-il encore valable ? (désactivation, révocation...)
    rep_moi = requests.get(f"{API_URL}/auth/moi", timeout=15)  # Qui suis-je ?
except requests.exceptions.ConnectionError:  # API non lancée
    st.error("API injoignable. Lance d'abord uvicorn.")  # Message
    st.stop()  # Arrêt
st.session_state["utilisateur"] = rep_moi.json()  # Données à jour (rôle, obligation de changer de mot de passe...)
utilisateur_connecte = st.session_state["utilisateur"]  # Raccourci utilisé plus bas


def formulaire_mot_de_passe(cle: str):  # Formulaire de changement de mot de passe
    with st.form(f"form_mdp_{cle}"):  # Formulaire
        ancien = st.text_input("Mot de passe actuel", type="password")  # Ancien mot de passe
        nouveau = st.text_input("Nouveau mot de passe (10 caractères minimum, lettres et chiffres)", type="password")  # Nouveau
        confirmation = st.text_input("Confirme le nouveau mot de passe", type="password")  # Confirmation
        envoyer = st.form_submit_button("Changer le mot de passe")  # Bouton
    if envoyer:  # Au clic
        if nouveau != confirmation:  # Saisies différentes
            st.error("Les deux nouveaux mots de passe sont différents.")  # Message
            return  # Fin
        rep = requests.post(f"{API_URL}/auth/mot-de-passe", json={"ancien_mot_de_passe": ancien, "nouveau_mot_de_passe": nouveau})  # Appel de l'API
        if rep.status_code == 200:  # Succès : les anciens jetons sont révoqués
            st.session_state.pop("jeton", None)  # On oublie le jeton
            st.session_state.pop("utilisateur", None)  # On oublie l'utilisateur
            st.session_state["message_connexion"] = "Mot de passe changé : reconnecte-toi."  # Message
            st.rerun()  # Retour à la connexion
        else:  # Erreur
            st.error(str(rep.json().get("detail")))  # Message de l'API


with st.sidebar:  # Barre latérale : identité de la personne connectée
    st.write(f"👤 **{utilisateur_connecte['nom_complet'] or utilisateur_connecte['nom_utilisateur']}**")  # Nom
    st.write(f"Rôle : `{utilisateur_connecte['role']}`")  # Rôle
    if st.button("Se déconnecter"):  # Déconnexion
        requests.post(f"{API_URL}/auth/deconnexion")  # Le serveur révoque les jetons
        st.session_state.pop("jeton", None)  # On oublie le jeton
        st.session_state.pop("utilisateur", None)  # On oublie l'utilisateur
        st.rerun()  # Retour à la connexion

if utilisateur_connecte["mdp_a_changer"]:  # Mot de passe provisoire
    st.title("Changement de mot de passe obligatoire")  # Titre
    st.warning("Ton mot de passe est provisoire : choisis-en un nouveau pour continuer.")  # Explication
    formulaire_mot_de_passe("obligatoire")  # Formulaire
    st.stop()  # Rien d'autre n'est affiché avant le changement


# ==================== EN-TÊTE DE L'APPLICATION ====================
st.title(" Factures IA")  # Titre de la page
if "message_gestion" in st.session_state:  # Un message a été laissé par l'action précédente
    st.success(st.session_state.pop("message_gestion"))  # On l'affiche une seule fois, en haut de page


# ==================== 1. IMPORT DES DOCUMENTS ====================
st.subheader("Import des documents")  # Titre de la section
categorie = st.selectbox("Type de document", CATEGORIES)  # Liste déroulante pour choisir le type
fichiers = st.file_uploader(  # Zone de dépôt de fichiers
    "Dépose tes documents (PDF, JPG, PNG)",  # Texte affiché
    type=["pdf", "jpg", "jpeg", "png"],  # Extensions acceptées côté interface
    accept_multiple_files=True,  # Autorise plusieurs fichiers à la fois
)

if st.button("Importer") and fichiers:  # Au clic, s'il y a au moins un fichier
    for f in fichiers:  # On traite chaque fichier un par un
        try:  # On protège l'appel réseau
            reponse = requests.post(  # Envoi du fichier à l'API
                f"{API_URL}/documents/import",  # Route d'import
                files={"fichier": (f.name, f.getvalue(), f.type)},  # Le fichier : nom, contenu, type MIME
                data={"categorie": categorie},  # Le type de document choisi
            )
        except requests.exceptions.ConnectionError:  # Si l'API n'est pas lancée
            st.error("API injoignable. Lance d'abord uvicorn.")  # Message explicite
            break  # On arrête la boucle
        if reponse.status_code == 200:  # Import réussi
            info = reponse.json()  # On lit la réponse JSON
            st.success(f"{info['nom_original']} importé ({info['format_detecte']})")  # Message de succès
        else:  # Import refusé
            st.error(f"{f.name} : {reponse.json().get('detail', 'Erreur inconnue')}")  # Message d'erreur de l'API

st.subheader("Documents importés")  # Sous-titre de la liste
documents = []  # Liste des documents (utilisée par toutes les sections suivantes)
try:  # On protège l'appel réseau
    rep_liste = requests.get(f"{API_URL}/documents/")  # Un seul appel pour toute la page
    if rep_liste.status_code == 200:  # Succès
        documents = rep_liste.json()  # Liste des documents
    else:  # Erreur (droits, serveur...)
        st.error(str(rep_liste.json().get("detail", "Erreur inconnue")))  # Message de l'API
except requests.exceptions.ConnectionError:  # API injoignable
    st.warning("API non démarrée.")  # Avertissement
if documents:  # S'il y en a
    st.dataframe(pd.DataFrame(documents), use_container_width=True)  # On les affiche en tableau
else:  # Sinon
    st.info("Aucun document importé pour le moment.")  # Message d'information


# ==================== 2. EXTRACTION DES INFORMATIONS ====================
st.divider()  # Ligne de séparation visuelle
st.subheader("Extraction des informations")  # Titre de la section

if documents:  # S'il y a des documents
    options = {f"#{d['id']} - {d['nom_original']} ({d['format_detecte']})": d["id"] for d in documents}  # Texte affiché -> id du document
    choix = st.selectbox("Document à analyser", list(options.keys()))  # Liste déroulante
    if st.button("Lancer l'extraction"):  # Au clic
        with st.spinner("Extraction en cours (l'OCR peut prendre quelques secondes)..."):  # Indicateur d'attente
            rep = requests.post(f"{API_URL}/documents/{options[choix]}/extraire", timeout=300)  # Appel de l'API (jusqu'à 5 minutes)
        if rep.status_code == 200:  # Succès
            e = rep.json()  # Résultat JSON
            confiance = f" (confiance OCR : {e['confiance_ocr']} %)" if e["confiance_ocr"] is not None else ""  # Confiance affichée si OCR
            st.success(f"Extraction terminée via {e['methode']}{confiance}")  # Message de succès
            c1, c2, c3 = st.columns(3)  # Trois colonnes
            c1.metric("N° facture", e["numero_facture"] or "—")  # Numéro
            c2.metric("Date", e["date_facture"] or "—")  # Date
            c3.metric("Fournisseur", e["fournisseur"] or "—")  # Fournisseur
            c4, c5, c6 = st.columns(3)  # Trois autres colonnes
            c4.metric("SIRET", e["siret"] or "—")  # SIRET
            c5.metric("TVA intracom.", e["tva_intracom"] or "—")  # TVA intracommunautaire
            c6.metric("Taux TVA", f"{e['taux_tva']} %" if e["taux_tva"] is not None else "—")  # Taux
            c7, c8, c9 = st.columns(3)  # Trois dernières colonnes
            c7.metric("Montant HT", e["montant_ht"] if e["montant_ht"] is not None else "—")  # HT
            c8.metric("Montant TVA", e["montant_tva"] if e["montant_tva"] is not None else "—")  # TVA
            c9.metric("Montant TTC", e["montant_ttc"] if e["montant_ttc"] is not None else "—")  # TTC
            if e["champs_manquants"]:  # Des champs n'ont pas été trouvés
                st.warning("Champs non trouvés : " + ", ".join(e["champs_manquants"]))  # On les liste
            with st.expander("Voir le texte brut"):  # Zone repliable
                st.text(e["texte_brut"])  # Texte brut complet
        else:  # Erreur
            st.error(str(rep.json().get("detail", "Erreur inconnue")))  # Message de l'API
else:  # Aucun document
    st.info("Importe d'abord un document.")  # Message d'information


# ==================== 3. GESTION DES DOCUMENTS (MODIFIER / SUPPRIMER) ====================
st.divider()  # Ligne de séparation
st.subheader("Gérer les documents (modifier / supprimer)")  # Titre de la section

CHAMPS_EXTRACTION = [  # Champs corrigeables : (nom technique, libellé affiché)
    ("numero_facture", "N° de facture"), ("date_facture", "Date (AAAA-MM-JJ)"), ("fournisseur", "Fournisseur"),
    ("siret", "SIRET (14 chiffres)"), ("tva_intracom", "TVA intracommunautaire"), ("montant_ht", "Montant HT"),
    ("montant_tva", "Montant TVA"), ("montant_ttc", "Montant TTC"), ("taux_tva", "Taux de TVA (%)"), ("devise", "Devise"),
]


def nettoyer(champ, valeur):  # Prépare une saisie avant envoi à l'API
    valeur = valeur.strip()  # On enlève les espaces autour
    if champ.startswith(("montant", "taux")):  # Pour les nombres
        valeur = valeur.replace(",", ".").replace(" ", "")  # "1 200,50" devient "1200.50"
    return valeur or None  # Une saisie vide devient "rien" (le champ sera vidé)


if documents:  # S'il y a des documents
    options_g = {f"#{d['id']} - {d['nom_original']}": d["id"] for d in documents}  # Texte affiché -> id
    choix_g = st.selectbox("Document à gérer", list(options_g.keys()), key="choix_gestion")  # Liste déroulante
    doc_id = options_g[choix_g]  # Id du document choisi
    doc = next(d for d in documents if d["id"] == doc_id)  # Ses informations actuelles
    onglet1, onglet2, onglet3, onglet4 = st.tabs(["✏️ Infos", "🧮 Extraction", "🔄 Remplacer le fichier", "🗑️ Supprimer"])  # Quatre onglets

    with onglet1:  # Modifier nom et catégorie
        nouveau_nom = st.text_input("Nom du document", value=doc["nom_original"], key=f"nom_{doc_id}")  # Champ nom
        nouvelle_cat = st.selectbox("Catégorie", CATEGORIES, index=CATEGORIES.index(doc["categorie"]), key=f"cat_{doc_id}")  # Liste catégorie
        if st.button("Enregistrer les modifications", key=f"btn_infos_{doc_id}"):  # Au clic
            rep = requests.patch(f"{API_URL}/documents/{doc_id}", json={"nom_original": nouveau_nom, "categorie": nouvelle_cat})  # Appel de l'API
            if rep.status_code == 200:  # Succès
                st.session_state["message_gestion"] = "Document modifié."  # Message pour après le rechargement
                st.rerun()  # On recharge la page pour afficher les nouvelles valeurs
            else:  # Erreur
                st.error(str(rep.json().get("detail")))  # Message de l'API

    with onglet2:  # Corriger l'extraction
        rep_e = requests.get(f"{API_URL}/documents/{doc_id}/extraction")  # Extraction actuelle
        e = rep_e.json() if rep_e.status_code == 200 else {}  # Vide s'il n'y en a pas encore
        if not e:  # Pas d'extraction
            st.info("Aucune extraction : tu peux saisir les valeurs à la main.")  # Explication
        elif e.get("corrige_manuellement"):  # Déjà corrigée
            st.info("Cette extraction a déjà été corrigée à la main.")  # Information
        with st.form(f"form_extraction_{doc_id}"):  # Formulaire : un seul envoi pour tous les champs
            saisies = {}  # Valeurs saisies
            for champ, libelle in CHAMPS_EXTRACTION:  # Pour chaque champ
                saisies[champ] = st.text_input(libelle, value=str(e.get(champ) or ""), key=f"{champ}_{doc_id}")  # Champ prérempli
            envoyer = st.form_submit_button("Enregistrer les corrections")  # Bouton d'envoi
        if envoyer:  # Au clic
            payload = {champ: nettoyer(champ, valeur) for champ, valeur in saisies.items()}  # Données nettoyées
            rep = requests.patch(f"{API_URL}/documents/{doc_id}/extraction", json=payload)  # Appel de l'API
            if rep.status_code == 200:  # Succès
                st.session_state["message_gestion"] = "Extraction corrigée (classification, imputation, écriture et contrôle recalculés s'ils existaient)."  # Message
                st.rerun()  # Rechargement
            else:  # Erreur
                st.error(str(rep.json().get("detail")))  # Message de l'API

    with onglet3:  # Remplacer le fichier
        nouveau_fichier = st.file_uploader("Nouveau fichier (PDF, JPG, PNG)", type=["pdf", "jpg", "jpeg", "png"], key=f"upl_{doc_id}")  # Zone de dépôt
        st.warning("Tous les résultats existants (extraction, classification, imputation, contrôle, écriture, validation) seront supprimés : il faudra les relancer.")  # Avertissement
        if st.button("Remplacer le fichier", key=f"btn_remp_{doc_id}") and nouveau_fichier:  # Au clic, avec un fichier
            rep = requests.put(  # Appel de l'API
                f"{API_URL}/documents/{doc_id}/fichier",
                files={"fichier": (nouveau_fichier.name, nouveau_fichier.getvalue(), nouveau_fichier.type)},  # Le nouveau fichier
            )
            if rep.status_code == 200:  # Succès
                st.session_state["message_gestion"] = "Fichier remplacé."  # Message
                st.rerun()  # Rechargement
            else:  # Erreur
                st.error(str(rep.json().get("detail")))  # Message de l'API

    with onglet4:  # Supprimer
        st.warning("Suppression définitive : le fichier et tous ses résultats seront effacés (l'historique est conservé).")  # Avertissement
        confirme = st.checkbox("Je confirme la suppression", key=f"conf_{doc_id}")  # Case de confirmation
        if st.button("Supprimer définitivement", disabled=not confirme, key=f"btn_sup_{doc_id}"):  # Bouton actif seulement si confirmé
            rep = requests.delete(f"{API_URL}/documents/{doc_id}")  # Appel de l'API
            if rep.status_code == 200:  # Succès
                st.session_state["message_gestion"] = "Document supprimé."  # Message
                st.rerun()  # Rechargement : le document disparaît des listes
            else:  # Erreur
                st.error(str(rep.json().get("detail")))  # Message de l'API


# ==================== 4. CLASSIFICATION DU DOCUMENT ====================
st.divider()  # Ligne de séparation
st.subheader("Classification du document")  # Titre de la section

LIBELLES_TYPES = {  # Libellés lisibles pour chaque type final
    "facture_fournisseur": "🧾 Facture fournisseur (achat)",
    "facture_client": "💶 Facture client (vente)",
    "facture_a_qualifier": "❓ Facture à qualifier (sens indéterminé)",
    "devis": "📝 Devis",
    "avoir": "↩️ Avoir",
    "recu": "🧷 Reçu",
    "autre": "📄 Autre document",
}

if documents:  # S'il y a des documents
    options_c = {f"#{d['id']} - {d['nom_original']}": d["id"] for d in documents}  # Texte affiché -> id
    choix_c = st.selectbox("Document à classer", list(options_c.keys()), key="choix_classif")  # Liste déroulante
    if st.button("Classer le document"):  # Au clic
        rep = requests.post(f"{API_URL}/documents/{options_c[choix_c]}/classifier", timeout=60)  # Appel de l'API
        if rep.status_code == 200:  # Succès
            c = rep.json()  # Résultat JSON
            st.success(LIBELLES_TYPES.get(c["type_final"], c["type_final"]))  # Type final en grand
            k1, k2, k3 = st.columns(3)  # Trois colonnes
            k1.metric("Sens", c["sens"])  # Achat / vente / inconnu
            k2.metric("Confiance", f"{int(c['confiance'] * 100)} %")  # Confiance globale
            k3.metric("Catégorie choisie à l'import", c["categorie_declaree"])  # Ce que l'utilisateur avait déclaré
            if not c["concordance"]:  # Désaccord
                st.warning(f"Type détecté « {c['type_document']} » ≠ catégorie choisie « {c['categorie_declaree']} ».")  # Alerte
            if c["a_valider"]:  # Doit être vérifié
                st.warning("À valider par un humain (confiance faible ou désaccord).")  # Alerte
            with st.expander("Pourquoi cette décision ?"):  # Zone repliable
                st.text(c["raisons"])  # Liste des raisons
        else:  # Erreur
            st.error(str(rep.json().get("detail", "Erreur inconnue")))  # Message de l'API


# ==================== 5. IMPUTATION COMPTABLE ====================
st.divider()  # Ligne de séparation
st.subheader("Imputation comptable")  # Titre de la section

if documents:  # S'il y a des documents
    options_i = {f"#{d['id']} - {d['nom_original']}": d["id"] for d in documents}  # Texte affiché -> id
    choix_i = st.selectbox("Document à imputer", list(options_i.keys()), key="choix_imputation")  # Liste déroulante
    mode_sens = st.radio("Sens (achat / vente)", ["Automatique (détecté)", "achat", "vente"], horizontal=True, key="sens_imputation")  # Sens automatique ou imposé
    if st.button("Proposer l'imputation"):  # Au clic
        params = {} if mode_sens.startswith("Automatique") else {"sens": mode_sens}  # Paramètre envoyé seulement si le sens est imposé
        with st.spinner("Calcul en cours (l'IA locale peut prendre quelques secondes)..."):  # Indicateur d'attente
            rep = requests.post(f"{API_URL}/documents/{options_i[choix_i]}/imputer", params=params, timeout=300)  # Appel de l'API
        if rep.status_code == 200:  # Succès
            i = rep.json()  # Résultat JSON
            st.success(f"Opération : {i['type_operation']}  |  méthode : {i['methode']}  |  confiance : {int(i['confiance'] * 100)} %")  # Résumé
            c1, c2, c3 = st.columns(3)  # Trois colonnes : un compte par colonne
            c1.markdown(f"**Charge / produit**\n\n`{i['compte_principal']}`\n\n{i['libelle_principal']}")  # Compte principal
            c2.markdown(f"**TVA**\n\n`{i['compte_tva'] or '—'}`\n\n{i['libelle_tva'] or ''}")  # Compte de TVA
            c3.markdown(f"**Tiers**\n\n`{i['compte_tiers']}`\n\n{i['libelle_tiers']}")  # Compte de tiers
            if i["tiers_nom"]:  # Un nom de tiers a été trouvé
                st.write(f"Tiers : **{i['tiers_nom']}**  (auxiliaire : `{i['tiers_auxiliaire'] or '—'}`)")  # Nom et auxiliaire
            if i["a_valider"]:  # Doit être vérifié
                st.warning("À valider par un comptable (confiance inférieure à 70 %).")  # Alerte
            with st.expander("Pourquoi ces comptes ?"):  # Zone repliable
                st.text(i["raisons"])  # Liste des raisons
        else:  # Erreur
            st.error(str(rep.json().get("detail", "Erreur inconnue")))  # Message de l'API


# ==================== 6. CONTRÔLE DE COHÉRENCE ====================
st.divider()  # Ligne de séparation
st.subheader("Contrôle de cohérence")  # Titre de la section

if documents:  # S'il y a des documents
    options_k = {f"#{d['id']} - {d['nom_original']}": d["id"] for d in documents}  # Texte affiché -> id
    choix_k = st.selectbox("Document à contrôler", list(options_k.keys()), key="choix_controle")  # Liste déroulante
    if st.button("Lancer le contrôle"):  # Au clic
        rep = requests.post(f"{API_URL}/documents/{options_k[choix_k]}/controler", timeout=60)  # Appel de l'API
        if rep.status_code == 200:  # Succès
            k = rep.json()  # Résultat JSON
            message = f"Niveau de confiance : {k['niveau']} ({round(k['confiance_globale'] * 100)} %) — {k['nb_erreurs']} erreur(s), {k['nb_avertissements']} avertissement(s)"  # Résumé
            if k["statut"] == "conforme":  # Tout est bon
                st.success(message)
            elif k["statut"] == "avertissements":  # Avertissements seulement
                st.warning(message)
            else:  # Erreurs
                st.error(message)
            m1, m2, m3 = st.columns(3)  # Trois colonnes de scores
            m1.metric("Confiance extraction", f"{round(k['confiance_extraction'] * 100)} %")  # Score d'extraction
            m2.metric("Confiance imputation", f"{round(k['confiance_imputation'] * 100)} %" if k["confiance_imputation"] is not None else "—")  # Score d'imputation
            m3.metric("Confiance globale", f"{round(k['confiance_globale'] * 100)} %")  # Score global
            if k["a_valider"]:  # Doit être vérifié
                st.warning("À valider par un comptable.")  # Alerte
            icones = {"erreur": "🔴", "avertissement": "🟠", "info": "🔵"}  # Icône par gravité
            for a in k["anomalies"]:  # Pour chaque anomalie
                st.write(f"{icones[a['severite']]} **{a['code']}** — {a['message']}")  # Affichage
            if not k["anomalies"]:  # Aucune anomalie
                st.write("Aucune anomalie détectée.")  # Message
            rep_e = requests.get(f"{API_URL}/documents/{options_k[choix_k]}/ecriture-previsionnelle")  # Écriture prévisionnelle
            if rep_e.status_code == 200:  # Elle est calculable
                e = rep_e.json()  # Résultat JSON
                st.markdown("**Écriture prévisionnelle**")  # Titre
                st.dataframe(pd.DataFrame(e["lignes"]), use_container_width=True)  # Tableau des lignes
                if e["equilibree"]:  # Débit = crédit
                    st.success(f"Équilibrée : débit = crédit = {e['total_debit']:.2f} €")  # Message de succès
                else:  # Déséquilibre
                    st.error(f"Déséquilibrée : débit {e['total_debit']:.2f} € ≠ crédit {e['total_credit']:.2f} €")  # Message d'erreur
            else:  # Écriture non calculable
                st.info(str(rep_e.json().get("detail")))  # Raison
        else:  # Erreur
            st.error(str(rep.json().get("detail", "Erreur inconnue")))  # Message de l'API


# ==================== 7. ÉCRITURE, VALIDATION, DOSSIER ET HISTORIQUE ====================
st.divider()  # Ligne de séparation
st.subheader("Écriture, validation et historique")  # Titre de la section

if documents:  # S'il y a des documents
    options_a = {f"#{d['id']} - {d['nom_original']}": d["id"] for d in documents}  # Texte affiché -> id
    choix_a = st.selectbox("Document", list(options_a.keys()), key="choix_archive")  # Liste déroulante
    id_a = options_a[choix_a]  # Id du document choisi

    if st.button("Générer et enregistrer l'écriture", key=f"btn_ecriture_{id_a}"):  # Génération de l'écriture
        rep = requests.post(f"{API_URL}/documents/{id_a}/ecriture", timeout=60)  # Appel de l'API
        if rep.status_code == 200:  # Succès
            e = rep.json()  # Résultat JSON
            st.success(f"Écriture {e['journal']} du {e['date_ecriture']} enregistrée : {e['libelle']} (statut : {e['statut']})")  # Résumé
            st.dataframe(pd.DataFrame(e["lignes"])[["ordre", "compte", "libelle", "debit", "credit"]], use_container_width=True)  # Lignes
            if not e["equilibree"]:  # Déséquilibre
                st.error(f"Écriture déséquilibrée : débit {e['total_debit']:.2f} € ≠ crédit {e['total_credit']:.2f} €")  # Alerte
        else:  # Erreur
            st.error(str(rep.json().get("detail")))  # Message de l'API

    with st.form(f"form_validation_{id_a}"):  # Formulaire de décision du comptable
        decision = st.radio("Décision", ["validee", "rejetee"], horizontal=True)  # Valider ou rejeter
        commentaire = st.text_area("Commentaire (obligatoire pour un rejet ou un document en anomalie)")  # Justification
        soumis = st.form_submit_button("Enregistrer la décision")  # Bouton d'envoi
    if soumis:  # Au clic
        corps = {"decision": decision, "commentaire": commentaire or None}  # Données envoyées (le validateur est le compte connecté)
        rep = requests.post(f"{API_URL}/documents/{id_a}/valider", json=corps, timeout=60)  # Appel de l'API
        if rep.status_code == 200:  # Succès
            st.success(f"Décision enregistrée : {rep.json()['decision']} par {rep.json()['validateur']}")  # Confirmation
        else:  # Erreur
            st.error(str(rep.json().get("detail")))  # Message de l'API

    rep_d = requests.get(f"{API_URL}/documents/{id_a}/dossier")  # Dossier complet (après les actions ci-dessus : toujours à jour)
    if rep_d.status_code == 200:  # Dossier disponible
        d = rep_d.json()  # Résultat JSON
        i1, i2, i3 = st.columns(3)  # Trois indicateurs
        i1.metric("Statut du document", d["document"]["statut"])  # Statut
        i2.metric("Écriture", d["ecriture"]["statut"] if d["ecriture"] else "—")  # Statut de l'écriture
        i3.metric("Décision du comptable", d["validation"]["decision"] if d["validation"] else "—")  # Décision
        st.write(f"Importé par : **{d['document']['importe_par'] or 'inconnu'}**")  # Qui a importé le document
        if d["fichier_integre"] is True:  # Fichier intact
            st.write("Intégrité du fichier original : ✅ intact")  # Message
        elif d["fichier_integre"] is False:  # Fichier altéré ou absent
            st.write("Intégrité du fichier original : ❌ altéré ou introuvable")  # Message
        else:  # Pas d'empreinte
            st.write("Intégrité du fichier original : non vérifiable")  # Message
        original = requests.get(f"{API_URL}/documents/{id_a}/fichier")  # Fichier original
        if original.status_code == 200:  # Disponible
            st.download_button("Télécharger l'original", data=original.content, file_name=d["document"]["nom_original"], key=f"dl_{id_a}")  # Bouton de téléchargement
        st.markdown("**Historique de ce document**")  # Titre
        if d["historique"]:  # Il y a des événements
            st.dataframe(pd.DataFrame(d["historique"])[["date_action", "nom_utilisateur", "action", "succes", "detail"]], use_container_width=True)  # Historique du document, avec l'auteur de chaque action

if utilisateur_connecte["role"] == "admin":  # Le journal global est réservé à l'administrateur
    with st.expander("Journal global (50 derniers événements, tous documents)"):  # Zone repliable
        rep_j = requests.get(f"{API_URL}/historique/", params={"limite": 50})  # Journal global
        if rep_j.status_code == 200:  # Succès
            journal = rep_j.json()  # Liste JSON
            if journal:  # Il y a des événements
                st.dataframe(pd.DataFrame(journal)[["date_action", "nom_utilisateur", "adresse_ip", "document_id", "nom_document", "action", "succes", "detail"]], use_container_width=True)  # Tableau avec auteur et adresse IP
            else:  # Journal vide
                st.info("Journal vide.")  # Message
        else:  # Erreur
            st.error(str(rep_j.json().get("detail")))  # Message de l'API


# ==================== 8. MON COMPTE ET ADMINISTRATION ====================
st.divider()  # Ligne de séparation
with st.expander("Mon compte : changer mon mot de passe"):  # Zone repliable
    formulaire_mot_de_passe("compte")  # Formulaire de changement

if utilisateur_connecte["role"] == "admin":  # Section réservée à l'administrateur (le serveur contrôle aussi le droit)
    st.subheader("Administration : utilisateurs et audit")  # Titre
    rep_u = requests.get(f"{API_URL}/utilisateurs/")  # Liste des comptes
    if rep_u.status_code == 200:  # Succès
        utilisateurs = rep_u.json()  # Liste JSON
        st.dataframe(pd.DataFrame(utilisateurs)[["id", "nom_utilisateur", "nom_complet", "role", "actif", "derniere_connexion", "verrouille_jusqua", "mdp_a_changer"]], use_container_width=True)  # Tableau des comptes

        with st.expander("Créer un utilisateur"):  # Zone repliable
            with st.form("form_creation_utilisateur"):  # Formulaire de création
                nu = st.text_input("Identifiant (minuscules, chiffres, . _ -)")  # Identifiant
                nc = st.text_input("Nom complet")  # Nom complet
                ro = st.selectbox("Rôle", ["lecteur", "comptable", "admin"])  # Rôle
                mp = st.text_input("Mot de passe temporaire (10 caractères minimum, lettres et chiffres)", type="password")  # Mot de passe provisoire
                cree = st.form_submit_button("Créer")  # Bouton
            if cree:  # Au clic
                rep = requests.post(f"{API_URL}/utilisateurs/", json={"nom_utilisateur": nu.strip().lower(), "nom_complet": nc or None, "role": ro, "mot_de_passe_temporaire": mp})  # Appel de l'API
                if rep.status_code == 201:  # Succès
                    st.session_state["message_gestion"] = f"Utilisateur « {nu.strip().lower()} » créé : il devra changer son mot de passe à la première connexion."  # Message
                    st.rerun()  # Rechargement de la liste
                else:  # Erreur
                    st.error(str(rep.json().get("detail")))  # Message de l'API

        with st.expander("Modifier un utilisateur"):  # Zone repliable
            choix_u = st.selectbox("Utilisateur", [f"{u['id']} - {u['nom_utilisateur']}" for u in utilisateurs], key="choix_user_admin")  # Compte à modifier
            cible = next(u for u in utilisateurs if u["id"] == int(choix_u.split(" - ")[0]))  # Ses données actuelles
            roles = ["lecteur", "comptable", "admin"]  # Rôles possibles
            nouveau_role = st.selectbox("Rôle", roles, index=roles.index(cible["role"]), key=f"role_{cible['id']}")  # Rôle
            est_actif = st.checkbox("Compte actif", value=cible["actif"], key=f"actif_{cible['id']}")  # Actif ou non
            deverrouiller = st.checkbox("Déverrouiller le compte", key=f"deverr_{cible['id']}")  # Lever un verrouillage
            nouveau_mdp = st.text_input("Nouveau mot de passe provisoire (vide = inchangé)", type="password", key=f"mdp_{cible['id']}")  # Réinitialisation
            if st.button("Appliquer", key=f"appliquer_{cible['id']}"):  # Au clic
                corps = {"role": nouveau_role, "actif": est_actif, "deverrouiller": deverrouiller, "nouveau_mot_de_passe": nouveau_mdp or None}  # Données envoyées
                rep = requests.patch(f"{API_URL}/utilisateurs/{cible['id']}", json=corps)  # Appel de l'API
                if rep.status_code == 200:  # Succès
                    st.session_state["message_gestion"] = "Utilisateur modifié (ses sessions en cours sont coupées si ses droits ont changé)."  # Message
                    st.rerun()  # Rechargement
                else:  # Erreur
                    st.error(str(rep.json().get("detail")))  # Message de l'API

    if st.button("Vérifier l'intégrité du journal d'audit"):  # Contrôle de la chaîne d'empreintes
        rep = requests.get(f"{API_URL}/historique/verification")  # Appel de l'API
        if rep.status_code == 200:  # Succès
            v = rep.json()  # Résultat JSON
            if v["integre"]:  # Chaîne intacte
                st.success(f"{v['message']} ({v['lignes_verifiees']} lignes protégées contrôlées, {v['lignes_anterieures_non_protegees']} lignes antérieures sans empreinte)")  # Message
            else:  # Falsification détectée
                st.error(f"{v['message']} Première ligne en cause : #{v['premiere_anomalie_id']}")  # Alerte
            if v["derniere_empreinte"]:  # Empreinte de fin de chaîne
                st.caption(f"Dernière empreinte (à noter ailleurs pour détecter une suppression en fin de journal) : {v['derniere_empreinte']}")  # Information
        else:  # Erreur
            st.error(str(rep.json().get("detail")))  # Message de l'API