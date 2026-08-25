import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from detenir_core.chemins import (
    CheminsDonnees,
    DATA_MARKER,
    DataRootConflictError,
    VerrouRacineDonnees,
    preparer_racine_donnees,
    racine_donnees_par_defaut,
)
from main import Api


class UserDataPathsTests(unittest.TestCase):
    def test_platform_roots_and_override(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary) / "home"
            local = Path(temporary) / "local"
            xdg = Path(temporary) / "xdg"
            override = Path(temporary) / "override"
            self.assertEqual(
                racine_donnees_par_defaut("darwin", {}, home),
                home.resolve() / "Library" / "Application Support" / "Detenir",
            )
            self.assertEqual(
                racine_donnees_par_defaut("win32", {"LOCALAPPDATA": str(local)}, home),
                local.resolve() / "Detenir",
            )
            self.assertEqual(
                racine_donnees_par_defaut("linux", {"XDG_DATA_HOME": str(xdg)}, home),
                xdg.resolve() / "detenir",
            )
            self.assertEqual(
                racine_donnees_par_defaut("linux", {}, home),
                home.resolve() / ".local" / "share" / "detenir",
            )
            self.assertEqual(
                racine_donnees_par_defaut("linux", {"DETENIR_DATA_DIR": str(override)}, home),
                override.resolve(),
            )

    def test_migration_is_verified_idempotent_and_keeps_legacy(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            legacy = root / "project" / "data"
            exemplar = legacy / "exemplaires" / "jeu"
            exemplar.mkdir(parents=True)
            (exemplar / "bagit.txt").write_text("BagIt-Version: 1.0\n", encoding="utf-8")
            old_path = str(exemplar)
            (legacy / "collection.json").write_text(
                json.dumps([{"id": "jeu", "dossier_exemplaire": old_path, "dossier_source": "/source/historique"}]),
                encoding="utf-8",
            )
            (legacy / "audits.json").write_text(
                json.dumps({"jeu": {"dossier_exemplaire": old_path}}), encoding="utf-8"
            )
            (legacy / "parametres.json").write_text('{"theme":"sable"}', encoding="utf-8")
            (legacy / "cache" / "metadata").mkdir(parents=True)
            (legacy / "cache" / "metadata" / "cover.jpg").write_bytes(b"cover")
            (legacy / "cache" / "third_party").mkdir(parents=True)
            (legacy / "cache" / "third_party" / "staging.tmp").write_bytes(b"temporaire")
            destination = root / "user" / "Detenir"
            chemins = CheminsDonnees.creer(destination)

            result = preparer_racine_donnees(chemins, legacy)

            self.assertEqual(result["status"], "migrated")
            self.assertTrue((destination / DATA_MARKER).is_file())
            self.assertTrue((legacy / "collection.json").is_file(), "l’ancien data doit rester intact")
            self.assertTrue((destination / "cache" / "metadata" / "cover.jpg").is_file())
            self.assertFalse((destination / "cache" / "third_party").exists())
            migrated_collection = json.loads((destination / "collection.json").read_text(encoding="utf-8"))
            self.assertEqual(migrated_collection[0]["dossier_exemplaire"], str(destination.resolve() / "exemplaires" / "jeu"))
            self.assertEqual(migrated_collection[0]["dossier_source"], "/source/historique")
            self.assertEqual(preparer_racine_donnees(chemins, legacy)["status"], "ready")

    def test_existing_destination_and_legacy_are_never_merged(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            legacy = root / "legacy"; legacy.mkdir(); (legacy / "collection.json").write_text("[]")
            destination = root / "new"; destination.mkdir(); (destination / "collection.json").write_text("[]")
            with self.assertRaises(DataRootConflictError):
                preparer_racine_donnees(CheminsDonnees.creer(destination), legacy)
            self.assertEqual((legacy / "collection.json").read_text(), "[]")
            self.assertEqual((destination / "collection.json").read_text(), "[]")

    def test_interrupted_migration_can_be_restarted(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            legacy = root / "legacy"; legacy.mkdir(); (legacy / "collection.json").write_text("[]")
            destination = root / "new"
            real_copytree = __import__("shutil").copytree

            def interrupted(source, target, **kwargs):
                Path(target).mkdir(parents=True)
                (Path(target) / "partiel").write_text("incomplet")
                raise OSError("interruption simulée")

            with patch("detenir_core.chemins.shutil.copytree", side_effect=interrupted):
                with self.assertRaises(OSError):
                    preparer_racine_donnees(CheminsDonnees.creer(destination), legacy)
            self.assertFalse(destination.exists())
            self.assertTrue(legacy.exists())
            with patch("detenir_core.chemins.shutil.copytree", side_effect=real_copytree):
                result = preparer_racine_donnees(CheminsDonnees.creer(destination), legacy)
            self.assertEqual(result["status"], "migrated")

    def test_existing_new_root_without_legacy_is_adopted(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            destination = root / "new"; destination.mkdir(); (destination / "collection.json").write_text("[]")
            result = preparer_racine_donnees(
                CheminsDonnees.creer(destination), rechercher_ancienne=False
            )
            self.assertEqual(result["status"], "adopted")
            self.assertTrue((destination / DATA_MARKER).is_file())


class DataRootLockTests(unittest.TestCase):
    def _subprocess_lock(self, root):
        script = (
            "from detenir_core.chemins import VerrouRacineDonnees, DataRootLockedError; "
            "import sys; "
            "lock=VerrouRacineDonnees(sys.argv[1]); "
            "\ntry:\n lock.acquire(); print('acquired')\n"
            "except DataRootLockedError:\n print('locked')\n"
        )
        return subprocess.run(
            [sys.executable, "-c", script, str(root)],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

    def test_same_root_is_locked_then_released_for_another_process(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "data"
            lock = VerrouRacineDonnees(root).acquire()
            self.assertEqual(self._subprocess_lock(root), "locked")
            lock.release()
            self.assertEqual(self._subprocess_lock(root), "acquired")

    def test_process_crash_does_not_leave_a_phantom_lock(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "data"
            script = (
                "import os,sys; from detenir_core.chemins import VerrouRacineDonnees; "
                "lock=VerrouRacineDonnees(sys.argv[1]).acquire(); os._exit(23)"
            )
            result = subprocess.run([sys.executable, "-c", script, str(root)], cwd=Path(__file__).resolve().parents[1])
            self.assertEqual(result.returncode, 23)
            self.assertEqual(self._subprocess_lock(root), "acquired")

    def test_two_different_roots_can_be_locked_together(self):
        with tempfile.TemporaryDirectory() as temporary:
            first = VerrouRacineDonnees(Path(temporary) / "a").acquire()
            second = VerrouRacineDonnees(Path(temporary) / "b").acquire()
            self.assertTrue(first.held)
            self.assertTrue(second.held)
            self.assertEqual(self._subprocess_lock(Path(temporary) / "c"), "acquired")
            second.release(); first.release()


class CollectionProtectionTests(unittest.TestCase):
    def test_empty_collection_and_unreadable_collection_are_distinct(self):
        with tempfile.TemporaryDirectory() as temporary:
            api = Api(data_root=Path(temporary) / "data", migrate_legacy=False)
            try:
                self.assertEqual(api.get_collection(), [])
                api.data_paths.collection.write_text("{invalide", encoding="utf-8")
                result = api.get_collection()
                self.assertFalse(result["ok"])
                self.assertEqual(result["error"]["code"], "collection_unreadable")
                self.assertTrue(result["error"]["recoverable"])
                self.assertIn("Aucun Exemplaire", result["error"]["message"])
                self.assertEqual(api.data_paths.collection.read_text(encoding="utf-8"), "{invalide")
                diagnostic = api.get_diagnostic()
                self.assertFalse(diagnostic["collection"]["lisible"])
                operation = api.demarrer_construction({})
                status = api.get_operation_status(operation["id"])
                self.assertEqual(status["statut"], "echec")
                self.assertEqual(status["resultat"]["error"], "collection_unreadable")
                self.assertEqual(api.data_paths.collection.read_text(encoding="utf-8"), "{invalide")
            finally:
                api.close()

    def test_collection_read_error_is_not_reported_as_empty(self):
        with tempfile.TemporaryDirectory() as temporary:
            api = Api(data_root=Path(temporary) / "data", migrate_legacy=False)
            try:
                api.data_paths.collection.write_text("[]", encoding="utf-8")
                with patch("builtins.open", side_effect=PermissionError("lecture refusée")):
                    result = api.get_collection()
                self.assertFalse(result["ok"])
                self.assertEqual(result["error"]["code"], "collection_unreadable")
            finally:
                api.close()

    def test_collection_persists_across_controlled_restart(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "data"
            exemplar = root / "exemplaires" / "jeu"; exemplar.mkdir(parents=True)
            first = Api(data_root=root, migrate_legacy=False)
            first.collection_mgr.sauvegarder_collection([
                {"id": "jeu", "titre": "Jeu", "dossier_exemplaire": str(exemplar)}
            ])
            first.close()
            second = Api(data_root=root, migrate_legacy=False)
            try:
                self.assertEqual(second.get_collection()[0]["id"], "jeu")
            finally:
                second.close()


if __name__ == "__main__":
    unittest.main()
