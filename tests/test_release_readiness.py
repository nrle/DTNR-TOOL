import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from wsgiref.util import setup_testing_defaults

from detenir_core.diagnostic_demarrage import (
    DependancesManquantesError,
    diagnostiquer_environnement,
    verifier_dependances_obligatoires,
)
from main import Api, creer_application_web


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class ReleaseReadinessTests(unittest.TestCase):
    def test_missing_dependency_message_names_install_command(self):
        def finder(module):
            return None if module == "webview" else object()

        with self.assertRaises(DependancesManquantesError) as contexte:
            verifier_dependances_obligatoires(trouveur=finder)

        self.assertIn("pywebview", str(contexte.exception))
        self.assertIn("-m pip install -r requirements.txt", str(contexte.exception))

    def test_environment_diagnostic_does_not_create_data_root(self):
        with tempfile.TemporaryDirectory() as temporaire:
            racine = Path(temporaire) / "absente"
            resultat = diagnostiquer_environnement(racine)

            self.assertTrue(resultat["ok"])
            self.assertFalse(resultat["donnees"]["existe"])
            self.assertTrue(resultat["donnees"]["ecriture"])
            self.assertFalse(racine.exists())

    def test_embedded_help_is_whitelisted(self):
        api = Api.__new__(Api)

        aide = api.lire_document_aide("COMPRENDRE_MON_EXEMPLAIRE.md")

        self.assertTrue(aide["succes"])
        self.assertIn("# Comprendre mon Exemplaire", aide["contenu"])
        self.assertFalse(api.lire_document_aide("../README.md")["succes"])

    def test_application_diagnostic_reports_runtime_dependencies(self):
        with tempfile.TemporaryDirectory() as temporaire:
            api = Api(data_root=Path(temporaire) / "data", migrate_legacy=False)
            try:
                resultat = api.get_diagnostic()
                about = api.get_about()
            finally:
                api.close()

            from detenir_core.version import APP_VERSION

            self.assertTrue(resultat["dependances"]["webview"]["disponible"])
            self.assertEqual(resultat["dependances"]["bagit"]["version"], "1.9.0")
            self.assertEqual(resultat["version_detenir"], APP_VERSION)
            self.assertEqual(about["version"], APP_VERSION)

    def test_main_window_confirms_close_only_for_active_operations(self):
        source = (PROJECT_ROOT / "main.py").read_text(encoding="utf-8")

        self.assertIn("fenetre_principale.events.closing += api.confirmer_fermeture_si_operation", source)
        self.assertIn("Une opération est encore en cours", source)

    def test_embedded_web_app_serves_index_at_root(self):
        environnement = {}
        setup_testing_defaults(environnement)
        environnement["PATH_INFO"] = "/"
        statut = []

        def demarrer_reponse(code, _entetes, _exc_info=None):
            statut.append(code)

        contenu = b"".join(creer_application_web()(environnement, demarrer_reponse))

        self.assertEqual(statut, ["200 OK"])
        self.assertIn(b"<!DOCTYPE html>", contenu)

    def test_smoke_script_uses_only_a_temporary_root(self):
        with tempfile.TemporaryDirectory() as temporaire:
            racine_interdite = Path(temporaire) / "ne-pas-toucher"
            environnement = dict(os.environ)
            environnement["DETENIR_DATA_DIR"] = str(racine_interdite)
            resultat = subprocess.run(
                [sys.executable, "scripts/smoke_test.py"],
                cwd=PROJECT_ROOT,
                env=environnement,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(resultat.returncode, 0, resultat.stderr)
            self.assertIn("persistance vérifiés", resultat.stdout)
            self.assertFalse(racine_interdite.exists())

    def test_branding_assets_are_wired_for_packaging(self):
        logo = PROJECT_ROOT / "assets" / "branding" / "detenir-logo.png"
        icon_macos = PROJECT_ROOT / "assets" / "macos" / "detenir.icns"
        icon_windows = PROJECT_ROOT / "assets" / "windows" / "detenir.ico"
        icon_linux = PROJECT_ROOT / "assets" / "linux" / "detenir.png"
        build_script = (PROJECT_ROOT / "scripts" / "build_macos.sh").read_text(encoding="utf-8")
        requirements = (PROJECT_ROOT / "requirements.txt").read_text(encoding="utf-8")
        build_requirements = (PROJECT_ROOT / "requirements-build.txt").read_text(encoding="utf-8")
        build_windows = (PROJECT_ROOT / "scripts" / "build_windows.ps1").read_text(encoding="utf-8")
        build_windows_standard = build_windows.split("if ($IncludeArrrrTools)", 1)[0]
        main_source = (PROJECT_ROOT / "main.py").read_text(encoding="utf-8")

        self.assertEqual(logo.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(icon_linux.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(icon_macos.read_bytes()[:4], b"icns")
        self.assertEqual(icon_windows.read_bytes()[:4], b"\x00\x00\x01\x00")
        self.assertIn('--icon "assets/branding/detenir-logo.png"', build_script)
        self.assertIn('--add-data "assets/branding/detenir-logo.png:assets/branding"', build_script)
        self.assertNotIn('--add-data "assets:assets"', build_script)
        self.assertIn('--add-data "LICENSE:."', build_script)
        self.assertIn('--osx-bundle-identifier "com.nrle.detenir"', build_script)
        self.assertIn("CFBundleShortVersionString $APP_VERSION", build_script)
        self.assertIn("bottle==0.13.4", requirements)
        self.assertIn("Pillow>=10,<12", build_requirements)
        self.assertIn("--onedir", build_script)
        self.assertNotIn("third_party/", build_script)
        self.assertNotIn("data/", build_script)
        self.assertNotIn("/Volumes/", build_script)
        self.assertIn('"--icon", "assets/windows/detenir.ico"', build_windows)
        self.assertIn('"--add-data", "static;static"', build_windows)
        self.assertIn('"--add-data", "docs;docs"', build_windows)
        self.assertIn('"--add-data", "LICENSE;."', build_windows)
        self.assertIn('"--collect-all", "webview"', build_windows)
        self.assertIn('"--onedir"', build_windows)
        self.assertNotIn("third_party/", build_windows_standard)
        self.assertNotIn("data/", build_windows)
        self.assertNotIn("/Volumes/", build_windows)
        self.assertIn('"third_party/steamless;third_party/steamless"', build_windows)
        self.assertIn('"third_party/steamautocrack;third_party/steamautocrack"', build_windows)
        self.assertIn('"third_party_licenses;third_party_licenses"', build_windows)
        self.assertIn("project_root=resolve_resource_root()", main_source)
        from detenir_core.metadata.network import USER_AGENT
        from detenir_core.version import APP_VERSION

        self.assertEqual(USER_AGENT, f"Detenir/{APP_VERSION} (+https://github.com/nrle/detnr)")


if __name__ == "__main__":
    unittest.main()
