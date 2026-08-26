'use strict';

/* Vue de la Console d'activité : aucun champ de commande, aucun accès fichier. */
(function initialiserConsoleView(global) {
  const CATEGORIES = [
    'application', 'analyse', 'creation', 'audit', 'versions',
    'restauration', 'materialisation', 'maintenance', 'metadata', 'external_tool',
  ];

  function echapper(valeur) {
    return String(valeur ?? '').replace(/[&<>"']/g, caractere => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    })[caractere]);
  }

  function traduire(key, fallback, variables = {}) {
    const value = global.DetenirI18n?.t(key, variables);
    if (value && value !== key) return value;
    return String(fallback).replace(/\{([a-zA-Z0-9_]+)\}/g, (match, name) => (
      Object.prototype.hasOwnProperty.call(variables, name) ? String(variables[name]) : match
    ));
  }

  function traduireMessage(message) {
    const source = String(message ?? '');
    const audit = source.match(/^Audit de (.+)…$/);
    if (audit) return traduire('console.audit_named', `Audit de ${audit[1]}…`, { title: audit[1] });
    return global.DetenirI18n?.translateText(source) || source;
  }

  function createState(options = {}) {
    return {
      entries: [], lastId: 0, level: 'ALL', category: 'ALL', query: '',
      autoscroll: true, technical: false, initialized: false,
      external: Boolean(options.external),
    };
  }

  function filterEntries(entries, state) {
    const recherche = String(state.query || '').trim().toLocaleLowerCase(global.DetenirI18n?.getLocale?.() || 'fr');
    return (entries || []).filter(entree => {
      if (!state.technical && entree.level === 'DEBUG') return false;
      if (state.level === 'INFO' && !['INFO', 'SUCCESS'].includes(entree.level)) return false;
      if (!['ALL', 'INFO'].includes(state.level) && entree.level !== state.level) return false;
      if (state.category !== 'ALL' && entree.category !== state.category) return false;
      if (!recherche) return true;
      const texte = `${entree.message || ''} ${entree.category || ''} ${JSON.stringify(entree.details || '')}`.toLocaleLowerCase(global.DetenirI18n?.getLocale?.() || 'fr');
      return texte.includes(recherche);
    });
  }

  function heure(timestamp) {
    const correspondance = String(timestamp || '').match(/T(\d{2}:\d{2}:\d{2})/);
    return correspondance ? correspondance[1] : '--:--:--';
  }

  function render(state) {
    const entrees = filterEntries(state.entries, state);
    const boutons = [
      ['ALL', traduire('console.all', 'Tous')],
      ['INFO', 'Info'],
      ['WARNING', traduire('console.warnings', 'Avertissements')],
      ['ERROR', traduire('console.errors', 'Erreurs')],
    ].map(([niveau, libelle]) => `<button type="button" class="console-filter ${state.level === niveau ? 'active' : ''}" data-console-level="${niveau}">${echapper(libelle)}</button>`).join('');
    const options = CATEGORIES.map(categorie => `<option value="${categorie}" ${state.category === categorie ? 'selected' : ''}>${categorie}</option>`).join('');
    const lignes = entrees.map(entree => {
      const niveauClasse = ['debug', 'info', 'warning', 'error', 'success'].includes(String(entree.level).toLowerCase())
        ? String(entree.level).toLowerCase()
        : 'info';
      return `<div class="console-entry console-${niveauClasse}" data-console-entry="${Number(entree.id) || 0}">
      <div class="console-entry-meta"><time>${heure(entree.timestamp)}</time><span class="console-level">${echapper(entree.level)}</span><span class="console-category">${echapper(entree.category)}</span></div>
      <div class="console-message">${echapper(traduireMessage(entree.message))}</div>
      ${state.technical && entree.details ? `<details class="console-details"><summary>${echapper(traduire('console.technical_details', 'Détails techniques'))}</summary><pre data-i18n-ignore>${echapper(JSON.stringify(entree.details, null, 2))}</pre></details>` : ''}
    </div>`;
    }).join('');

    return `<div class="screen console-screen">
      ${state.external ? '' : `<button type="button" class="back" data-back="parametres">← ${echapper(traduire('nav.settings', 'Paramètres'))}</button>`}
      <h2 class="screen-title">${echapper(traduire('route.console', 'Console'))}</h2>
      <div class="screen-sub">${state.external
        ? echapper(traduire('console.external_subtitle', 'Fenêtre de surveillance indépendante — elle partage l’activité de Détenir en direct.'))
        : echapper(traduire('console.subtitle', 'Activité technique de cette session — ce visualiseur n’est pas un terminal système.'))}</div>
      <div class="console-toolbar" role="toolbar" aria-label="${echapper(traduire('console.filters', 'Filtres de la Console'))}">${boutons}</div>
      <div class="console-controls">
        <input id="console-search" type="search" value="${echapper(state.query)}" placeholder="${echapper(traduire('console.search', 'Rechercher dans l’activité…'))}" aria-label="${echapper(traduire('console.search_aria', 'Rechercher dans la Console'))}">
        <select id="console-category" aria-label="${echapper(traduire('console.category', 'Filtrer par catégorie'))}"><option value="ALL">${echapper(traduire('console.all_categories', 'Toutes les catégories'))}</option>${options}</select>
      </div>
      <div class="console-options">
        <label><input type="checkbox" id="console-autoscroll" ${state.autoscroll ? 'checked' : ''}> ${echapper(traduire('console.autoscroll', 'Défilement automatique'))}</label>
        <label><input type="checkbox" id="console-technical" ${state.technical ? 'checked' : ''}> ${echapper(traduire('console.technical', 'Afficher les détails techniques'))}</label>
      </div>
      <div class="console-terminal" id="console-terminal" role="log" aria-live="polite" aria-label="${echapper(traduire('console.activity', 'Activité de Détenir'))}">
        ${lignes || `<div class="console-empty">${echapper(traduire('console.empty', 'Aucune activité ne correspond aux filtres.'))}</div>`}
      </div>
      <div class="console-actions">
        ${state.external ? '' : `<button type="button" class="secondary-btn" id="btn-console-external">${echapper(traduire('console.external', 'Ouvrir dans une fenêtre séparée'))}</button>`}
        <button type="button" class="secondary-btn" id="btn-console-clear">${echapper(traduire('common.clear', 'Vider'))}</button>
        <button type="button" class="secondary-btn" id="btn-console-copy">${echapper(traduire('common.copy', 'Copier'))}</button>
      </div>
    </div>`;
  }

  function isNearBottom(element, marge = 48) {
    if (!element) return true;
    return element.scrollHeight - element.scrollTop - element.clientHeight <= marge;
  }

  function createController(options) {
    let pollingTimer = null;
    let pollingEnCours = false;
    const etat = () => options.getState();

    function stop() {
      if (pollingTimer !== null) global.clearInterval(pollingTimer);
      pollingTimer = null;
    }

    function rerender(forceBas = false) {
      const ancienTerminal = global.document.getElementById('console-terminal');
      const procheDuBas = isNearBottom(ancienTerminal);
      const anciennePosition = ancienTerminal ? ancienTerminal.scrollTop : 0;
      const actif = global.document.activeElement;
      const actifId = actif && actif.id;
      const selection = actif && typeof actif.selectionStart === 'number'
        ? [actif.selectionStart, actif.selectionEnd]
        : null;
      options.render();
      const nouveauTerminal = global.document.getElementById('console-terminal');
      if (nouveauTerminal) {
        if (etat().autoscroll && (forceBas || procheDuBas)) {
          nouveauTerminal.scrollTop = nouveauTerminal.scrollHeight;
        } else {
          nouveauTerminal.scrollTop = anciennePosition;
        }
      }
      if (actifId) {
        const nouvelActif = global.document.getElementById(actifId);
        if (nouvelActif) {
          nouvelActif.focus();
          if (selection && nouvelActif.setSelectionRange) nouvelActif.setSelectionRange(...selection);
        }
      }
    }

    async function refresh(force = false) {
      if (!options.isActive() || pollingEnCours) return;
      pollingEnCours = true;
      const consoleState = etat();
      try {
        const resultat = await options.getApi().get_console_entries(consoleState.lastId, 200);
        const nouvelles = Array.isArray(resultat?.entries) ? resultat.entries : [];
        if (nouvelles.length) {
          const parId = new Map(consoleState.entries.map(entree => [entree.id, entree]));
          nouvelles.forEach(entree => parId.set(entree.id, entree));
          consoleState.entries = [...parId.values()].sort((a, b) => a.id - b.id).slice(-1000);
          consoleState.lastId = Math.max(consoleState.lastId, ...nouvelles.map(entree => Number(entree.id) || 0));
        } else if (resultat && Number(resultat.last_id) > consoleState.lastId) {
          consoleState.lastId = Number(resultat.last_id);
        }
        if (force || nouvelles.length || !consoleState.initialized) {
          consoleState.initialized = true;
          rerender(force);
        }
      } catch (erreur) {
        if (!consoleState.initialized) {
          consoleState.initialized = true;
          consoleState.entries = [{
            id: -1, timestamp: new Date().toISOString(), level: 'ERROR', category: 'application',
            message: `Console inaccessible : ${erreur}`,
          }];
          rerender(true);
        }
      } finally {
        pollingEnCours = false;
      }
    }

    function start() {
      stop();
      refresh(true);
      pollingTimer = global.setInterval(() => {
        if (!options.isActive()) { stop(); return; }
        refresh();
      }, 750);
    }

    function attachEvents() {
      const consoleState = etat();
      global.document.querySelectorAll('[data-console-level]').forEach(button => {
        button.onclick = () => {
          consoleState.level = button.getAttribute('data-console-level') || 'ALL';
          rerender();
        };
      });
      const recherche = global.document.getElementById('console-search');
      if (recherche) recherche.oninput = () => {
        consoleState.query = recherche.value;
        rerender();
      };
      const categorie = global.document.getElementById('console-category');
      if (categorie) categorie.onchange = () => {
        consoleState.category = categorie.value;
        rerender();
      };
      const autoscroll = global.document.getElementById('console-autoscroll');
      if (autoscroll) autoscroll.onchange = () => {
        consoleState.autoscroll = autoscroll.checked;
        if (autoscroll.checked) rerender(true);
      };
      const technique = global.document.getElementById('console-technical');
      if (technique) technique.onchange = () => {
        consoleState.technical = technique.checked;
        rerender();
      };
      const vider = global.document.getElementById('btn-console-clear');
      if (vider) vider.onclick = async () => {
        vider.disabled = true;
        try {
          const resultat = await options.getApi().clear_console();
          if (!resultat || !resultat.succes) throw new Error(resultat?.erreur || 'nettoyage impossible');
          consoleState.entries = [];
          rerender(true);
          options.toast('Console vidée');
        } catch (erreur) {
          vider.disabled = false;
          options.toast('Impossible de vider la Console : ' + erreur, 'error');
        }
      };
      const copier = global.document.getElementById('btn-console-copy');
      if (copier) copier.onclick = async () => {
        const texte = filterEntries(consoleState.entries, consoleState)
          .map(entree => `${String(entree.timestamp || '').slice(11, 19)}  ${entree.level}  [${entree.category}] ${entree.message}`)
          .join('\n');
        try {
          if (global.navigator.clipboard && global.navigator.clipboard.writeText) {
            await global.navigator.clipboard.writeText(texte);
          } else {
            const zone = global.document.createElement('textarea');
            zone.value = texte; global.document.body.appendChild(zone); zone.select();
            global.document.execCommand('copy'); global.document.body.removeChild(zone);
          }
          options.toast('Activité visible copiée');
        } catch (erreur) {
          options.toast('Copie impossible : ' + erreur, 'error');
        }
      };
      const externe = global.document.getElementById('btn-console-external');
      if (externe) externe.onclick = async () => {
        externe.disabled = true;
        try {
          const resultat = await options.getApi().ouvrir_console_externe();
          if (!resultat || !resultat.succes) {
            throw new Error(resultat?.erreur || 'ouverture impossible');
          }
          options.toast(
            resultat.deja_ouverte
              ? 'Fenêtre Console remise au premier plan'
              : 'Console ouverte dans une fenêtre séparée'
          );
        } catch (erreur) {
          externe.disabled = false;
          options.toast('Ouverture impossible : ' + erreur, 'error');
        }
      };
    }

    return Object.freeze({ start, stop, refresh, attachEvents });
  }

  global.DetenirConsoleView = Object.freeze({
    CATEGORIES, createState, filterEntries, traduireMessage, render, isNearBottom, createController,
  });
})(window);
