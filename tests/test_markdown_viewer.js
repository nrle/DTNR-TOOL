'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const script = fs.readFileSync(new URL('../static/js/components/markdown-viewer.js', `file://${__filename}`), 'utf8');
const contexte = { window: {} };
vm.createContext(contexte);
vm.runInContext(script, contexte);
const viewer = contexte.window.DetenirMarkdownViewer;

const markdown = `# POSTAL

Texte **important** et *italique* avec \`code\`.

- Premier
- Second

1. Étape une
2. Étape deux

> Citation

---

\`\`\`
<balise> brute
\`\`\`

[Site sûr](https://example.org/page?a=1&b=2)`;
const rendu = viewer.renderMarkdown(markdown);
for (const attendu of ['<h1>POSTAL</h1>', '<strong>important</strong>', '<em>italique</em>', '<code>code</code>', '<ul>', '<ol>', '<blockquote>', '<hr>', '<pre><code>', 'href="https://example.org/page?a=1&amp;b=2"']) {
  assert.match(rendu, new RegExp(attendu.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));
}

const dangereux = viewer.renderMarkdown('<script>alert(1)</script>\n\n[x](javascript:alert(1))\n\n[x](file:///etc/passwd)');
assert.match(dangereux, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/);
assert.doesNotMatch(dangereux, /<script>|href="javascript:|href="file:/);
assert.equal(viewer.isSafeLink('javascript:alert(1)'), null);
assert.equal(viewer.isSafeLink('https://example.org'), 'https://example.org');

const composant = viewer.render({
  title: 'PASSEPORT.md', content: markdown, backLabel: 'Fiche de l’exemplaire', canOpenExternal: true,
});
assert.match(composant, /class="screen markdown-viewer"/);
assert.match(composant, /data-close-document/);
assert.match(composant, /PASSEPORT\.md/);
assert.match(composant, /data-open-document-externe/);

console.log('MarkdownViewer : rendu générique et protections de sécurité vérifiés.');
