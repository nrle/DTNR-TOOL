#!/bin/zsh
set -euo pipefail

# Construit une application macOS locale dans dist/Détenir.app.
# À lancer depuis la racine du dépôt : zsh scripts/build_macos.sh

PROJECT_ROOT="${0:A:h:h}"
cd "$PROJECT_ROOT"

python3 -m pip install -r requirements-build.txt
python3 -m PyInstaller \
  --noconfirm \
  --clean \
  --windowed \
  --onedir \
  --name "Détenir" \
  --icon "assets/macos/detenir.icns" \
  --add-data "static:static" \
  --add-data "docs:docs" \
  --add-data "assets/branding/detenir-logo.png:assets/branding" \
  --add-data "LICENSE:." \
  --add-data "CHANGELOG.md:." \
  --collect-all webview \
  main.py

print "Application créée : $PROJECT_ROOT/dist/Détenir.app"
