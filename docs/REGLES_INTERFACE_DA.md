# Règles d’interface et de direction artistique

Ce document est le guide de reprise de l’interface de Détenir. Il décrit la
direction artistique V2 introduite par le commit `4a4fa8b` et les règles à
respecter lors d’une correction, d’un nouvel écran ou de la création d’un
thème.

Les termes **doit**, **ne doit pas** et **peut** sont normatifs. En cas d’écart
entre ce guide et l’application, le comportement fonctionnel testé reste
prioritaire ; la divergence visuelle doit ensuite être corrigée ou documentée.

## 1. Ordre des priorités

Une évolution d’interface doit préserver, dans cet ordre :

1. le fonctionnement et les données de l’utilisateur ;
2. le sens des informations affichées ;
3. l’accessibilité et la navigation au clavier ;
4. le responsive et l’absence de débordement ;
5. l’identité visuelle de Détenir ;
6. les particularités esthétiques du thème actif.

Un patch purement visuel ne doit pas modifier les routes, le modèle métier, le
`CompositionPlan`, les appels API, les événements ou l’ordre d’un parcours. La
complexité interne peut être élevée, mais elle ne doit apparaître à
l’utilisateur que lorsqu’elle lui est utile.

## 2. Intention générale

Détenir est un outil local de possession, de conservation et de
matérialisation. Son interface doit évoquer subtilement :

- une fiche d’archive ;
- un inventaire ;
- une étiquette ou un cartouche ;
- une boîte et son contenu ;
- un objet de collection durable.

Cette évocation repose sur des références, des lignes, des repères, des
jaquettes, des labels condensés et des zones de métadonnées. Elle ne doit pas
devenir un skeuomorphisme lourd.

Même sans le logo et le nom « Détenir. », une capture doit rester identifiable
par sa composition, sa densité et son langage d’archive.

### Motifs à éviter

- esthétique Claude, ChatGPT, Notion ou tableau de bord SaaS ;
- succession de grandes cartes arrondies identiques ;
- boutons en forme de pilule utilisés par défaut ;
- surfaces beige/gris uniformes et sans contraste ;
- verre translucide décoratif ;
- néons RGB ou esthétique de terminal « hacker » ;
- apparence de boutique ou de launcher commercial ;
- icônes décoratives plus visibles que le texte ;
- animations qui ralentissent la compréhension.

## 3. Responsabilité des fichiers

| Fichier | Responsabilité |
| --- | --- |
| `static/css/app.css` | Structure visuelle commune, composants, densité des vues et responsive. |
| `static/css/themes.css` | Contrat de tokens, palettes, matières et surcharges propres à chaque thème. |
| `static/js/components/themes.js` | Registre unique des thèmes visibles dans l’interface. |
| `static/js/components/visuals.js` | Marque, SVG, registre d’icônes et emplacements de jaquette. |
| `static/js/components/metadata-preview.js` | Panneau contextuel de recherche, prévisualisation, choix et conflits Metadata V1. |
| `static/js/components/navigation.js` | Structure de la navigation principale. |
| `static/js/components/markdown-viewer.js` | Structure et sécurité du lecteur documentaire. |
| `static/js/views/home.js` | Composition fonctionnelle de l’accueil. |
| `static/js/views/create.js` | Parcours Créer, mono-source, multi-source et progression. |
| `static/js/views/console.js` | Structure, filtres et comportement de la Console. |
| `static/index.html` | Coque, assemblage des vues existantes et branchement des événements. |

Règles d’architecture :

- `app.css` doit employer des rôles CSS, jamais des couleurs propres à un
  thème nommé ;
- `themes.css` doit être chargé après `app.css` afin qu’un thème puisse
  surcharger complètement un composant ;
- la liste Sable/Clair/Sombre ne doit exister qu’une fois, dans `themes.js` ;
- JavaScript ne doit pas contenir de couleur ou de décision esthétique liée à
  un thème ;
- une classe de vue doit décrire son rôle (`game-card`, `detail-hero`) et non
  son apparence (`rounded-beige-card`) ;
- un nouveau gros refactor frontend n’est justifié que si la structure
  actuelle empêche réellement le changement demandé.

## 4. Typographie

Les quatre rôles sont obligatoires et définis dans `themes.css` :

```css
--font-ui
--font-display
--font-document
--font-mono
```

