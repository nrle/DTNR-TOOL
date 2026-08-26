'use strict';

/* Couche API de démonstration utilisée quand pywebview n'est pas connecté. */

function createBrowserApi() {
  if (!Array.isArray(state.demoConsoleEntries)) {
    state.demoConsoleEntries = [{
      id: 1,
      timestamp: new Date().toISOString(),
      level: 'INFO',
      category: 'application',
      message: 'Détenir fonctionne en mode navigateur de démonstration.',
    }];
  }
  return {
    get_locales: async () => {
      const [fr, en] = await Promise.all([
        fetch('locales/fr.json').then(response => response.json()),
        fetch('locales/en.json').then(response => response.json()),
      ]);
      return { fr, en };
    },
    get_console_entries: async (afterId = 0, limit = 200, level = null, category = null) => {
      const borne = Math.min(Math.max(Number(limit) || 200, 1), 500);
      const entries = state.demoConsoleEntries.filter(entree =>
        entree.id > (Number(afterId) || 0)
        && (!level || entree.level === level)
        && (!category || entree.category === category)
      ).slice(0, borne);
      return { entries, last_id: entries.at(-1)?.id || Number(afterId) || 0, max_entries: 1000 };
    },
    clear_console: async () => {
      const removed = state.demoConsoleEntries.length;
      state.demoConsoleEntries = [];
      return { succes: true, removed };
    },
    vider_cache: async () => ({
      ok: true,
      succes: true,
      files_removed: 0,
      bytes_freed: 0,
      caches: ['metadata', 'sources', 'exemplaires'],
      protected: ['third_party'],
      errors: [],
    }),
    get_cache_size: async () => ({
      ok: true, succes: true, files: 0, bytes: 0,
      caches: ['metadata', 'sources', 'exemplaires'], protected: ['third_party'], errors: [],
    }),
    get_about: async () => ({
      succes: true,
      nom: 'Détenir',
      version: '1.0.0-rc.1',
      statut: 'Release Candidate',
      dossier_donnees: 'Données locales du navigateur',
      licence: 'Licence du projet : GNU GPL v3 ou ultérieure (GPL-3.0-or-later)',
    }),
    ouvrir_dossier_donnees: async () => ({ succes: false, erreur: 'L’emplacement des données nécessite l’application locale Détenir.' }),
    exporter_diagnostic: async () => ({ succes: false, annule: true }),
    ouvrir_console_externe: async () => ({
      succes: false,
      erreur: 'La fenêtre Console séparée nécessite l’application locale Détenir.',
    }),
    rechercher_metadonnees: async (identity) => {
      const title = identity?.oeuvre?.titre || identity?.jeu?.titre || identity?.titre || identity?.title || 'Jeu local';
      const match = {
        id: 'metadata-demo-match', provider: 'demo', external_id: 'demo-1',
        title, source_url: '', confidence: 'medium', external_ids: {}, complete: true,
      };
      state.demoMetadataSearch = { succes: true, game_key: 'demo', identity, matches: [match], errors: [], ambiguous: false };
      return state.demoMetadataSearch;
    },
    preparer_metadonnees_automatiques: async (identity) => ({
      succes: true,
      status: 'unavailable',
      source: 'local',
      from_cache: false,
      ambiguous: false,
      presentation: null,
      matches: [],
      errors: [],
    }),
    previsualiser_metadonnees: async (identity, matchId) => {
      const title = identity?.oeuvre?.titre || identity?.jeu?.titre || identity?.titre || identity?.title || 'Jeu local';
      const developer = identity?.oeuvre?.developpeur || identity?.jeu?.developpeur || identity?.developpeur || null;
      const candidates = [
        { id: 'demo-title', field: 'title', value: title, provider: 'demo', source_url: '', confidence: 'medium', retrieved_at: new Date().toISOString(), external_id: 'demo-1' },
        { id: 'demo-developer', field: 'developer', value: 'Développeur de démonstration', provider: 'demo', source_url: '', confidence: 'medium', retrieved_at: new Date().toISOString(), external_id: 'demo-1' },
      ];
      state.demoMetadataPreview = {
        succes: true, game_key: 'demo', match_id: matchId, title, providers: ['demo'], artwork: [],
        fields: [
          { field: 'title', local_value: title, local_priority: true, conflict: false, candidates: [candidates[0]], default_candidate_id: null },
          { field: 'developer', local_value: developer, local_priority: Boolean(developer), conflict: Boolean(developer && developer !== candidates[1].value), candidates: [candidates[1]], default_candidate_id: developer ? null : candidates[1].id },
        ],
      };
      return state.demoMetadataPreview;
    },
    appliquer_metadonnees: async (_identity, _matchId, selection) => {
      const fields = {};
      (state.demoMetadataPreview?.fields || []).forEach(row => {
        const selectedId = selection?.fields?.[row.field];
        const candidate = row.candidates.find(item => item.id === selectedId);
        if (candidate) fields[row.field] = candidate.value;
      });
      return { succes: true, presentation: { game_key: 'demo', fields, provenance: {}, applied_at: new Date().toISOString() } };
    },
    get_collection: async () => {
      if (!state.itemsLoaded) {
        const saved = loadLocalItems();
        if (saved) state.items = saved;
        state.itemsLoaded = true;
      }
      return state.items || [];
    },
    get_parametres: async () => {
      try {
        const raw = localStorage.getItem('detenir_parametres');
        return raw ? JSON.parse(raw) : PARAMETRES_DEFAUT;
      } catch (e) { return PARAMETRES_DEFAUT; }
    },
    sauvegarder_parametres: async (parametres) => {
      localStorage.setItem('detenir_parametres', JSON.stringify(parametres));
      return parametres;
    },
    get_third_party_status: async () => ({ arrr_enabled: false, warning_acknowledged: false, tools: [] }),
    lancer_outil_tiers: async () => ({ success: false, error: 'Les outils tiers nécessitent l’application locale Détenir.' }),
    rejeter_staging_outil_tiers: async () => ({ succes: false, erreur: 'Les outils tiers nécessitent l’application locale Détenir.' }),
    publier_staging_outil_tiers: async () => ({ succes: false, erreur: 'Les outils tiers nécessitent l’application locale Détenir.' }),
    get_stagings_outils_tiers: async () => [],
    get_exemplaire: async (id) => state.items.find(i => i.id === id) || null,
    get_orphelins: async () => state.orphans || [],
    get_derniers_audits: async () => state.audits || {},
    get_resume_sante_collection: async () => {
      const resume = { total: state.items.length, sain: 0, altere: 0, introuvable: 0, inaccessible: 0, erreur: 0, non_audite: 0 };
      state.items.forEach(item => { const statut = state.audits[item.id]?.statut; if (statut in resume) resume[statut]++; else resume.non_audite++; });
      return resume;
    },
    get_resume_versions: async () => state.versions || {},
    get_versions: async (itemId) => {
      const resume = state.versions[itemId];
      return resume && resume.derniere ? [resume.derniere] : [];
    },
    demarrer_creation_version: async (itemId, mode, raison) => {
      const id = 'version_' + Date.now();
      const version = {
        id: 'v_' + Date.now(), exemplaire_id: itemId, mode,
        raison, cree_le: new Date().toISOString(), nombre_fichiers: 0, taille_octets: 0,
      };
      state.versions[itemId] = { nombre: (state.versions[itemId]?.nombre || 0) + 1, derniere: version };
      state.demoOperations[id] = {
        statut: 'terminee',
        logs: [{ texte: 'Création du point de restauration…', etape_actuelle: 1, etape_totale: 1 }],
        resultat: { succes: true, version },
      };
      return { id };
    },
    demarrer_approbation_changements: async (itemId, classifications, note, mode) => {
      const id = 'approval_' + Date.now();
      const rapport = { ...(state.audits[itemId] || {}), statut: 'sain', resume: 'Modifications approuvées.' };
      state.audits[itemId] = rapport;
      const version = {
        id: 'v_' + Date.now(), exemplaire_id: itemId, mode,
        raison: 'Modifications approuvées', cree_le: new Date().toISOString(),
      };
      state.versions[itemId] = { nombre: (state.versions[itemId]?.nombre || 0) + 1, derniere: version };
      state.demoOperations[id] = {
        statut: 'terminee',
        logs: [{ texte: 'Modifications approuvées.', etape_actuelle: 3, etape_totale: 3 }],
        resultat: { succes: true, version, rapport },
      };
      return { id };
    },
    demarrer_restauration_version: async (itemId, versionId) => {
      const id = 'restore_' + Date.now();
      const rapport = { ...(state.audits[itemId] || {}), statut: 'sain', resume: 'Version restaurée.' };
      state.audits[itemId] = rapport;
      state.demoOperations[id] = {
        statut: 'terminee',
        logs: [{ texte: 'Restauration terminée.', etape_actuelle: 3, etape_totale: 3 }],
        resultat: { succes: true, rapport },
      };
      return { id };
    },
    demarrer_audit_collection: async () => {
      const id = 'audit_' + Date.now();
      const rapports = [...state.items, ...state.orphans].map(item => ({
        exemplaire_id: item.id,
        titre: item.titre,
        statut: item.dossier_exemplaire ? 'sain' : 'introuvable',
        resume: item.dossier_exemplaire ? 'Exemplaire de démonstration vérifié.' : 'Dossier introuvable.',
        audite_le: new Date().toISOString(),
        nombre_fichiers: (item.composants || []).length,
        taille_octets: 0,
        manquants: [], modifies: [], supplementaires: [], erreurs: [],
      }));
      rapports.forEach(rapport => { state.audits[rapport.exemplaire_id] = rapport; });
      state.demoOperations[id] = {
        statut: 'terminee',
        logs: rapports.map((rapport, index) => ({
          texte: 'Audit de ' + rapport.titre + '…',
          etape_actuelle: index + 1,
          etape_totale: rapports.length,
        })),
        resultat: { succes: true, rapports },
      };
      return { id };
    },
    demarrer_audit_exemplaire: async (itemId) => {
      const id = 'audit_one_' + Date.now();
      const item = [...state.items, ...state.orphans].find(element => element.id === itemId);
      const rapport = {
        exemplaire_id: itemId, titre: item ? item.titre : 'Inconnu',
        statut: item && item.dossier_exemplaire ? 'sain' : 'introuvable',
        resume: item && item.dossier_exemplaire ? 'Exemplaire de démonstration vérifié.' : 'Dossier introuvable.',
        audite_le: new Date().toISOString(), nombre_fichiers: 0, taille_octets: 0,
        manquants: [], modifies: [], supplementaires: [], erreurs: [],
      };
      state.audits[itemId] = rapport;
      state.demoOperations[id] = {
        statut: 'terminee',
        logs: [{ texte: 'Audit de ' + rapport.titre + '…', etape_actuelle: 1, etape_totale: 1 }],
        resultat: { succes: true, rapports: [rapport] },
      };
      return { id };
    },
    exporter_dernier_audit: async () => ({
      succes: true,
      chemins: { markdown: 'data/rapports/audit-demo.md', json: 'data/rapports/audit-demo.json' },
    }),
    exporter_collection: async () => ({ succes: true, chemin: 'data/exports/collection-demo.json' }),
    sauvegarder_donnees_locales: async () => ({ succes: true, chemin: 'data/sauvegardes/detenir-sauvegarde-demo.zip' }),
    ouvrir_dossier_exemplaire: async () => ({ succes: true }),
    ouvrir_document_exemplaire: async () => ({ succes: true }),
    lire_document_exemplaire: async (id, document) => ({ succes: false, erreur: `Le lecteur interne est indisponible en mode navigateur (${document}).` }),
    lire_document_aide: async document => ({ succes: false, erreur: window.DetenirI18n?.t('browser.help_required', { document }) || `L’aide intégrée nécessite l’application locale Détenir (${document}).` }),
    get_recuperations_demarrage: async () => [],
    reanalyser_recuperations: async () => [],
    ouvrir_emplacement_recuperation: async () => ({ succes: false, erreur: 'Indisponible en mode navigateur.' }),
    demarrer_recuperation_suppression: async () => {
      const id = 'recovery_' + Date.now();
      state.demoOperations[id] = { statut: 'terminee', logs: [], resultat: { succes: false, erreur: 'Indisponible en mode navigateur.' } };
      return { id };
    },
    get_diagnostic: async () => ({
      succes: true, exemplaires_indexes: state.items.length, recuperations_a_examiner: 0,
      version_python: 'navigateur', version_detenir: '1.0.0-rc.1',
      systeme: { nom: 'Navigateur', version: '', architecture: '' },
    }),
    preparer_materialisation: async () => ({
      succes: false,
      erreur: 'La copie vérifiée nécessite le moteur local de Détenir.',
    }),
    demarrer_materialisation: async () => {
      const id = 'materialisation_' + Date.now();
      state.demoOperations[id] = {
        statut: 'terminee',
        logs: [],
        resultat: { succes: false, erreur: 'La copie vérifiée nécessite le moteur local de Détenir.' },
      };
      return { id };
    },
    restaurer_orphelin: async (id, dossier) => {
      const index = state.orphans.findIndex(item => item.id === id);
      if (index < 0 || !dossier) return { succes: false, erreur: 'Dossier introuvable.' };
      const item = { ...state.orphans[index], dossier_exemplaire: dossier };
      state.orphans.splice(index, 1);
      state.items.push(item);
      saveLocalItems(state.items);
      return { succes: true, dossier };
    },
    supprimer_historique_orphelin: async (id) => {
      const before = state.orphans.length;
      state.orphans = state.orphans.filter(item => item.id !== id);
      return state.orphans.length !== before;
    },
    supprimer_exemplaire: async (id) => {
    state.items = state.items.filter(i => i.id !== id);
    saveLocalItems(state.items);
},
    demarrer_suppression_exemplaire: async (itemId) => {
      const id = 'suppression_' + Date.now();
      state.items = state.items.filter(item => item.id !== itemId);
      saveLocalItems(state.items);
      state.demoOperations[id] = { statut: 'terminee', logs: [], resultat: { succes: true } };
      return { id };
    },

rechercher_doublon: async (plan) => {

    return state.items.find(i =>
        i.titre === plan.oeuvre.titre &&
        i.editeur === plan.oeuvre.developpeur
    ) || null;

},

remplacer_exemplaire: async (id, plan) => {

    const index = state.items.findIndex(i => i.id === id);

    if (index >= 0) {

        state.items[index] = {

            id,

            titre: plan.oeuvre.titre,

            editeur: plan.oeuvre.developpeur,

            date: new Date().toISOString().split("T")[0],

            statut: plan.statut,

            source: plan.source,

            composants: plan.composants,

            journal_texte:
                "Exemplaire remplacé le " +
                new Date().toLocaleString()

        };

        saveLocalItems(state.items);

    }

    return {

        succes: true,

        validation: [

            {

                ok: true,

                nom: "Exemplaire remplacé",

                detail: "L'ancien exemplaire a été remplacé."

            }

        ]

    };

},

   pick_folder: async () => 'C:/Jeux/ExempleJeu',
   pick_file: async () => 'C:/Jeux/setup_exemple.exe',
    analyser_dossier: async () => ({
      erreur: "Le moteur Python de Détenir n’est pas connecté. Lance l’application avec main.py au lieu d’ouvrir static/index.html dans un navigateur."
    }),
    demarrer_analyse: async (path) => {
      const id = 'analyse_' + Date.now();
      state.demoOperations[id] = {
        statut: 'terminee',
        logs: [
          { texte: 'Scan du dossier…', etape_actuelle: 1, etape_totale: 2 },
          { texte: 'Classification des fichiers…', etape_actuelle: 2, etape_totale: 2 },
        ],
        resultat: await getApi().analyser_dossier(path),
      };
      return { id };
    },
    analyser_sources: async (sources) => {
      const normalisees = (sources || []).map((source, index) => {
        const path = source.path || source.chemin;
        const kind = source.kind || source.type || 'folder';
        return {
          id: `source_demo_${index + 1}`, name: path.split(/[\\/]/).pop(), path,
          type: kind === 'folder' ? 'local_installation' : kind === 'manual' ? 'manual_file' : 'local_installer',
          source_type: kind === 'folder' ? 'local_installation' : kind === 'manual' ? 'manual_file' : 'local_installer',
          plateforme: 'unknown', confiance: 'unknown', evidence: ['mode_browser'],
        };
      });
      const composants = normalisees.map((source, index) => ({
        id: `component_demo_${index + 1}`, nom: source.name, chemin: source.name,
        type: source.type === 'manual_file' ? 'documentaire' : 'fondamental',
        source_id: source.id, source_name: source.name,
        provenance: { source_id: source.id, method: 'mode_browser' }, obligatoire: source.type !== 'manual_file', checked: true,
      }));
      return { dossier_source: normalisees.length === 1 ? normalisees[0].path : null,
        oeuvre: { titre: normalisees[0]?.name || 'Exemplaire', developpeur: 'Inconnu' },
        source: normalisees.map(source => source.name).join(' / '), statut: 'full',
        sources: normalisees, sources_donnees: normalisees, composants, ambiguites: [] };
    },
    demarrer_analyse_sources: async (sources) => {
      const id = 'analyse_sources_' + Date.now();
      state.demoOperations[id] = { statut: 'terminee', logs: [
        { texte: 'Analyse du contenu utilisé…', etape_actuelle: 1, etape_totale: 1 },
      ], resultat: await getApi().analyser_sources(sources) };
      return { id };
    },
    demarrer_construction: async (plan) => {
      const id = 'construction_' + Date.now();
      state.demoOperations[id] = {
        statut: 'terminee',
        logs: [
          { texte: 'Copie des composants sélectionnés…', etape_actuelle: 1, etape_totale: 5 },
          { texte: 'Construction du bag BagIt…', etape_actuelle: 2, etape_totale: 5 },
          { texte: 'Génération du passeport…', etape_actuelle: 3, etape_totale: 5 },
          { texte: 'Écriture du journal…', etape_actuelle: 4, etape_totale: 5 },
          { texte: 'Vérification de la validation…', etape_actuelle: 5, etape_totale: 5 },
        ],
        resultat: await getApi().construire_exemplaire(plan),
      };
      return { id };
    },
    get_operation_status: async (id) => state.demoOperations[id] || { statut: 'inconnue', logs: [] },
    construire_exemplaire: async (plan) => {
      const newItem = {
        id: 'item_' + Date.now(),
        titre: plan.oeuvre.titre,
        editeur: plan.oeuvre.developpeur,
        date: new Date().toISOString().split('T')[0],
        statut: plan.statut,
        source: plan.source,
        composants: plan.composants,
        journal_texte: 'Exemplaire créé le ' + new Date().toLocaleString()
      };
      state.items.push(newItem);
      saveLocalItems(state.items);
      return { succes: true, exemplaire_id: newItem.id, validation: [{ ok: true, nom: 'Structure valide', detail: 'Tous les fichiers requis sont présents.' }] };
    }
  };
}
