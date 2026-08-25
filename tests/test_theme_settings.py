import json
import tempfile
import unittest
from pathlib import Path

from detenir_core.parametres import PARAMETRES_PAR_DEFAUT, ParametresManager


class ThemeSettingsTest(unittest.TestCase):
    def test_symmetry_is_persisted_without_changing_the_default_theme(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            settings_file = Path(temporary_directory) / "parametres.json"
            manager = ParametresManager(str(settings_file))

            self.assertEqual(PARAMETRES_PAR_DEFAUT["theme"], "sable")
            self.assertEqual(manager.get_parametres()["theme"], "sable")

            saved = manager.sauvegarder_parametres({"theme": "symmetry"})

            self.assertEqual(saved["theme"], "symmetry")
            self.assertEqual(ParametresManager(str(settings_file)).get_parametres()["theme"], "symmetry")
            self.assertEqual(json.loads(settings_file.read_text(encoding="utf-8"))["theme"], "symmetry")

    def test_unknown_theme_still_falls_back_to_sable(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            settings_file = Path(temporary_directory) / "parametres.json"
            settings_file.write_text('{"theme": "theme-inconnu"}', encoding="utf-8")

            self.assertEqual(ParametresManager(str(settings_file)).get_parametres()["theme"], "sable")


if __name__ == "__main__":
    unittest.main()