| Rôle | Famille souhaitée | Usages |
| --- | --- | --- |
| Interface | Helvetica / Helvetica Neue | Navigation, boutons, formulaires, paragraphes, paramètres et métadonnées. |
| Display | Oswald | Titres courts, numérotation, labels forts, sections et accents. |
| Document | Source Serif 4 | Passeport, Journal, documentation et corps du MarkdownViewer. |
| Technique | IBM Plex Mono | Console, chemins, hashes, identifiants, références, code et sorties techniques. |

Contraintes :

- aucune police distante ne doit être téléchargée ;
- toutes les piles doivent garder des fallbacks locaux lisibles ;
- Oswald ne doit jamais servir aux paragraphes ou aux longs textes ;
- la coque du MarkdownViewer reste en police d’interface, tandis que le
  document lui-même utilise la police documentaire ;
- le code inclus dans un document reste en police mono ;
- un chemin, un hash, un `source_id` ou une référence EPD ne doit pas utiliser
  la police display.

## 5. Géométrie et densité

Les valeurs communes actuelles constituent l’échelle de référence :

- espacements : `4`, `8`, `16`, `24`, `36` et `52px` ;
- largeurs de contenu : `720`, `880` et `1080px` ;
- rayons : `2`, `4` et `7px` ;
- mouvements : `130` et `210ms` ;
- repère d’archive principal : `3px`.

Un nouvel espacement ou rayon ne doit être ajouté que si aucune valeur de
l’échelle ne convient.

Une carte ne doit être utilisée que si le bloc représente réellement un objet,
une sélection ou une action autonome. Pour structurer une page, préférer :

- une section ouverte ;
- une ligne horizontale ou verticale ;
- une colonne ;
- une différence de densité ;
- une surface structurante unique ;
- un panneau asymétrique.

Les ombres sont réservées aux éléments qui doivent sembler physiquement
séparés, notamment une page documentaire ou une jaquette. Les pilules sont
réservées aux contrôles dont la forme capsule a un sens ; elles ne sont pas le
style par défaut des boutons et statuts.

## 6. Couleurs, surfaces et états

Les composants communs utilisent exclusivement les rôles de `themes.css` :

- fonds : `--bg`, `--surface`, `--surface-raised`, `--surface-soft` ;
- textes : `--text`, `--text-secondary`, `--text-muted` ;
- action : `--accent`, `--accent-strong`, `--accent-contrast` ;
- états : `--success`, `--warning`, `--danger`, `--unknown` et leurs variantes
  `-soft` ;
- structure : `--border`, `--border-strong`, `--archive-line` ;
- document : `--document-bg`, `--document-text` ;
- Console : `--terminal-bg`, `--terminal-surface`, `--terminal-text`,
  `--terminal-muted` ;
- jaquette : `--cover-start`, `--cover-end`, `--cover-ink` ;
- matière : `--app-texture`, `--shadow-sm`, `--shadow-md`.

Les couleurs hexadécimales des thèmes ont pour source de vérité
`static/css/themes.css` et ne doivent pas être dupliquées ici ou dans les vues.

Un état Sain, Attention, Erreur ou Inconnu doit être reconnaissable par au
moins deux signaux parmi : couleur, texte, point, ligne ou icône. La couleur
seule ne suffit pas. Les états doivent rester compacts et ne pas devenir de
gros badges arrondis.

Le contraste visé est au minimum de `4.5:1` pour le texte courant et `3:1` pour
les grands textes et composants d’interface pertinents.

## 7. Signature de marque et icônes

La marque s’écrit **Détenir.** avec son point final. Le mot utilise le rôle UI,
un poids fort et un espacement serré. Le point constitue une signature et peut
être repris discrètement comme repère visuel.

Le logo applicatif est fourni par `assets/branding/detenir-logo.png` et branché
dans `visuals.js` sans modifier les vues métier. Le symbole CSS historique reste
le fallback hors ligne lorsque l’asset ne peut pas être chargé. L’image est
décorative dans le lockup, dont le texte « Détenir. » porte le nom accessible.

Les icônes doivent :

- provenir du registre SVG existant ;
- rester secondaires au libellé ;
- avoir un `aria-label` lorsqu’elles portent seules une action ;
- être masquées aux technologies d’assistance lorsqu’elles sont décoratives ;
- ne pas dépendre d’une bibliothèque ou d’un service externe.

