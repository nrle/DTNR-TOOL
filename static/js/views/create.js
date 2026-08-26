'use strict';

/* Vue Créer : sélection des contenus, provenance et composition. */

function traduireCreation(key, fallback, variables = {}) {
  const value = window.DetenirI18n?.t(key, variables);
  if (value && value !== key) return value;
  return String(fallback).replace(/\{([a-zA-Z0-9_]+)\}/g, (match, name) => (
    Object.prototype.hasOwnProperty.call(variables, name) ? String(variables[name]) : match
  ));
}

function suiviMetadataCreation(draft) {
  if (!draft.metadataTouched || typeof draft.metadataTouched !== 'object') draft.metadataTouched = {};
  if (!Number.isInteger(draft.metadataGeneration)) draft.metadataGeneration = 0;
  return draft.metadataTouched;
}

function marquerMetadataCreation(draft, field) {
  suiviMetadataCreation(draft)[field] = true;
}

function retirerChampMetadataAutomatique(plan, field) {
  if (!plan.metadata_ui) return;
  if (plan.metadata_ui.fields) delete plan.metadata_ui.fields[field];
  if (plan.metadata_ui.provenance) delete plan.metadata_ui.provenance[field];
}

function appliquerPresentationMetadataCreation(draft, plan, presentation, automatique = true) {
  if (!presentation || typeof presentation !== 'object') return;
  const touched = suiviMetadataCreation(draft);
  const ancienne = plan.metadata_ui && typeof plan.metadata_ui === 'object' ? plan.metadata_ui : {};
  const fields = { ...(ancienne.fields || {}) };
  const provenance = { ...(ancienne.provenance || {}) };
  Object.entries(presentation.fields || {}).forEach(([field, value]) => {
    if (automatique && touched[field]) return;
    fields[field] = value;
    if (presentation.provenance?.[field]) provenance[field] = presentation.provenance[field];
    if (field === 'title' && !touched.title) plan.oeuvre.titre = value;
    if (field === 'developer' && !touched.developer) plan.oeuvre.developpeur = value;
    if (field === 'publisher' && !plan.oeuvre.developpeur && !touched.developer) plan.oeuvre.developpeur = value;
  });
  plan.metadata_ui = { ...ancienne, ...presentation, fields, provenance };
  if (automatique && touched.cover) {
    plan.metadata_ui.artwork = ancienne.artwork;
    plan.metadata_ui.cover_data_url = ancienne.cover_data_url;
  }
}

async function tenterPrefillMetadataCreation(api, draft, plan) {
  suiviMetadataCreation(draft);
  const generation = ++draft.metadataGeneration;
  plan.metadata_automatic = { status: 'loading' };
  if (state.view === 'add') render();
  try {
    if (!api.preparer_metadonnees_automatiques) throw new Error('API Metadata automatique indisponible');
    const resultat = await api.preparer_metadonnees_automatiques(plan);
    if (draft.plan !== plan || draft.metadataGeneration !== generation) return false;
    if (resultat?.presentation) appliquerPresentationMetadataCreation(draft, plan, resultat.presentation, true);
    plan.metadata_automatic = {
      status: resultat?.status || 'unavailable',
      source: resultat?.source,
      from_cache: !!resultat?.from_cache,
      matches: resultat?.matches || [],
      errors: resultat?.errors || [],
    };
  } catch (error) {
    if (draft.plan !== plan || draft.metadataGeneration !== generation) return false;
    plan.metadata_automatic = { status: 'unavailable', errors: [{ message: String(error) }] };
  }
  if (state.view === 'add') render();
  return true;
}

function renduMetadataCreation(plan) {
  const metadata = plan.metadata_ui || {};
  const etat = plan.metadata_automatic || {};
  const cover = metadata.cover_data_url
    ? DetenirVisuals.cover(plan.oeuvre?.titre, {
        src: metadata.cover_data_url,
        type: metadata.artwork?.type,
        width: metadata.artwork?.width,
        height: metadata.artwork?.height,
        aspectRatio: metadata.artwork?.aspect_ratio,
      })
    : '';
  const metadataHorsLigne = Array.isArray(etat.errors) && etat.errors.length > 0;
  const message = etat.status === 'loading'
    ? traduireCreation('create.metadata_search', 'Recherche discrète dans Metadata V1…')
    : etat.status === 'ambiguous'
      ? traduireCreation('create.metadata_candidates', `${etat.matches?.length || 0} candidats possibles — aucun choix automatique.`, { count: etat.matches?.length || 0 })
      : etat.status === 'unavailable' && metadataHorsLigne
        ? traduireCreation('create.metadata_offline', 'Metadata en ligne indisponibles — les informations locales sont conservées.')
        : etat.status === 'unavailable'
          ? traduireCreation('create.metadata_none', 'Aucun résultat Metadata — continue avec les informations locales.')
        : metadata.automatic
          ? traduireCreation(etat.from_cache ? 'create.metadata_prefilled_cache' : 'create.metadata_prefilled', `Prérempli depuis ${etat.from_cache ? 'le cache Metadata' : 'Metadata V1'}.`)
          : traduireCreation('create.metadata_local', 'Les informations locales restent prioritaires.');
  return `<div class="metadata-create-summary ${etat.status === 'loading' ? 'is-loading' : ''}">
    ${cover}
    <div><div class="screen-sub">${esc(message)}</div>
      <div class="button-row" style="margin-top:8px;">
        <button type="button" class="secondary-btn" data-enrich-metadata="create">${etat.status === 'ambiguous' ? traduireCreation('create.choose_candidate', 'Choisir un candidat') : traduireCreation('create.modify_information', 'Modifier les informations')}</button>
        ${metadata.cover_data_url ? `<button type="button" class="ghost-btn" data-create-cover-remove>${traduireCreation('create.remove_cover', 'Retirer la cover')}</button>` : ''}
      </div>
    </div>
  </div>`;
}

