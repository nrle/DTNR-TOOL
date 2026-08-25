'use strict';

/* Lecteur Markdown générique et volontairement limité à du HTML sûr. */
(function initialiserMarkdownViewer(global) {
  function echapper(valeur) {
    return String(valeur ?? '').replace(/[&<>"']/g, caractere => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    })[caractere]);
  }

  function lienSur(raw) {
    const valeur = String(raw || '').trim();
    return /^https?:\/\/[^\s<>"']+$/i.test(valeur) ? valeur : null;
  }

  function inline(texte) {
    const jetons = [];
    let rendu = echapper(texte).replace(/`([^`]+)`/g, (_, code) => {
      const jeton = `\u0000CODE${jetons.length}\u0000`;
      jetons.push(`<code>${code}</code>`);
      return jeton;
    });
    rendu = rendu.replace(/\[([^\]]+)\]\(([^\s)]+)\)/g, (_, label, url) => {
      // Le texte a déjà été échappé : restaurer seulement « & » pour ne pas
      // doubler l'encodage des paramètres d'un lien HTTP(S).
      const destination = lienSur(url.replace(/&amp;/g, '&'));
      return destination
        ? `<a href="${echapper(destination)}" target="_blank" rel="noopener noreferrer">${label}</a>`
        : `${label} (${echapper(url)})`;
    });
    rendu = rendu.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    rendu = rendu.replace(/(^|[^*])\*([^*]+)\*/g, '$1<em>$2</em>');
    jetons.forEach((jeton, index) => {
      rendu = rendu.replace(`\u0000CODE${index}\u0000`, jeton);
    });
    return rendu;
  }

  function renderMarkdown(markdown) {
    const lignes = String(markdown || '').replace(/\r\n?/g, '\n').split('\n');
    const blocs = [];
    let paragraphe = [];
    let liste = null;
    let code = null;
    const viderParagraphe = () => {
      if (paragraphe.length) blocs.push(`<p>${inline(paragraphe.join(' '))}</p>`);
      paragraphe = [];
    };
    const viderListe = () => {
      if (liste) {
        blocs.push(`<${liste.type}>${liste.items.map(item => `<li>${inline(item)}</li>`).join('')}</${liste.type}>`);
      }
      liste = null;
    };

    for (const ligne of lignes) {
      if (/^```/.test(ligne)) {
        viderParagraphe(); viderListe();
        if (code === null) code = [];
        else { blocs.push(`<pre><code>${echapper(code.join('\n'))}</code></pre>`); code = null; }
        continue;
      }
      if (code !== null) { code.push(ligne); continue; }
      if (!ligne.trim()) { viderParagraphe(); viderListe(); continue; }
      if (/^\s{0,3}([-*_])(?:\s*\1){2,}\s*$/.test(ligne)) {
        viderParagraphe(); viderListe(); blocs.push('<hr>'); continue;
      }
      const titre = ligne.match(/^(#{1,6})\s+(.+)$/);
      const item = ligne.match(/^\s*[-*+]\s+(.+)$/);
      const itemOrdonne = ligne.match(/^\s*\d+[.)]\s+(.+)$/);
      if (titre) {
        viderParagraphe(); viderListe();
        const niveau = titre[1].length;
        blocs.push(`<h${niveau}>${inline(titre[2])}</h${niveau}>`);
        continue;
      }
      if (item || itemOrdonne) {
        viderParagraphe();
        const type = itemOrdonne ? 'ol' : 'ul';
        if (liste && liste.type !== type) viderListe();
        if (!liste) liste = { type, items: [] };
        liste.items.push((item || itemOrdonne)[1]);
        continue;
      }
      if (/^>\s?/.test(ligne)) {
        viderParagraphe(); viderListe();
        blocs.push(`<blockquote>${inline(ligne.replace(/^>\s?/, ''))}</blockquote>`);
        continue;
      }
      paragraphe.push(ligne.trim());
    }
    if (code !== null) blocs.push(`<pre><code>${echapper(code.join('\n'))}</code></pre>`);
    viderParagraphe(); viderListe();
    return blocs.join('') || '<p>Ce document est vide.</p>';
  }

  function render(options = {}) {
    const titre = options.title || 'Document';
    const retour = options.backLabel || 'Retour';
    const origine = options.subtitle || 'Lecture seule — document conservé dans cet Exemplaire.';
    return `<div class="screen markdown-viewer">
      <button type="button" class="back" data-close-document>← ${echapper(retour)}</button>
      <h2 class="screen-title">${echapper(titre)}</h2>
      <div class="screen-sub">${echapper(origine)}</div>
      ${options.error
        ? `<div class="notice">${echapper(options.error)}</div>`
        : `<article class="markdown-reader">${renderMarkdown(options.content)}</article>`}
      ${options.canOpenExternal
        ? `<button type="button" class="secondary-btn" data-open-document-externe="${echapper(options.document || titre)}">Ouvrir avec l’application système</button>`
        : ''}
    </div>`;
  }

  global.DetenirMarkdownViewer = Object.freeze({ render, renderMarkdown, isSafeLink: lienSur });
})(window);
