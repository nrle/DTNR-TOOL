'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const lire = chemin => fs.readFileSync(new URL(chemin, `file://${__filename}`), 'utf8');
const html = lire('../static/index.html');
const css = lire('../static/css/app.css');
const themesCss = lire('../static/css/themes.css');
const themesScript = lire('../static/js/components/themes.js');
const visualsScript = lire('../static/js/components/visuals.js');
const navigationScript = lire('../static/js/components/navigation.js');
const homeScript = lire('../static/js/views/home.js');

const contexte = { window: {} };
vm.createContext(contexte);
for (const script of [themesScript, visualsScript, navigationScript, homeScript]) vm.runInContext(script, contexte);
const Themes = contexte.window.DetenirThemes;
const Visuals = contexte.window.DetenirVisuals;
const Navigation = contexte.window.DetenirNavigation;
const Home = contexte.window.DetenirHomeView;

assert.deepEqual(Array.from(Themes.THEMES, theme => theme.id), ['sable', 'clair', 'sombre', 'symmetry']);
assert.equal(Themes.normalize('sombre'), 'sombre');
assert.equal(Themes.normalize('symmetry'), 'symmetry');
assert.equal(Themes.normalize('theme-futur'), 'sable');
const attributs = {};
assert.equal(Themes.apply('clair', { setAttribute: (nom, valeur) => { attributs[nom] = valeur; } }), 'clair');
assert.equal(attributs['data-theme'], 'clair');
assert.equal(Themes.choices('sombre').find(theme => theme.active).id, 'sombre');
assert.equal(Themes.choices('symmetry').find(theme => theme.active).label, 'Symmetry');

