# Détenir — 1.0.0

Détenir est une application locale de préservation de jeux. Son objet central
est l’**Exemplaire Personnel Durable** : un dossier BagIt autonome, documenté,
contrôlable et restaurable, sans compte ni service cloud.

> Statut : version stable `1.0.0`. Détenir V1 est publiée avec un build macOS
> arm64 officiellement qualifié. L’application est conçue pour Windows et
> Linux et peut y être lancée depuis les sources, mais ces plateformes ne sont
> pas encore officiellement qualifiées et aucun binaire officiel n’y est
> fourni pour cette version.

## Commencer rapidement

- [Installation macOS, Windows et Linux](docs/INSTALLATION.md)
- [Comprendre mon Exemplaire](docs/COMPRENDRE_MON_EXEMPLAIRE.md)
- [Checklist manuelle V1](docs/VALIDATION_RC.md)
- [Construire et valider les artefacts V1](docs/BUILD_RC.md)
- [Documentation développeur](docs/DEVELOPPEMENT.md)
- [Changelog](CHANGELOG.md)

La V1 permet de créer, documenter, vérifier, versionner, restaurer et
matérialiser des Exemplaires. Elle ne sauvegarde pas les parties de jeux, ne
répare pas automatiquement tous les fichiers et ne fournit aucun outil Arrrr.

## État de qualification des plateformes

Le build macOS a été techniquement validé le 26 août 2026 sous macOS 15.7.3
sur Apple Silicon (arm64). L’application `Détenir.app` démarre depuis Terminal
et Finder, sert son interface sans erreur HTTP, utilise l’anglais par défaut,
persiste le choix FR/EN et les thèmes, et réussit les parcours essentiels de
création, audit, version, matérialisation, redémarrage et mono-instance. Le
bundle normal ne contient ni données utilisateur ni outils Arrrr.

Le build macOS publié dans cet état n’est ni signé avec un Developer ID Apple,
ni notarisé. Gatekeeper peut donc afficher un avertissement. Une signature
Developer ID Application, le hardened runtime, la notarisation et la validation
Gatekeeper restent nécessaires pour une distribution publique sans friction.

Windows et Linux ne sont **pas techniquement qualifiés pour cette version**.
Les sources et le script de build Windows restent disponibles, mais aucun
binaire Windows ou Linux officiel n’est fourni ou présenté comme validé.

## Ce que Détenir fait aujourd’hui

### Créer un exemplaire

- Sélectionne une installation ou un installateur, puis peut ajouter d’autres
  éléments : dossier, installateur, document ou fichier complémentaire.
- Réunit ces éléments dans un même `CompositionPlan` en conservant leur
  `source_id` et la provenance de chaque composant.
- Classe les fichiers en composants fondamentaux, officiels, documentaires,
  médias, communautaires et mémoire du joueur.
- Permet de rechercher les fichiers, d’ouvrir ou fermer leurs groupes, de les
  inclure ou exclure individuellement ou en masse, et de choisir leur statut
  obligatoire ou optionnel.
