'use strict';

/* Registre unique des thèmes exposés par l’interface. */
(function initialiserThemes(global) {
  const THEMES = Object.freeze([
    Object.freeze({ id: 'sable', label: 'Sable', intent: 'Papier et archive' }),
    Object.freeze({ id: 'clair', label: 'Clair', intent: 'Éditorial et précis' }),
    Object.freeze({ id: 'sombre', label: 'Sombre', intent: 'Dense et technique' }),
    Object.freeze({ id: 'symmetry', label: 'Symmetry', intent: 'Immersif et équilibré' }),
  ]);
  const PAR_ID = new Map(THEMES.map(theme => [theme.id, theme]));

  function normalize(theme) {
    return PAR_ID.has(theme) ? theme : 'sable';
  }

  function apply(theme, element) {
    const normalized = normalize(theme);
    const root = element || global.document?.documentElement;
    if (root) root.setAttribute('data-theme', normalized);
    return normalized;
  }

  function choices(active) {
    const current = normalize(active);
    return THEMES.map(theme => ({ ...theme, active: theme.id === current }));
  }

  global.DetenirThemes = Object.freeze({ THEMES, normalize, apply, choices });
})(window);
