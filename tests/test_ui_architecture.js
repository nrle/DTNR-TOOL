'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const lire = chemin => fs.readFileSync(new URL(chemin, `file://${__filename}`), 'utf8');
const html = lire('../static/index.html');
const coreScript = lire('../static/js/ui-core.js');
const apiScript = lire('../static/js/api.js');
const themesScript = lire('../static/js/components/themes.js');
const visualsScript = lire('../static/js/components/visuals.js');
const navigationScript = lire('../static/js/components/navigation.js');
const markdownScript = lire('../static/js/components/markdown-viewer.js');
const metadataScript = lire('../static/js/components/metadata-preview.js');
const homeScript = lire('../static/js/views/home.js');
const createScript = lire('../static/js/views/create.js');
const consoleScript = lire('../static/js/views/console.js');
const css = lire('../static/css/app.css');
const themesCss = lire('../static/css/themes.css');
const mainScript = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].at(-1)?.[1] || '';
const interfaceComplete = [html, coreScript, apiScript, themesScript, visualsScript, navigationScript, markdownScript, metadataScript, homeScript, createScript, consoleScript, mainScript, css, themesCss].join('\n');

for (const [nom, script] of [
  ['socle UI', coreScript],
  ['API navigateur', apiScript],
  ['registre de thèmes', themesScript],
  ['ressources visuelles', visualsScript],
  ['navigation', navigationScript],
  ['MarkdownViewer', markdownScript],
  ['preview metadata', metadataScript],
  ['vue Accueil', homeScript],
  ['vue Créer', createScript],
  ['vue Console', consoleScript],
  ['script principal', mainScript],
]) {
  assert.doesNotThrow(() => new vm.Script(script), `${nom} doit être syntaxiquement valide`);
}

assert.match(html, /href="css\/app\.css"/);
assert.match(html, /href="css\/themes\.css"/);
assert.match(html, /src="js\/ui-core\.js"/);
assert.match(html, /src="js\/api\.js"/);
assert.match(html, /src="js\/components\/themes\.js"/);
assert.match(html, /src="js\/components\/visuals\.js"/);
assert.match(html, /src="js\/components\/navigation\.js"/);
assert.match(html, /src="js\/components\/markdown-viewer\.js"/);
assert.match(html, /src="js\/components\/metadata-preview\.js"/);
assert.match(html, /src="js\/views\/home\.js"/);
assert.match(html, /src="js\/views\/create\.js"/);
assert.match(html, /src="js\/views\/console\.js"/);

const contexte = {
  window: {
    scrolls: 0,
    scrollTo() { this.scrolls += 1; },
  },
};
vm.createContext(contexte);
vm.runInContext(coreScript, contexte);
const UI = contexte.window.DetenirUI;

const routesAttendues = [
  'home', 'collection', 'detail', 'parametres', 'about', 'console', 'add', 'validate', 'analyse',
  'document', 'health', 'restaurations', 'materialiser', 'maintenance', 'orphans', 'loading', 'collection-error',
];
assert.deepEqual(Object.keys(UI.routes), routesAttendues);
assert.equal(UI.routes.collection.label, 'Bibliothèque');
assert.equal(UI.routes.health.label, 'Contrôler & restaurer');
assert.equal(UI.routes.maintenance.group, 'technique');

let rendus = 0;
const state = UI.createState({ view: 'home', draft: { conserve: true } });
UI.navigate(state, 'collection', () => { rendus += 1; });
UI.navigate(state, 'detail', () => { rendus += 1; });
assert.equal(state.view, 'detail');
assert.deepEqual(Array.from(state.navigation.history), ['home', 'collection']);
UI.back(state, 'home', () => { rendus += 1; });
assert.equal(state.view, 'collection');
assert.equal(state.draft.conserve, true, 'le retour ne doit pas remplacer le brouillon');
assert.equal(rendus, 3);
assert.equal(contexte.window.scrolls, 3);
assert.throws(() => UI.navigate(state, 'vue-inconnue', () => {}), /Vue UI inconnue/);

const registry = UI.createViewRegistry({
  home: () => 'accueil',
  collection: () => 'bibliothèque',
});
assert.equal(registry.render('home'), 'accueil');
assert.equal(registry.has('collection'), true);
assert.throws(() => registry.render('detail'), /Vue sans renderer/);

const apiReelle = { nom: 'réelle' };
const apiFallback = { nom: 'locale' };
let constructionsFallback = 0;
assert.equal(UI.resolveApi({ api: apiReelle }, () => apiFallback), apiReelle);
assert.equal(UI.resolveApi({}, () => { constructionsFallback += 1; return apiFallback; }), apiFallback);
assert.equal(constructionsFallback, 1);

