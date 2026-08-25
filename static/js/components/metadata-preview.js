'use strict';

/* Panneau contextuel Metadata V1 : recherche, choix, preview et conflits. */
(function initialiserMetadataPreview(global) {
  const FIELD_LABELS = Object.freeze({
    title: 'Titre',
    developer: 'Développeur',
    publisher: 'Éditeur',
    release_date: 'Date de sortie',
    summary: 'Résumé',
    external_ids: 'Identifiants externes',
    genres: 'Genres',
    platforms: 'Plateformes',
  });

  function escape(value) {
    return String(value ?? '').replace(/[&<>"']/g, character => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    })[character]);
  }

  function fieldLabel(field) {
    return FIELD_LABELS[field] || field;
  }

  function formatValue(value) {
    if (Array.isArray(value)) return value.join(', ');
    if (value && typeof value === 'object') {
      return Object.entries(value).map(([key, item]) => `${key}: ${item}`).join(' · ');
    }
    return String(value ?? '');
  }

  function safeImage(value) {
    return /^data:image\/(?:jpeg|png|webp|gif);base64,[a-z0-9+/=]+$/i.test(String(value || ''));
  }

  function artworkRatio(item = {}) {
    const explicit = Number(item.aspect_ratio);
    if (Number.isFinite(explicit) && explicit > 0) return explicit;
    const width = Number(item.width);
    const height = Number(item.height);
    return Number.isFinite(width) && Number.isFinite(height) && width > 0 && height > 0
      ? width / height
      : null;
  }

  function coverScore(item) {
    const ratio = artworkRatio(item);
    const ideal = ratio !== null && ratio >= 0.55 && ratio <= 0.75;
    const sufficient = Number(item.width) >= 300 && Number(item.height) >= 450;
    return (ideal ? 0 : 100) + (sufficient ? 0 : 10) + (ratio === null ? 5 : Math.abs(ratio - (2 / 3)));
  }

  function artworkDetails(item) {
    const ratio = artworkRatio(item);
    const width = Number(item.width);
    const height = Number(item.height);
    return ratio !== null && width > 0 && height > 0
      ? ` · ${width}×${height} · ratio ${ratio.toFixed(2)}`
      : '';
  }

  function shell(content, title = 'Enrichir les informations', busy = false) {
    return `<div class="metadata-backdrop" data-metadata-backdrop>
      <section class="metadata-dialog" role="dialog" aria-modal="true" aria-labelledby="metadata-dialog-title" tabindex="-1" ${busy ? 'aria-busy="true"' : ''}>
        <header class="metadata-dialog-header">
          <div><div class="page-kicker">Metadata V1</div><h2 id="metadata-dialog-title">${escape(title)}</h2></div>
          ${busy ? '' : '<button type="button" class="icon-btn" data-metadata-close aria-label="Fermer">×</button>'}
        </header>
        ${content}
      </section>
    </div>`;
  }

  function renderMatches(panel) {
    const matches = panel.search?.matches || [];
    const errors = panel.search?.errors || [];
    const identity = panel.identity || {};
    const titreRecherche = panel.query || identity.oeuvre?.titre || identity.jeu?.titre || identity.titre || identity.title || '';
    const content = matches.length ? `<p class="metadata-intro">Choisis le jeu correspondant. Aucune donnée ne sera appliquée avant la prévisualisation.</p>
      <div class="metadata-match-list">${matches.map(match => `
        <button type="button" class="metadata-match" data-metadata-match="${escape(match.id)}">
          <strong>${escape(match.title || 'Titre non renseigné')}</strong>
          <span>${escape(match.provider)} · confiance ${escape(match.confidence || 'inconnue')}</span>
        </button>`).join('')}</div>` : `<div class="metadata-empty-state"><strong>Aucun résultat trouvé</strong><p>Modifie le titre recherché ou continue avec les informations locales.</p><div class="path-row"><input data-metadata-query value="${escape(titreRecherche)}" aria-label="Titre à rechercher"><button type="button" class="secondary-btn" data-metadata-retry>Modifier la recherche</button></div></div>`;
    const offline = errors.length ? '<div class="metadata-offline-note" role="status">Metadata en ligne indisponibles · les données locales et le cache restent utilisables.</div>' : '';
    const warnings = errors.length ? `<details class="metadata-provider-errors"><summary>Providers indisponibles (${errors.length})</summary>${errors.map(error => `<p>${escape(error.provider)} : ${escape(error.message)}</p>`).join('')}</details>` : '';
    const closeLabel = matches.length ? 'Annuler' : 'Continuer avec les informations locales';
    return shell(`${offline}${content}${warnings}<div class="metadata-dialog-actions"><button type="button" class="secondary-btn" data-metadata-close>${closeLabel}</button></div>`, matches.length ? 'Résultats trouvés' : 'Aucun résultat');
  }

  function renderPreview(panel) {
    const preview = panel.preview || {};
    const artwork = [...(preview.artwork || [])]
      .filter(item => item.type === 'cover' && (artworkRatio(item) === null || artworkRatio(item) < 1))
      .sort((first, second) => coverScore(first) - coverScore(second));
    const firstArtwork = artwork.find(item => safeImage(item.data_url)) || artwork[0];
    const firstRatio = artworkRatio(firstArtwork);
    const previewFit = firstRatio !== null && firstRatio >= 0.55 && firstRatio <= 0.75
      ? ' metadata-cover-portrait'
      : ' metadata-cover-contain';
    const cover = firstArtwork && safeImage(firstArtwork.data_url)
      ? `<img class="${previewFit.trim()}" src="${escape(firstArtwork.data_url)}" alt="Cover proposée pour ${escape(preview.title)}">`
      : '<div class="metadata-cover-empty">Aucune cover disponible</div>';
    const artworkOptions = artwork.map(item => `
      <label class="metadata-source-choice">
        <input type="radio" name="metadata-artwork" value="${escape(item.id)}" ${item.id === firstArtwork?.id ? 'checked' : ''}>
        <span>${escape(item.provider)}${artworkDetails(item)}</span>
      </label>`).join('');
    const rows = (preview.fields || []).map(row => {
      const defaultId = row.default_candidate_id || row.candidates?.[0]?.id || '';
      const enabled = Boolean(row.default_candidate_id);
      const local = row.local_value !== null && row.local_value !== undefined
        ? `<div class="metadata-local-value"><strong>Local — conservé par défaut</strong><span>${escape(formatValue(row.local_value))}</span></div>`
        : '';
      const choices = (row.candidates || []).map(candidate => `
        <label class="metadata-source-choice">
          <input type="radio" name="metadata-field-${escape(row.field)}" value="${escape(candidate.id)}" ${candidate.id === defaultId ? 'checked' : ''}>
          <span><strong>${escape(formatValue(candidate.value))}</strong><small>${escape(candidate.provider)} · confiance ${escape(candidate.confidence)}</small></span>
        </label>`).join('');
      return `<fieldset class="metadata-field ${row.conflict ? 'has-conflict' : ''}">
        <legend><label><input type="checkbox" data-metadata-enable="${escape(row.field)}" ${enabled ? 'checked' : ''}> ${escape(fieldLabel(row.field))}</label>${row.conflict ? '<span class="metadata-conflict">Conflit</span>' : ''}</legend>
        ${local}${choices}
      </fieldset>`;
    }).join('');
    return shell(`
      <p class="metadata-intro">Vérifie les informations. Une valeur locale existante reste conservée tant que sa case n’est pas cochée.</p>
      <div class="metadata-preview-layout">
        <aside class="metadata-cover-preview">${cover}${artworkOptions ? `<label class="metadata-cover-toggle"><input type="checkbox" data-metadata-artwork-enable checked> Utiliser cette cover</label>${artworkOptions}` : ''}</aside>
        <div class="metadata-fields">${rows || '<div class="empty">Aucune donnée descriptive disponible.</div>'}</div>
      </div>
      <div class="metadata-dialog-actions">
        <button type="button" class="primary-btn" data-metadata-apply>Appliquer la sélection</button>
        <button type="button" class="secondary-btn" data-metadata-close>Annuler</button>
      </div>`, `Prévisualisation — ${preview.title || 'jeu'}`);
  }

  function render(panel) {
    if (!panel) return '';
    if (panel.phase === 'searching') {
      return shell('<div class="metadata-loading">Recherche via les providers disponibles…</div>', 'Recherche de métadonnées', true);
    }
    if (panel.phase === 'previewing' || panel.phase === 'applying') {
      return shell(`<div class="metadata-loading">${panel.phase === 'applying' ? 'Application de la sélection…' : 'Préparation de la prévisualisation…'}</div>`, 'Enrichir les informations', true);
    }
    if (panel.phase === 'error') {
      return shell(`<div class="notice">${escape(panel.error || 'Enrichissement indisponible.')}</div><div class="metadata-dialog-actions"><button type="button" class="secondary-btn" data-metadata-close>Fermer</button></div>`);
    }
    if (panel.phase === 'preview') return renderPreview(panel);
    return renderMatches(panel);
  }

  function readSelection(root) {
    const fields = {};
    root.querySelectorAll('[data-metadata-enable]:checked').forEach(input => {
      const field = input.getAttribute('data-metadata-enable');
      const selected = root.querySelector(`input[name="metadata-field-${field}"]:checked`);
      if (selected) fields[field] = selected.value;
    });
    const artworkEnabled = root.querySelector('[data-metadata-artwork-enable]:checked');
    const artwork = artworkEnabled ? root.querySelector('input[name="metadata-artwork"]:checked') : null;
    return { fields, artwork: artwork ? artwork.value : null };
  }

  global.DetenirMetadataView = Object.freeze({
    FIELD_LABELS, fieldLabel, formatValue, render, readSelection, safeImage, artworkRatio, coverScore,
  });
})(window);