function construireGroupesHTML(composants) {
  return COMP_GROUPS.map(groupe => {
    const elements = composants
      .map((composant, index) => ({ composant, index }))
      .filter(({ composant }) => composant.type === groupe.key);

    if (!elements.length) return '';

    const lignes = elements.map(({ composant, index }) => `
      <div class="comp-row" data-comp-row data-comp-name="${esc(composant.nom || '')}">
        <input type="checkbox" data-comp="${index}" class="comp-check" ${composant.checked ? 'checked' : ''}/>
        <span class="nom" data-i18n-ignore>${esc(composant.nom)}${composant.source_name ? `<small> — ${esc(traduireCreation('common.item', 'Élément'))} : ${esc(composant.source_name)}</small>` : ''}</span>
        <button type="button" class="oblig-toggle ${composant.obligatoire ? 'on' : ''}" data-oblig="${index}">
          ${composant.obligatoire ? 'Obligatoire' : 'Optionnel'}
        </button>
      </div>`).join('');
    const compte = elements.length;
    const libelleCompte = traduireCreation(compte === 1 ? 'count.file.one' : 'count.file.many', `${compte} fichier${compte > 1 ? 's' : ''}`, { count: compte });

    return `
      <details class="comp-group" data-comp-group ${compte <= 8 ? 'open' : ''}>
        <summary>
          <span class="comp-group-title">${esc(window.DetenirI18n?.t(groupe.labelKey) || groupe.label)}</span>
          <span class="comp-group-count">${libelleCompte}</span>
        </summary>
        <div class="comp-group-content">${lignes}</div>
      </details>`;
  }).join('');
}

function sourcesDuBrouillon(draft) {
  if (Array.isArray(draft?.sources)) return draft.sources;
  return draft?.dossier ? [{ kind: 'folder', path: draft.dossier }] : [];
}

function libelleTypeSource(source) {
  const type = source.source_type || source.type || source.kind;
  const valeurs = {
    folder: ['source.installation', 'Installation locale'], local_installation: ['source.installation', 'Installation locale'], installed_game: ['source.installation', 'Installation locale'],
    installer: ['source.installer', 'Installateur'], offline_installer: ['source.installer', 'Installateur'],
    probable_gog_installer: ['source.installer', 'Installateur'], local_installer: ['source.installer', 'Installateur'],
    manual: ['source.document', 'Document'], manual_file: ['source.document', 'Document'], unknown_executable: ['source.extra_file', 'Fichier complémentaire'],
  };
  const [key, fallback] = valeurs[type] || ['source.local_item', 'Élément local'];
  return window.DetenirI18n?.t(key) || fallback;
}

function libelleProvenanceSource(source) {
  const type = source.source_type || source.type || source.kind;
  const detection = source.detected_by || source.methode;
  if (type === 'manual' || type === 'manual_file' || detection === 'manual_add') return window.DetenirI18n?.t('source.manual') || 'Ajout manuel';
  const plateforme = String(source.platform || source.plateforme || '').trim().toLowerCase();
  return ({ gog: 'GOG', steam: 'Steam', epic: 'Epic' })[plateforme] || window.DetenirI18n?.t('source.unknown') || 'Inconnue';
}

function libelleConfianceSource(source) {
  const confiance = String(source.confidence || source.confiance || '').trim().toLowerCase();
  const valeur = ({
    high: ['confidence.high', 'élevée'], medium: ['confidence.medium', 'moyenne'],
    low: ['confidence.low', 'faible'], unknown: ['confidence.unknown', 'inconnue'],
    manual: ['confidence.manual', 'manuelle'],
  })[confiance];
  if (valeur) return window.DetenirI18n?.t(valeur[0]) || valeur[1];
  return confiance || window.DetenirI18n?.t('confidence.unknown') || 'inconnue';
}

function nomSource(source) {
  const chemin = source.path || source.chemin || '';
  return source.name || chemin.split(/[\\/]/).filter(Boolean).pop() || libelleTypeSource(source);
}

