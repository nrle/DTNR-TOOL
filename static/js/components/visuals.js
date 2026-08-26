'use strict';

/*
 * Ressources visuelles de Détenir.
 *
 * Les vues ne contiennent pas leurs propres SVG : une future famille d’icônes,
 * un logo définitif ou des jaquettes peuvent ainsi être branchés ici sans
 * modifier les parcours métier.
 */
(function initialiserRessourcesVisuelles(global) {
  const BRAND_LOGO_URL = '../assets/branding/detenir-logo.png';
  const contextualAccentCache = new Map();

  const ICONS = Object.freeze({
    home: '<path d="M3 11.5 12 4l9 7.5"/><path d="M5.5 10v10h13V10"/><path d="M9.5 20v-6h5v6"/>',
    library: '<path d="M5 4h12a2 2 0 0 1 2 2v14H7a2 2 0 0 1-2-2Z"/><path d="M7 4v16"/><path d="M10 8h6"/>',
    create: '<path d="M12 5v14M5 12h14"/>',
    analyse: '<circle cx="10.5" cy="10.5" r="5.5"/><path d="m15 15 5 5"/><path d="M10.5 8v5M8 10.5h5"/>',
    health: '<path d="M12 3 4.5 6v5.5c0 4.4 3 7.7 7.5 9.5 4.5-1.8 7.5-5.1 7.5-9.5V6Z"/><path d="m8.5 12 2.2 2.2 4.8-5"/>',
    materialise: '<path d="M7 7V4h13v13h-3"/><rect x="4" y="7" width="13" height="13" rx="1"/><path d="m8 13 2.2 2.2L14 11.5"/>',
    maintenance: '<path d="m14.5 6.5 3-3a4 4 0 0 1-5 5L5 16l3 3 7.5-7.5a4 4 0 0 1 5-5l-3 3Z"/><path d="m4 17 3 3"/>',
    settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1-2.8 2.8-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.6v.2h-4V21a1.7 1.7 0 0 0-1-1.6 1.7 1.7 0 0 0-1.9.3l-.1.1L4.2 17l.1-.1a1.7 1.7 0 0 0 .3-1.9A1.7 1.7 0 0 0 3 14H2.8v-4H3a1.7 1.7 0 0 0 1.6-1 1.7 1.7 0 0 0-.3-1.9L4.2 7 7 4.2l.1.1a1.7 1.7 0 0 0 1.9.3A1.7 1.7 0 0 0 10 3v-.2h4V3a1.7 1.7 0 0 0 1 1.6 1.7 1.7 0 0 0 1.9-.3l.1-.1L19.8 7l-.1.1a1.7 1.7 0 0 0-.3 1.9 1.7 1.7 0 0 0 1.6 1h.2v4H21a1.7 1.7 0 0 0-1.6 1Z"/>',
    console: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="m7 9 3 3-3 3M12 15h5"/>',
    refresh: '<path d="M20 7v5h-5"/><path d="M4 17v-5h5"/><path d="M6.1 8A7 7 0 0 1 18.4 6L20 8M4 16l1.6 2A7 7 0 0 0 17.9 16"/>',
    arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    game: '<path d="M8.2 8h7.6a5 5 0 0 1 4.7 6.7l-1 2.7a2 2 0 0 1-3.3.8L14 16h-4l-2.2 2.2a2 2 0 0 1-3.3-.8l-1-2.7A5 5 0 0 1 8.2 8Z"/><path d="M8 11v4M6 13h4M16.5 12.5h.01M18.5 14.5h.01"/>',
    document: '<path d="M6 3h8l4 4v14H6Z"/><path d="M14 3v5h5M9 12h6M9 16h6"/>',
  });

  function echapper(valeur) {
    return String(valeur ?? '').replace(/[&<>"']/g, caractere => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    })[caractere]);
  }

  function icon(nom, options = {}) {
    const dessin = ICONS[nom] || ICONS.game;
    const classe = options.className ? ` ${echapper(options.className)}` : '';
    const taille = Number(options.size) || 20;
    const accessibilite = options.label
      ? `role="img" aria-label="${echapper(options.label)}"`
      : 'aria-hidden="true"';
    return `<svg class="ui-icon${classe}" width="${taille}" height="${taille}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" ${accessibilite}>${dessin}</svg>`;
  }

  function brand(options = {}) {
    const compact = Boolean(options.compact);
    const tagline = options.tagline === false ? '' : (options.tagline || global.DetenirI18n?.t('brand.tagline') || 'Mes jeux m’appartiennent vraiment.');
    const logoUrl = options.logoUrl || BRAND_LOGO_URL;
    return `<span class="brand-lockup${compact ? ' brand-lockup-compact' : ''}">
      <span class="brand-mark" aria-hidden="true">
        <span class="brand-symbol brand-logo-fallback"><span></span></span>
        <img class="brand-logo" src="${echapper(logoUrl)}" alt="" width="94" height="70" decoding="async" onerror="this.hidden=true">
      </span>
      <span class="brand-copy"><span class="wordmark">Détenir<span class="dot">.</span></span>${tagline ? `<span class="brand-tagline">${echapper(tagline)}</span>` : ''}</span>
    </span>`;
  }

  function coverPlaceholder(titre, options = {}) {
    const initiale = String(titre || '?').trim().slice(0, 1).toLocaleUpperCase('fr') || '?';
    const provenance = options.provenance ? `<span>${echapper(options.provenance)}</span>` : '';
    return `<div class="game-cover-placeholder" aria-hidden="true"><span class="game-cover-initial">${echapper(initiale)}</span>${provenance}</div>`;
  }

  function artworkRatio(options = {}) {
    const explicit = Number(options.aspectRatio ?? options.aspect_ratio);
    if (Number.isFinite(explicit) && explicit > 0) return explicit;
    const width = Number(options.width);
    const height = Number(options.height);
    return Number.isFinite(width) && Number.isFinite(height) && width > 0 && height > 0
      ? width / height
      : null;
  }

  function isPortraitCover(options = {}) {
    const ratio = artworkRatio(options);
    return (!options.type || options.type === 'cover') && ratio !== null && ratio >= 0.55 && ratio <= 0.75;
  }

  function cover(titre, options = {}) {
    const source = String(options.src || '');
    if (!/^data:image\/(?:jpeg|png|webp|gif);base64,[a-z0-9+/=]+$/i.test(source)) {
      return coverPlaceholder(titre, options);
    }
    const ratio = artworkRatio(options);
    if ((options.type && options.type !== 'cover') || (ratio !== null && ratio >= 1)) {
      return coverPlaceholder(titre, options);
    }
    const provenance = options.provenance ? `<span>${echapper(options.provenance)}</span>` : '';
    const fitClass = isPortraitCover(options) ? ' is-portrait-cover' : ' is-safe-contain';
    const alt = global.DetenirI18n?.t('visual.cover_alt', { title: titre || 'ce jeu' }) || `Cover de ${titre || 'ce jeu'}`;
    return `<div class="game-cover-placeholder game-cover-artwork${fitClass}" data-context-cover><img src="${echapper(source)}" alt="${echapper(alt)}" decoding="async">${provenance}</div>`;
  }

  function cacheKey(source) {
    let hash = 2166136261;
    for (let index = 0; index < source.length; index += Math.max(1, Math.floor(source.length / 2048))) {
      hash ^= source.charCodeAt(index);
      hash = Math.imul(hash, 16777619);
    }
    return `${source.length}-${(hash >>> 0).toString(16)}`;
  }

  function rgbToHsl(red, green, blue) {
    const r = red / 255; const g = green / 255; const b = blue / 255;
    const max = Math.max(r, g, b); const min = Math.min(r, g, b);
    const lightness = (max + min) / 2;
    if (max === min) return [0, 0, lightness];
    const delta = max - min;
    const saturation = lightness > .5 ? delta / (2 - max - min) : delta / (max + min);
    let hue = max === r ? (g - b) / delta + (g < b ? 6 : 0)
      : max === g ? (b - r) / delta + 2 : (r - g) / delta + 4;
    hue /= 6;
    return [hue, saturation, lightness];
  }

  function hslToRgb(hue, saturation, lightness) {
    if (!saturation) return [lightness, lightness, lightness].map(value => Math.round(value * 255));
    const q = lightness < .5 ? lightness * (1 + saturation) : lightness + saturation - lightness * saturation;
    const p = 2 * lightness - q;
    const hueChannel = value => {
      if (value < 0) value += 1;
      if (value > 1) value -= 1;
      if (value < 1 / 6) return p + (q - p) * 6 * value;
      if (value < 1 / 2) return q;
      if (value < 2 / 3) return p + (q - p) * (2 / 3 - value) * 6;
      return p;
    };
    return [hueChannel(hue + 1 / 3), hueChannel(hue), hueChannel(hue - 1 / 3)]
      .map(value => Math.round(value * 255));
  }

  function extraireAccent(image) {
    const canvas = global.document.createElement('canvas');
    canvas.width = 24; canvas.height = 24;
    const context = canvas.getContext('2d', { willReadFrequently: true });
    if (!context) return null;
    context.drawImage(image, 0, 0, 24, 24);
    const pixels = context.getImageData(0, 0, 24, 24).data;
    let red = 0; let green = 0; let blue = 0; let weight = 0;
    for (let index = 0; index < pixels.length; index += 4) {
      if (pixels[index + 3] < 180) continue;
      const hsl = rgbToHsl(pixels[index], pixels[index + 1], pixels[index + 2]);
      if (hsl[2] < .08 || hsl[2] > .93 || hsl[1] < .16) continue;
      const currentWeight = .35 + hsl[1];
      red += pixels[index] * currentWeight;
      green += pixels[index + 1] * currentWeight;
      blue += pixels[index + 2] * currentWeight;
      weight += currentWeight;
    }
    if (!weight) return null;
    const average = [red / weight, green / weight, blue / weight];
    const [hue, saturation] = rgbToHsl(...average);
    // Cette plage donne un accent décoratif visible sur #090811 sans jamais
    // l'employer comme couleur de texte courant.
    const rgb = hslToRgb(hue, Math.min(.78, Math.max(.46, saturation)), .62);
    return { css: `rgb(${rgb.join(' ')})`, channels: rgb.join(', ') };
  }

  function applyContextualAccents(root = global.document) {
    root.querySelectorAll('[data-context-cover] img, .metadata-cover-preview img').forEach(image => {
      const target = image.closest('.game-card, .detail-hero, .metadata-create-summary, .metadata-dialog');
      if (!target || image.dataset.contextAccentBound === 'true') return;
      image.dataset.contextAccentBound = 'true';
      const apply = () => {
        image.closest('.game-cover-artwork')?.classList.add('is-loaded');
        try {
          const key = cacheKey(image.currentSrc || image.src || '');
          const accent = contextualAccentCache.has(key) ? contextualAccentCache.get(key) : extraireAccent(image);
          contextualAccentCache.set(key, accent);
          if (accent) {
            target.style.setProperty('--game-accent', accent.css);
            target.style.setProperty('--game-accent-rgb', accent.channels);
          }
        } catch (_error) {
          // Le fallback Symmetry reste actif si le raster est illisible.
        }
      };
      if (image.complete && image.naturalWidth) apply(); else image.addEventListener('load', apply, { once: true });
    });
  }

  function clearContextualAccentCache() {
    const removed = contextualAccentCache.size;
    contextualAccentCache.clear();
    return removed;
  }

  global.DetenirVisuals = Object.freeze({
    ICONS, BRAND_LOGO_URL, icon, brand, coverPlaceholder, cover, artworkRatio, isPortraitCover,
    applyContextualAccents, clearContextualAccentCache,
  });
})(window);