## 8. Composants communs

### Navigation

- conserver les destinations et le fonctionnement actuels ;
- garder une barre compacte, persistante et rectangulaire ;
- signaler la page active par une ligne d’accent et `aria-current="page"` ;
- utiliser des transitions sobres ;
- sur une fenêtre étroite, réduire le texte avant de casser la structure.

### Boutons

- l’action primaire doit être immédiatement identifiable ;
- une vue ne doit pas multiplier les actions primaires concurrentes ;
- les actions secondaires peuvent rester ouvertes ou transparentes ;
- les actions dangereuses doivent être isolées et explicitement nommées ;
- le focus clavier doit toujours rester visible.

### Formulaires

- un champ doit conserver un label explicite ;
- un chemin en lecture seule doit rester sélectionnable et lisible ;
- l’action « Choisir… » doit rester accolée au champ concerné ;
- ne pas remplacer une liste, une case à cocher ou un menu fonctionnel par un
  élément purement décoratif.

### Jaquettes et références

- la jaquette est l’ancrage visuel principal d’un jeu dans la Bibliothèque et
  la Fiche ;
- sans image, utiliser le placeholder centralisé dans `visuals.js` ;
- une référence EPD est secondaire, compacte et en police mono ;
- un futur service de jaquettes ne doit pas conditionner l’accès aux données
  locales.

### Métadonnées facultatives

- l’enrichissement reste une action secondaire de l’Analyse et de la Fiche ;
  il ne doit créer ni route principale ni étape obligatoire dans Créer ;
- la recherche, les candidats et la prévisualisation vivent dans le panneau
  léger centralisé par `metadata-preview.js` ;
- aucune donnée distante ne doit être appliquée sans validation explicite ;
- une donnée locale existante reste sélectionnée par défaut et tout conflit
  local/distant doit être nommé par du texte, pas seulement par une couleur ;
- les sources et confiances des valeurs appliquées restent consultables dans
  les détails techniques de la Fiche ;
- une cover de cache peut occuper l’emplacement existant, mais ne doit jamais
  être présentée comme un document durable de l’Exemplaire ;
- lors d’une création initiale, seuls les champs descriptifs explicitement
  choisis peuvent compléter le Passeport, dans une section séparée qui conserve
  leur provenance ; ni la cover ni son chemin de cache n’y sont inscrits ;
- enrichir une Fiche existante ne doit jamais réécrire silencieusement le
  Passeport ou invalider les manifestes BagIt ;
- le réseau ne doit pas être nécessaire pour analyser, créer, ouvrir une Fiche
  ou réafficher une cover déjà mise en cache ;
- l’absence de résultat, de réseau ou de cover conserve les parcours locaux et
  le placeholder existants.

## 9. Règles par écran

### Accueil

- conserver l’ordre : Créer, Analyser, Bibliothèque, santé, outils secondaires,
  accès techniques ;
- présenter Créer comme l’action principale et Analyser comme sa voisine ;
- employer une composition éditoriale et asymétrique, pas une grille de
  dashboard ;
- conserver les informations techniques dans une zone plus discrète ;
- garder la signature « LOCAL / DURABLE / VÉRIFIABLE » comme repère secondaire.

### Bibliothèque

- donner plus de poids à la jaquette qu’aux détails techniques ;
- prioriser titre, plateforme, provenance, santé et version ;
- afficher les jeux comme des objets de collection, pas comme une table de base
  de données ni une boutique ;
- conserver recherche, filtres, clavier et ouverture de fiche ;
- utiliser des rangées ouvertes et des séparateurs plutôt qu’une succession de
  cartes flottantes.

### Fiche Exemplaire

- commencer par jaquette, identité, titre, plateforme, provenance et état ;
- placer ensuite les actions principales ;
- séparer visuellement Composition, Documentation, Versions, Audit et détails
  techniques ;
- rendre l’emplacement lisible sans lui donner la priorité sur l’identité ;
- conserver les données techniques, mais dans un niveau secondaire.
- conserver « Enrichir les informations » comme action secondaire et afficher
  les valeurs appliquées sans réécrire l’identité locale de l’Exemplaire.

### Créer

Le parcours fonctionnel ne doit pas changer. Les étapes visibles sont Contenu,
Reconnaissance et Composition ; l’étape active utilise aussi
`aria-current="step"`.