assert.match(UI.components.toolCard({ id: 'analyse', title: 'Analyser', description: 'Lecture seule.' }), /class="tool-card ui-card"/);
assert.match(UI.components.emptyState('Vide'), /ui-empty-state/);
assert.match(UI.components.keyValue('Type', 'Installation locale'), /ui-key-value/);
assert.match(css, /\.ui-section/);
assert.match(interfaceComplete, /ui-panel/);

// Contrats de navigation des parcours critiques.
assert.match(mainScript, /const viewRegistry = DetenirUI\.createViewRegistry/);
assert.match(mainScript, /\[data-tool\]/);
assert.match(mainScript, /\[data-nav\]/);
assert.match(mainScript, /\[data-back\]/);
assert.match(mainScript, /DetenirNavigation\.render/);
assert.match(mainScript, /DetenirThemes\.apply\(theme\)/);
assert.match(mainScript, /DetenirThemes\.choices\(p\.theme\)/);
assert.match(mainScript, /!\['add', 'validate'\]\.includes\(state\.view\)[\s\S]*state\.draft = \{ dossier: null, sources: \[\], plan: null, etape: 'choix' \}/);
assert.match(mainScript, /tool === 'create'[\s\S]*sources: \[\][\s\S]*go\('add'\)/);
assert.match(mainScript, /btn-analyse-create[\s\S]*sources: \[\{ kind: 'folder', path: a\.dossier \}\][\s\S]*go\('add'\)/);
assert.match(mainScript, /\[data-open\][\s\S]*selectedExemplar = await api\.get_exemplaire\(id\)[\s\S]*go\('detail'\)/);
assert.match(mainScript, /const it = state\.selectedExemplar \|\| \{\}/);
assert.match(mainScript, /btn-settings[\s\S]*go\('parametres'\)/);
assert.match(mainScript, /btn-maintenance-settings[\s\S]*go\('parametres'\)/);
assert.match(mainScript, /btn-health-restorations[\s\S]*go\('restaurations'\)/);
assert.match(mainScript, /if \(state\.view === 'add'\) attachCreateEvents\(api\)/);