function renduSourcesExemplaire(sources, supprimer = false) {
  if (!sources.length) return `<div class="empty">${traduireCreation('create.no_source', 'Aucun élément ajouté.')}</div>`;
  const plusieursElements = sources.length > 1;
  return sources.map((source, index) => {
    const detections = source.detections || source.detection || {};
    const meta = source.donnees_locales?.metadonnees || detections.donnees_locales?.metadonnees || {};
    const provenance = libelleProvenanceSource(source);
    const confiance = libelleConfianceSource(source);
    const preuveBrute = source.evidence || detections.evidence || [];
    const preuve = Array.isArray(preuveBrute) ? preuveBrute : [preuveBrute];
    const detectedBy = source.detected_by || source.methode || detections.detected_by || detections.methode;
    const productId = meta.product_id || source.product_id;
    const sourceId = source.source_id || source.id;
    return `<div class="pp-block">
      <div class="k">${plusieursElements ? `${index + 1}. ${esc(libelleTypeSource(source))}` : esc(libelleTypeSource(source) === 'Installation locale' ? 'Installation principale' : 'Élément principal')}</div>
      <div class="v">${esc(nomSource(source))}</div>
      <div class="screen-sub" style="margin-top:8px;"><strong>${esc(traduireCreation('common.provenance', 'Provenance'))}</strong><br>${esc(traduireCreation('metadata.provider_confidence', '{provider} — confiance {confidence}', { provider: provenance, confidence: confiance }))}</div>
      <div class="screen-sub" style="margin-top:8px;"><strong>${esc(traduireCreation('common.type', 'Type'))}</strong><br><span data-i18n-ignore>${esc(libelleTypeSource(source))}</span></div>
      <div class="screen-sub" style="margin-top:8px;"><strong>${esc(traduireCreation('common.location', 'Emplacement'))}</strong><br><span class="path-text" data-i18n-ignore>${esc(source.path || source.chemin || traduireCreation('common.not_provided', 'Non renseigné'))}</span></div>
      ${(sourceId || productId || detectedBy || preuve.length) ? `<details class="source-technical-details">
        <summary>Détails techniques</summary>
        ${sourceId ? `<div class="screen-sub"><code>source_id</code> : ${esc(sourceId)}</div>` : ''}
        ${productId ? `<div class="screen-sub"><code>product_id</code> : ${esc(productId)}</div>` : ''}
        ${source.confidence || source.confiance ? `<div class="screen-sub"><code>confidence</code> : ${esc(source.confidence || source.confiance)}</div>` : ''}
        ${detectedBy ? `<div class="screen-sub"><code>detected_by</code> : ${esc(detectedBy)}</div>` : ''}
        ${preuve.length ? `<div class="screen-sub"><code>evidence</code> : ${esc(preuve.join(', '))}</div>` : ''}
        ${(detectedBy || preuve.length) ? `<div class="screen-sub" style="margin-top:6px;"><strong>${esc(traduireCreation('create.detected_thanks', 'Détecté grâce à'))}</strong><span data-i18n-ignore>${detectedBy ? `<br>• ${esc(detectedBy)}` : ''}${preuve.map(item => `<br>• ${esc(item)}`).join('')}</span></div>` : ''}
      </details>` : ''}
      ${supprimer ? `<button type="button" class="btn-small" data-remove-source="${index}" style="margin-top:8px;">Retirer cet élément</button>` : ''}
    </div>`;
  }).join('');
}

function renduAjoutSource() {
  return `<details class="add-source-details">
    <summary>Ajouter un autre élément</summary>
    <div class="button-row" style="margin-top:12px;">
      <button type="button" class="secondary-btn" data-add-source="folder">Ajouter une installation</button>
      <button type="button" class="secondary-btn" data-add-source="installer">Ajouter un installateur</button>
      <button type="button" class="secondary-btn" data-add-source="manual">Ajouter un document</button>
    </div>
  </details>`;
}

function provenancePrincipale(plan) {
  const sources = (plan?.sources && plan.sources.length) ? plan.sources : (plan?.sources_donnees || []);
  if (!sources.length) return { provenance: 'Inconnue', confiance: 'inconnue', type: 'Élément local' };
  const principale = sources[0];
  return {
    provenance: libelleProvenanceSource(principale),
    confiance: libelleConfianceSource(principale),
    type: libelleTypeSource(principale),
  };
}

function renduElementsChoisis(sources) {
  if (!sources.length) return '';
  const plusieursElements = sources.length > 1;
  return sources.map((source, index) => `<div class="pp-block">
    <div class="k">${plusieursElements ? `${index + 1}. ${esc(libelleTypeSource(source))}` : 'Élément choisi'}</div>
    <div class="v">${esc(nomSource(source))}</div>
    <div class="screen-sub" style="margin-top:8px;"><strong>${esc(traduireCreation('common.type', 'Type'))}</strong><br><span data-i18n-ignore>${esc(libelleTypeSource(source))}</span></div>
    <div class="screen-sub" style="margin-top:8px;"><strong>${esc(traduireCreation('common.location', 'Emplacement'))}</strong><br><span class="path-text" data-i18n-ignore>${esc(source.path || source.chemin || traduireCreation('common.not_provided', 'Non renseigné'))}</span></div>
    <button type="button" class="btn-small" data-remove-source="${index}" style="margin-top:8px;">Retirer cet élément</button>
  </div>`).join('');
}

function resumeContenuDetecte(plan) {
  const composants = plan?.composants || [];
  const categories = COMP_GROUPS
    .map(groupe => [window.DetenirI18n?.t(groupe.labelKey) || groupe.label, composants.filter(composant => composant.type === groupe.key).length])
    .filter(([, nombre]) => nombre > 0);
  return `<div class="screen-sub">${esc(traduireCreation(composants.length === 1 ? 'count.file_detected.one' : 'count.file_detected.many', `${composants.length} fichier(s) détecté(s).`, { count: composants.length }))}</div>
    ${categories.length ? `<div class="screen-sub" style="margin-top:6px;">${categories.map(([nom, nombre]) => `${esc(nom)} : ${nombre}`).join(' · ')}</div>` : ''}`;
}

