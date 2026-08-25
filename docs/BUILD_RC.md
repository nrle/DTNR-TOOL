# Construire les candidats Détenir 1.0.0-rc.1

Les builds doivent partir d’un checkout propre et d’un environnement virtuel
neuf. Ne placer aucune donnée utilisateur dans le dépôt. La migration réelle
reste exclue de cette phase de packaging.

## macOS — Détenir.app

```bash
git status --short
python3 -m venv .venv-build
source .venv-build/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -r requirements-build.txt
zsh scripts/build_macos.sh
```

Le script produit `dist/Détenir.app` et embarque `static/`, `docs/`, le logo,
l’icône `.icns`, `LICENSE`, `CHANGELOG.md`, pywebview, bagit et les dépendances
résolues par PyInstaller. Il n’ajoute ni `data/` ni `third_party/`.

Validation courte :

1. lancer l’application depuis Finder ;
2. vérifier « À propos » : `Détenir 1.0.0-rc.1` et `Release Candidate` ;
3. vérifier l’icône, les trois documents intégrés et la licence ;
4. confirmer l’utilisation de `~/Library/Application Support/Detenir` ;
5. vérifier le refus d’une seconde instance ;
6. poursuivre avec `docs/VALIDATION_RC.md`.

La signature et la notarisation restent nécessaires avant diffusion publique.

## Windows — Détenir.exe

Depuis un checkout propre sur Windows avec un Python 64 bits supporté :

```powershell
python -m venv .venv-build
.\.venv-build\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
```

Le script produit un dossier `dist\Détenir\` en mode `onedir`. Il embarque
`static/`, `docs/`, le logo, l’icône `.ico`, `LICENSE`, `CHANGELOG.md`,
pywebview, bagit et les dépendances résolues. Aucun Python utilisateur ne doit
être nécessaire pour lancer `dist\Détenir\Détenir.exe`.

Validation courte : WebView2, À propos/version, `%LOCALAPPDATA%\Detenir`,
verrou mono-instance, chemins Unicode, icône, puis checklist RC complète.

## Windows — bundle local de test Arrrr

Après installation manuelle des outils dans les dossiers ignorés par Git :

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1 -IncludeArrrrTools
```

Ce mode ajoute `third_party/steamless/`, `third_party/steamautocrack/` et
`third_party_licenses/`. Détenir les découvre depuis les ressources PyInstaller,
mais Arrrr reste désactivé par défaut. Ce bundle est réservé aux tests locaux :
ne pas le publier sans audit de redistribution des versions exactes et de
toutes leurs dépendances.

## Linux

Pour cette RC : **support expérimental / lancement depuis les sources**. Aucun
packaging Linux complexe n’est préparé avant validation réelle de GTK/WebKit ou
Qt sur une distribution cible.
