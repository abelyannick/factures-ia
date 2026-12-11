CREATE SCHEMA IF NOT EXISTS bi;

CREATE OR REPLACE VIEW bi.factures AS
SELECT
  d.id AS document_id, d.nom_original AS nom_document, d.format_detecte,
  d.statut AS statut_document, d.importe_par, d.date_import,
  e.numero_facture, e.date_facture, e.fournisseur, e.siret, e.devise,
  e.montant_ht, e.montant_tva, e.montant_ttc, e.taux_tva,
  e.methode AS methode_extraction, e.confiance_ocr,
  COALESCE(e.corrige_manuellement, FALSE) AS corrige_manuellement,
  c.type_document AS nature, c.sens, c.type_final, c.confiance AS confiance_classification,
  i.type_operation, i.compte_principal, i.libelle_principal AS libelle_compte,
  i.compte_tva, i.compte_tiers, i.methode AS methode_imputation, i.confiance AS confiance_imputation,
  k.statut AS statut_controle, k.nb_erreurs, k.nb_avertissements,
  k.confiance_globale, k.niveau AS niveau_confiance,
  (k.nb_erreurs > 0 OR k.confiance_globale < 0.7) AS a_valider,
  v.decision, v.validateur, v.date_validation,
  w.journal, w.statut AS statut_ecriture, w.equilibree AS ecriture_equilibree,
  CASE WHEN COALESCE(v.decision, '') = 'rejetee' THEN NULL
       WHEN c.type_document = 'avoir' THEN -e.montant_ht ELSE e.montant_ht END AS montant_ht_net,
  CASE WHEN COALESCE(v.decision, '') = 'rejetee' THEN NULL
       WHEN c.type_document = 'avoir' THEN -e.montant_tva ELSE e.montant_tva END AS montant_tva_net,
  CASE WHEN COALESCE(v.decision, '') = 'rejetee' THEN NULL
       WHEN c.type_document = 'avoir' THEN -e.montant_ttc ELSE e.montant_ttc END AS montant_ttc_net,
  EXTRACT(EPOCH FROM (v.date_validation - d.date_import)) / 3600.0 AS delai_heures
FROM documents d
LEFT JOIN extractions e ON e.document_id = d.id
LEFT JOIN classifications c ON c.document_id = d.id
LEFT JOIN imputations i ON i.document_id = d.id
LEFT JOIN controles k ON k.document_id = d.id
LEFT JOIN validations v ON v.document_id = d.id
LEFT JOIN ecritures w ON w.document_id = d.id;

CREATE OR REPLACE VIEW bi.anomalies AS
SELECT k.document_id,
       a ->> 'code' AS code, a ->> 'categorie' AS categorie,
       a ->> 'severite' AS severite, a ->> 'message' AS message
FROM controles k
CROSS JOIN LATERAL jsonb_array_elements(COALESCE(NULLIF(k.resultats, ''), '[]')::jsonb) AS a;

CREATE OR REPLACE VIEW bi.lignes_ecriture AS
SELECT w.document_id, w.journal, w.date_ecriture, w.statut AS statut_ecriture, w.reference,
       l.ordre, l.compte, l.libelle AS libelle_compte, l.debit, l.credit,
       LEFT(l.compte, 1) AS classe_compte
FROM lignes_ecriture l
JOIN ecritures w ON w.id = l.ecriture_id;

CREATE OR REPLACE VIEW bi.journal AS
SELECT h.id, h.date_action, h.document_id, h.action, h.succes, h.nom_utilisateur
FROM historique h;