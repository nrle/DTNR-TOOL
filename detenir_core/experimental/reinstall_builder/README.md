# Reinstall Builder (expérimental)

Ce module étudie la création d'un mécanisme de restauration d'un jeu à partir
d'une installation existante. Il est **expérimental**, conservé pour un
développement futur et n'est ni importé ni utilisé par l'application principale.

L'inventaire d'un dossier ne prouve pas qu'un jeu est autonome ou réinstallable.
Launchers, services, pilotes, activations, dépendances, fichiers placés ailleurs
et données utilisateur peuvent manquer. La compatibilité n'est donc jamais
garantie et les résultats doivent conserver leur niveau d'incertitude.

Ce code ne doit pas servir à contourner un DRM, une activation, un anti-triche
ou tout autre mécanisme de protection. Il ne télécharge ni n'installe de
dépendance, ne restaure rien et ne modifie pas le système. Les exporteurs ne
font que produire des fichiers texte à examiner explicitement.

Le format de manifeste défini ici est un brouillon indépendant : il ne fait pas
partie du format officiel des exemplaires Détenir.

## Premier prototype de restauration

Le prototype couvre uniquement la chaîne suivante pour un jeu portable simple :

```text
analyser → empaqueter → vérifier → restaurer → revérifier
```

Un paquet est un dossier ordinaire nommé `Nom.detnr-experimental` :

```text
Nom.detnr-experimental/
├── manifest.json
├── payload/
├── reports/
│   ├── creation_report.json
│   └── journal.jsonl
└── README.txt
```

`payload` conserve l'arborescence relative du dossier source. La création et
la restauration passent par des dossiers temporaires : une opération incomplète
n'est pas publiée comme réussie. Un paquet ou une destination existants sont
refusés sauf demande explicite avec `--overwrite`.

## CLI expérimentale

Depuis la racine du projet :

```bash
python -m detenir_core.experimental.reinstall_builder.cli --help

python -m detenir_core.experimental.reinstall_builder.cli analyze \
  "/chemin/vers/le/jeu" --json

python -m detenir_core.experimental.reinstall_builder.cli create \
  "/chemin/vers/le/jeu" "/chemin/vers/les/paquets" \
  --name "Nom du jeu" --executable "Game.exe"

python -m detenir_core.experimental.reinstall_builder.cli verify \
  "/chemin/vers/Nom du jeu.detnr-experimental" --json

python -m detenir_core.experimental.reinstall_builder.cli restore \
  "/chemin/vers/Nom du jeu.detnr-experimental" \
  "/chemin/vers/restauration/Nom du jeu" --json

python -m detenir_core.experimental.reinstall_builder.cli launch-check \
  "/chemin/vers/Nom du jeu.detnr-experimental" \
  "/chemin/vers/restauration/Nom du jeu" --dry-run
```

`launch-check --dry-run` affiche seulement la commande. Sans `--dry-run`, une
confirmation interactive est exigée ; `--yes` constitue la confirmation
explicite pour un appel non interactif. Aucun lancement n'est effectué par les
autres commandes. Le lancement éventuel ne change jamais le niveau de
compatibilité déclaré.

## Interface HTML expérimentale

Une interface autonome permet d'effectuer le même test sans modifier
l'application principale :

```bash
python -m detenir_core.experimental.reinstall_builder.web_ui
```

Ouvrir ensuite l'adresse affichée dans le terminal, par défaut :

```text
http://127.0.0.1:8765/
```

L'interface est liée uniquement à la machine locale et utilise un jeton de
session. Elle propose l'analyse, la création, la vérification et la restauration.
Son contrôle de lancement est toujours un `dry-run` : il affiche la commande
mais ne lance jamais le jeu. Arrêter le serveur avec `Ctrl+C`.

## Protocole du premier test réel

Choisir un jeu légalement acquis, DRM-free, petit, sans launcher obligatoire,
anti-triche, service ou pilote, et dont une copie simple du dossier est réputée
fonctionner. Ne pas commencer avec un jeu Steam, Epic ou dépendant d'une
activation.

### Dossier source

1. Fermer complètement le jeu.
2. Sauvegarder séparément les données importantes et sauvegardes existantes.
3. Identifier le dossier installé et noter son état initial.
4. Lancer `analyze` et examiner tous les candidats exécutables et avertissements.
5. Confirmer manuellement le chemin relatif de l'exécutable principal.
6. Lancer `create` vers un emplacement distinct du dossier source.
7. Lancer `verify` sur le paquet et conserver sa sortie JSON.
8. Sur une copie jetable du paquet, modifier un fichier de `payload`, vérifier
   que `verify` détecte la corruption, puis supprimer cette copie corrompue.

### Environnement de destination

1. Utiliser de préférence une machine virtuelle Windows propre ou une seconde
   machine compatible.
2. Copier le paquet intact vers cet environnement.
3. Lancer `verify` avant toute restauration.
4. Lancer `restore` vers un dossier nouveau et dédié.
5. Confirmer que `verification_after.valid` vaut `true`.
6. Utiliser d'abord `launch-check --dry-run` et lire la commande affichée.
7. Lancer ensuite le jeu manuellement ou confirmer explicitement `launch-check`.
8. Contrôler le menu principal, créer une partie de test, fermer puis relancer.
9. Vérifier que la sauvegarde de test est retrouvée et noter toute dépendance,
   demande de launcher, DRM ou erreur système.

### Grille de résultat

Consigner séparément, sans réduire le résultat à « compatible » :

| Critère | Résultat / observation |
| --- | --- |
| Paquet créé | succès / échec |
| Restauration des fichiers | succès / échec |
| Intégrité confirmée | succès / échec |
| Exécutable lancé | oui / non |
| Menu principal atteint | oui / non |
| Nouvelle partie fonctionnelle | oui / non |
| Sauvegarde créée | oui / non |
| Sauvegarde retrouvée après redémarrage | oui / non |
| Dépendance externe constatée | détail |
| Launcher ou DRM demandé | détail |

Un succès d'intégrité démontre uniquement que les fichiers ont été conservés et
restaurés conformément au manifeste. Il ne démontre pas une compatibilité
universelle ni la conservation de données situées hors du dossier du jeu.
