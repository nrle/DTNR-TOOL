# Développement V1

Cette note décrit les points d’extension existants sans imposer de
refactorisation avant la Release Candidate.

## Environnement de développement

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements-dev.txt
```

Node.js sert uniquement à exécuter les tests JavaScript sans dépendance npm.
PyInstaller est installé séparément via `requirements-build.txt` pour les
essais de packaging.

Toujours utiliser `DETENIR_DATA_DIR` ou une injection de racine temporaire dans
les tests. Ne jamais démarrer une migration sur les données réelles pendant un
test de développement.

## Assets de marque et packaging

Les sources raster de travail sont conservées sous
`assets/branding/sources/`. L’interface charge uniquement
`assets/branding/detenir-logo.png`; son fallback CSS reste disponible si
l’image manque. L’icône carrée de référence est
`assets/branding/detenir-icon-1024.png`.

Le build macOS utilise `assets/macos/detenir.icns` et n’embarque comme ressource
de marque que le logo nécessaire à l’interface. Il ne signe ni ne notarise
l’application. Pour un futur build Windows PyInstaller, l’icône préparée est
`assets/windows/detenir.ico` et s’emploiera avec
`--icon assets/windows/detenir.ico`. Linux dispose du PNG 512 px
`assets/linux/detenir.png` pour l’intégration au bureau.

## Ajouter un provider Metadata

1. Implémenter `MetadataProvider` dans
   `detenir_core/metadata/providers/` avec un identifiant stable.
2. Normaliser les recherches et résultats en `ProviderGame`,
   `MetadataCandidate` et `ArtworkCandidate`.
3. Exporter le provider depuis `providers/__init__.py`, puis l’inscrire dans la
   liste construite par `MetadataResolver`.
4. Conserver la priorité aux identités et preuves locales. Une donnée distante
   reste une proposition descriptive avec provider, URL source, confiance,
   date de récupération et identifiant externe.
5. Utiliser `MetadataCache` et `HttpClient` plutôt qu’un cache ou client réseau
   parallèle.
6. Classer les artworks selon leur usage réel. Une bannière horizontale ne
   devient jamais automatiquement une cover.
7. Tester succès, absence de résultat, ambiguïté, réponse invalide, panne
   réseau, cache hors ligne, conflits locaux et provenance des champs.

## Ajouter un adaptateur d’outil tiers

Arrrr est gelé pour la V1. Toute extension future exige une décision de
périmètre distincte.

1. Sous-classer `BaseThirdPartyAdapter` sous
   `detenir_core/integrations/third_party/`.
2. Définir un identifiant stable, la détection du chemin et du runtime, puis la
   construction explicite de la commande externe.
3. Enregistrer l’adaptateur dans le registre fermé de `ThirdPartyManager`.
4. Ne jamais lancer un binaire pendant une analyse ou un simple diagnostic de
   statut/version.
5. Réutiliser staging, inventaires SHA-256, contrôle de chemins, verrou
   d’écriture, validation et journalisation existants.
6. Tester uniquement avec de faux exécutables placés dans des dossiers
   temporaires jusqu’à une validation séparée de l’outil réel.
7. Ajouter sa notice sous `third_party_licenses/` avant toute distribution.

Cette documentation ne décrit aucune automatisation de contournement de
protection logicielle.

## Ajouter un outil métier Détenir

Le chemin minimal est :

1. logique métier isolée dans `detenir_core/` ;
2. méthode étroite dans `Api` (`main.py`) qui délègue au cœur ;
3. méthode correspondante dans le fallback de `static/js/api.js` ;
4. vue enregistrée dans le registre de `static/js/ui-core.js` et son renderer ;
5. opération de fond via `_demarrer_operation` pour toute tâche lente ou
   écriture sensible ;
6. tests Python du moteur/API et tests Node du contrat d’interface.

Éviter d’ajouter de la logique métier dans le HTML ou de créer un second moteur
de transaction, de cache ou de chemins.

## Version et licence

La source canonique de version du runtime Python est `APP_VERSION` dans
`detenir_core/version.py`. L’interface À propos, le diagnostic et le User-Agent
Metadata l’utilisent directement. Le titre du `README.md` et le fallback de
démonstration dans `static/js/api.js` restent des miroirs documentaires à
mettre à jour lors d’un changement de release. Les tags historiques incluent
`V.0.3` et `V.0.3.1`. La version préparée est désormais `1.0.0` ; aucun tag ne
doit être créé avant examen du build final, de son hash et des notes de version.

Détenir est placé sous `GPL-3.0-or-later`; le texte officiel est `LICENSE` à la
racine. Cette licence ne remplace pas les licences propres aux dépendances ou
outils indépendants. Les notices de référence restent sous
`third_party_licenses/` et dans `docs/THIRD_PARTY_NOTICES.md`.