assert.match(Visuals.icon('library'), /<svg class="ui-icon"/);
assert.match(Visuals.icon('inconnu', { label: '<test>' }), /aria-label="&lt;test&gt;"/);
assert.match(Visuals.brand(), /Détenir<span class="dot">\.<\/span>/);
assert.match(Visuals.brand(), /Mes jeux m’appartiennent vraiment\./);
assert.match(Visuals.coverPlaceholder('Postal', { provenance: 'GOG' }), /game-cover-initial">P/);
assert.match(Visuals.cover('Postal', { src: 'data:image/png;base64,aGVsbG8=' }), /game-cover-artwork/);
assert.match(Visuals.cover('Postal', { src: 'data:image/png;base64,aGVsbG8=' }), /data-context-cover/);
assert.equal(typeof Visuals.applyContextualAccents, 'function');
assert.match(Visuals.cover('Postal', { src: 'https://example.org/cover.png' }), /game-cover-initial/);

let canvasCrees = 0;
const pixels = new Uint8ClampedArray(24 * 24 * 4);
for (let index = 0; index < pixels.length; index += 4) {
  pixels[index] = 180; pixels[index + 1] = 45; pixels[index + 2] = 80; pixels[index + 3] = 255;
}
contexte.window.document = {
  createElement: () => {
    canvasCrees += 1;
    return { getContext: () => ({ drawImage: () => {}, getImageData: () => ({ data: pixels }) }) };
  },
};
const proprietesAccent = {};
const targetAccent = { style: { setProperty: (nom, valeur) => { proprietesAccent[nom] = valeur; } } };
const wrapperCover = { classList: { add: () => {} } };
const imageAccent = source => ({
  dataset: {}, complete: true, naturalWidth: 600, currentSrc: source, src: source,
  closest: selector => selector === '.game-cover-artwork' ? wrapperCover : targetAccent,
});
Visuals.applyContextualAccents({ querySelectorAll: () => [imageAccent('data:image/png;base64,une-cover')] });
assert.match(proprietesAccent['--game-accent'], /^rgb\(/);
assert.match(proprietesAccent['--game-accent-rgb'], /^\d+, \d+, \d+$/);
Visuals.applyContextualAccents({ querySelectorAll: () => [imageAccent('data:image/png;base64,une-cover')] });
assert.equal(canvasCrees, 1, 'la même cover doit réutiliser son accent en cache');
Visuals.applyContextualAccents({ querySelectorAll: () => [imageAccent('data:image/png;base64,cover-modifiee')] });
assert.equal(canvasCrees, 2, 'une cover modifiée doit invalider la clé de cache');
assert.equal(Visuals.clearContextualAccentCache(), 2, 'le cache mémoire doit pouvoir être vidé explicitement');
Visuals.applyContextualAccents({ querySelectorAll: () => [imageAccent('data:image/png;base64,une-cover')] });
assert.equal(canvasCrees, 3, 'une cover doit être recalculée après vidage du cache mémoire');

const navigation = Navigation.render({ current: 'add' });
for (const destination of ['home', 'collection', 'create', 'analyse', 'parametres']) {
  assert.match(navigation, new RegExp(`data-nav="${destination}"`));
}
assert.match(navigation, /data-nav="create" aria-current="page"/);
assert.doesNotMatch(navigation, /data-nav="maintenance"|data-nav="console"/);

const accueilSain = Home.render({
  items: [{ id: 'postal', titre: 'Postal' }],
  health: { total: 1, sain: 1, altere: 0, erreur: 0, introuvable: 0, inaccessible: 0, non_audite: 0 },
  recoveries: [],
});
for (const contrat of ['data-tool="create"', 'data-tool="analyse"', 'data-tool="collection"', 'data-tool="health"', 'data-tool="materialiser"', 'data-tool="parametres"', 'data-tool="maintenance"', 'data-tool="console"']) {
  assert.match(accueilSain, new RegExp(contrat));
}
const ordreAccueil = ['Créer un exemplaire', 'Analyser un jeu', 'Bibliothèque', '>État<', '>Outils<']
  .map(libelle => accueilSain.indexOf(libelle));
assert.ok(ordreAccueil.every(index => index >= 0));
assert.deepEqual([...ordreAccueil].sort((a, b) => a - b), ordreAccueil);
assert.match(accueilSain, /1 exemplaire sain/);
assert.match(accueilSain, /Aucun problème détecté lors du dernier contrôle/);
assert.doesNotMatch(accueilSain, /Pages principales|tool-card/);

const accueilAttention = Home.render({
  items: [{ id: 'postal' }, { id: 'doom' }],
  health: { total: 2, sain: 1, altere: 1 },
});
assert.match(accueilAttention, /1 exemplaire demande votre attention/);
assert.match(accueilAttention, /state-attention/);

const accueilInconnu = Home.render({ items: [{ id: 'postal' }], health: null });
assert.match(accueilInconnu, /État à contrôler/);
assert.doesNotMatch(accueilInconnu, /exemplaire sain|Aucun problème détecté/);

for (const token of [
  '--bg', '--surface', '--surface-raised', '--text', '--text-secondary', '--text-muted',
  '--accent', '--success', '--warning', '--danger', '--border', '--radius-sm', '--radius-md',
  '--radius-lg', '--space-xs', '--space-sm', '--space-md', '--space-lg', '--space-xl',
]) {
  assert.match(themesCss, new RegExp(token.replace('--', '\\-\\-') + ':'));
}
for (const theme of ['sable', 'clair', 'sombre', 'symmetry']) assert.match(themesCss, new RegExp(`data-theme="${theme}"`));
for (const police of ['--font-ui', '--font-display', '--font-document', '--font-mono']) {
  assert.match(themesCss, new RegExp(police + ':'));
}
assert.match(themesCss, /Helvetica Neue/);
assert.match(themesCss, /Oswald/);
assert.match(themesCss, /Source Serif 4/);
assert.match(themesCss, /IBM Plex Mono/);
for (const fontFile of [
  'Inter-VariableFont_opsz,wght.ttf',
  'Oswald-VariableFont_wght.ttf',
  'SourceSerif4-VariableFont_opsz,wght.ttf',
  'IBMPlexMono-Regular.ttf',
]) {
  assert.match(themesCss, new RegExp(fontFile.replace(/[.]/g, '\\.')));
}
for (const classe of ['primary-btn', 'secondary-btn', 'ghost-btn', 'danger-btn', 'primary-action-card', 'compact-action', 'state-badge']) {
  assert.match(css, new RegExp(`\\.${classe}`));
}
assert.match(css, /Direction artistique V2/);
assert.match(css, /\.create-progress/);
assert.match(css, /\.game-card-reference/);
assert.match(css, /font-family: var\(--font-document\)/);
assert.match(css, /font-family: var\(--font-mono\)/);
assert.match(html, /href="css\/themes\.css"/);
assert.match(html, /src="js\/components\/themes\.js"/);
assert.match(css, /prefers-reduced-motion: reduce/);
assert.match(css, /@media \(max-width: 560px\)/);
assert.doesNotMatch(html, /fonts\.googleapis\.com|https:\/\/fonts/);
assert.match(css, /\.path-row input \{ flex: 1; min-width: 0; \}/);
assert.match(css, /\.third-party-status \{/);
assert.match(css, /\.secondary-btn:disabled,/);

for (const contratSymmetry of [
  'app-chrome', 'home-screen', 'primary-action-card', 'library-screen', 'game-card',
  'game-cover-placeholder', 'detail-hero', 'detail-key-facts', 'detail-data',
  'tool-panel', 'primary-btn', 'danger-btn', 'progress-track', 'metadata-dialog', 'toast',
]) {
  assert.match(themesCss, new RegExp(`data-theme="symmetry"\\] \\.${contratSymmetry}`));
}
assert.match(themesCss, /@supports \(\(\-webkit-backdrop-filter: blur\(1px\)\) or \(backdrop-filter: blur\(1px\)\)\)/);
assert.match(themesCss, /background-color: #181522/);
assert.match(themesCss, /--motion-fast: 180ms/);
assert.match(themesCss, /--motion-medium: 260ms/);
assert.match(themesCss, /@media \(prefers-reduced-motion: reduce\)/);
assert.match(themesCss, /--game-accent:/);
assert.match(themesCss, /symmetry-shimmer/);
assert.match(themesCss, /metadata-create-summary/);
assert.match(visualsScript, /contextualAccentCache/);
assert.match(visualsScript, /getImageData/);
assert.match(themesCss, /@media \(max-width: 560px\)/);
assert.match(themesCss, /theme-grid:has\(\[data-theme-choice="symmetry"\]\)/);
assert.match(themesCss, /theme-choice:nth-child\(even\)/);
assert.match(themesCss, /game-card-state \.ui-icon \{ display: none; \}/);
assert.match(themesCss, /data-theme="symmetry"\] \.health-grid \{ grid-template-columns: 1fr; \}/);
assert.doesNotMatch(themesCss, /data-theme="symmetry"\] \.game-card-state \{ display: none; \}/);
const debutSupports = themesCss.indexOf('@supports');
const finSupports = themesCss.indexOf('@media (max-width: 720px)', debutSupports);
const blocSupports = themesCss.slice(debutSupports, finSupports);
assert.doesNotMatch(blocSupports, /data-theme="symmetry"\] \.game-card,/);
assert.doesNotMatch(themesScript, /if\s*\([^)]*theme\s*={2,3}\s*['"]symmetry/);
assert.match(themesCss, /data-theme="symmetry"\] \.detail-main-actions \[data-detail-audit\]/);
assert.match(themesCss, /radial-gradient\(circle at 14% 40%, rgba\(var\(--game-accent-rgb\)/);
assert.match(themesCss, /@media \(max-width: 700px\)/);
assert.match(themesCss, /@media \(max-width: 500px\)/);
assert.doesNotMatch(themesCss, /data-theme="(?:sable|clair|sombre)"\] \.detail-hero[^\n]*game-accent/);

console.log('Design system V2 : typographies, accueil, navigation, quatre thèmes extensibles et états vérifiés.');
