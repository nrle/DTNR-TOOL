'use strict';

/* Accueil orienté vers les décisions : agir, retrouver, vérifier. */
(function initialiserHomeView(global) {
  function nombre(valeur) {
    const resultat = Number(valeur);
    return Number.isFinite(resultat) && resultat >= 0 ? resultat : 0;
  }

  function pluriel(total, singulier, plurielForme) {
    const key = total === 1 ? 'count.exemplar.one' : 'count.exemplar.many';
    return global.DetenirI18n?.t(key, { count: total })
      || `${total} ${total === 1 ? singulier : (plurielForme || singulier + 's')}`;
  }

  function traduire(key, fallback, variables = {}) {
    return global.DetenirI18n?.t(key, variables) || fallback;
  }

  function etatRapide(items, resume) {
    const totalCollection = Array.isArray(items) ? items.length : 0;
    if (!resume || typeof resume !== 'object') {
      return totalCollection
        ? { tone: 'unknown', title: traduire('home.check_state', 'État à contrôler'), detail: traduire('home.no_audit', 'Aucun audit récent disponible.') }
        : { tone: 'unknown', title: traduire('home.empty_title', 'Collection vide'), detail: traduire('home.empty_help', 'Crée un premier exemplaire pour commencer.') };
    }
    const total = nombre(resume.total) || totalCollection;
    const sains = nombre(resume.sain);
    const attention = nombre(resume.altere) + nombre(resume.erreur) + nombre(resume.introuvable) + nombre(resume.inaccessible);
    const nonAudites = nombre(resume.non_audite);
    if (attention) {
      return {
        tone: 'attention',
        title: traduire(attention === 1 ? 'home.attention.one' : 'home.attention.many', `${pluriel(attention, 'exemplaire')} ${attention === 1 ? 'demande' : 'demandent'} votre attention`, { count: attention }),
        detail: traduire('home.open_health', 'Ouvrez Contrôler & restaurer pour examiner la situation.'),
      };
    }
    if (nonAudites) {
      return {
        tone: 'unknown',
        title: traduire(nonAudites === 1 ? 'home.remaining.one' : 'home.remaining.many', `${pluriel(nonAudites, 'exemplaire')} ${nonAudites === 1 ? 'reste' : 'restent'} à contrôler`, { count: nonAudites }),
        detail: traduire('home.audit_unknown', 'Aucun état n’est supposé tant que l’audit n’a pas été effectué.'),
      };
    }
    if (total && sains === total) {
      return {
        tone: 'success',
        title: traduire(sains === 1 ? 'home.healthy.one' : 'home.healthy.many', `${pluriel(sains, 'exemplaire')} ${sains === 1 ? 'sain' : 'sains'}`, { count: sains }),
        detail: traduire('home.healthy', 'Aucun problème détecté lors du dernier contrôle.'),
      };
    }
    return total
      ? { tone: 'unknown', title: traduire('home.partial', 'État partiellement disponible'), detail: traduire('home.partial_help', 'Consultez le contrôle de collection pour le détail.') }
      : { tone: 'unknown', title: traduire('home.empty_title', 'Collection vide'), detail: traduire('home.empty_help', 'Crée un premier exemplaire pour commencer.') };
  }

  function render(options = {}) {
    const items = Array.isArray(options.items) ? options.items : [];
    const total = items.length;
    const resume = options.health || null;
    const sains = resume ? nombre(resume.sain) : null;
    const alertes = resume
      ? nombre(resume.altere) + nombre(resume.erreur) + nombre(resume.introuvable) + nombre(resume.inaccessible)
      : null;
    const etat = etatRapide(items, resume);
    const recuperations = (options.recoveries || []).filter(item => item.etat === 'a_examiner').length;
    const V = global.DetenirVisuals;

    return `<div class="home-screen">
      <section class="home-hero" aria-labelledby="home-title">
        <h1 id="home-title" class="sr-only">Détenir</h1>
        ${V.brand()}
      </section>

      ${recuperations ? `<button type="button" class="notice home-recovery" data-tool="maintenance">${traduire(recuperations === 1 ? 'home.recovery.one' : 'home.recovery.many', `${recuperations} récupération${recuperations > 1 ? 's' : ''} à examiner après un arrêt inattendu.`, { count: recuperations })}</button>` : ''}

      <section class="home-primary-actions" aria-label="${traduire('home.primary_actions', 'Actions principales')}">
        <button type="button" class="primary-action-card create" data-tool="create">
          <span class="action-icon">${V.icon('create', { size: 24 })}</span>
          <span class="action-copy"><strong>${traduire('home.create_title', 'Créer un exemplaire')}</strong><span>${traduire('home.create_help', 'Transformer un jeu en exemplaire personnel durable.')}</span></span>
          ${V.icon('arrow', { size: 19, className: 'action-arrow' })}
        </button>
        <button type="button" class="primary-action-card" data-tool="analyse">
          <span class="action-icon">${V.icon('analyse', { size: 24 })}</span>
          <span class="action-copy"><strong>${traduire('home.analyse_title', 'Analyser un jeu')}</strong><span>${traduire('home.analyse_help', 'Examiner un dossier en lecture seule.')}</span></span>
          ${V.icon('arrow', { size: 19, className: 'action-arrow' })}
        </button>
      </section>

      <section class="home-library-panel home-panel" aria-labelledby="home-library-title">
        <div class="panel-icon">${V.icon('library', { size: 22 })}</div>
        <div class="panel-copy"><h2 id="home-library-title">${traduire('home.library', 'Bibliothèque')}</h2><p>${pluriel(total, 'exemplaire')}</p>
          ${resume ? `<div class="panel-metadata"><span>${traduire(sains === 1 ? 'count.healthy.one' : 'count.healthy.many', `${sains} sain${sains === 1 ? '' : 's'}`, { count: sains })}</span><span>${traduire('count.review', `${alertes} à examiner`, { count: alertes })}</span></div>` : ''}
        </div>
        <button type="button" class="secondary-btn compact-btn" data-tool="collection">${traduire('common.open', 'Ouvrir')}</button>
      </section>

      <section class="home-status-panel home-panel state-${etat.tone}" aria-labelledby="home-status-title">
        <div class="status-indicator">${V.icon('health', { size: 21 })}</div>
        <div class="panel-copy"><h2 id="home-status-title">${traduire('home.state', 'État')}</h2><strong>${etat.title}</strong><p>${etat.detail}</p></div>
        <button type="button" class="ghost-btn compact-btn" data-tool="health">${traduire('common.details', 'Détails')}</button>
      </section>

      <section class="home-tools" aria-labelledby="home-tools-title">
        <h2 id="home-tools-title" class="section-heading">${traduire('home.tools', 'Outils')}</h2>
        <div class="compact-action-list">
          <button type="button" class="compact-action" data-tool="health">${V.icon('health', { size: 19 })}<span><strong>${traduire('home.health', 'Contrôler & restaurer')}</strong><small>${traduire('home.health_help', 'Audits, changements et restaurations')}</small></span>${V.icon('arrow', { size: 17 })}</button>
          <button type="button" class="compact-action" data-tool="materialiser">${V.icon('materialise', { size: 19 })}<span><strong>${traduire('home.materialize', 'Matérialiser')}</strong><small>${traduire('home.materialize_help', 'Créer une copie vérifiée ailleurs')}</small></span>${V.icon('arrow', { size: 17 })}</button>
        </div>
      </section>

      <nav class="home-secondary-links" aria-label="${traduire('home.secondary', 'Accès secondaires')}">
        <button type="button" id="btn-settings" data-tool="parametres">${V.icon('settings', { size: 15 })}${traduire('nav.settings', 'Paramètres')}</button>
        <button type="button" data-tool="maintenance">${V.icon('maintenance', { size: 15 })}Maintenance</button>
        <button type="button" data-tool="console">${V.icon('console', { size: 15 })}Console</button>
        <button type="button" data-help-document="COMPRENDRE_MON_EXEMPLAIRE.md">${V.icon('document', { size: 15 })}${traduire('home.understand', 'Comprendre mon Exemplaire')}</button>
      </nav>
    </div>`;
  }

  global.DetenirHomeView = Object.freeze({ render, healthSummary: etatRapide });
})(window);
