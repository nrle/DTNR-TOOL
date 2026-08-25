import hashlib
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from detenir_core.experimental.reinstall_builder.cli import main as cli_main
from detenir_core.experimental.reinstall_builder.package import (
    create_restoration_package,
    restore_package,
    verify_restoration_package,
)
from detenir_core.experimental.reinstall_builder.web_ui import HTML_PATH, execute_action


def file_snapshot(root):
    return {
        path.relative_to(root).as_posix(): (
            path.read_bytes(), path.stat().st_mtime_ns,
        )
        for path in root.rglob("*") if path.is_file() and not path.is_symlink()
    }


class RestorationFlowTests(unittest.TestCase):
    def _fake_game(self, root, name="Fake Game é"):
        game = Path(root, name)
        files = {
            "FakeGame.exe": b"fake-windows-executable",
            "data/level1.dat": b"level-one",
            "data/level2.dat": b"level-two",
            "config/default.ini": "langue=français\n".encode("utf-8"),
        }
        for relative, content in files.items():
            target = game / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        return game, files

    def _create(self, temporary_directory):
        source, files = self._fake_game(temporary_directory)
        packages = Path(temporary_directory, "paquets")
        result = create_restoration_package(
            source, packages, "Jeu Démo é", "FakeGame.exe"
        )
        return source, files, Path(result["package_directory"]), result

    def test_complete_create_verify_restore_flow_preserves_source(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            source, expected, package, creation = self._create(temporary_directory)
            before = file_snapshot(source)

            verification = verify_restoration_package(package)
            destination = Path(temporary_directory, "restauré", "Jeu Démo é")
            restoration = restore_package(package, destination)

            self.assertTrue(creation["verification"]["valid"])
            self.assertTrue(verification["valid"])
            self.assertTrue(restoration["verification_after"]["valid"])
            restored = {
                path.relative_to(destination).as_posix(): path.read_bytes()
                for path in destination.rglob("*") if path.is_file()
            }
            self.assertEqual(restored, expected)
            self.assertEqual(file_snapshot(source), before)
            manifest = json.loads((package / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["game"]["main_executable"], "FakeGame.exe")
            for item in manifest["files"]:
                self.assertEqual(
                    item["sha256"],
                    hashlib.sha256(expected[item["relative_path"]]).hexdigest(),
                )

    def test_corruption_missing_size_and_hash_are_detected(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            _, _, package, _ = self._create(temporary_directory)
            target = package / "payload" / "data" / "level1.dat"
            target.write_bytes(b"corrupted-longer")
            report = verify_restoration_package(package)
            self.assertFalse(report["valid"])
            self.assertEqual(report["corrupted_files"][0]["relative_path"], "data/level1.dat")
            self.assertIn("SHA-256 différent", report["corrupted_files"][0]["reasons"])
            self.assertTrue(any("taille" in reason for reason in report["corrupted_files"][0]["reasons"]))

            target.unlink()
            report = verify_restoration_package(package)
            self.assertIn("data/level1.dat", report["missing_files"])

    def test_manifest_traversal_and_wrong_declared_values_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            _, _, package, _ = self._create(temporary_directory)
            manifest_path = package / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["files"][0]["relative_path"] = "../escape.dat"
            manifest["files"][1]["size"] += 1
            manifest["files"][2]["sha256"] = "0" * 64
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            report = verify_restoration_package(package)
            self.assertFalse(report["valid"])
            self.assertTrue(any("non sûr" in warning for warning in report["warnings"]))
            self.assertGreaterEqual(len(report["corrupted_files"]), 2)

    def test_unexpected_payload_file_is_reported_but_not_invalid(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            _, _, package, _ = self._create(temporary_directory)
            (package / "payload" / "note.txt").write_text("extra", encoding="utf-8")
            report = verify_restoration_package(package)
            self.assertTrue(report["valid"])
            self.assertEqual(report["unexpected_files"], ["note.txt"])

    def test_invalid_sources_and_executables_are_refused(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            output = Path(temporary_directory, "output")
            with self.assertRaises(FileNotFoundError):
                create_restoration_package(Path(temporary_directory, "missing"), output, "Game", "game.exe")
            empty = Path(temporary_directory, "empty")
            empty.mkdir()
            with self.assertRaises(ValueError):
                create_restoration_package(empty, output, "Game", "game.exe")
            source, _ = self._fake_game(temporary_directory, "source")
            with self.assertRaises(ValueError):
                create_restoration_package(source, output, "Game", "missing.exe")
            with self.assertRaises(ValueError):
                create_restoration_package(source, output, "Game", "../outside.exe")
            with self.assertRaises(ValueError):
                create_restoration_package(source, output, "Game", str(Path(temporary_directory, "outside.exe")))

    @unittest.skipUnless(hasattr(os, "symlink"), "Liens symboliques indisponibles")
    def test_outgoing_symlink_is_excluded_from_package(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            source, _ = self._fake_game(temporary_directory, "source")
            outside = Path(temporary_directory, "secret.dat")
            outside.write_bytes(b"secret")
            os.symlink(outside, source / "data" / "escape.dat")
            result = create_restoration_package(source, Path(temporary_directory, "output"), "Game", "FakeGame.exe")
            package = Path(result["package_directory"])
            self.assertFalse((package / "payload" / "data" / "escape.dat").exists())
            self.assertTrue(any("Lien symbolique" in warning for warning in result["creation_report"]["warnings"]))

    def test_existing_package_and_destination_are_refused(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            source, _, package, _ = self._create(temporary_directory)
            with self.assertRaises(FileExistsError):
                create_restoration_package(source, package.parent, "Jeu Démo é", "FakeGame.exe")
            destination = Path(temporary_directory, "destination")
            destination.mkdir()
            with self.assertRaises(FileExistsError):
                restore_package(package, destination)

    def test_explicit_overwrite_replaces_package_and_destination(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            source, _, package, _ = self._create(temporary_directory)
            (package / "obsolete.txt").write_text("old", encoding="utf-8")
            recreated = create_restoration_package(
                source, package.parent, "Jeu Démo é", "FakeGame.exe", overwrite=True
            )
            self.assertTrue(recreated["verification"]["valid"])
            self.assertFalse((package / "obsolete.txt").exists())

            destination = Path(temporary_directory, "destination")
            destination.mkdir()
            (destination / "obsolete.txt").write_text("old", encoding="utf-8")
            report = restore_package(package, destination, overwrite=True)
            self.assertTrue(report["verification_after"]["valid"])
            self.assertFalse((destination / "obsolete.txt").exists())

    def test_missing_or_unsupported_manifest_is_reported(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            package = Path(temporary_directory, "broken.detnr-experimental")
            package.mkdir()
            missing = verify_restoration_package(package)
            self.assertFalse(missing["valid"])
            self.assertTrue(any("manifest.json" in warning for warning in missing["warnings"]))
            (package / "manifest.json").write_text(
                json.dumps({"format_version": 999, "experimental": True, "files": []}),
                encoding="utf-8",
            )
            (package / "payload").mkdir()
            unsupported = verify_restoration_package(package)
            self.assertFalse(unsupported["valid"])
            self.assertTrue(any("non pris en charge" in warning for warning in unsupported["warnings"]))

    def test_creation_interruption_cleans_staging(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            source, _ = self._fake_game(temporary_directory, "source")
            output = Path(temporary_directory, "output")
            with patch(
                "detenir_core.experimental.reinstall_builder.package.shutil.copy2",
                side_effect=OSError("interruption simulée"),
            ), self.assertRaises(OSError):
                create_restoration_package(source, output, "Game", "FakeGame.exe")
            self.assertEqual(list(output.glob("*.detnr-experimental")), [])
            self.assertEqual(list(output.glob(".*.staging-*")), [])

    def test_restore_interruption_leaves_no_partial_destination(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            _, _, package, _ = self._create(temporary_directory)
            destination = Path(temporary_directory, "destination")
            with patch(
                "detenir_core.experimental.reinstall_builder.package.shutil.copy2",
                side_effect=OSError("interruption simulée"),
            ), self.assertRaises(OSError):
                restore_package(package, destination)
            self.assertFalse(destination.exists())
            self.assertEqual(list(destination.parent.glob(".*.restoring-*")), [])

    def test_sensitive_destination_is_refused(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            _, _, package, _ = self._create(temporary_directory)
            with self.assertRaises(ValueError):
                restore_package(package, Path.home(), overwrite=True)
            with self.assertRaises(ValueError):
                restore_package(package, Path("/etc/detenir-test"), overwrite=True)

    def test_cli_json_flow_and_dry_run_do_not_launch(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            source, _ = self._fake_game(temporary_directory, "source")
            output = Path(temporary_directory, "output")
            stdout = StringIO()
            with redirect_stdout(stdout):
                code = cli_main(["create", str(source), str(output), "--name", "Game", "--executable", "FakeGame.exe", "--json"])
            self.assertEqual(code, 0)
            package = output / "Game.detnr-experimental"
            with redirect_stdout(StringIO()):
                self.assertEqual(cli_main(["verify", str(package), "--json"]), 0)
            destination = Path(temporary_directory, "restored")
            with redirect_stdout(StringIO()):
                self.assertEqual(cli_main(["restore", str(package), str(destination), "--json"]), 0)
            with patch("subprocess.Popen") as popen, redirect_stdout(StringIO()):
                self.assertEqual(cli_main(["launch-check", str(package), str(destination), "--dry-run", "--json"]), 0)
            popen.assert_not_called()

    def test_experimental_html_actions_cover_flow_without_launching(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            source, _ = self._fake_game(temporary_directory, "source")
            analysis = execute_action("analyze", {
                "source_directory": str(source), "game_name": "Fake Game",
            })
            self.assertEqual(analysis["file_count"], 4)
            created = execute_action("create", {
                "source_directory": str(source),
                "output_directory": str(Path(temporary_directory, "output")),
                "game_name": "Fake Game", "executable_path": "FakeGame.exe",
                "calculate_hashes": True,
            })
            package = created["package_directory"]
            self.assertTrue(execute_action("verify", {"package_directory": package})["valid"])
            destination = str(Path(temporary_directory, "restored"))
            self.assertTrue(execute_action("restore", {
                "package_directory": package, "destination_directory": destination,
            })["success"])
            with patch("subprocess.Popen") as popen:
                launch = execute_action("launch-check", {
                    "package_directory": package, "restored_directory": destination,
                })
            self.assertTrue(launch["dry_run"])
            popen.assert_not_called()

    def test_experimental_html_contains_all_actions_and_session_token(self):
        html = HTML_PATH.read_text(encoding="utf-8")
        for action in ("analyze", "create", "verify", "restore", "launch-check"):
            self.assertIn(f'data-action="{action}"', html)
        self.assertIn("__DETENIR_SESSION_TOKEN__", html)


if __name__ == "__main__":
    unittest.main()