- Crée un exemplaire [BagIt](https://datatracker.ietf.org/doc/html/rfc8493)
  avec empreintes et validation d’intégrité.
- Génère un `PASSEPORT.md`, un `JOURNAL.md` et, lorsque des sources sont
  trouvées, un `SOURCES.json`.
- Enregistre systématiquement l’état initial dans `metadata/states.json` et
  l’événement `EXEMPLAR_CREATED` dans `metadata/journal.json`.
- Publie le résultat de façon transactionnelle, l’indexe dans la collection,
  l’audite après publication puis crée un point de restauration initial.
- Propose ensuite de créer immédiatement une copie vérifiée dans un autre
  emplacement, sans déplacer l’original géré par Détenir.

Une création qui échoue avant l’indexation est annulée : le staging est retiré
et un éventuel exemplaire remplacé est restauré. Si le point de restauration
initial échoue après un audit sain, l’exemplaire reste disponible avec un
avertissement explicite.

Le parcours de création reste progressif : choix du contenu, analyse, résultat
reconnu, puis configuration. Le cas mono-élément reste simple ; les contrôles
multi-élément apparaissent seulement lorsque l’utilisateur ajoute un autre
contenu. L’interface distingue systématiquement :

- le **contenu utilisé**, c’est-à-dire les fichiers et dossiers ajoutés ;
- la **provenance**, limitée à GOG, Steam, Epic, ajout manuel ou inconnue ;
- le **type**, par exemple installation locale, installateur ou document ;
- l’**emplacement**, qui contient uniquement le chemin local.

Les identifiants et preuves techniques (`product_id`, `confidence`,
`detected_by`, `evidence`, `source_id`) restent accessibles dans les détails
sans alourdir le parcours normal.

### Analyser et identifier

- Analyse un dossier sans obligatoirement créer d’exemplaire.
- Détecte localement les manifestes GOG, Steam et Epic quand ils sont
  disponibles.
- Conserve les métadonnées locales et leurs empreintes dans la provenance.
- Détecte quelques dépendances Steam/Epic connues, sans prétendre effectuer
  une analyse complète du DRM ou de l’autonomie.
- Peut lancer volontairement un enrichissement après l’analyse ; aucune
  requête réseau n’est effectuée pendant un scan normal et cette étape reste
  facultative avant la création.

### Enrichir les informations et les covers

- Recherche une identité exacte à partir des identifiants Steam ou GOG connus.
  Sans identifiant exploitable, Steam et PCGamingWiki sont aussi interrogés par
  titre ; les mentions d’édition courantes peuvent être retirées pour retrouver
  le titre canonique, tout en laissant le choix final à l’utilisateur.
- Présente tous les jeux candidats et une prévisualisation avant toute
  application. Un résultat ambigu n’est jamais choisi automatiquement.
- Propose titre, développeur, éditeur, date de sortie, résumé, identifiants
  externes, genres et plateformes selon les données disponibles.
- Conserve une valeur locale par défaut lorsqu’elle entre en conflit avec une
  valeur distante. Chaque valeur acceptée garde son provider, sa source, sa
  confiance, sa date de récupération et son identifiant externe.
- Utilise Steam Store et un provider PCGamingWiki minimal derrière un même
  contrat `MetadataProvider`. L’intégration Steam historique reste compatible.
- Ne confond pas les identifiants techniques locaux (`folder_…`, `source_…` ou
  empreinte d’installateur) avec un AppID Steam ou un `product_id` GOG.
- Met en cache les résultats et les covers sous `data/cache/metadata/`. Les
  covers déjà récupérées restent visibles hors ligne dans la Bibliothèque et la
  Fiche ; sans cover, le placeholder existant est conservé.
- Résout la présentation de cover par le même chemin dans la Bibliothèque et la
  Fiche, y compris lorsque le cache lié au titre redirige vers un AppID connu.
- Classe les visuels selon leur usage : affiche portrait en `cover`, bannière
  horizontale en `hero`, logo en `logo` et capture en `screenshot`. Dimensions,
  ratio, provider et URL source suivent chaque candidat afin que le resolver
  privilégie une affiche proche de 2:3 avec une résolution suffisante.
- Pour Steam, tente de résoudre l’affiche officielle `library_600x900_2x` liée à
  l’AppID. Les `capsule_image` et `header_image`, horizontales, ne sont jamais
  proposées comme jaquettes. Si aucune affiche portrait n’existe, la Fiche et la
  Bibliothèque conservent leur placeholder.
- Le rendu ne déforme jamais un visuel : une cover portrait adaptée peut remplir
  son cadre ; un ratio inconnu ou atypique utilise `object-fit: contain`, et une
  image horizontale connue n’est pas affichée à la place d’une jaquette.
- Lors de la création initiale, les valeurs descriptives explicitement choisies
  sont recopiées dans une section dédiée du Passeport avec leur provider,
  confiance, identifiant, URL source et date de récupération. Elles restent
  distinctes de l’identité et des preuves locales.
- Les fichiers du cache et les covers restent des assets d’interface : ils ne
  sont jamais ajoutés au BagIt, au Passeport, au Journal, à `SOURCES.json` ou
  aux états d’un Exemplaire. Enrichir une Fiche déjà construite ne réécrit pas
  silencieusement son Passeport ni ses manifestes d’intégrité.

PCGamingWiki est utilisé uniquement via ses redirections publiques par AppID ou
identifiant GOG et ses API MediaWiki publiques de recherche/lecture. Les
requêtes Cargo structurées peuvent nécessiter un Bot Password depuis la
migration annoncée pour août 2026 ; Détenir ne les utilise pas, ne demande
aucun secret et accepte donc que certaines informations détaillées restent
absentes.

Lors du test réel du 24 août 2026, la redirection publique PCGamingWiki a
répondu HTTP 403 malgré le User-Agent dédié. La
[documentation du service](https://www.pcgamingwiki.com/wiki/PCGamingWiki%3AAPI)
décrit ce code comme un blocage possible de l’agent ou de l’adresse IP. Détenir le
signale comme provider indisponible et poursuit avec Steam ou le cache, sans
bloquer l’utilisateur.

Le test réel POSTAL (AppID Steam `232770`) résout une affiche officielle
600×900, ratio 0,667. La capsule 231×87 et le header 460×215 restent des
`hero` ; l’affiche portrait est la seule cover proposée et mise en cache.

### Gérer la bibliothèque

- Consulte, recherche et filtre les exemplaires existants.
- Ouvre le dossier, le Passeport ou le Journal d’un exemplaire.
- Conserve l’historique d’un exemplaire dont le dossier a disparu et permet de
  le réassocier prudemment dans l’espace Détenir.
- Affiche les informations et la cover appliquées depuis le cache Metadata V1,
  sans rendre le réseau nécessaire à l’ouverture de la collection.

### Vérifier, documenter les changements et restaurer

- Audite un exemplaire ou toute la collection en lecture seule.
- Détecte les fichiers manquants, ajoutés, modifiés et les déplacements
  probables, ainsi que les changements de documents BagIt.
- Conserve l’historique des audits et exporte des rapports JSON et Markdown.
- Crée des points de restauration complets ou dédupliqués par SHA-256.
- Demande de classifier explicitement les changements avant de les approuver
  comme nouvelle référence.
- Restaure transactionnellement une version antérieure puis la ré-audite.

### Données locales et maintenance

- Exporte l’index de collection et crée une archive ZIP des index locaux
  (collection, paramètres et audits), sans recopier les exemplaires volumineux.
- Ouvre la racine utilisateur depuis Paramètres ou Maintenance et exporte un
  diagnostic de support expurgé vers un emplacement choisi.
- Mesure et vide uniquement les caches reconstruisibles Metadata, Sources et
  ancien cache Exemplaires, sans inclure `third_party` ni les données durables.
- Écrit les index critiques de façon atomique.
- Sérialise les opérations d’écriture sensibles.
- Détecte au démarrage les staging et sauvegardes abandonnés après un crash.
  Un cas ambigu est conservé pour examen : Détenir ne supprime pas
  automatiquement la seule copie possible.

### Interface et navigation

- L’accueil met d’abord en avant **Créer** et **Analyser**, puis la Bibliothèque,
  un état de santé fondé uniquement sur les audits réellement disponibles et
  des outils plus compacts. Paramètres, Maintenance et Console restent dans
  des accès secondaires.
- Une navigation supérieure compacte et persistante donne accès à Accueil,
  Bibliothèque, Créer, Analyser et Paramètres sans dépendre uniquement du
  bouton Retour.
- La navigation utilise un registre de vues et un historique de retour commun,
  sans perdre le brouillon de création.
- Le brouillon de création et l’Exemplaire ouvert dans une fiche disposent
  d’états séparés.
- Les audits et les restaurations restent techniquement distincts, mais sont
  regroupés sous l’entrée **Contrôler & restaurer**.
- Les fonctions non implémentées ne sont pas simulées.
- La direction artistique V2 donne à chaque écran une densité propre : accueil
  éditorial, bibliothèque de collection, fiche « objet », Console technique et
  lecteur documentaire. Les sections ouvertes, lignes d’archive, références et
  faibles rayons remplacent les conteneurs génériques trop présents.
- Quatre rôles typographiques hors ligne sont centralisés : Helvetica pour
  l’interface, Oswald pour les accents courts, Source Serif 4 pour les
  documents et IBM Plex Mono pour les chemins, identifiants et sorties
  techniques. Chaque pile conserve des polices de repli locales.
- Sable, Clair, Sombre et Symmetry partagent seulement un contrat de rôles
  visuels. Leurs palettes, matières et éventuelles surcharges de composants
  vivent dans une feuille dédiée chargée après les styles communs. Symmetry
  ajoute ainsi sa profondeur, ses panneaux fumés et ses compositions équilibrées
  sans dupliquer les vues métier ni modifier le thème par défaut.
- Le design system respecte les fenêtres étroites, le focus clavier et
  `prefers-reduced-motion`.
- La marque, le logo raster avec fallback CSS, les icônes SVG et les
  emplacements de futures jaquettes sont centralisés dans un composant visuel.
  Une évolution de logo ou de famille d’icônes ne nécessite donc pas de modifier
  les vues métier.
- La Bibliothèque prépare l’affichage futur de jaquettes, plateformes,
  provenances, versions et badges sans dépendre d’un service d’images.

Pour ajouter un thème, déclarer son identifiant et son libellé dans
`static/js/components/themes.js`, puis définir ses rôles sous
`html[data-theme="…"]` dans `static/css/themes.css`. Des surcharges placées à
la suite de ce bloc peuvent aller jusqu’à redéfinir complètement les composants
du thème ; aucune liste dupliquée n’est à maintenir dans l’écran Paramètres.
Les règles complètes de reprise sont regroupées dans
[`docs/REGLES_INTERFACE_DA.md`](docs/REGLES_INTERFACE_DA.md).

### Console de session

**Paramètres → Console** ouvre un visualiseur d’activité interne, sans shell et
sans saisie de commande. Les événements sont conservés uniquement en mémoire
dans un buffer thread-safe de 1 000 entrées : les plus anciens disparaissent
automatiquement et un redémarrage vide donc l’historique.

Chaque événement possède un horodatage, un niveau (`DEBUG`, `INFO`, `WARNING`,
`ERROR` ou `SUCCESS`), une catégorie et un message humain. Les catégories
actuelles couvrent l’application, l’analyse, la création, les audits, les
versions, la restauration, la matérialisation, les métadonnées et la
maintenance. La catégorie `external_tool` isole les événements de l’intégration
expérimentale Arrrr lorsqu’elle est activée explicitement.

L’écran se met à jour par polling incrémental toutes les 750 ms. Il permet de
filtrer, rechercher, suspendre le défilement automatique, afficher les détails
techniques, vider le buffer ou copier l’activité visible. Les mots de passe,
tokens, clés API, cookies et en-têtes d’autorisation usuels sont masqués avant
d’entrer dans le buffer. Aucun fichier de log n’est créé par cette V1.

Le bouton **Ouvrir dans une fenêtre séparée** détache le lecteur dans une
seconde fenêtre native. Elle partage le même buffer et continue donc de recevoir
les événements pendant que l’utilisateur agit dans la fenêtre principale. Une
seule fenêtre Console externe est créée : une nouvelle demande remet celle qui
existe déjà au premier plan ; après sa fermeture, elle peut être recréée.

Cette Console décrit l’activité technique de la session. Elle reste distincte
de `JOURNAL.md`, qui documente durablement l’histoire d’un Exemplaire.

### Arrrr expérimental

Arrrr est une intégration CLI optionnelle, désactivée par défaut et limitée à
Steamless et SteamAutoCrack. Le build V1 normal n’embarque aucun de ces outils.
Un mode PyInstaller Windows explicitement réservé aux tests locaux peut inclure
les copies installées sous `third_party/`; il ne constitue pas un artefact
redistribuable avant audit des licences exactes. Les outils réels ne sont pas
encore validés : les tests automatisés emploient exclusivement de faux
exécutables contrôlés. Aucun outil, pas même une interrogation de version,
n’est lancé à l’ouverture de Détenir.

Une exécution demandée explicitement travaille sur une copie en staging. La
publication refuse les liens, fichiers spéciaux et divergences SHA-256, utilise
le verrou d’écriture de Détenir et reste soumise à une validation explicite.
Les essais réels devront être effectués ultérieurement dans une VM Windows.

L’architecture, les protections, les limites et la procédure d’ajout d’un futur
adaptateur sont documentées dans
[`docs/ARRRR_EXPERIMENTAL.md`](docs/ARRRR_EXPERIMENTAL.md). Les licences de
référence sont présentes dans
[`third_party_licenses/`](third_party_licenses/README.md) et leur provenance est
recensée dans [`docs/THIRD_PARTY_NOTICES.md`](docs/THIRD_PARTY_NOTICES.md).

### Lecteur Markdown

Le lecteur interne est désormais un composant `MarkdownViewer` réutilisable.
La Fiche Exemplaire continue de lui confier `PASSEPORT.md` et `JOURNAL.md`, avec
un rendu commun des titres, paragraphes, listes, citations, séparateurs, code
et liens web sûrs. Le HTML brut est neutralisé ; les schémas dangereux tels que
`javascript:` et `file:` ne deviennent jamais des liens.

L’API Python conserve une liste fermée de documents autorisés dans le contexte
de l’Exemplaire. Le composant pourra donc servir à une future vue Documentation
sans offrir au frontend un lecteur de chemin arbitraire.

### Matérialiser

L’écran crée une copie vérifiée d’un Exemplaire vers un dossier choisi : il
contrôle d’abord l’original, calcule la taille et l’espace disponible, copie
dans un staging local, vérifie le nouveau bag puis le publie. Une interruption
ne laisse aucune copie partielle. L’original reste dans l’espace utilisateur
`exemplaires/` géré par Détenir afin que les audits, versions, restaurations et
suppressions sécurisées continuent de fonctionner.

## Ce qui n’est pas encore disponible

- Analyse complète de l’autonomie, des dépendances, du DRM et de la capacité
  de réinstallation.
- Édition documentaire depuis l’application.
- Pipeline complet de réparation automatique ou assistée.
- Sauvegarde des parties de jeu.
- Déplacement d’un Exemplaire géré hors de l’espace `exemplaires/`, génération
  d’installeur ou formatage de disque.
- Variantes Windows, macOS et Linux dans un même exemplaire.
- Providers de métadonnées autres que Steam Store et PCGamingWiki, notamment
  IGDB ou SteamGridDB.
- Validation réelle des adaptateurs Arrrr sous Windows ; leur état actuel reste
  expérimental et repose uniquement sur des fixtures locales.

Le dossier `detenir_core/experimental/reinstall_builder` contient un prototype
séparé de paquet de restauration et d’intégration Ludusavi. Il n’est pas
chargé par l’application principale et ne représente pas une fonctionnalité
stable de Détenir.

## Installation

La procédure complète par OS et les diagnostics sont dans
[`docs/INSTALLATION.md`](docs/INSTALLATION.md). Installation minimale sur
macOS/Linux :

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt
python3 scripts/diagnostic_environment.py
```

Sous Windows :

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python scripts\diagnostic_environment.py
```

Le runtime V1 est figé sur `pywebview==6.2.1`, `bottle==0.13.4` et
`bagit==1.9.0`. Python 3.9.6 sur macOS est l’environnement réellement validé ;
Python 3.9 à 3.13 est la plage prévue pour l’exécution depuis les sources.
Python 3.14 n’est pas
déclaré incompatible, mais reste à tester avec pywebview correctement installé.

## Lancer Détenir

macOS / Linux :

```bash
python3 main.py
```

Windows :

```powershell
python main.py
```

Détenir ouvre une fenêtre locale pywebview, pas une application web distante.

## Construire l’application macOS

```bash
zsh scripts/build_macos.sh
```

Le script utilise PyInstaller, inclut `static/` et `docs/`, et produit
`dist/Détenir.app`. Cette application arm64 est techniquement validée sur le
Mac de développement. Elle n’est actuellement ni signée ni notarisée ; une
signature Developer ID Apple et la notarisation restent nécessaires pour une
distribution publique sans avertissement Gatekeeper.

Un script candidat Windows est également préparé :

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
```

Il doit être exécuté et validé sous Windows et vise un dossier
`dist\Détenir\` contenant `Détenir.exe`. Aucun build Windows validé ni script
de build Linux n’est encore fourni.

Pour un build **local de test Arrrr**, après installation manuelle des outils
dans les dossiers ignorés par Git :

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1 -IncludeArrrrTools
```

Ce mode ajoute Steamless, SteamAutoCrack et `third_party_licenses/` au bundle.
Il ne doit pas être publié tant que les versions exactes et toutes leurs
dépendances n’ont pas fait l’objet d’un audit de redistribution.

## Première utilisation

1. Lancer Détenir avec le même Python que celui utilisé pour l’installation.
2. Créer un premier Exemplaire à partir d’une copie de test.
3. Examiner le Passeport, le Journal et la provenance détectée.
4. Vérifier l’Exemplaire et son point de restauration initial.
5. Lire [Comprendre mon Exemplaire](docs/COMPRENDRE_MON_EXEMPLAIRE.md), également
   accessible depuis l’accueil de l’application.

## Format d’un exemplaire

Un nouvel exemplaire contient notamment :

```text
Mon_Jeu/
├── bagit.txt
├── bag-info.txt
├── manifest-sha256.txt
├── tagmanifest-sha256.txt
├── data/                     # payload BagIt : contenu réellement préservé
│   ├── Jeu/
│   ├── Documentation/       # uniquement si présente
│   ├── Médias/              # uniquement si présents
│   ├── Bonus/               # uniquement si présents
│   └── Mods/                # uniquement si présents
├── LIRE-MOI.md              # point d’entrée humain autonome
├── PASSEPORT.md              # lecture humaine : identité et composition
├── JOURNAL.md                # journal humain
├── SOURCES.json              # provenance, si des sources sont disponibles
└── metadata/
    ├── states.json           # état initial et états futurs
    └── journal.json          # événements structurés
```

`bag-info.txt` porte `Detenir-Structure-Version: 2`. Les Exemplaires
historiques avec `fondamental/`, `documentaire/` ou `media/` restent pris en
charge sans migration. Les noms physiques V2 sont français et stables ; ils ne
varient pas selon la langue de l’interface.

Les exemplaires restent des dossiers lisibles hors de Détenir. Les versions
restaurables sont stockées séparément sous `versions/` dans la racine
utilisateur ; en mode
dédupliqué, elles dépendent de ces blocs SHA-256 partagés.

## Données locales

Détenir utilise désormais une racine persistante conforme au système :

- macOS : `~/Library/Application Support/Detenir` ;
- Windows : `%LOCALAPPDATA%\Detenir` ;
- Linux : `$XDG_DATA_HOME/detenir`, ou `~/.local/share/detenir` si XDG n’est
  pas défini.

Pour un test ou un lancement de développement contrôlé, `DETENIR_DATA_DIR`
permet de choisir une autre racine. Un chemin relatif est résolu depuis le
dossier de lancement ; un chemin absolu est recommandé. Lorsqu’un override est
présent, aucune migration depuis le dépôt n’est déclenchée automatiquement.

La structure interne contient notamment :

- `collection.json` : index de la bibliothèque ;
- `parametres.json` : préférences locales ;
- `audits.json` : historique des contrôles ;
- `exemplaires/` : Exemplaires gérés ;
- `versions/` : points de restauration et blobs dédupliqués ;
- `cache/metadata/` et `cache/sources/` : informations d’interface récupérées ;
- `cache/third_party/` : stagings Arrrr en attente de publication ou de rejet ;
- `rapports/`, `exports/`, `sauvegardes/` : sorties demandées par l’utilisateur.

### Migration de l’ancien dossier `data/`

**Avant le premier démarrage susceptible de migrer les données, sauvegarder
l’intégralité de l’ancien dossier `data/` dans un emplacement distinct.** Ne
pas utiliser le dossier original pour un essai destructif de migration.

Au premier démarrage sans nouvelle racine existante, Détenir copie l’ancien
`data/` vers un staging, vérifie chaque fichier par SHA-256, adapte uniquement
les chemins d’Exemplaires gérés dans les index puis publie la nouvelle racine.
L’ancien dossier reste intact. Un marqueur versionné rend l’opération
idempotente. Si l’ancien et le nouvel emplacement contiennent tous deux des
données, Détenir refuse toute fusion automatique et affiche un conflit.

Les caches Metadata et Sources sont migrés. Les stagings expérimentaux Arrrr
et les fichiers temporaires d’écriture clairement identifiés ne le sont pas.
Les Exemplaires, versions, audits, paramètres, exports, rapports et sauvegardes
locales sont conservés.

Une seule instance de Détenir peut utiliser une racine donnée. Le verrou repose
sur les primitives du système et se libère automatiquement si le processus
s’arrête, même brutalement. Un fichier de verrou restant n’interdit donc pas à
lui seul un futur démarrage.

Si `collection.json` est illisible, l’application affiche un mode protection au
lieu d’une bibliothèque vide. Aucun Exemplaire n’est supprimé et les opérations
d’écriture liées à la collection restent bloquées jusqu’à résolution du
problème. Maintenance permet de consulter l’état minimal de la racine.

L’ancien `data/collection.json` du dépôt reste une donnée utilisateur tant que
la migration n’a pas été examinée ; il ne doit jamais être ajouté à un commit
de code par inadvertance.

## Structure du code

```text
main.py                     API pywebview et orchestration transactionnelle
static/index.html           shell, vues existantes et branchement des événements
static/css/app.css          structure visuelle, primitives et styles des vues
static/css/themes.css       contrat, palettes et surcharges propres aux thèmes
static/js/ui-core.js        routes, navigation, état et composants réutilisables
static/js/api.js            API navigateur de secours, derrière l’accès API commun
static/js/components/
  themes.js                 registre central des thèmes et application du choix
  visuals.js                marque, registre d’icônes et emplacements de jaquette
  metadata-preview.js       recherche, candidats, preview et conflits metadata
  navigation.js             navigation principale compacte et persistante
  markdown-viewer.js        rendu Markdown générique et sécurisé
static/js/views/home.js     accueil hiérarchisé et état rapide de collection
static/js/views/create.js   parcours Créer mono-source et multi-source
static/js/views/console.js  rendu, filtres et comportement de la Console
detenir_core/
  console.py                buffer mémoire, catégories et sanitisation
  integrations/third_party/ registre, exécuteur sécurisé et adaptateurs Arrrr
  metadata/                 providers normalisés, resolver, cache et covers UI
  analyseur.py              scan, détection et classification
  sources/                  connecteurs locaux GOG / Steam / Epic et Steam Store
  constructeur.py           staging, BagIt et finalisation documentaire
  validateur.py             critères de validation
  audit.py                  audit BagIt, historique et exports
  versions.py               versionnement et restauration
  collection.py             collection, exports et récupération de crash
  journal.py                journaux et états structurés atomiques
  modeles.py                modèles de composition, provenance et états
  securite.py               contrôle des chemins sensibles
  chemins.py                racine utilisateur, migration et verrou mono-instance
```

## Vérifier le projet

```bash
python3 -m unittest discover -s tests -v
python3 -m pytest -q
node tests/test_create_ui.js
node tests/test_console_ui.js
node tests/test_markdown_viewer.js
node tests/test_metadata_ui.js
node tests/test_ui_architecture.js
node tests/test_design_system.js
node tests/test_i18n.js
node --check tests/test_create_ui.js
node --check tests/test_console_ui.js
node --check tests/test_markdown_viewer.js
node --check tests/test_metadata_ui.js
node --check tests/test_ui_architecture.js
node --check tests/test_design_system.js
node --check static/js/ui-core.js
node --check static/js/api.js
node --check static/js/components/themes.js
node --check static/js/components/visuals.js
node --check static/js/components/metadata-preview.js
node --check static/js/components/navigation.js
node --check static/js/components/markdown-viewer.js
node --check static/js/views/home.js
node --check static/js/views/create.js
node --check static/js/views/console.js
```

À l’état actuel, la suite compte **260 tests pytest**, dont **240 sont aussi
découverts par unittest**. Elle couvre notamment BagIt,
construction transactionnelle, validations, provenance, audits, versions,
restauration, matérialisation vérifiée, Console mémoire, sanitisation,
opérations de fichiers, Metadata V1, l’exclusion des fichiers parasites système,
la récupération après crash, la migration de la racine utilisateur, le verrou
inter-processus et la sécurisation d’Arrrr avec de faux exécutables.
Les sept suites Node
vérifient en complément le parcours Créer, le vocabulaire de provenance, le
multi-élément, la Console, le `MarkdownViewer`, le registre des vues, le design
system, l’accueil, l’état, l’accès API, la prévisualisation des métadonnées, les
conflits, les covers, les parcours de navigation critiques et l’i18n FR/EN.

## Utilisation prudente

Avant de traiter une collection importante, effectuer un essai sur une copie
de jeu. Vérifier ensuite le Passeport, le Journal, l’audit sain et le point de
restauration initial avant de supprimer toute autre copie.

## Licence

Détenir est distribué sous la **GNU General Public License version 3 ou toute
version ultérieure**, identifiant SPDX `GPL-3.0-or-later`. Le texte officiel
intégral se trouve dans [`LICENSE`](LICENSE).

Notice globale du projet : `SPDX-License-Identifier: GPL-3.0-or-later`.
Aucun titulaire de copyright unique n’étant déclaré de manière cohérente dans
le dépôt, cette documentation n’en invente pas.

Les textes et notices des composants optionnels sont conservés dans
[`third_party_licenses/`](third_party_licenses/README.md) et
[`docs/THIRD_PARTY_NOTICES.md`](docs/THIRD_PARTY_NOTICES.md). Les outils réels
placés localement sous `third_party/steamless/` et
`third_party/steamautocrack/` restent ignorés par Git. Ils ne sont pas inclus
dans le build V1 normal ; seul le mode Windows local `-IncludeArrrrTools` les
embarque pour validation. La GPL de Détenir ne remplace ni ne relicencie les
composants tiers indépendants.

## Après la V1

- sauvegardes de parties et intégration Ludusavi ;
- Metadata V2 et providers IGDB ou SteamGridDB ;
- exécution et validation réelles d’Arrrr ;
- `detenir_core/experimental/reinstall_builder` ;
- Matérialisation V2 et profils de supports ;
- réparation automatique avancée ;
- nouvelle refonte Symmetry ;
- grosse refactorisation de `main.py`.

Ces éléments ne sont pas requis pour Détenir V1. Le `reinstall_builder` reste
un prototype de développement séparé et non une fonction de l’application.
