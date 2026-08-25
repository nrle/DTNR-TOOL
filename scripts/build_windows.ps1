param(
  [switch]$IncludeArrrrTools
)

$ErrorActionPreference = "Stop"

# Candidat de build Windows V1. À exécuter et valider sur une machine Windows.
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $ProjectRoot

$PyInstallerArgs = @(
  "--noconfirm",
  "--clean",
  "--windowed",
  "--onedir",
  "--name", "Détenir",
  "--icon", "assets/windows/detenir.ico",
  "--add-data", "static;static",
  "--add-data", "docs;docs",
  "--add-data", "assets/branding/detenir-logo.png;assets/branding",
  "--add-data", "LICENSE;.",
  "--add-data", "CHANGELOG.md;.",
  "--collect-all", "webview"
)

if ($IncludeArrrrTools) {
  $RequiredTools = @(
    "third_party/steamless/Steamless.CLI.exe",
    "third_party/steamautocrack/SteamAutoCrack.exe"
  )
  foreach ($RequiredTool in $RequiredTools) {
    if (-not (Test-Path -LiteralPath $RequiredTool -PathType Leaf)) {
      throw "Build Arrrr refusé : outil absent ($RequiredTool)."
    }
  }
  $PyInstallerArgs += @(
    "--add-data", "third_party/steamless;third_party/steamless",
    "--add-data", "third_party/steamautocrack;third_party/steamautocrack",
    "--add-data", "third_party_licenses;third_party_licenses"
  )
  Write-Warning "BUILD LOCAL DE TEST : outils Arrrr réels inclus. Ne pas distribuer sans audit des licences exactes."
}

python -m pip install -r requirements-build.txt
& python -m PyInstaller @PyInstallerArgs "main.py"

Write-Host "Application candidate créée : $ProjectRoot\dist\Détenir\Détenir.exe"
