# Installer Détenir depuis les sources

## Versions et dépendances

La V1 requiert Python 3.9 au minimum. L’environnement effectivement validé est
macOS avec Python 3.9.6, pywebview 6.2.1, bottle 0.13.4 et bagit 1.9.0.

Python 3.9 à 3.13 constitue la plage prévue pour l’exécution depuis les
sources. Cela ne signifie pas que toutes ces versions ont déjà été
testées sur chaque OS. Python 3.14 n’est pas déclaré incompatible : le problème
Windows observé était l’absence du module `webview`, donc une installation de
dépendances incorrecte. Il reste à qualifier avec pywebview sur une vraie
machine Windows.

Les dépendances obligatoires sont :

- `pywebview==6.2.1` pour la fenêtre native et le pont JavaScript/Python ;
- `bottle==0.13.4` pour le serveur local de l’interface ;
- `bagit==1.9.0` pour créer et vérifier les Exemplaires BagIt.

Arrrr, Wine, .NET/Mono et les exécutables tiers sont optionnels. Aucun n’est
nécessaire pour lancer ou utiliser normalement Détenir.

`innoextract` est également optionnel : lorsqu’il est présent, Détenir peut
obtenir des indices supplémentaires sans extraire ni lancer certains
installateurs GOG/Inno Setup. Son absence n’empêche ni l’analyse générale ni la
création d’un Exemplaire.

## Avant une première migration

Si un ancien dossier `data/` existe dans le dépôt, en faire une copie complète
dans un emplacement distinct **avant le premier lancement susceptible de le
migrer**. Conserver cette sauvegarde jusqu’à validation manuelle de la nouvelle
racine utilisateur. Ne jamais tester une corruption ou une reprise directement
sur les données personnelles.

## macOS

Dans Terminal, depuis la racine du dépôt :

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt
python3 scripts/diagnostic_environment.py
python3 main.py
```

Les données sont enregistrées dans :

```text
~/Library/Application Support/Detenir
```

Si le Python fourni par macOS pose des problèmes de focus avec pywebview,
utiliser une distribution Python autonome, par exemple celle de python.org ou
Homebrew, puis recréer le `.venv`.

Le script `zsh scripts/build_macos.sh` utilise PyInstaller et produit
`dist/Détenir.app`. Le build arm64 a été qualifié fonctionnellement sur macOS
15.7.3. Il n’est toutefois ni signé avec un Developer ID Apple ni notarisé ;
Gatekeeper peut donc afficher un avertissement.

## Windows

Installer une version 64 bits de Python dans la plage candidate, en veillant à
rendre la commande `python` accessible. Dans PowerShell :

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python scripts\diagnostic_environment.py
python -c "import webview; print('webview importé')"
python -c "import bagit; print('bagit importé')"
python main.py
```

Si PowerShell refuse l’activation, on peut utiliser directement :

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

Les données sont enregistrées dans :

```text
%LOCALAPPDATA%\Detenir
```

pywebview utilise de préférence le moteur Edge Chromium. Installer ou réparer
le **Microsoft Edge WebView2 Runtime** si la fenêtre est vide ou si le moteur
n’est pas disponible. `pywebview` installe également sa dépendance Windows
`pythonnet` via `requirements.txt`.

Détenir utilise un verrou natif : une deuxième instance visant la même racine
est refusée proprement. Les builds Windows ne sont pas encore qualifiés ; le
lancement depuis les sources est la procédure disponible pour cette V1.

Le script candidat `scripts/build_windows.ps1` prépare un dossier PyInstaller
contenant `Détenir.exe`, `static/`, `docs/`, le branding et les dépendances
collectées. Il doit être exécuté **sur Windows** : aucun build Windows n’a été
qualifié pour cette V1 et aucun binaire officiel n’est fourni.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
```

La sortie attendue est `dist\Détenir\Détenir.exe`. Le mode dossier est retenu
pour la V1 car il est plus simple à diagnostiquer qu’un exécutable monolithique.

Pour les futurs tests Windows réels d’Arrrr, un mode local opt-in embarque les
outils installés dans les dossiers `third_party/` ignorés par Git :

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1 -IncludeArrrrTools
```

Le script refuse ce mode si les exécutables principaux sont absents et inclut
également `third_party_licenses/`. Ce bundle de test n’est pas un artefact V1
redistribuable tant que ses composants exacts n’ont pas été audités.

## Linux

Linux nécessite de choisir explicitement un backend pywebview. La voie GTK est
la référence documentaire actuelle.

Sur une distribution Debian/Ubuntu récente, installer d’abord les bibliothèques
système GTK/WebKit :

```bash
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-webkit2-4.1
```

Puis, depuis le dépôt :

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt
python3 -m pip install "pywebview[gtk]==6.2.1"
python3 scripts/diagnostic_environment.py
python3 main.py
```

Qt reste une alternative avec `python3 -m pip install
"pywebview[qt]==6.2.1"`. Ne pas installer simultanément plusieurs backends sans
raison : cela complique le diagnostic et les futurs builds.

Pour Fedora, Arch ou une autre famille, installer les équivalents GTK 3,
PyGObject et WebKit2GTK fournis par la distribution. Cette documentation ne
prétend pas valider ces distributions.

Les données sont enregistrées dans :

```text
$XDG_DATA_HOME/detenir
```

ou, si `XDG_DATA_HOME` n’est pas défini :

```text
~/.local/share/detenir
```

Aucun build Linux n’est encore fourni.

## Diagnostiquer l’environnement

Les commandes suivantes doivent toutes utiliser le même Python :

```bash
python --version
python -m pip --version
python -c "import importlib.metadata as m; import webview; print(m.version('pywebview'))"
python -c "import importlib.metadata as m; import bagit; print(m.version('bagit'))"
python scripts/diagnostic_environment.py
```

Sur macOS/Linux, remplacer `python` par `python3` si nécessaire. Le chemin de
l’interpréteur affiché par le diagnostic doit correspondre au `.venv` actif.

Pour un diagnostic totalement isolé des données réelles :

```bash
DETENIR_DATA_DIR="$(mktemp -d)/detenir" python3 scripts/smoke_test.py
```

Sous PowerShell :

```powershell
$env:DETENIR_DATA_DIR = Join-Path $env:TEMP "detenir-smoke"
python scripts\smoke_test.py
Remove-Item Env:DETENIR_DATA_DIR
```

Le smoke test crée de toute façon sa propre racine temporaire et ne lance
aucune fenêtre native.

Documentation pywebview officielle :

- https://pywebview.flowrl.com/guide/installation
- https://pywebview.flowrl.com/guide/web_engine
- https://pywebview.flowrl.com/guide/freezing
