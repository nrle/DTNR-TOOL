'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const html = fs.readFileSync(new URL('../static/index.html', `file://${__filename}`), 'utf8');
const createScript = fs.readFileSync(new URL('../static/js/views/create.js', `file://${__filename}`), 'utf8');
const scriptsInline = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(resultat => resultat[1]);
const mainScript = scriptsInline.at(-1);
const interfaceComplete = `${html}\n${createScript}\n${mainScript}`;
assert.ok(mainScript, 'le shell HTML doit conserver son script principal');
assert.doesNotThrow(() => new vm.Script(mainScript), 'le JavaScript principal doit être syntaxiquement valide');
assert.doesNotThrow(() => new vm.Script(createScript), 'le module Créer doit être syntaxiquement valide');
const debutEsc = mainScript.indexOf('function esc(');
const finEsc = mainScript.indexOf('\nfunction toast', debutEsc);
assert.ok(debutEsc >= 0 && finEsc > debutEsc);

const contexte = {
  COMP_GROUPS: [],
  construireGroupesHTML: () => '',
  setTimeout: rappel => rappel(),
  window: {},
};
vm.createContext(contexte);
vm.runInContext(`${mainScript.slice(debutEsc, finEsc)}\nvar state = null;\n${createScript}`, contexte);

const postal = {
  id: 'source_folder_postal',
  name: 'Postal',
  type: 'local_installation',
  plateforme: 'gog',
  path: '/Volumes/Jeux/Postal',
  confidence: 'medium',
  product_id: '1207658691',
  detected_by: 'gog_local_manifest',
  evidence: ['goggame-1207658691.info'],
};
const renduPostal = contexte.renduSourcesExemplaire([postal], true);
assert.match(renduPostal, /<strong>Provenance<\/strong><br>GOG — confiance moyenne/);
assert.match(renduPostal, /<strong>Type<\/strong><br><span data-i18n-ignore>Installation locale<\/span>/);
assert.match(renduPostal, /<strong>Emplacement<\/strong><br><span class="path-text" data-i18n-ignore>\/Volumes\/Jeux\/Postal<\/span>/);
assert.doesNotMatch(renduPostal, /<strong>Provenance<\/strong><br>\/Volumes/);
assert.match(renduPostal, /<summary>Détails techniques<\/summary>/);
for (const champ of ['source_id', 'product_id', 'confidence', 'detected_by', 'evidence']) {
  assert.match(renduPostal, new RegExp(`<code>${champ}<\\/code>`));
}
assert.match(renduPostal, /Détecté grâce à/);

const inconnue = {
  id: 'source_unknown', name: 'Jeu local', type: 'local_installation',
  plateforme: 'unknown', path: '/Jeux/Inconnu', confidence: 'unknown',
};
const renduInconnu = contexte.renduSourcesExemplaire([inconnue]);
assert.match(renduInconnu, /<strong>Provenance<\/strong><br>Inconnue — confiance inconnue/);

const manuel = {
  id: 'source_manual', name: 'manuel.pdf', type: 'manual_file',
  plateforme: 'unknown', path: '/Jeux/manuel.pdf', detected_by: 'manual_add',
};
const renduManuel = contexte.renduSourcesExemplaire([manuel]);
assert.match(renduManuel, /<strong>Provenance<\/strong><br>Ajout manuel/);
assert.match(renduManuel, /<strong>Type<\/strong><br><span data-i18n-ignore>Document<\/span>/);

const installateurGog = {
  id: 'source_installer_postal', name: 'setup_postal.exe', type: 'offline_installer',
  plateforme: 'gog', path: '/Installateurs/setup_postal.exe', confidence: 'high',
};
const renduInstallateur = contexte.renduSourcesExemplaire([installateurGog]);
assert.match(renduInstallateur, /<strong>Provenance<\/strong><br>GOG — confiance élevée/);
assert.match(renduInstallateur, /<strong>Type<\/strong><br><span data-i18n-ignore>Installateur<\/span>/);

const sources = [postal, inconnue];
const instantane = JSON.stringify(sources);
const renduMultiple = contexte.renduSourcesExemplaire(sources, true);
assert.equal((renduMultiple.match(/class="pp-block"/g) || []).length, 2);
assert.equal(JSON.stringify(sources), instantane);

const ajout = contexte.renduAjoutSource();
assert.match(ajout, /<summary>Ajouter un autre élément<\/summary>/);
assert.match(ajout, /data-add-source="folder"/);
assert.match(ajout, /data-add-source="installer"/);
assert.match(ajout, /data-add-source="manual"/);