function rebrancherMenusDeroulants(racine = document) {
  racine.querySelectorAll('details > summary').forEach(resume => {
    resume.onclick = evenement => {
      evenement.preventDefault();
      evenement.stopPropagation();
      const details = resume.parentElement;
      const ouvrir = !details.open;
      details.open = ouvrir;
      // WKWebView rebascule parfois <details> après le gestionnaire malgré
      // preventDefault(). Réaffirmer l'état au tour suivant garde le contrôle
      // utilisable sans modifier son comportement dans les autres moteurs.
      setTimeout(() => { details.open = ouvrir; }, 0);
      return false;
    };
  });
}

function rebrancherEvenementsComposants(plan) {
  const mettreAJourCompteur = () => {
    const compteur = document.getElementById('comp-selection-count');
    if (!compteur) return;
    const selectionnes = plan.composants.filter(composant => composant.checked !== false).length;
    compteur.textContent = traduireCreation('create.included', `${selectionnes} / ${plan.composants.length} inclus`, { selected: selectionnes, total: plan.composants.length });
  };

  document.querySelectorAll('.comp-check').forEach(element => {
    element.onchange = event => {
      const index = Number(event.currentTarget.getAttribute('data-comp'));
      plan.composants[index].checked = event.currentTarget.checked;
      mettreAJourCompteur();
    };
  });

  document.querySelectorAll('[data-oblig]').forEach(element => {
    element.onclick = () => {
      const index = Number(element.getAttribute('data-oblig'));
      plan.composants[index].obligatoire = !plan.composants[index].obligatoire;
      element.classList.toggle('on', plan.composants[index].obligatoire);
      element.textContent = plan.composants[index].obligatoire
        ? traduireCreation('create.required', 'Obligatoire')
        : traduireCreation('create.optional', 'Optionnel');
    };
  });

  const definirSelection = selectionne => {
    plan.composants.forEach(composant => { composant.checked = selectionne; });
    document.querySelectorAll('.comp-check').forEach(element => { element.checked = selectionne; });
    mettreAJourCompteur();
  };
  const toutInclure = document.getElementById('btn-comp-include-all');
  if (toutInclure) toutInclure.onclick = () => definirSelection(true);
  const toutExclure = document.getElementById('btn-comp-exclude-all');
  if (toutExclure) toutExclure.onclick = () => definirSelection(false);

  const recherche = document.getElementById('f-comp-search');
  if (!recherche) return;

  const normaliser = texte => String(texte || '').toLocaleLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  const filtrer = () => {
    const terme = normaliser(recherche.value.trim());
    document.querySelectorAll('[data-comp-group]').forEach(groupe => {
      const lignes = [...groupe.querySelectorAll('[data-comp-row]')];
      const correspondances = lignes.filter(ligne => normaliser(ligne.dataset.compName || '').includes(terme));
      lignes.forEach(ligne => { ligne.hidden = terme !== '' && !correspondances.includes(ligne); });

      if (terme) {
        if (!('openBeforeSearch' in groupe.dataset)) {
          groupe.dataset.openBeforeSearch = String(groupe.open);
        }
        groupe.hidden = correspondances.length === 0;
        groupe.open = correspondances.length > 0;
      } else {
        groupe.hidden = false;
        if ('openBeforeSearch' in groupe.dataset) {
          groupe.open = groupe.dataset.openBeforeSearch === 'true';
          delete groupe.dataset.openBeforeSearch;
        }
      }
    });
  };
  recherche.oninput = filtrer;
}

function renduEtapesCreation(active) {
  const etapes = [
    ['contenu', '01', 'Contenu'],
    ['reconnaissance', '02', 'Reconnaissance'],
    ['composition', '03', 'Composition'],
  ];
  return `<ol class="create-progress" aria-label="Étapes de création">${etapes.map(([id, numero, label]) => `
    <li class="${id === active ? 'active' : ''}" ${id === active ? 'aria-current="step"' : ''}><span>${numero}</span>${label}</li>`).join('')}</ol>`;
}

function cheminSourceNormalise(source) {
  return String(source?.path || source?.chemin || '').replace(/\\/g, '/').replace(/\/$/, '');
}

function instantaneConfiguration(plan) {
  const cheminsSources = new Map((plan.sources || []).map(source => [source.id || source.source_id, cheminSourceNormalise(source)]));
  const composants = new Map();
  (plan.composants || []).forEach(composant => {
    const source = cheminsSources.get(composant.source_id) || composant.source_name || '';
    const chemin = String(composant.chemin || composant.path || composant.nom || '').replace(/\\/g, '/');
    if (source && chemin) composants.set(`${source}|${chemin}`, {
      checked: composant.checked !== false,
      obligatoire: !!composant.obligatoire,
      type: composant.type,
    });
  });
  return {
    oeuvre: { ...(plan.oeuvre || {}) },
    statut: plan.statut,
    support_materialisation: plan.support_materialisation,
    metadata_ui: plan.metadata_ui,
    documentation: plan.documentation,
    composants,
  };
}