Le cas mono-source doit rester simple. Il montre principalement :

```text
Source principale
[nom du jeu ou de l’élément]

Provenance
GOG — confiance moyenne

Type
Installation locale

Emplacement
/chemin/local

[Ajouter une autre source]
```

Règles sémantiques impératives :

- **Provenance** signifie GOG, Steam, Epic, ajout manuel ou inconnue ;
- **Type** signifie installation locale, installateur, document ou autre type
  physique ;
- **Emplacement** contient uniquement le chemin ;
- un chemin ne doit jamais être présenté comme une provenance ;
- `product_id`, `confidence`, `detected_by`, `evidence` et `source_id` doivent
  être conservés dans une section de détails ;
- les contrôles multi-source ne deviennent dominants que lorsqu’au moins deux
  sources ont réellement été ajoutées ;
- « Ajouter une autre source » ne doit pas effacer ou reconstruire le brouillon ;
- recherche, groupes, cases à cocher, inclusion en masse et menus déroulants de
  composition doivent rester utilisables.

### Analyser

- expliciter qu’il s’agit d’une lecture seule ;
- distinguer le choix du dossier du résultat reconnu ;
- afficher séparément provenance, confiance, type et nombre de fichiers ;
- ne pas donner l’impression qu’un Exemplaire a déjà été créé.
- proposer l’enrichissement uniquement après une analyse réussie, comme action
  secondaire qui ne concurrence pas la poursuite vers Créer.

### Paramètres

- garder des groupes ouverts et lisibles ;
- générer les choix de thème depuis `DetenirThemes.choices()` ;
- présenter pour chaque thème un nom et une intention ;
- signaler la sélection par une ligne ou un repère, pas par une grosse carte.

### Console

- utiliser IBM Plex Mono pour le terminal, les filtres et les détails ;
- favoriser une forte densité et des lignes sèches ;
- distinguer INFO, SUCCESS, WARNING et ERROR par texte et bordure ;
- conserver un fond distinct, minéral, sans noir absolu ni néon ;
- ne jamais ajouter de champ de commande ou d’accès arbitraire aux fichiers ;
- conserver l’ouverture dans une fenêtre externe et le même buffer partagé.

### MarkdownViewer

- séparer nettement la coque d’interface de la page documentaire ;
- limiter la largeur de lecture à environ `720px` ;
- employer Source Serif 4 pour le document et IBM Plex Mono pour le code ;
- conserver une marge confortable et une hiérarchie éditoriale ;
- préserver l’échappement HTML et le refus des liens dangereux ;
- ne pas transformer le lecteur en lecteur de chemin arbitraire.

### Matérialiser et outils techniques

- garder la tâche principale et ses conséquences clairement expliquées ;
- présenter les chemins et résultats techniques sans concurrencer l’action ;
- ne jamais suggérer que l’original sera déplacé lorsque seule une copie est
  créée ;
- une DA ne doit pas simuler une fonction non implémentée.

## 10. Thèmes actuels

### Sable

Doit évoquer le papier, l’archive, la chaleur et une matière physique. Il ne
doit pas devenir un beige SaaS uniforme. L’accent rouille doit rester franc.

### Clair

Doit être éditorial, net et précis, avec des surfaces blanches bien séparées et
des traits visibles. Il ne doit pas être un simple Sable désaturé.

### Sombre

Doit être dense, minéral, élégant et légèrement technique. Il évite le noir
absolu, le bleu néon et les codes RGB gamer. Son accent est un orange brûlé.

## 11. Ajouter ou remplacer un thème

Un thème futur peut modifier complètement l’apparence tout en conservant le
contrat fonctionnel.

1. Ajouter une seule entrée `{ id, label, intent }` dans `THEMES`, dans
   `static/js/components/themes.js`.
2. Ajouter un bloc `html[data-theme="identifiant"]` dans
   `static/css/themes.css`.
3. Définir tous les rôles de couleur, surface, document, Console, jaquette,
   texture et ombre utilisés par le contrat.
4. Ajouter, immédiatement après ce bloc, les surcharges de composants propres
   au thème en les préfixant par `html[data-theme="identifiant"]`.
5. Ne pas ajouter de condition correspondante dans les vues ou l’écran
   Paramètres : celui-ci lit automatiquement le registre.