const principale = contexte.provenancePrincipale({ sources: [postal] });
assert.equal(principale.provenance, 'GOG');
assert.equal(principale.confiance, 'moyenne');
assert.equal(principale.type, 'Installation locale');

const planPostal = {
  oeuvre: { titre: 'Postal', developpeur: 'Running With Scissors' },
  composants: [{ nom: 'Postal.exe', type: 'jeu_principal', obligatoire: true, checked: true }],
  sources: [postal],
  sources_donnees: [],
  statut: 'full',
};

const ancienPlan = {
  ...planPostal,
  oeuvre: { titre: 'Titre corrigé', developpeur: 'Éditeur corrigé', version: '1.2' },
  support_materialisation: 'Disque froid',
  metadata_ui: { fields: { title: { value: 'Postal' } } },
  sources: [{ ...postal, id: 'source-postal' }],
  composants: [{ nom: 'Postal.exe', chemin: 'Postal.exe', source_id: 'source-postal', type: 'jeu_principal', obligatoire: false, checked: false }],
  statut: 'part',
};
const nouvelAnalyse = {
  ...planPostal,
  oeuvre: { titre: 'Postal détecté', developpeur: 'Détection' },
  sources: [{ ...postal, id: 'source-postal-2' }],
  composants: [{ nom: 'Postal.exe', chemin: 'Postal.exe', source_id: 'source-postal-2', type: 'jeu_principal', obligatoire: true, checked: true }],
};
const restaure = contexte.restaurerConfiguration(nouvelAnalyse, contexte.instantaneConfiguration(ancienPlan));
assert.equal(restaure.oeuvre.titre, 'Titre corrigé');
assert.equal(restaure.statut, 'part');
assert.equal(restaure.support_materialisation, 'Disque froid');
assert.equal(restaure.composants[0].checked, false);
assert.equal(restaure.composants[0].obligatoire, false);
const nouveauAvecProtection = contexte.restaurerConfiguration({
  ...nouvelAnalyse,
  oeuvre: { titre: 'Nouveau titre local', developpeur: 'Nouveau développeur local' },
  metadata_ui: undefined,
  statut: 'full',
}, contexte.instantaneConfiguration(ancienPlan), { title: true });
assert.equal(nouveauAvecProtection.oeuvre.titre, 'Titre corrigé');
assert.equal(nouveauAvecProtection.oeuvre.developpeur, 'Nouveau développeur local');
assert.equal(nouveauAvecProtection.statut, 'full');
assert.deepEqual(JSON.parse(JSON.stringify(nouveauAvecProtection.metadata_ui.fields)), {
  title: { value: 'Postal' },
});

const draftProtege = { metadataTouched: { title: true, cover: true }, metadataGeneration: 2 };
const planProtege = {
  oeuvre: { titre: 'Titre saisi', developpeur: '' },
  metadata_ui: { cover_data_url: 'data:image/png;base64,bWFudWVsbGU=', artwork: { type: 'cover' } },
};
contexte.appliquerPresentationMetadataCreation(draftProtege, planProtege, {
  fields: { title: 'Titre tardif', developer: 'Studio distant' },
  provenance: { title: { provider: 'steam' }, developer: { provider: 'steam' } },
  cover_data_url: 'data:image/png;base64,dGFyZGl2ZQ==',
  artwork: { type: 'cover', width: 600, height: 900 },
}, true);
assert.equal(planProtege.oeuvre.titre, 'Titre saisi');
assert.equal(planProtege.oeuvre.developpeur, 'Studio distant');
assert.equal(planProtege.metadata_ui.fields.title, undefined);
assert.equal(planProtege.metadata_ui.fields.developer, 'Studio distant');
assert.equal(planProtege.metadata_ui.cover_data_url, 'data:image/png;base64,bWFudWVsbGU=');
contexte.retirerChampMetadataAutomatique(planProtege, 'developer');
assert.equal(planProtege.metadata_ui.fields.developer, undefined);
assert.equal(planProtege.metadata_ui.provenance.developer, undefined);
const analyseSansAncienneSource = contexte.restaurerConfiguration({
  ...planPostal,
  sources: [{ ...installateurGog, id: 'nouvelle-source' }],
  composants: [{ nom: 'setup.exe', chemin: 'setup.exe', source_id: 'nouvelle-source', type: 'officiel', obligatoire: true, checked: true }],
}, contexte.instantaneConfiguration(ancienPlan));
assert.equal(analyseSansAncienneSource.composants.length, 1);
assert.equal(analyseSansAncienneSource.composants[0].checked, true);
assert.equal(analyseSansAncienneSource.composants[0].obligatoire, true);
contexte.state = { draft: { dossier: null, sources: [], plan: null, etape: 'choix' } };
const choixInitial = contexte.renderAdd();
assert.match(choixInitial, />Choisir un dossier</);
assert.match(choixInitial, />Choisir un installateur</);
assert.doesNotMatch(choixInitial, /Ajouter un autre élément/);

