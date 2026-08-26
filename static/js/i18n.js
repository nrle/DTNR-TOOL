'use strict';

/* Internationalisation légère, locale et sans dépendance de Détenir. */
(function initialiserI18n(global) {
  const SUPPORTED = Object.freeze(['fr', 'en']);
  const FALLBACKS = Object.freeze(['en', 'fr']);
  const ATTRIBUTES = Object.freeze(['aria-label', 'title', 'placeholder']);
  const DATA_SELECTORS = [
    '[data-i18n-ignore]', '.card-title', '.card-meta', '.console-message',
    '.markdown-reader', '.path-text', '.recovery-path', '.orphan-path', '.v', '.nom',
    '.detail-components', '.detail-metadata-row dd', '.detail-metadata-summary p',
    '.metadata-local-value span', '.metadata-source-choice strong',
    '.detail-identity .screen-title', '.detail-journal p',
  ].join(',');

  let catalogs = { fr: {}, en: {} };
  let current = detectSystemLanguage();
  let loaded = false;
  let loading = null;
  let frenchToKey = new Map();
  let frenchTemplates = [];

  function normalizeLanguage(value) {
    return String(value || '').toLowerCase().startsWith('fr') ? 'fr' : 'en';
  }

  function detectSystemLanguage(languages) {
    const values = languages || global.navigator?.languages || [global.navigator?.language || ''];
    return normalizeLanguage(Array.isArray(values) ? values[0] : values);
  }

  function rebuildSourceIndex() {
    frenchToKey = new Map();
    frenchTemplates = [];
    Object.entries(catalogs.fr || {}).forEach(([key, value]) => {
      if (typeof value !== 'string' || !value) return;
      if (!value.includes('{')) {
        frenchToKey.set(value.trim(), key);
        return;
      }
      const names = [];
      const source = value.trim().split(/(\{[a-zA-Z0-9_]+\})/g).map(part => {
        const match = part.match(/^\{([a-zA-Z0-9_]+)\}$/);
        if (match) { names.push(match[1]); return '(.+?)'; }
        return part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      }).join('');
      frenchTemplates.push({ key, names, pattern: new RegExp(`^${source}$`) });
    });
  }

  function setCatalogs(value) {
    const source = value && typeof value === 'object' ? value : {};
    catalogs = {
      fr: source.fr && typeof source.fr === 'object' ? source.fr : {},
      en: source.en && typeof source.en === 'object' ? source.en : {},
    };
    loaded = true;
    rebuildSourceIndex();
    return catalogs;
  }

  async function fetchCatalogs() {
    const [frResponse, enResponse] = await Promise.all([
      global.fetch('locales/fr.json'), global.fetch('locales/en.json'),
    ]);
    if (!frResponse.ok || !enResponse.ok) throw new Error('Catalogues i18n indisponibles');
    return { fr: await frResponse.json(), en: await enResponse.json() };
  }

  async function load(loader) {
    if (loaded) return catalogs;
    if (loading) return loading;
    loading = (async () => {
      let resultat = null;
      if (typeof loader === 'function') {
        try { resultat = await loader(); } catch (_error) { resultat = null; }
      }
      if (!resultat || !resultat.fr || !resultat.en) resultat = await fetchCatalogs();
      return setCatalogs(resultat);
    })();
    try { return await loading; } finally { loading = null; }
  }

  function interpolate(value, variables = {}) {
    return String(value).replace(/\{([a-zA-Z0-9_]+)\}/g, (match, key) => (
      Object.prototype.hasOwnProperty.call(variables, key) ? String(variables[key]) : match
    ));
  }

  function t(key, variables = {}) {
    const order = [current, ...FALLBACKS.filter(language => language !== current)];
    for (const language of order) {
      const value = catalogs[language]?.[key];
      if (typeof value === 'string') return interpolate(value, variables);
    }
    return String(key);
  }

  function translateText(value) {
    const source = String(value ?? '');
    if (current === 'fr' || !source.trim()) return source;
    const leading = source.match(/^\s*/)?.[0] || '';
    const trailing = source.match(/\s*$/)?.[0] || '';
    const key = frenchToKey.get(source.trim());
    if (key) return `${leading}${t(key)}${trailing}`;
    for (const template of frenchTemplates) {
      const match = source.trim().match(template.pattern);
      if (!match) continue;
      const variables = Object.fromEntries(template.names.map((name, index) => [name, match[index + 1]]));
      return `${leading}${t(template.key, variables)}${trailing}`;
    }
    return source;
  }

  function isUserDataNode(node) {
    const parent = node?.nodeType === 1 ? node : node?.parentElement;
    return Boolean(parent?.closest?.(DATA_SELECTORS));
  }

  function translateTree(root) {
    if (!root) return root;
    const doc = root.ownerDocument || global.document;
    if (!doc || current === 'fr') return root;
    if (root.nodeType === 1 && root.dataset?.i18n) root.textContent = t(root.dataset.i18n);
    const elements = root.querySelectorAll ? [root, ...root.querySelectorAll('*')] : [];
    elements.forEach(element => {
      if (!element || isUserDataNode(element)) return;
      const key = element.dataset?.i18n;
      if (key) element.textContent = t(key);
      ATTRIBUTES.forEach(attribute => {
        if (!element.hasAttribute?.(attribute)) return;
        const attributeKey = element.dataset?.[`i18n${attribute.replace(/(^|-)(.)/g, (_m, _d, c) => c.toUpperCase())}`];
        const value = attributeKey ? t(attributeKey) : translateText(element.getAttribute(attribute));
        element.setAttribute(attribute, value);
      });
    });
    if (!doc.createTreeWalker || !global.NodeFilter) return root;
    const walker = doc.createTreeWalker(root, global.NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    nodes.forEach(node => {
      if (!isUserDataNode(node)) node.nodeValue = translateText(node.nodeValue);
    });
    return root;
  }

  function setLocale(language) {
    current = normalizeLanguage(language);
    if (global.document?.documentElement) global.document.documentElement.lang = current;
    return current;
  }

  function resolveInitialLanguage(configured, languages) {
    return SUPPORTED.includes(configured) ? configured : detectSystemLanguage(languages);
  }

  function formatDate(value, options = { dateStyle: 'medium' }) {
    const date = value instanceof Date ? value : new Date(value);
    if (Number.isNaN(date.getTime())) return String(value ?? '');
    return new Intl.DateTimeFormat(current, options).format(date);
  }

  function formatNumber(value, options) {
    return new Intl.NumberFormat(current, options).format(Number(value) || 0);
  }

  function auditCatalogs(required = []) {
    const fr = new Set(Object.keys(catalogs.fr || {}));
    const en = new Set(Object.keys(catalogs.en || {}));
    return {
      missingInFrench: [...en].filter(key => !fr.has(key)),
      missingInEnglish: [...fr].filter(key => !en.has(key)),
      missingRequired: required.filter(key => !fr.has(key) || !en.has(key)),
    };
  }

  global.DetenirI18n = Object.freeze({
    SUPPORTED, FALLBACKS, normalizeLanguage, detectSystemLanguage,
    resolveInitialLanguage, setCatalogs, load, t, translateText, translateTree,
    setLocale, getLocale: () => current, formatDate, formatNumber, auditCatalogs,
  });
  setLocale(current);
})(window);
