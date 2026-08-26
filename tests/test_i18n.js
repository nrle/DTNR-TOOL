'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const lire = chemin => fs.readFileSync(new URL(chemin, `file://${__filename}`), 'utf8');
const script = lire('../static/js/i18n.js');
const visualsScript = lire('../static/js/components/visuals.js');
const homeScript = lire('../static/js/views/home.js');
const metadataScript = lire('../static/js/components/metadata-preview.js');
const consoleScript = lire('../static/js/views/console.js');
const createScript = lire('../static/js/views/create.js');
const fr = JSON.parse(lire('../static/locales/fr.json'));
const en = JSON.parse(lire('../static/locales/en.json'));
const contexte = {
  window: {
    navigator: { languages: ['fr-FR'] },
    document: { documentElement: { lang: '' } },
    NodeFilter: { SHOW_TEXT: 4 },
  },
};
vm.createContext(contexte);
vm.runInContext(script, contexte);
const I18n = contexte.window.DetenirI18n;

I18n.setCatalogs({ fr, en });
assert.equal(I18n.getLocale(), 'en');
assert.equal(contexte.window.document.documentElement.lang, 'en');
assert.equal(I18n.detectSystemLanguage(['fr-CA']), 'fr');
assert.equal(I18n.detectSystemLanguage(['de-DE']), 'en');
assert.equal(I18n.resolveInitialLanguage(null, ['fr-FR']), 'en');
assert.equal(I18n.resolveInitialLanguage(null, ['es-ES']), 'en');
assert.equal(I18n.resolveInitialLanguage('fr', ['en-US']), 'fr');

assert.equal(I18n.setLocale('en'), 'en');
assert.equal(contexte.window.document.documentElement.lang, 'en');
assert.equal(I18n.t('nav.library'), 'Library');
assert.equal(I18n.translateText('Aucun Exemplaire n’existe encore.'), 'No Exemplar exists yet.');
assert.equal(I18n.translateText('3 fichiers détectés.'), '3 files detected.');
assert.equal(I18n.translateText('POSTAL Classic And Uncut'), 'POSTAL Classic And Uncut');
assert.equal(I18n.t('detail.personal_exemplar'), 'Durable Personal Exemplar');
assert.equal(I18n.t('maintenance.title'), 'Tools / maintenance');
assert.equal(I18n.t('third_party.version_unverified'), 'Version not verified');

const texteUI = { nodeType: 3, nodeValue: 'Bibliothèque', parentElement: null };
const texteMetadata = { nodeType: 3, nodeValue: 'Résumé', parentElement: null };
const elementUI = {
  nodeType: 1, dataset: {}, parentElement: null, textContent: '',
  attributes: { placeholder: 'Rechercher un titre, développeur…' },
  closest: () => null,
  hasAttribute(name) { return Object.hasOwn(this.attributes, name); },
  getAttribute(name) { return this.attributes[name]; },
  setAttribute(name, value) { this.attributes[name] = value; },
};
const elementMetadata = {
  ...elementUI, attributes: {},
  closest: selector => selector.includes('.card-title') ? elementMetadata : null,
};
texteUI.parentElement = elementUI;
texteMetadata.parentElement = elementMetadata;
const parcours = [texteUI, texteMetadata];
const documentFaux = {
  createTreeWalker: () => ({
    index: -1, currentNode: null,
    nextNode() { this.index += 1; this.currentNode = parcours[this.index]; return this.currentNode; },
  }),
};
const racine = {
  nodeType: 1, dataset: {}, ownerDocument: documentFaux,
  closest: () => null, hasAttribute: () => false,
  querySelectorAll: () => [elementUI, elementMetadata],
};
I18n.translateTree(racine);
assert.equal(texteUI.nodeValue, 'Library');
assert.equal(elementUI.attributes.placeholder, 'Search by title or developer…');
assert.equal(texteMetadata.nodeValue, 'Résumé', 'une valeur Metadata ne doit pas être traduite');

I18n.setCatalogs({ fr: { 'fallback.only': 'Texte de secours' }, en: {} });
I18n.setLocale('en');
assert.equal(I18n.t('fallback.only'), 'Texte de secours');
assert.equal(I18n.t('missing.key'), 'missing.key');

I18n.setCatalogs({ fr, en });
I18n.setLocale('fr');
assert.equal(I18n.t('nav.library'), 'Bibliothèque');
assert.equal(contexte.window.document.documentElement.lang, 'fr');
assert.deepEqual(JSON.parse(JSON.stringify(I18n.auditCatalogs(['nav.home']))), {
  missingInFrench: [], missingInEnglish: [], missingRequired: [],
});

