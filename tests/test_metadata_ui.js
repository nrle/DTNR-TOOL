'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const lire = chemin => fs.readFileSync(new URL(chemin, `file://${__filename}`), 'utf8');
const html = lire('../static/index.html');
const apiScript = lire('../static/js/api.js');
const createScript = lire('../static/js/views/create.js');
const metadataScript = lire('../static/js/components/metadata-preview.js');
const visualsScript = lire('../static/js/components/visuals.js');
const css = lire('../static/css/app.css');
const mainScript = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].at(-1)?.[1] || '';

assert.doesNotThrow(() => new vm.Script(metadataScript));
assert.doesNotThrow(() => new vm.Script(mainScript));
const contexte = { window: {} };
vm.createContext(contexte);
vm.runInContext(metadataScript, contexte);
vm.runInContext(visualsScript, contexte);
const MetadataView = contexte.window.DetenirMetadataView;
const Visuals = contexte.window.DetenirVisuals;

const searchPanel = MetadataView.render({
  phase: 'matches',
  search: {
    matches: [
      { id: 'postal', title: 'POSTAL', provider: 'steam', confidence: 'high' },
      { id: 'postal-2', title: 'Postal 2', provider: 'pcgamingwiki', confidence: 'medium' },
    ],
    errors: [{ provider: 'example', message: 'hors ligne' }],
  },
});
assert.match(searchPanel, /role="dialog"/);
assert.match(searchPanel, /data-metadata-match="postal"/);
assert.match(searchPanel, /data-metadata-match="postal-2"/);
assert.match(searchPanel, /Providers indisponibles/);
assert.match(searchPanel, /metadata-offline-note/);
assert.doesNotMatch(searchPanel, /data-metadata-apply/);

const emptyPanel = MetadataView.render({
  phase: 'matches',
  query: 'Jeu introuvable',
  search: { matches: [], errors: [] },
});
assert.match(emptyPanel, /Aucun résultat trouvé/);
assert.match(emptyPanel, /data-metadata-query/);
assert.match(emptyPanel, /data-metadata-retry/);
assert.match(emptyPanel, /Continuer avec les informations locales/);
assert.doesNotMatch(emptyPanel, /metadata-offline-note/);

const previewPanel = MetadataView.render({
  phase: 'preview',
  preview: {
    title: 'POSTAL',
    artwork: [
      {
        id: 'banner-steam', type: 'cover', provider: 'steam', width: 460, height: 215,
        data_url: 'data:image/png;base64,YmFubmVy',
      },
      {
        id: 'cover-steam', type: 'cover', provider: 'steam', width: 600, height: 900,
        aspect_ratio: 0.666667, data_url: 'data:image/png;base64,aGVsbG8=',
      },
    ],
    fields: [
      {
        field: 'title', local_value: 'POSTAL Classic And Uncut', local_priority: true,
        conflict: true, default_candidate_id: null,
        candidates: [{ id: 'title-steam', value: 'POSTAL', provider: 'steam', confidence: 'high' }],
      },
      {
        field: 'publisher', local_value: null, local_priority: false,
        conflict: false, default_candidate_id: 'publisher-steam',
        candidates: [{ id: 'publisher-steam', value: 'Ripcord Games', provider: 'steam', confidence: 'medium' }],
      },
    ],
  },
});
assert.match(previewPanel, /Prévisualisation — POSTAL/);
assert.match(previewPanel, /Local — conservé par défaut/);
assert.match(previewPanel, /metadata-conflict">Conflit/);
assert.match(previewPanel, /data-metadata-enable="title" >/);
assert.match(previewPanel, /data-metadata-enable="publisher" checked/);
assert.match(previewPanel, /data-metadata-artwork-enable checked/);
assert.match(previewPanel, /data-metadata-apply/);
assert.match(previewPanel, /data-metadata-close/);
assert.match(previewPanel, /src="data:image\/png;base64,aGVsbG8="/);
assert.match(previewPanel, /metadata-cover-portrait/);
assert.match(previewPanel, /600×900 · ratio 0\.67/);
assert.doesNotMatch(previewPanel, /banner-steam/);

const enabled = [{ getAttribute: () => 'publisher' }];
const root = {
  querySelectorAll: selector => selector === '[data-metadata-enable]:checked' ? enabled : [],
  querySelector: selector => {
    if (selector === 'input[name="metadata-field-publisher"]:checked') return { value: 'publisher-steam' };
    if (selector === '[data-metadata-artwork-enable]:checked') return { checked: true };
    if (selector === 'input[name="metadata-artwork"]:checked') return { value: 'cover-steam' };
    return null;
  },
};
assert.deepEqual(JSON.parse(JSON.stringify(MetadataView.readSelection(root))), {
  fields: { publisher: 'publisher-steam' }, artwork: 'cover-steam',
});

const cover = Visuals.cover('POSTAL', { src: 'data:image/jpeg;base64,aGVsbG8=', provenance: 'GOG' });
assert.match(cover, /game-cover-artwork/);
assert.match(cover, /is-safe-contain/);
assert.match(cover, /alt="Cover de POSTAL"/);
const portraitCover = Visuals.cover('POSTAL', {
  src: 'data:image/jpeg;base64,aGVsbG8=', type: 'cover', width: 600, height: 900,
});
assert.match(portraitCover, /is-portrait-cover/);
const horizontalCover = Visuals.cover('POSTAL', {
  src: 'data:image/jpeg;base64,aGVsbG8=', type: 'cover', width: 460, height: 215,
});
assert.match(horizontalCover, /game-cover-initial/);
assert.doesNotMatch(horizontalCover, /game-cover-artwork/);
assert.match(Visuals.cover('POSTAL', { src: 'https://unsafe.example/cover.jpg' }), /game-cover-initial/);
assert.match(Visuals.coverPlaceholder('POSTAL'), /game-cover-initial/);

assert.match(html, /src="js\/components\/metadata-preview\.js"/);
assert.match(apiScript, /rechercher_metadonnees/);
assert.match(apiScript, /previsualiser_metadonnees/);
assert.match(apiScript, /appliquer_metadonnees/);
assert.equal((mainScript.match(/Enrichir les informations/g) || []).length >= 2, true);
assert.match(mainScript, /data-enrich-metadata="analyse"/);
assert.match(mainScript, /data-enrich-metadata="detail"/);
assert.match(mainScript, /DetenirVisuals\.cover\(displayTitle/);
assert.match(mainScript, /metadataCoverOptions/);
assert.match(mainScript, /DetenirMetadataView\.readSelection/);
assert.match(metadataScript, /local_priority|conflict/);
assert.match(mainScript, /e\.key === 'Tab' && state\.metadataPanel/);
assert.match(createScript, /metadata_ui: plan\.metadata_ui/);
assert.match(createScript, /restaurerConfiguration\(plan, configuration, draft\.metadataTouched\)/);
assert.match(css, /\.metadata-backdrop/);
assert.match(css, /\.metadata-preview-layout/);
assert.match(css, /\.game-cover-artwork img/);
assert.match(css, /\.game-cover-artwork\.is-portrait-cover img[^}]*object-fit: cover/);
assert.match(css, /\.metadata-cover-preview > img\.metadata-cover-portrait[^}]*object-fit: cover/);

console.log('Metadata UI : recherche, candidats, preview, conflits, application et covers vérifiés.');
