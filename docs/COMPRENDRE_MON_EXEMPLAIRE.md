# Comprendre mon Exemplaire

Un **Exemplaire Personnel Durable** est une copie organisée d’un jeu et des
éléments que vous avez choisi de conserver. Il rassemble le contenu, son
origine documentée et les informations nécessaires pour vérifier plus tard
qu’il n’a pas changé.

Détenir utilise une structure d’archivage technique, mais vous n’avez pas
besoin de connaître chaque fichier pour créer, consulter ou vérifier un
Exemplaire.

## Ce que contient un Exemplaire

Selon les éléments choisis, un Exemplaire peut contenir :

- les fichiers du jeu, installateurs, documents ou compléments conservés ;
- la description des sources et de leur provenance ;
- des empreintes numériques pour contrôler l’intégrité ;
- un Passeport destiné à la lecture humaine ;
- un Journal retraçant les opérations durables importantes ;
- des états structurés utilisés par Détenir.

Les versions et leurs blocs dédupliqués sont gérés séparément dans la racine de
données de Détenir. Ils ne sont donc pas nécessairement contenus dans le dossier
de l’Exemplaire lui-même.

## BagIt, l’enveloppe vérifiable

Détenir organise chaque Exemplaire selon **BagIt**, un format d’archivage
ouvert. On peut le voir comme une enveloppe accompagnée d’une liste de contrôle.

### `bagit.txt`

Ce fichier identifie le dossier comme une structure BagIt et indique la version
du format utilisée.

### `bag-info.txt`

Détenir y inscrit les informations BagIt fournies pendant la construction,
notamment le titre et l’organisation source lorsqu’elles sont connues. Ce
fichier décrit le bag ; il ne contient pas le jeu.

### `data/` dans l’Exemplaire

Le dossier `data/` **situé à l’intérieur de l’Exemplaire** contient les fichiers
réellement préservés. Il ne faut pas le confondre avec la racine de données de
l’application Détenir, qui contient la collection, les paramètres, les
Exemplaires et les versions.

Depuis la version 2 de la structure Détenir, les nouveaux Exemplaires utilisent
des noms physiques français stables, indépendants d’une éventuelle langue
d’interface :

- `Jeu/` pour les fichiers principaux et officiels ;
- `Documentation/` pour les manuels et documents ;
- `Médias/` pour les visuels et autres médias ;
- `Bonus/` et `Mods/` uniquement lorsqu’un contenu correspondant existe.

Les Exemplaires plus anciens peuvent conserver `fondamental/`,
`documentaire/`, `media/` et les autres catégories historiques. Détenir les
lit, les vérifie, les versionne, les restaure et les matérialise sans migration.
Le champ `Detenir-Structure-Version` de `bag-info.txt` identifie les nouvelles
constructions ; son absence désigne simplement le format historique.

### `LIRE-MOI.md`

Les nouveaux Exemplaires proposent à la racine ce guide d’accueil très court.
Il indique où se trouve le contenu, pourquoi les fichiers BagIt ne doivent pas
être supprimés et comment lancer une vérification dans Détenir.

### `manifest-sha256.txt`

Le manifeste énumère les fichiers conservés sous `data/` et leur empreinte
SHA-256. Détenir produit actuellement ce manifeste SHA-256 lors de la création.

### `tagmanifest-sha256.txt`

Ce second manifeste protège les fichiers descriptifs placés autour de `data/`,
par exemple le Passeport, le Journal et les informations BagIt.

### Une empreinte numérique

Une empreinte SHA-256 ou SHA-512 est une valeur calculée à partir du contenu
d’un fichier. Si le fichier change, son empreinte change presque toujours
aussi. Elle aide à détecter une modification ou une corruption ; elle ne
constitue pas à elle seule une preuve absolue d’authenticité ou de propriété.

## Le Passeport

`PASSEPORT.md` est la fiche descriptive humaine de l’Exemplaire. Selon les
informations réellement disponibles, il présente :

- l’identité et la variation du jeu ;
- les composants conservés et leur caractère obligatoire ou optionnel ;
- les sources, leur type, leur provenance, leur confiance et leurs preuves ;
- la note de support prévue pour une future matérialisation ;
- les métadonnées descriptives explicitement choisies et leur fournisseur.

Une métadonnée distante enrichit la description. Elle ne remplace jamais les
preuves locales de provenance.

## Le Journal

`JOURNAL.md` raconte l’histoire durable des opérations importantes réalisées
sur l’Exemplaire : création, vérifications ou changements documentés selon les
opérations effectuées. Les événements structurés associés sont conservés sous
`metadata/journal.json`.

Le Journal ne recense pas chaque clic de l’interface. La Console de Détenir est
un affichage technique temporaire distinct, vidé au redémarrage.

## Source, provenance et métadonnées

Ces trois notions ne désignent pas la même chose.

- **Source** : le contenu concret fourni à Détenir, par exemple un dossier
  installé, un installateur ou un document complémentaire.
- **Provenance** : l’origine connue ou supposée de ce contenu, par exemple GOG,
  Steam, Epic, locale ou inconnue.
- **Métadonnées** : les informations descriptives du jeu, comme son titre, sa
  cover, son développeur ou sa description.

Une cover trouvée sur Steam peut identifier visuellement un jeu, mais ne prouve
pas que vos fichiers proviennent de Steam.

## Détenable, Partiel ou Non détenable

Ce statut est une appréciation documentaire enregistrée avec l’Exemplaire :

- **Détenable** : les éléments choisis paraissent suffisants pour constituer
  l’Exemplaire durable envisagé ;
- **Partiel** : une partie utile est conservée, mais des éléments importants
  restent absents ou incertains ;
- **Non détenable** : l’analyse ne permet pas de considérer l’ensemble fourni
  comme un Exemplaire durable complet.

Ce statut n’est ni une garantie juridique, ni une promesse que le jeu
fonctionnera toujours sur un futur système.

## Vérifier, approuver et restaurer

- **Vérifier** compare les fichiers présents aux empreintes et documents de
  référence sans modifier l’Exemplaire.
- **Approuver un nouvel état** documente des changements constatés et en fait
  une nouvelle référence après votre confirmation.
- **Restaurer une version** remplace transactionnellement l’état courant par un
  point de restauration précédemment conservé, puis le vérifie.

Détenir ne reconstruit pas automatiquement n’importe quel fichier endommagé.
Une anomalie doit être examinée avant une approbation ou une restauration.

## Matérialiser

Matérialiser crée une copie vérifiée vers une destination externe. Détenir
estime la capacité nécessaire, vérifie l’original, copie dans un staging,
contrôle la copie puis la publie. L’Exemplaire original reste dans l’espace
géré par Détenir.

La **Note de support prévue** est uniquement documentaire dans la V1. Elle ne
choisit pas automatiquement un disque, ne formate aucun support et ne change
pas le format de la copie.

## Ce que sauvegarde « Sauvegarder les données locales »

Cette commande crée une archive légère contenant, lorsqu’ils existent :

- `collection.json` ;
- `parametres.json` ;
- `audits.json`.

Elle ne copie ni les Exemplaires volumineux, ni les versions, ni les parties de
jeux. La sauvegarde automatique des parties est reportée après la V1.

## Arrrr

Arrrr est expérimental, désactivé par défaut et inutile au fonctionnement
normal de Détenir. Les outils correspondants ne sont pas fournis et leurs
exécutables réels ne sont pas validés pour la V1.