6. Mettre à jour le test des identifiants attendus dans
   `tests/test_design_system.js`.
7. Contrôler les neuf vues de référence dans le nouveau thème.

Un thème ne doit pas :

- modifier le DOM pour une simple décision esthétique ;
- changer le sens d’un état ou d’une provenance ;
- cacher une action disponible dans les autres thèmes ;
- casser le focus, les labels, le responsive ou `prefers-reduced-motion` ;
- charger une police, une image ou une librairie distante.

Si une variation nécessite une structure réellement différente, créer d’abord
un composant commun sémantique, puis le styler par thème. Ne pas dupliquer une
vue métier entière.

## 12. Responsive, accessibilité et motion

- aucune vue ne doit provoquer de défilement horizontal à `390px` ;
- les largeurs `390`, `540`, `760` et `980px` constituent les contrôles de
  référence ;
- les seuils existants `720`, `620`, `560` et `390px` doivent être réutilisés
  avant d’ajouter un breakpoint ;
- le texte doit rester lisible sans zoom et les chemins doivent pouvoir se
  couper proprement ;
- toutes les actions doivent rester accessibles au clavier ;
- les focus utilisent `:focus-visible` et ne doivent jamais être supprimés sans
  remplacement ;
- les boutons icône seuls exigent un nom accessible ;
- les régions dynamiques importantes conservent leurs attributs `aria-live` ;
- la structure des titres doit rester logique ;
- toute animation doit respecter `prefers-reduced-motion: reduce` ;
- les micro-interactions peuvent signaler focus, sélection, navigation ou
  changement d’état, jamais retarder une action.

## 13. Vérification obligatoire

Après une modification d’interface, lancer au minimum :

```bash
python3 -m unittest discover -s tests -v
python3 -m pytest -q
node tests/test_create_ui.js
node tests/test_console_ui.js
node tests/test_markdown_viewer.js
node tests/test_metadata_ui.js
node tests/test_ui_architecture.js
node tests/test_design_system.js
```

Exécuter également `node --check` sur tous les fichiers JavaScript modifiés et
sur leurs tests, puis compiler Python :

```bash
PYTHONPYCACHEPREFIX=/private/tmp/detenir-pycache \
  python3 -m compileall -q -x '(^|/)\.venv/' .
```

Pour un changement visuel notable, lancer réellement pywebview et contrôler :

- Accueil ;
- Bibliothèque ;
- Fiche ;
- Créer ;
- Analyser ;
- Paramètres ;
- Console ;
- MarkdownViewer ;
- Matérialiser ;
- les thèmes Sable, Sombre et Clair ;
- les largeurs `390`, `540` et `980px` ;
- lisibilité, contraste, focus, polices calculées et débordements.

La référence actuelle est de 155 tests Python et six suites Node. Ce nombre
peut augmenter ; il ne doit pas diminuer sans justification explicite.

`data/collection.json` contient des données utilisateur et ne doit jamais être
ajouté à un commit de code ou de documentation.

## 14. Définition de terminé

Avant de considérer une évolution d’interface terminée, vérifier :

- [ ] parcours et navigation inchangés sauf demande fonctionnelle explicite ;
- [ ] vocabulaire Provenance / Type / Emplacement correct ;
- [ ] cas mono-source toujours simple et multi-source toujours disponible ;
- [ ] aucune fonction simulée ;
- [ ] pas de nouvelle dépendance distante ;
- [ ] enrichissement metadata facultatif, explicite et sans mutation BagIt ;
- [ ] cover de cache et placeholder fonctionnels hors ligne ;
- [ ] rôles typographiques respectés ;
- [ ] pas de retour aux grandes cartes et pilules génériques ;
- [ ] états identifiables sans dépendre uniquement de la couleur ;
- [ ] thème Sable, Clair et Sombre cohérents ;
- [ ] thème futur encore ajoutable depuis le registre et la feuille dédiée ;
- [ ] focus, labels, `aria` et `prefers-reduced-motion` préservés ;
- [ ] aucun débordement aux largeurs de référence ;
- [ ] tests Python, Node, syntaxe et compilation verts ;
- [ ] contrôle pywebview effectué si l’apparence a changé ;
- [ ] `README.md` et ce guide mis à jour si le contrat évolue ;
- [ ] `data/collection.json` absent du commit.
