'use strict';

(function initialiserFondationsUI(global) {
  const routes = Object.freeze({
    home: { label: 'Accueil', group: 'transverse' },
    collection: { label: 'Bibliothèque', group: 'transverse' },
    detail: { label: 'Fiche Exemplaire', group: 'transverse' },
    parametres: { label: 'Paramètres', group: 'transverse' },
    about: { label: 'À propos', group: 'transverse' },
    console: { label: 'Console', group: 'technique' },
    add: { label: 'Créer un exemplaire', group: 'outil' },
    validate: { label: 'Validation', group: 'outil' },
    analyse: { label: 'Analyser', group: 'outil' },
    document: { label: 'Documentation', group: 'outil' },
    health: { label: 'Contrôler & restaurer', group: 'outil' },
    restaurations: { label: 'Restaurations', group: 'outil' },
    materialiser: { label: 'Matérialiser', group: 'outil' },
    maintenance: { label: 'Maintenance', group: 'technique' },
    orphans: { label: 'Exemplaires introuvables', group: 'technique' },
    loading: { label: 'Opération en cours', group: 'technique' },
    'collection-error': { label: 'Bibliothèque indisponible', group: 'technique' },
  });

  function createState(initialState) {
    const current = initialState.view || 'home';
    return {
      ...initialState,
      navigation: {
        current,
        previous: null,
        history: [],
      },
      ui: initialState.ui || {},
    };
  }

  function assertRoute(view) {
    if (!routes[view]) throw new Error(`Vue UI inconnue : ${view}`);
  }

  function navigate(state, view, render, options = {}) {
    assertRoute(view);
    const current = state.view || 'home';
    if (view !== current) {
      if (!options.replace) state.navigation.history.push(current);
      state.navigation.previous = current;
    }
    state.navigation.current = view;
    state.view = view;
    render();
    if (global.scrollTo) global.scrollTo(0, 0);
  }

  function back(state, fallback, render) {
    const destination = state.navigation.history.pop() || fallback || 'home';
    navigate(state, destination, render, { replace: true });
  }

  function createViewRegistry(renderers) {
    Object.keys(renderers).forEach(assertRoute);
    return Object.freeze({
      has: view => typeof renderers[view] === 'function',
      render(view) {
        assertRoute(view);
        const renderer = renderers[view];
        if (!renderer) throw new Error(`Vue sans renderer : ${view}`);
        return renderer();
      },
      names: () => Object.keys(renderers),
    });
  }

  function resolveApi(pywebview, createFallback) {
    if (pywebview && pywebview.api) return pywebview.api;
    return createFallback();
  }

  const components = Object.freeze({
    toolCard({ id, title, description, disabled = false }) {
      return `<button type="button" class="tool-card ui-card" data-tool="${id}" ${disabled ? 'disabled aria-disabled="true"' : ''}><span class="tool-mark">→</span><strong>${title}</strong><span>${description}</span></button>`;
    },
    sectionTitle(title) {
      return `<div class="section-label ui-section-title">${title}</div>`;
    },
    keyValue(label, value, className = '') {
      return `<div class="pp-block ui-key-value ${className}"><div class="k">${label}</div><div class="v">${value}</div></div>`;
    },
    emptyState(message) {
      return `<div class="empty ui-empty-state">${message}</div>`;
    },
    badge(label, status) {
      return `<span class="badge ui-badge ${status}">${label}</span>`;
    },
  });

  global.DetenirUI = Object.freeze({
    routes,
    createState,
    navigate,
    back,
    createViewRegistry,
    resolveApi,
    components,
  });
})(window);