function restaurerConfiguration(plan, instantane, touched = null) {
  if (!instantane) return plan;
  if (touched && typeof touched === 'object') {
    plan.oeuvre = { ...(plan.oeuvre || {}) };
    if (touched.title) plan.oeuvre.titre = instantane.oeuvre?.titre;
    if (touched.developer) plan.oeuvre.developpeur = instantane.oeuvre?.developpeur;
    if (touched.status && instantane.statut) plan.statut = instantane.statut;
    const ancienneMetadata = instantane.metadata_ui || {};
    const fields = Object.fromEntries(Object.entries(ancienneMetadata.fields || {}).filter(([field]) => touched[field]));
    const provenance = Object.fromEntries(Object.entries(ancienneMetadata.provenance || {}).filter(([field]) => touched[field]));
    if (Object.keys(fields).length || touched.cover) {
      plan.metadata_ui = { fields, provenance };
      if (touched.cover && ancienneMetadata.cover_data_url) {
        plan.metadata_ui.cover_data_url = ancienneMetadata.cover_data_url;
        plan.metadata_ui.artwork = ancienneMetadata.artwork;
      }
    }
  } else {
    plan.oeuvre = { ...(plan.oeuvre || {}), ...(instantane.oeuvre || {}) };
    if (instantane.statut) plan.statut = instantane.statut;
    if (instantane.metadata_ui !== undefined) plan.metadata_ui = instantane.metadata_ui;
  }
  for (const cle of ['support_materialisation', 'documentation']) {
    if (instantane[cle] !== undefined) plan[cle] = instantane[cle];
  }
  const cheminsSources = new Map((plan.sources || []).map(source => [source.id || source.source_id, cheminSourceNormalise(source)]));
  (plan.composants || []).forEach(composant => {
    const source = cheminsSources.get(composant.source_id) || composant.source_name || '';
    const chemin = String(composant.chemin || composant.path || composant.nom || '').replace(/\\/g, '/');
    const choix = source && chemin ? instantane.composants.get(`${source}|${chemin}`) : null;
    if (!choix) return;
    composant.checked = choix.checked;
    composant.obligatoire = choix.obligatoire;
    composant.type = choix.type;
  });
  return plan;
}

