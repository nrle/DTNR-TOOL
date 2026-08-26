#!/bin/zsh
set -euo pipefail

# Construit une application macOS locale dans dist/Détenir.app.
# À lancer depuis la racine du dépôt : zsh scripts/build_macos.sh

PROJECT_ROOT="${0:A:h:h}"
cd "$PROJECT_ROOT"

APP_VERSION="$(python3 -c 'from detenir_core.version import APP_VERSION; print(APP_VERSION)')"
BUILD_VERSION="${APP_VERSION%%-*}"

python3 -m pip install -r requirements-build.txt
python3 -m PyInstaller \
  --noconfirm \
  --clean \
  --windowed \
  --onedir \
  --name "Détenir" \
  --osx-bundle-identifier "com.nrle.detenir" \
  --icon "assets/branding/detenir-logo.png" \
  --add-data "static:static" \
  --add-data "docs:docs" \
  --add-data "assets/branding/detenir-logo.png:assets/branding" \
  --add-data "LICENSE:." \
  --add-data "CHANGELOG.md:." \
  --collect-all webview \
  main.py

INFO_PLIST="$PROJECT_ROOT/dist/Détenir.app/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $APP_VERSION" "$INFO_PLIST"
if ! /usr/libexec/PlistBuddy -c "Set :CFBundleVersion $BUILD_VERSION" "$INFO_PLIST"; then
  /usr/libexec/PlistBuddy -c "Add :CFBundleVersion string $BUILD_VERSION" "$INFO_PLIST"
fi

print "Application créée : $PROJECT_ROOT/dist/Détenir.app"
