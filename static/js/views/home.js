'use strict';

/* Accueil orienté vers les décisions : agir, retrouver, vérifier. */
(function initialiserHomeView(global) {
  function nombre(valeur) {
    const resultat = Number(valeur);
    return Number.isFinite(resultat) && resultat >= 0 ? resultat : 0;
  }

  function pluriel(total, singulier, plurielForme) {
    return `${total} ${total === 1 ? singulier : (plurielForme || singulier + 's')}`;
  }

  function etatRapide(items, resume) {
    const totalCollection = Array.isArray(items) ? items.length : 0;
    if (!resume || typeof resume !== 'object') {
      return totalCollection
        ? { tone: 'unknown', title: 'État à contrôler', detail: 'Aucun audit récent disponible.' }
        : { tone: 'unknown', title: 'Collection vide', detail: 'Crée un premier exemplaire pour commencer.' };
    }
    const total = nombre(resume.total) || totalCollection;
    const sains = nombre(resume.sain);
    const attention = nombre(resume.altere) + nombre(resume.erreur) + nombre(resume.introuvable) + nombre(resume.inaccessible);
    const nonAudites = nombre(resume.non_audite);
    if (attention) {
      return {
        tone: 'attention',
        title: `${pluriel(attention, 'exemplaire')} ${attention === 1 ? 'demande' : 'demandent'} votre attention`,
        detail: 'Ouvrez Contrôler & restaurer pour examiner la situation.',
      };
    }
    if (nonAudites) {
      return {
        tone: 'unknown',
        title: `${pluriel(nonAudites, 'exemplaire')} ${nonAudites === 1 ? 'reste' : 'restent'} à contrôler`,
        detail: 'Aucun état n’est supposé tant que l’audit n’a pas été effectué.',
      };
    }
    if (total && sains === total) {
      return {
        tone: 'success',
        title: `${pluriel(sains, 'exemplaire')} ${sains === 1 ? 'sain' : 'sains'}`,
        detail: 'Aucun problème détecté lors du dernier contrôle.',
      };
    }
    return total
      ? { tone: 'unknown', title: 'État partiellement disponible', detail: 'Consultez le contrôle de collection pour le détail.' }
      : { tone: 'unknown', title: 'Collection vide', detail: 'Crée un premier exemplaire pour commencer.' };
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

      ${recuperations ? `<button type="button" class="notice home-recovery" data-tool="maintenance">${recuperations} récupération${recuperations > 1 ? 's' : ''} à examiner après un arrêt inattendu.</button>` : ''}

      <section class="home-primary-actions" aria-label="Actions principales">
        <button type="button" class="primary-action-card create" data-tool="create">
          <span class="action-icon">${V.icon('create', { size: 24 })}</span>
          <span class="action-copy"><strong>Créer un exemplaire</strong><span>Transformer un jeu en exemplaire personnel durable.</span></span>
          ${V.icon('arrow', { size: 19, className: 'action-arrow' })}
        </button>
        <button type="button" class="primary-action-card" data-tool="analyse">
          <span class="action-icon">${V.icon('analyse', { size: 24 })}</span>
          <span class="action-copy"><strong>Analyser un jeu</strong><span>Examiner un dossier en lecture seule.</span></span>
          ${V.icon('arrow', { size: 19, className: 'action-arrow' })}
        </button>
      </section>

      <section class="home-library-panel home-panel" aria-labelledby="home-library-title">
        <div class="panel-icon">${V.icon('library', { size: 22 })}</div>
        <div class="panel-copy"><h2 id="home-library-title">Bibliothèque</h2><p>${pluriel(total, 'exemplaire')}</p>
          ${resume ? `<div class="panel-metadata"><span>${sains} sain${sains === 1 ? '' : 's'}</span><span>${alertes} à examiner</span></div>` : ''}
        </div>
        <button type="button" class="secondary-btn compact-btn" data-tool="collection">Ouvrir</button>
      </section>

      <section class="home-status-panel home-panel state-${etat.tone}" aria-labelledby="home-status-title">
        <div class="status-indicator">${V.icon('health', { size: 21 })}</div>
        <div class="panel-copy"><h2 id="home-status-title">État</h2><strong>${etat.title}</strong><p>${etat.detail}</p></div>
        <button type="button" class="ghost-btn compact-btn" data-tool="health">Détails</button>
      </section>

      <section class="home-tools" aria-labelledby="home-tools-title">
        <h2 id="home-tools-title" class="section-heading">Outils</h2>
        <div class="compact-action-list">
          <button type="button" class="compact-action" data-tool="health">${V.icon('health', { size: 19 })}<span><strong>Contrôler & restaurer</strong><small>Audits, changements et restaurations</small></span>${V.icon('arrow', { size: 17 })}</button>
          <button type="button" class="compact-action" data-tool="materialiser">${V.icon('materialise', { size: 19 })}<span><strong>Matérialiser</strong><small>Créer une copie vérifiée ailleurs</small></span>${V.icon('arrow', { size: 17 })}</button>
        </div>
      </section>

      <nav class="home-secondary-links" aria-label="Accès secondaires">
        <button type="button" id="btn-settings" data-tool="parametres">${V.icon('settings', { size: 15 })}Paramètres</button>
        <button type="button" data-tool="maintenance">${V.icon('maintenance', { size: 15 })}Maintenance</button>
        <button type="button" data-tool="console">${V.icon('console', { size: 15 })}Console</button>
        <button type="button" data-help-document="COMPRENDRE_MON_EXEMPLAIRE.md">${V.icon('document', { size: 15 })}Comprendre mon Exemplaire</button>
      </nav>
    </div>`;
  }

  global.DetenirHomeView = Object.freeze({ render, healthSummary: etatRapide });
})(window);