function renderAdd() {
  const d = state.draft || {};
  const sourcesBrouillon = sourcesDuBrouillon(d);
  const contenuChoisi = sourcesBrouillon.length > 0;
  const etape = d.etape || (d.plan ? 'configuration' : 'choix');

  if (etape === 'choix' || !d.plan) {
    const plusieursElements = sourcesBrouillon.length > 1;
    return `
      <div class="screen create-screen">
        <button type="button" class="back" id="btn-back-collection">← Bibliothèque</button>
        ${renduEtapesCreation('contenu')}
        <h2 class="screen-title">Créer un exemplaire</h2>
        <div class="screen-sub">Choisis le contenu que tu souhaites préserver.</div>
        ${contenuChoisi ? `<div class="section-label">${plusieursElements ? 'Contenu utilisé' : 'Élément choisi'}</div>${renduElementsChoisis(sourcesBrouillon)}${renduAjoutSource()}` : `
          <button type="button" class="secondary-btn" data-add-source="folder">Choisir un dossier</button>
          <button type="button" class="secondary-btn" data-add-source="installer">Choisir un installateur</button>`}
        <button type="button" class="primary-btn" id="btn-analyser" ${contenuChoisi ? '' : 'disabled'}>${traduireCreation(plusieursElements ? 'create.analyse_many' : 'create.analyse_one', `Analyser ${plusieursElements ? 'ces éléments' : 'cet élément'}`)}</button>
      </div>
    `;
  }

  const plan = d.plan;
  const moteurLocalConnecte = !!(window.pywebview && window.pywebview.api);
  const groups = construireGroupesHTML(plan.composants);
  const selectionnes = plan.composants.filter(composant => composant.checked !== false).length;
  const sourcesDonnees = plan.sources_donnees || [];
  const sourcesComposition = (plan.sources && plan.sources.length) ? plan.sources : sourcesBrouillon;
  const provenance = provenancePrincipale(plan);
  const sourcesHTML = sourcesDonnees.map((source, index) => {
    const enrichissement = source.enrichissement;
    const donneesLocales = source.donnees_locales;
    const metaDistante = enrichissement && enrichissement.metadonnees;
    const metaLocale = donneesLocales && donneesLocales.metadonnees;
    const meta = metaDistante || metaLocale;
    const languesLocales = metaLocale
      ? (Array.isArray(metaLocale.langues) ? metaLocale.langues.join(', ') : (metaLocale.langues || metaLocale.langue || ''))
      : '';
    const lancementPrincipal = metaLocale && Array.isArray(metaLocale.lancement)
      ? metaLocale.lancement.find(tache => tache.isPrimary) || metaLocale.lancement[0]
      : null;
    const empreinte = donneesLocales && donneesLocales.empreinte_sha256;
    const libellePlateforme = (source.plateforme || '').toUpperCase();
    const detailsLocaux = metaLocale ? `
      <div class="screen-sub" style="margin-top:8px;">
        ${metaLocale.type_produit ? `<div><span class="ui-label">${esc(traduireCreation('common.type', 'Type'))} :</span> <span data-i18n-ignore>${esc(metaLocale.type_produit)}</span></div>` : ''}
        ${metaLocale.version !== undefined ? `<div>Version : ${esc(metaLocale.version)}</div>` : ''}
        ${languesLocales ? `<div><span class="ui-label">${esc(traduireCreation('metadata.languages_label', 'Langue(s)'))} :</span> <span data-i18n-ignore>${esc(languesLocales)}</span></div>` : ''}
        ${lancementPrincipal && lancementPrincipal.path ? `<div><span class="ui-label">${esc(traduireCreation('metadata.executable_label', 'Exécutable'))} :</span> <span class="path-text" data-i18n-ignore>${esc(lancementPrincipal.path)}</span></div>` : ''}
        <div>Preuve : ${esc(source.preuve || 'manifeste local')}</div>
        ${empreinte ? `<div title="${esc(empreinte)}">SHA-256 : ${esc(empreinte.slice(0, 16))}…</div>` : ''}
      </div>` : '';
    const actionSource = source.plateforme === 'steam'
      ? `<button type="button" class="btn-small" data-enrich-source="${index}" style="margin-top:8px;">${metaDistante ? 'Rafraîchir les métadonnées' : 'Enrichir avec Steam'}</button>`
      : metaLocale
        ? `<button type="button" class="btn-small" data-apply-local-source="${index}" style="margin-top:8px;">${esc(traduireCreation(donneesLocales.appliquees ? 'create.reapply_platform_data' : 'create.apply_platform_data', donneesLocales.appliquees ? 'Réappliquer les données {platform}' : 'Appliquer les données {platform}', { platform: libellePlateforme }))}</button>
           <div class="screen-sub" style="margin-top:6px;">Information locale vérifiée — aucun appel réseau.</div>`
        : '<div class="screen-sub" style="margin-top:6px;">Aucune métadonnée exploitable dans le manifeste.</div>';
    return `
      <div class="pp-block">
        <div class="k">${esc(libellePlateforme)} · ${esc(source.identifiant || '')}</div>
        <div class="v">${esc(source.methode || '')} — confiance ${esc(source.confiance || 'inconnue')}</div>
        ${meta ? `<div class="v" style="margin-top:6px;">${esc(meta.titre || '')}${meta.developpeurs && meta.developpeurs.length ? ` — ${esc(meta.developpeurs.join(', '))}` : ''}</div>` : ''}
        ${detailsLocaux}
        ${actionSource}
      </div>`;
  }).join('');

  if (etape === 'resultat') {
    return `
      <div class="screen create-screen">
        <button type="button" class="back" id="btn-back-add-choice">← Modifier le contenu utilisé</button>
        ${renduEtapesCreation('reconnaissance')}
        <h2 class="screen-title">Jeu reconnu</h2>
        <div class="screen-sub">L’analyse est terminée. Vérifie le résultat avant de poursuivre.</div>
        <div class="tool-panel" style="margin-top:18px;">
          <h3>${esc(plan.oeuvre.titre || 'Titre non reconnu')}</h3>
          <div class="meta-grid">
            <div><b>Provenance</b>${esc(provenance.provenance)}</div>
            <div><b>Confiance</b>${esc(provenance.confiance)}</div>
            <div><b>Type</b>${esc(provenance.type)}</div>
            <div><b>Fichiers</b>${plan.composants.length}</div>
          </div>
        </div>
        <div class="section-label">Contenu utilisé</div>
        ${renduSourcesExemplaire(sourcesComposition)}
        ${plan.alerte_drm ? `<div class="notice" style="margin:12px 0;">${esc(plan.alerte_drm)}</div>` : ''}
        <button type="button" class="primary-btn" id="btn-create-configure">Continuer la création</button>
      </div>`;
  }

  return `
    <div class="screen create-screen">
      <button type="button" class="back" id="btn-back-add">← Retour</button>
      ${renduEtapesCreation('composition')}
      <h2 class="screen-title">Construire l'exemplaire</h2>
      <div class="screen-sub">${traduireCreation((sourcesComposition.length || 1) > 1 ? 'create.detected_from.many' : 'create.detected_from.one', `${plan.composants.length} fichiers détectés depuis ${sourcesComposition.length || 1} élément${(sourcesComposition.length || 1) > 1 ? 's' : ''}.`, { files: plan.composants.length, sources: sourcesComposition.length || 1 })}</div>
      <div class="screen-sub" style="margin-top:4px;">${moteurLocalConnecte ? 'Moteur local connecté' : 'Mode navigateur — moteur local non connecté'}</div>
      ${plan.alerte_drm ? `<div class="notice" style="margin:0 0 14px;">${esc(plan.alerte_drm)}</div>` : ''}

      <div class="section-label">Identité</div>
      <div class="field"><label for="f-titre">Titre de l'œuvre</label><input id="f-titre" value="${esc(plan.oeuvre.titre)}"/></div>
      <div class="field"><label for="f-editeur">Développeur / Éditeur</label><input id="f-editeur" value="${esc(plan.oeuvre.developpeur)}"/></div>
      ${renduMetadataCreation(plan)}

      <div class="section-label">Contenu utilisé</div>
      ${sourcesComposition.length
        ? renduSourcesExemplaire(sourcesComposition, true)
        : `<div class="notice" style="margin:12px 0;">${moteurLocalConnecte
          ? 'Aucune provenance de plateforme prouvée par les fichiers locaux. Le jeu peut avoir été installé par un lanceur tiers.'
          : 'Analyse non fiable : le moteur Python de Détenir n’est pas connecté.'}</div>`}
      ${renduAjoutSource()}

      <div class="section-label">Contenu détecté</div>
      ${resumeContenuDetecte(plan)}
      ${plan.ambiguites?.length ? `<div class="notice" style="margin:12px 0;"><strong>Ambiguïtés à examiner</strong>${plan.ambiguites.map(ambiguite => `<div>⚠ ${esc(ambiguite)}</div>`).join('')}</div>` : ''}
      ${sourcesHTML ? `<details><summary>Informations détectées</summary>${sourcesHTML}</details>` : ''}

      <div class="section-label">Autonomie / Compatibilité</div>
      <div class="field">
        <label>Statut de compatibilité</label>
        <div class="screen-sub">État documentaire du degré d’autonomie observé. Détenable, Partiel et Non détenable ne garantissent pas le fonctionnement futur.</div>
        <div class="status-choice">
          <button type="button" data-statut="full" class="${plan.statut === 'full' ? 'sel-full' : ''}">Détenable</button>
          <button type="button" data-statut="part" class="${plan.statut === 'part' ? 'sel-part' : ''}">Partiel</button>
          <button type="button" data-statut="none" class="${plan.statut === 'none' ? 'sel-none' : ''}">Non détenable</button>
        </div>
      </div>

      <div class="section-label">Composition</div>
      ${groups ? `<div class="comp-search"><label for="f-comp-search">Rechercher un fichier</label><input id="f-comp-search" type="search" placeholder="Nom du fichier…" autocomplete="off"/></div>` : ''}
      ${groups ? `<div class="comp-toolbar"><span class="comp-toolbar-count" id="comp-selection-count">${traduireCreation('create.included', `${selectionnes} / ${plan.composants.length} inclus`, { selected: selectionnes, total: plan.composants.length })}</span><button type="button" id="btn-comp-include-all">Tout inclure</button><button type="button" id="btn-comp-exclude-all">Tout exclure</button></div>` : ''}
      ${groups || '<div class="screen-sub">Aucun composant détecté.</div>'}

      <button type="button" class="primary-btn" id="btn-validate">Construire l'exemplaire</button>
    </div>
  `;
}