// Rendus réels des composants principaux en anglais.
I18n.setLocale('en');
for (const componentScript of [visualsScript, homeScript, metadataScript, consoleScript]) {
  vm.runInContext(componentScript, contexte);
}
const homeEnglish = contexte.window.DetenirHomeView.render({
  items: [{ id: 'postal', titre: 'POSTAL' }],
  health: { total: 1, sain: 1, altere: 0, erreur: 0, introuvable: 0, inaccessible: 0, non_audite: 0 },
  recoveries: [],
});
assert.match(homeEnglish, /Create an exemplar/);
assert.match(homeEnglish, /Analyze a game/);
assert.match(homeEnglish, /1 healthy exemplar/);
assert.match(homeEnglish, /Understanding your Exemplar/);
assert.doesNotMatch(homeEnglish, /Créer un exemplaire|Analyser un jeu|Comprendre mon Exemplaire/);

const metadataEnglish = contexte.window.DetenirMetadataView.render({
  phase: 'preview',
  preview: {
    title: 'POSTAL', artwork: [],
    fields: [{
      field: 'developer', local_value: 'Running With Scissors', conflict: false,
      default_candidate_id: 'candidate',
      candidates: [{ id: 'candidate', value: 'Running With Scissors', provider: 'steam', confidence: 'medium' }],
    }],
  },
});
assert.match(metadataEnglish, /Preview — POSTAL/);
assert.match(metadataEnglish, /steam · medium confidence/);
assert.match(metadataEnglish, /Running With Scissors/);
assert.doesNotMatch(metadataEnglish, /Prévisualisation|confiance moyenne/);

const consoleState = contexte.window.DetenirConsoleView.createState();
consoleState.entries = [{
  id: 1, timestamp: '2026-08-26T20:00:00Z', level: 'INFO', category: 'audit',
  message: 'Audit de POSTAL…',
}];
const consoleEnglish = contexte.window.DetenirConsoleView.render(consoleState);
assert.match(consoleEnglish, /Auditing POSTAL…/);
assert.match(consoleEnglish, /Search activity…/);
assert.doesNotMatch(consoleEnglish, /Audit de POSTAL|Rechercher dans l’activité/);

// Simulation ciblée du rendu Créer : labels traduits, valeurs intactes.
vm.runInContext(`
  var COMP_GROUPS = [];
  var state = {};
  function esc(value) { return String(value ?? '').replace(/[&<>"']/g, character => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[character]); }
`, contexte);
vm.runInContext(createScript, contexte);
const createEnglish = contexte.renduSourcesExemplaire([{
  id: 'source-postal', name: 'POSTAL', type: 'local_installation', plateforme: 'gog',
  path: '/Games/POSTAL', confidence: 'medium', detected_by: 'gog_manifest',
}], true);
assert.match(createEnglish, /Provenance/);
assert.match(createEnglish, /GOG · medium confidence/);
assert.match(createEnglish, /Type<\/strong><br><span data-i18n-ignore>Local installation/);
assert.match(createEnglish, /\/Games\/POSTAL/);
assert.doesNotMatch(createEnglish, /confiance moyenne|Emplacement/);

// Rendus inline : les modèles dynamiques utilisés par Maintenance, Arrrr et la fiche.
assert.equal(I18n.t('maintenance.cleanup_refused', { error: 'disk busy' }), 'Cleanup refused: disk busy');
assert.equal(I18n.t('third_party.runtime_required', { runtime: 'Wine' }), 'File found · Wine required');
assert.equal(I18n.t('detail.source_languages', { languages: 'Français, English' }), 'Language(s): Français, English');
assert.equal(I18n.t('analyse.third_party_counts', { created: 2, modified: 1, deleted: 0 }), 'Created: 2 · Modified: 1 · Deleted: 0');
assert.equal(I18n.t('materialize.copy_target', { path: '/Volumes/Test' }), 'The copy will be created in: /Volumes/Test');
assert.equal(I18n.t('create.platform_data_applied', { platform: 'GOG' }), 'GOG data applied');

const html = lire('../static/index.html');
assert.match(html, /<html lang="en">/);
assert.match(html, /langue: 'en'/);
assert.match(html, /id="f-language"/);
assert.match(html, /DetenirI18n\.setLocale\(language\.value\)/);
assert.match(html, /api\.sauvegarder_parametres\(state\.parametres\)/);
assert.match(html, /DetenirI18n\.translateTree\(app\)/);
assert.match(html, /health\.current_state\.one/);
assert.match(html, /third_party\.runtime_required/);
assert.match(html, /detail\.component_source/);

console.log('I18n FR/EN : anglais par défaut, fallback, persistance UI et langue HTML vérifiés.');
