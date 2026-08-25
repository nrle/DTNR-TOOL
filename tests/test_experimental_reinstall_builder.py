import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from detenir_core.experimental.reinstall_builder.analyzer import (
    analyze_directory,
    detect_executable_candidates,
)
from detenir_core.experimental.reinstall_builder.exporters.inno_setup import (
    generate_inno_setup_script,
)
from detenir_core.experimental.reinstall_builder.integrations.ludusavi import (
    find_ludusavi_games,
    is_ludusavi_available,
    preview_save_backup,
)
from detenir_core.experimental.reinstall_builder.manifest_builder import (
    build_experimental_manifest,
    manifest_to_json,
)
from detenir_core.experimental.reinstall_builder.models import (
    CompatibilityReport,
    Confidence,
    InventoriedFile,
    RestorePlan,
    SourceGame,
    VerificationStatus,
)


class DirectoryAnalyzerTests(unittest.TestCase):
    def test_inventory_uses_relative_paths_and_optional_hashes(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            nested = Path(temporary_directory, "bin")
            nested.mkdir()
            content = b"game-content"
            Path(nested, "game.exe").write_bytes(content)

            plain = analyze_directory(temporary_directory)
            hashed = analyze_directory(temporary_directory, calculate_hashes=True)

            self.assertEqual(plain.files[0].relative_path, "bin/game.exe")
            self.assertEqual(plain.files[0].size, len(content))
            self.assertIsNone(plain.files[0].sha256)
            self.assertEqual(hashed.files[0].sha256, hashlib.sha256(content).hexdigest())
            self.assertEqual(hashed.files[0].verification_status, VerificationStatus.VERIFIED)

    def test_missing_source_is_rejected(self):
        with self.assertRaises(FileNotFoundError):
            analyze_directory("/path/that/does/not/exist")

    def test_disappeared_or_unreadable_file_becomes_warning(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            Path(temporary_directory, "volatile.dat").write_bytes(b"data")
            with patch(
                "detenir_core.experimental.reinstall_builder.analyzer._sha256",
                side_effect=FileNotFoundError("disparu pendant l'analyse"),
            ):
                result = analyze_directory(temporary_directory, calculate_hashes=True)
            self.assertEqual(result.files, [])
            self.assertIn("volatile.dat", result.warnings[0])

    @unittest.skipUnless(hasattr(os, "symlink"), "Liens symboliques indisponibles")
    def test_symbolic_links_are_not_followed(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            outside = Path(temporary_directory).parent / "outside-reinstall-test.txt"
            outside.write_text("outside", encoding="utf-8")
            try:
                os.symlink(outside, Path(temporary_directory, "escape.txt"))
                result = analyze_directory(temporary_directory)
                self.assertEqual(result.files, [])
                self.assertIn("Lien symbolique ignoré", result.warnings[0])
            finally:
                outside.unlink(missing_ok=True)


class ExecutableDetectionTests(unittest.TestCase):
    def test_candidates_are_scored_and_obvious_helpers_penalized(self):
        files = [
            InventoriedFile("MyGame.exe", 20 * 1024 * 1024),
            InventoriedFile("tools/setup.exe", 30 * 1024 * 1024),
            InventoriedFile("launcher.exe", 100_000),
            InventoriedFile("readme.txt", 1_000),
        ]
        candidates = detect_executable_candidates(files, "My Game")
        self.assertEqual([candidate.relative_path for candidate in candidates], [
            "MyGame.exe", "launcher.exe", "tools/setup.exe",
        ])
        self.assertGreater(candidates[0].score, candidates[1].score)
        self.assertTrue(any("setup" in reason for reason in candidates[-1].reasons))


class ManifestAndExporterTests(unittest.TestCase):
    def setUp(self):
        self.game = SourceGame("C:/Games/Example", "Example", main_executable="Example.exe")
        self.file = InventoriedFile("Example.exe", 42)
        self.compatibility = CompatibilityReport(
            restorability_level=4,
            warnings=["Compatibilité non garantie"],
            overall_confidence=Confidence.POSSIBLE,
        )
        self.plan = RestorePlan(
            files_to_copy=["Example.exe"],
            proposed_destination="{autopf}\\Example",
            main_executable="Example.exe",
        )

    def test_manifest_is_explicitly_experimental_and_stable_json(self):
        manifest = build_experimental_manifest(
            self.game, [self.file], self.compatibility, self.plan,
        )
        first = manifest_to_json(manifest)
        second = manifest_to_json(build_experimental_manifest(
            self.game, [self.file], self.compatibility, self.plan,
        ))
        parsed = json.loads(first)
        self.assertEqual(first, second)
        self.assertTrue(parsed["experimental"])
        self.assertEqual(parsed["format_version"], 1)
        self.assertEqual(parsed["compatibility"]["overall_confidence"], "possible")

    def test_inno_script_copies_payload_and_creates_shortcut(self):
        script = generate_inno_setup_script("Example", self.plan, game_version="1.2")
        self.assertIn("PROTOTYPE EXPÉRIMENTAL", script)
        self.assertIn("recursesubdirs", script)
        self.assertIn("Uninstallable=yes", script)
        self.assertIn("{autodesktop}\\Example", script)
        self.assertIn("{app}\\Example.exe", script)

    def test_inno_script_requires_validated_executable(self):
        with self.assertRaises(ValueError):
            generate_inno_setup_script("Example", RestorePlan())

    def test_inno_script_rejects_unsafe_paths_and_line_injection(self):
        for executable in ("C:/Games/game.exe", "/game.exe", "../game.exe"):
            with self.subTest(executable=executable), self.assertRaises(ValueError):
                generate_inno_setup_script(
                    "Example", RestorePlan(main_executable=executable)
                )
        with self.assertRaises(ValueError):
            generate_inno_setup_script("Example\n[Code]", self.plan)

    def test_inno_script_escapes_quotes_and_literal_constants(self):
        script = generate_inno_setup_script('Example "{app}"', self.plan)
        self.assertIn('AppName=Example ""{{app}""', script)


class LudusaviIntegrationTests(unittest.TestCase):
    @patch("detenir_core.experimental.reinstall_builder.integrations.ludusavi.shutil.which", return_value=None)
    def test_absent_ludusavi_is_reported_without_subprocess(self, which):
        with patch("subprocess.run") as run:
            self.assertFalse(is_ludusavi_available())
            result = find_ludusavi_games()
            preview = preview_save_backup("Example")
        self.assertFalse(result.available)
        self.assertFalse(preview.available)
        self.assertIn("pas installé", result.stderr)
        run.assert_not_called()

    @patch("detenir_core.experimental.reinstall_builder.integrations.ludusavi.shutil.which", return_value="/bin/ludusavi")
    def test_preview_uses_argument_list_without_shell(self, which):
        with patch("subprocess.run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = "{}"
            run.return_value.stderr = ""
            result = preview_save_backup("Example")
        self.assertTrue(result.available)
        arguments, keywords = run.call_args
        self.assertIsInstance(arguments[0], list)
        self.assertIn("--preview", arguments[0])
        self.assertFalse(keywords["shell"])
        self.assertEqual(keywords["timeout"], 15)


if __name__ == "__main__":
    unittest.main()