function attachCreateEvents(api) {
  // Sources du brouillon : le champ historique draft.dossier reste alimenté
  // avec le premier dossier pour préserver les chemins mono-source existants.
  if (state.view === 'add') {
    const draft = state.draft;
    if (!Array.isArray(draft.sources)) draft.sources = sourcesDuBrouillon(draft);
    const reanalyserSources = async () => {
      suiviMetadataCreation(draft);
      draft.metadataGeneration += 1;
      const configuration = draft.plan ? instantaneConfiguration(draft.plan) : null;
      const etape = draft.etape;
      const operation = await api.demarrer_analyse_sources(draft.sources);
      const plan = await suivreOperation(operation);
      if (plan.erreur) throw new Error(plan.erreur);
      draft.plan = restaurerConfiguration(plan, configuration, draft.metadataTouched);
      draft.etape = etape === 'configuration' ? 'configuration' : 'resultat';
      go('add');
      tenterPrefillMetadataCreation(api, draft, draft.plan);
    };
    document.querySelectorAll('[data-add-source]').forEach(button => {
      button.onclick = async () => {
        const kind = button.getAttribute('data-add-source');
        const chemin = kind === 'folder' ? await api.pick_folder() : await api.pick_file();
        if (!chemin) return;
        draft.sources.push({ kind, path: chemin });
        if (!draft.dossier && kind === 'folder') draft.dossier = chemin;
        try {
          if (draft.plan && draft.etape === 'configuration') await reanalyserSources(); else render();
        } catch (error) {
          toast('Analyse du contenu impossible : ' + error, 'error');
          render();
        }
      };
    });
    document.querySelectorAll('[data-remove-source]').forEach(button => {
      button.onclick = async () => {
        const index = Number(button.getAttribute('data-remove-source'));
        if (draft.plan && !draft.sources.length) {
          draft.sources = (draft.plan.sources || []).map(source => ({
            kind: source.type === 'local_installation' ? 'folder' : source.type === 'manual_file' ? 'manual' : 'installer',
            path: source.path,
          }));
        }
        draft.sources.splice(index, 1);
        draft.dossier = draft.sources.find(source => source.kind === 'folder')?.path || null;
        if (!draft.plan || draft.etape === 'choix') { render(); return; }
        if (!draft.sources.length) { draft.plan = null; draft.etape = 'choix'; render(); return; }
        try { await reanalyserSources(); }
        catch (error) { toast('Analyse du contenu impossible : ' + error, 'error'); render(); }
      };
    });
  }

  // Vue 'add' - Étape 1 : choisir puis analyser le contenu utilisé.
  if (state.view === 'add' && (state.draft.etape === 'choix' || !state.draft.plan)) {
    const btnAnalyser = document.getElementById('btn-analyser');
    if (btnAnalyser) {
      btnAnalyser.onclick = async () => {
        // L'analyse est généralement instantanée : ne pas détourner l'utilisateur
        // vers l'écran de progression. Le bouton empêche simplement un double clic.
        btnAnalyser.disabled = true;
        const libelleInitial = btnAnalyser.textContent;
        btnAnalyser.textContent = traduireCreation('progress.analysis', 'Analyse en cours…');
        try {
          const operation = await api.demarrer_analyse_sources(state.draft.sources);
          const plan = await suivreOperation(operation);
          if (plan.erreur) {
            toast(plan.erreur, 'error');
            btnAnalyser.disabled = false;
            btnAnalyser.textContent = libelleInitial;
            return;
          }
          state.draft.plan = plan;
          state.draft.etape = 'resultat';
          go('add');
          tenterPrefillMetadataCreation(api, state.draft, plan);
        } catch (error) {
          console.error('Erreur d’analyse :', error);
          toast('Analyse impossible : ' + error, 'error');
          btnAnalyser.disabled = false;
          btnAnalyser.textContent = libelleInitial;
        }
      };
    }
  }

  // Vue 'add' - Étape 3 : configurer la composition.
  if (state.view === 'add' && state.draft.plan && (state.draft.etape || 'configuration') === 'configuration') {
    const plan = state.draft.plan;

    const fTitre = document.getElementById('f-titre');
    if (fTitre) fTitre.oninput = e => {
      plan.oeuvre.titre = e.target.value;
      marquerMetadataCreation(state.draft, 'title');
      retirerChampMetadataAutomatique(plan, 'title');
    };

    const fEditeur = document.getElementById('f-editeur');
    if (fEditeur) fEditeur.oninput = e => {
      plan.oeuvre.developpeur = e.target.value;
      marquerMetadataCreation(state.draft, 'developer');
      retirerChampMetadataAutomatique(plan, 'developer');
      retirerChampMetadataAutomatique(plan, 'publisher');
    };

    const removeCover = document.querySelector('[data-create-cover-remove]');
    if (removeCover) removeCover.onclick = () => {
      marquerMetadataCreation(state.draft, 'cover');
      if (plan.metadata_ui) {
        delete plan.metadata_ui.cover_data_url;
        delete plan.metadata_ui.artwork;
      }
      render();
    };

    document.querySelectorAll('[data-enrich-source]').forEach(button => {
      button.onclick = async () => {
        const index = Number(button.getAttribute('data-enrich-source'));
        const source = plan.sources_donnees[index];
        if (!source) return;
        const rafraichir = !!source.enrichissement;
        button.disabled = true;
        button.textContent = traduireCreation('progress.metadata', 'Consultation des métadonnées…');
        await prochainRendu();
        try {
          const resultat = await api.enrichir_source(
            source.plateforme,
            source.identifiant,
            rafraichir
          );
          if (!resultat || !resultat.succes) {
            throw new Error(resultat && resultat.erreur ? resultat.erreur : 'métadonnées indisponibles');
          }
          source.enrichissement = resultat.enrichissement;
          const meta = resultat.enrichissement && resultat.enrichissement.metadonnees;
          if (meta) {
            if (meta.titre) plan.oeuvre.titre = meta.titre;
            const responsables = [...(meta.developpeurs || []), ...(meta.editeurs || [])];
            if (responsables.length) plan.oeuvre.developpeur = [...new Set(responsables)].join(' / ');
          }
          toast(resultat.depuis_cache ? 'Métadonnées chargées depuis le cache' : 'Métadonnées Steam collectées');
          render();
        } catch (error) {
          console.error('Erreur d’enrichissement :', error);
          toast('Enrichissement impossible : ' + error, 'error');
          render();
        }
      };
    });

    document.querySelectorAll('[data-apply-local-source]').forEach(button => {
      button.onclick = () => {
        const index = Number(button.getAttribute('data-apply-local-source'));
        const source = plan.sources_donnees[index];
        const donneesLocales = source && source.donnees_locales;
        const meta = donneesLocales && donneesLocales.metadonnees;
        if (!source || !meta) return;

        if (meta.titre) plan.oeuvre.titre = meta.titre;
        if (meta.version !== undefined) plan.oeuvre.version = meta.version;
        if (meta.langues || meta.langue) {
          plan.oeuvre.langues = meta.langues || [meta.langue];
        }
        if (source.plateforme === 'gog') {
          plan.source = 'GOG (métadonnées du manifeste local appliquées)';
        } else if (source.plateforme === 'epic') {
          plan.source = 'Epic Games Store (métadonnées du manifeste local appliquées)';
        }
        donneesLocales.appliquees = true;
        toast(traduireCreation('create.platform_data_applied', 'Données {platform} appliquées', { platform: String(source.plateforme || '').toUpperCase() }));
        render();
      };
    });

    // Changement de statut
    document.querySelectorAll('[data-statut]').forEach(el => {
      el.onclick = () => {
        plan.statut = el.getAttribute('data-statut');
        marquerMetadataCreation(state.draft, 'status');
        render();
      };
    });

    rebrancherEvenementsComposants(plan);

    // Validation
    const btnValidate = document.getElementById('btn-validate');
    if (btnValidate) {
      btnValidate.onclick = async () => {
        commencerChargement('Construction de l’exemplaire', 'add');
        await prochainRendu();
        const resultat = await validerEtConstruire(plan);
        if (resultat) {
          state.draft.resultat = resultat;
          go('validate');
        } else {
          echouerChargement('Construction annulée.');
        }
      };
    }
  }
}
