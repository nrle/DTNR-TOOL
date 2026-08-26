# Arrrr — intégration expérimentale d’outils tiers

Arrrr est un pont expérimental et entièrement optionnel entre Détenir et des
outils CLI installés séparément par l’utilisateur ou inclus dans un build local
Windows réservé aux tests. Il est désactivé par défaut,
n’est jamais activé lors d’une migration et ne fait rien tant que l’utilisateur
n’a pas accepté l’avertissement puis activé un outil individuel.

Le périmètre actuel est volontairement fermé à Steamless et SteamAutoCrack.
`innoextract` et tout troisième outil sont hors de cette intégration. Le build
V1 normal ne distribue aucun binaire Arrrr et Détenir n’en réimplémente pas le
fonctionnement.

Pour préparer un bundle de validation sous Windows :

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1 -IncludeArrrrTools
```

Ce mode local embarque les dossiers Steamless et SteamAutoCrack présents sur la
machine ainsi que `third_party_licenses/`. Il doit rester non publié jusqu’à
l’audit des versions et dépendances exactes.

## Niveau de validation

Les outils réels ne sont pas validés dans l’environnement de développement
actuel. Tous les tests automatisés utilisent des scripts factices placés dans
des dossiers temporaires. Une validation distincte dans une VM Windows restera
nécessaire avant de considérer les adaptateurs compatibles avec leurs outils
réels. Cette validation devra porter sur l’interface CLI, les runtimes, les
codes de sortie et le comportement des processus enfants, sans travailler sur
un Exemplaire original.

Cette documentation décrit uniquement l’architecture, le diagnostic, l’audit
et les protections de l’intégration. Elle ne constitue pas une procédure de
modification ou de contournement d’un logiciel.

## Architecture

Le pont Arrrr est composé de quatre niveaux :

1. Les méthodes `Api` de `main.py` forment la frontière pywebview. Elles
   déclenchent les opérations explicites et réutilisent le verrou d’écriture de
   Détenir.
2. `ThirdPartyManager` joue le rôle de registre et d’orchestrateur. Il applique
   l’opt-in, choisit l’adaptateur, crée le staging, valide, journalise, publie ou
   rejette.
3. `BaseThirdPartyAdapter` est l’exécuteur commun : environnement minimal,
   timeout, arrêt de l’arbre de processus, capture bornée et inventaires
   SHA-256.
4. Les adaptateurs Steamless et SteamAutoCrack ne contiennent que la validation
   du runtime et la construction de l’appel propre à leur interface externe.

Les stagings récupérables vivent sous `data/cache/third_party/`. Le journal
technique durable vit dans `data/rapports/third_party-events.jsonl`. Aucun de
ces emplacements ne fait partie d’un Exemplaire.

## Contrat de sécurité

- L’analyse d’un jeu ne lance jamais un outil.
- L’ouverture de Détenir ne lance pas même une interrogation `--version`.
- Une exécution complète exige une action utilisateur explicite.
- Le dossier source est copié avant l’exécution ; l’original n’est pas la cible.
- L’environnement subprocess est limité aux variables système nécessaires. Les
  variables Python, tokens et secrets applicatifs ne sont pas transmis.
- Les sorties capturées sont bornées et les chemins sensibles sont masqués dans
  le journal.
- Un staging publiable ne contient que des répertoires normaux et des fichiers
  réguliers à lien unique. Symlinks, hardlinks, FIFO, sockets et devices sont
  refusés sans être suivis.
- Les fichiers parasites de l’OS utilisent la règle centrale de Détenir et ne
  participent ni à l’inventaire ni à la publication.
- La publication compare l’inventaire validé, la copie temporaire et une seconde
  lecture du staging avant le remplacement final.
- Un refus conserve le staging récupérable. Un rejet explicite le supprime et
  laisse une trace dans le journal.

## Ajouter ultérieurement un adaptateur

Un adaptateur futur doit rester hors du cœur métier : sous-classe de
`BaseThirdPartyAdapter`, identifiant stable, validation de runtime, construction
de commande documentée et enregistrement dans le registre du manager. Il doit
être optionnel, absent sans empêcher le démarrage, couvert uniquement par des
fixtures contrôlées jusqu’à sa validation réelle, et accompagné de sa notice de
licence sous `third_party_licenses/`.

Ajouter un outil exige une décision de périmètre explicite. Le registre actuel
reste volontairement limité aux deux adaptateurs existants.

## Origine et licences

L’organisation générale est inspirée du principe de registre d’outils tiers de
SFF/SteaMidra. Une recherche de similitudes textuelles sur les classes et
identifiants propres à Détenir n’a révélé aucune reprise directe dans la copie
locale examinée. SFF/SteaMidra est distribué sous GPL-3.0-or-later ; aucun de ses
fichiers source n’est incorporé ici.

Les textes de licence de référence et leurs provenances sont conservés dans
`third_party_licenses/` et recensés dans `docs/THIRD_PARTY_NOTICES.md`. Ils
devront être comparés aux licences des versions exactes avant toute distribution
ou validation réelle.
