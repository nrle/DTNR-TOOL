'use strict';

/* Navigation compacte et persistante de la fenêtre principale. */
(function initialiserNavigation(global) {
  const PRINCIPALES = Object.freeze([
    { id: 'home', label: 'Accueil', icon: 'home' },
    { id: 'collection', label: 'Bibliothèque', icon: 'library' },
    { id: 'create', label: 'Créer', icon: 'create' },
    { id: 'analyse', label: 'Analyser', icon: 'analyse' },
  ]);

  const ROUTE_ACTIVE = Object.freeze({
    add: 'create', validate: 'create', detail: 'collection', document: 'collection',
    orphans: 'collection', restaurations: 'health', console: 'parametres',
  });

  function render(options = {}) {
    const vue = options.current || 'home';
    const active = ROUTE_ACTIVE[vue] || vue;
    const boutons = PRINCIPALES.map(item => `
      <button type="button" class="app-nav-item ${active === item.id ? 'active' : ''}" data-nav="${item.id}" ${active === item.id ? 'aria-current="page"' : ''}>
        ${global.DetenirVisuals.icon(item.icon, { size: 18 })}<span>${item.label}</span>
      </button>`).join('');
    return `<header class="app-chrome">
      <button type="button" class="app-brand-button" data-nav="home" aria-label="Aller à l’accueil">
        ${global.DetenirVisuals.brand({ compact: true, tagline: false })}
      </button>
      <nav class="app-nav" aria-label="Navigation principale">${boutons}</nav>
      <button type="button" class="app-nav-settings ${active === 'parametres' ? 'active' : ''}" data-nav="parametres" aria-label="Paramètres" title="Paramètres" ${active === 'parametres' ? 'aria-current="page"' : ''}>
        ${global.DetenirVisuals.icon('settings', { size: 19 })}
      </button>
    </header>`;
  }

  global.DetenirNavigation = Object.freeze({ PRINCIPALES, render });
})(window);
