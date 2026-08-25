'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const lire = chemin => fs.readFileSync(new URL(chemin, `file://${__filename}`), 'utf8');
const consoleScript = lire('../static/js/views/console.js');
const html = lire('../static/index.html');
const mainScript = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].at(-1)?.[1] || '';

const contexte = { window: {} };
vm.createContext(contexte);
vm.runInContext(consoleScript, contexte);
const ConsoleView = contexte.window.DetenirConsoleView;
assert.ok(ConsoleView.CATEGORIES.includes('metadata'));

const state = ConsoleView.createState();
state.entries = [
  { id: 1, timestamp: '2026-08-24T16:42:01+02:00', level: 'INFO', category: 'analyse', message: 'Analyse de POSTAL…' },
  { id: 2, timestamp: '2026-08-24T16:42:02+02:00', level: 'WARNING', category: 'analyse', message: 'Identifiant GOG non disponible' },
  { id: 3, timestamp: '2026-08-24T16:42:03+02:00', level: 'ERROR', category: 'audit', message: 'Audit interrompu' },
  { id: 4, timestamp: '2026-08-24T16:42:04+02:00', level: 'DEBUG', category: 'external_tool', message: 'Détail futur Arrrr' },
];

let rendu = ConsoleView.render(state);
assert.match(rendu, /Console/);
assert.match(rendu, /Analyse de POSTAL/);
assert.match(rendu, /Identifiant GOG non disponible/);
assert.doesNotMatch(rendu, /Détail futur Arrrr/);
assert.match(rendu, /id="console-autoscroll" checked/);
assert.match(rendu, /id="btn-console-clear"/);
assert.match(rendu, /id="btn-console-copy"/);
assert.match(rendu, /id="btn-console-external"/);
assert.match(rendu, /Ouvrir dans une fenêtre séparée/);
assert.match(rendu, /data-back="parametres"/);
assert.doesNotMatch(rendu, /prompt|commande|shell-input/);

state.level = 'ERROR';
assert.deepEqual(Array.from(ConsoleView.filterEntries(state.entries, state), entree => entree.id), [3]);
state.level = 'ALL';
state.category = 'analyse';
assert.deepEqual(Array.from(ConsoleView.filterEntries(state.entries, state), entree => entree.id), [1, 2]);
state.query = 'gog';
assert.deepEqual(Array.from(ConsoleView.filterEntries(state.entries, state), entree => entree.id), [2]);
state.category = 'ALL'; state.query = ''; state.technical = true;
assert.equal(ConsoleView.filterEntries(state.entries, state).length, 4);

assert.equal(ConsoleView.isNearBottom({ scrollHeight: 500, scrollTop: 300, clientHeight: 180 }), true);
assert.equal(ConsoleView.isNearBottom({ scrollHeight: 500, scrollTop: 100, clientHeight: 180 }), false);

const externe = ConsoleView.createState({ external: true });
externe.entries = state.entries;
const renduExterne = ConsoleView.render(externe);
assert.match(renduExterne, /Fenêtre de surveillance indépendante/);
assert.doesNotMatch(renduExterne, /btn-console-external|data-back="parametres"/);
assert.match(renduExterne, /id="console-terminal"/);

assert.match(consoleScript, /get_console_entries\(consoleState\.lastId, 200\)/);
assert.match(consoleScript, /setInterval\([\s\S]*750/);
assert.match(consoleScript, /clear_console\(\)/);
assert.match(consoleScript, /consoleState\.autoscroll/);
assert.match(consoleScript, /ouvrir_console_externe\(\)/);
assert.match(mainScript, /btn-open-console[\s\S]*go\('console'\)/);
assert.match(mainScript, /consoleController\.attachEvents\(\)/);
assert.match(mainScript, /window\.location\.hash === '#console-externe'/);
assert.match(mainScript, /CONSOLE_EXTERNE[\s\S]*go\('console'\)/);

console.log('Console UI : affichage, filtres, polling, autoscroll, vidage et retour vérifiés.');