contexte.state.draft = { dossier: postal.path, sources: [{ kind: 'folder', path: postal.path }], plan: null, etape: 'choix' };
const choixMono = contexte.renderAdd();
assert.match(choixMono, /Élément choisi/);
assert.match(choixMono, /Analyser cet élément/);
assert.match(choixMono, /Ajouter un autre élément/);

contexte.state.draft = { dossier: postal.path, sources: [{ kind: 'folder', path: postal.path }], plan: planPostal, etape: 'resultat' };
const resultatMono = contexte.renderAdd();
assert.match(resultatMono, /Jeu reconnu/);
assert.match(resultatMono, /<b>Provenance<\/b>GOG/);
assert.doesNotMatch(resultatMono, /<b>Provenance<\/b>\/Volumes/);
assert.match(resultatMono, /Continuer la création/);

contexte.state.draft.etape = 'configuration';
const configuration = contexte.renderAdd();
const ordre = ['Identité', 'Contenu utilisé', 'Contenu détecté', 'Autonomie / Compatibilité', 'Composition']
  .map(libelle => configuration.indexOf(`<div class="section-label">${libelle}</div>`));
assert.ok(ordre.every(index => index >= 0));
assert.deepEqual([...ordre].sort((a, b) => a - b), ordre);
assert.match(configuration, /État documentaire du degré d’autonomie observé/);
assert.match(configuration, /ne garantissent pas le fonctionnement futur/);
assert.match(configuration, /data-enrich-metadata="create"/);
assert.match(interfaceComplete, /preparer_metadonnees_automatiques/);
assert.match(interfaceComplete, /draft\.plan !== plan \|\| draft\.metadataGeneration !== generation/);

contexte.state.draft = {
  dossier: postal.path,
  sources: [{ kind: 'folder', path: postal.path }, { kind: 'installer', path: installateurGog.path }],
  plan: { ...planPostal, sources: [postal, installateurGog] },
  etape: 'resultat',
};
const resultatMultiple = contexte.renderAdd();
assert.equal((resultatMultiple.match(/class="pp-block"/g) || []).length, 2);

const details = { open: false };
const resume = { parentElement: details };
contexte.rebrancherMenusDeroulants({ querySelectorAll: () => [resume] });
let comportementNatifBloque = false;
let propagationBloquee = false;
const retourOuverture = resume.onclick({
  preventDefault: () => { comportementNatifBloque = true; },
  stopPropagation: () => { propagationBloquee = true; },
});
assert.equal(comportementNatifBloque, true);
assert.equal(propagationBloquee, true);
assert.equal(retourOuverture, false);
assert.equal(details.open, true);
resume.onclick({ preventDefault: () => {}, stopPropagation: () => {} });
assert.equal(details.open, false);

for (const libelle of ['Identité', 'Contenu utilisé', 'Contenu détecté', 'Autonomie / Compatibilité', 'Composition']) {
  assert.match(interfaceComplete, new RegExp(`<div class="section-label">${libelle.replace('/', '\\/')}</div>`));
}
assert.match(interfaceComplete, /<summary>Informations détectées<\/summary>/);
assert.match(interfaceComplete, /class="create-progress"/);
for (const etape of ['Contenu', 'Reconnaissance', 'Composition']) {
  assert.match(interfaceComplete, new RegExp(etape));
}
assert.doesNotMatch(interfaceComplete, /Sources de données détectées/);
assert.match(interfaceComplete, /backAdd\.onclick = \(\) => \{ state\.draft\.etape = 'resultat'; go\('add'\); \};/);
assert.match(interfaceComplete, /backAddChoice\.onclick = \(\) => \{ state\.draft\.etape = 'choix'; go\('add'\); \};/);

console.log('Interface Créer : tests mono-source et multi-source réussis.');