// Hiérarchie visible : les portes d’entrée précèdent Bibliothèque, état et outils.
for (const libelle of ['Bibliothèque', 'État', 'Outils', 'Créer un exemplaire', 'Analyser un jeu', 'Contrôler & restaurer', 'Matérialiser', 'Paramètres', 'Maintenance', 'Console', 'Comprendre mon Exemplaire']) {
  assert.match(homeScript, new RegExp(libelle.replace('&', '&')));
}
assert.doesNotMatch(homeScript, /Pages principales|class="tool-grid"/);
assert.match(mainScript, /class="card game-card/);
assert.match(mainScript, /class="screen detail-screen"/);
assert.doesNotMatch(mainScript, /PATCH 3/);
assert.match(mainScript, /Créer la copie vérifiée/);
assert.match(mainScript, /Impossible de lire la bibliothèque/);
assert.match(mainScript, /collectionResult\.ok === false/);
assert.match(mainScript, /Aucun Exemplaire sur disque n’a été supprimé/);
assert.match(mainScript, /demarrer_materialisation/);
assert.match(mainScript, /btn-finish-materialize/);
assert.match(mainScript, /L’original reste dans l’espace géré par Détenir/);
assert.match(interfaceComplete, /Ouvrir dans une fenêtre séparée/);
assert.match(apiScript, /ouvrir_console_externe/);
assert.match(apiScript, /lire_document_aide/);
assert.match(mainScript, /data-help-document/);
assert.match(mainScript, /api\.lire_document_aide\(document\)/);
assert.match(mainScript, /state\.documentLecteur\?\.retour \|\| 'detail'/);
assert.match(apiScript, /rechercher_metadonnees/);
assert.match(mainScript, /data-enrich-metadata="detail"/);
assert.match(mainScript, /data-enrich-metadata="analyse"/);
assert.match(mainScript, /DetenirMetadataView\.render\(state\.metadataPanel\)/);
assert.match(mainScript, /data-third-party-publish/);
assert.match(mainScript, /suivreOperation\(await api\.publier_staging_outil_tiers/);
assert.match(mainScript, /Note de support prévue/);
assert.match(mainScript, /Information uniquement — ne modifie pas la matérialisation/);
assert.match(mainScript, /Reprendre le nettoyage/);
assert.match(mainScript, /Pourquoi aucune action automatique/);
assert.match(mainScript, /demarrer_suppression_exemplaire/);
assert.match(mainScript, /data-third-party-reject/);
const vueMaterialiser = mainScript.slice(mainScript.indexOf('function renderMaterialiser'), mainScript.indexOf('function renderMaintenance'));
assert.match(vueMaterialiser, /Note de support prévue/);
assert.match(vueMaterialiser, /Information uniquement — ne modifie ni la destination ni la copie/);
assert.match(mainScript, /function presentationStatutOutilTiers/);
for (const statutOutil of ['third_party.not_configured', 'third_party.file_missing', 'third_party.windows_wine', 'third_party.ready', 'third_party.version_unverified']) {
  assert.match(mainScript, new RegExp(statutOutil.replace('.', '\\.')));
}
assert.match(mainScript, /state\.thirdPartyStatus = statut/);
assert.match(apiScript, /publier_staging_outil_tiers/);
assert.match(apiScript, /rejeter_staging_outil_tiers/);

// Maintenance du cache : une seule opération backend, confirmation et retour structuré.
assert.match(apiScript, /vider_cache: async/);
assert.match(mainScript, /id="btn-clear-cache"/);
assert.match(mainScript, /Aucun Exemplaire, version ou document personnel ne sera supprimé/);
assert.match(mainScript, /await api\.vider_cache\(\)/);
assert.match(mainScript, /clearContextualAccentCache\(\)/);
assert.match(mainScript, /files_removed/);
assert.match(mainScript, /bytes_freed/);

// Bonus V1 : support local, informations de version et états vides explicites.
assert.match(mainScript, /function renderAbout/);
assert.match(mainScript, /À propos de Détenir/);
assert.match(mainScript, /Détenir.*1\.0\.0-rc\.1/);
assert.match(mainScript, /Licence du projet : GNU GPL v3 ou ultérieure \(GPL-3\.0-or-later\)/);
assert.match(mainScript, /data-help-document="INSTALLATION\.md"/);
assert.match(mainScript, /data-help-document="DEVELOPPEMENT\.md"/);
assert.match(mainScript, /id="btn-open-data-settings"/);
assert.match(mainScript, /id="btn-open-data-maintenance"/);
assert.match(mainScript, /id="btn-export-diagnostic"/);
assert.match(apiScript, /get_cache_size/);
assert.match(apiScript, /get_about/);
assert.match(apiScript, /ouvrir_dossier_donnees/);
assert.match(apiScript, /exporter_diagnostic/);
assert.match(mainScript, /Cache :/);
assert.match(mainScript, /\['maintenance', 'parametres'\]\.includes\(view\)/);
assert.match(mainScript, /Aucun Exemplaire n’existe encore/);
assert.match(mainScript, /Aucun Exemplaire sélectionné/);
assert.match(mainScript, /Aucun point de restauration n’a encore été créé/);
assert.match(mainScript, /data-empty-history-detail/);

// Fiche : actions métier intactes et hiérarchie cover → identité → actions → informations.
for (const action of [
  'data-detail-audit', 'data-detail-material', 'id="btn-open-exemplaire"',
  'data-detail-changes', 'data-detail-version', 'data-detail-history', 'data-enrich-metadata="detail"',
]) assert.match(mainScript, new RegExp(action));
for (const contrat of [
  'detail-hero-actions', 'detail-main-actions', 'detail-secondary-actions', 'detail-utility-row',
  'detail-information-grid', 'detail-metadata-grid', 'metadata-provenance-details',
]) assert.match(mainScript, new RegExp(`class="[^"]*${contrat}`));
assert.match(mainScript, /data-open-document="PASSEPORT\.md"/);
assert.match(mainScript, /data-open-document="JOURNAL\.md"/);
for (const libelle of ['Provenance', 'Type', 'Emplacement']) assert.match(mainScript, new RegExp(libelle));
assert.match(css, /@media \(max-width: 700px\)/);
assert.match(css, /@media \(max-width: 500px\)/);

// Le vocabulaire visible ne confond jamais provenance et chemin local.
assert.match(createScript, /common\.provenance/);
assert.match(createScript, /common\.type/);
assert.match(createScript, /common\.location/);
assert.match(createScript, /data-i18n-ignore/);
assert.doesNotMatch(interfaceComplete, /Analyse des sources impossible/);
assert.doesNotMatch(interfaceComplete, /Consultation de la source/);

console.log('Architecture UI : navigation, API, état et vocabulaire vérifiés.');
