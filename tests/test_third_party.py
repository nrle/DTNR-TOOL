import json
import os
import shutil
import tempfile
import time
import unittest
import subprocess
import threading
from pathlib import Path
from unittest.mock import patch

from detenir_core.integrations.third_party import ThirdPartyManager
from detenir_core.integrations.third_party.base_adapter import BaseThirdPartyAdapter
from detenir_core.integrations.third_party.steamless_adapter import SteamlessAdapter
from detenir_core.parametres import ParametresManager
from main import Api


class ThirdPartyIntegrationTests(unittest.TestCase):
    def _manager(self, root, **tools):
        params = ParametresManager(str(root / "parametres.json"))
        config = {"arrr_enabled": True, "warning_acknowledged": True}
        for name, path in tools.items():
            config[name] = {"enabled": True, "executable_path": str(path)}
        params.sauvegarder_parametres({"third_party": config})
        return ThirdPartyManager(params, project_root=root)

    @staticmethod
    def _tool_status(manager, tool_id="steamless"):
        return next(tool for tool in manager.get_status()["tools"] if tool["tool_id"] == tool_id)

    def test_status_distinguishes_an_unconfigured_tool(self):
        with tempfile.TemporaryDirectory() as directory:
            status = self._tool_status(self._manager(Path(directory)))

            self.assertEqual(status["status_code"], "non_configure")
            self.assertEqual(status["file_state"], "non_configure")
            self.assertEqual(status["runtime_state"], "inconnu")
            self.assertFalse(status["path_configured"])
            self.assertFalse(status["path_detected"])
            self.assertFalse(status["available"])

    def test_status_finds_an_existing_absolute_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            executable = root / "tool"
            executable.write_text("#!/bin/sh\nexit 0\n")
            executable.chmod(0o755)

            status = self._tool_status(self._manager(root, steamless=executable))

            self.assertEqual(status["status_code"], "pret")
            self.assertEqual(status["file_state"], "trouve")
            self.assertEqual(status["runtime_state"], "non_requis")
            self.assertTrue(status["path_configured"])
            self.assertTrue(status["path_detected"])
            self.assertTrue(status["available"])
            self.assertEqual(status["path_display"], str(executable.resolve()))

    def test_status_distinguishes_an_absent_absolute_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            missing = root / "missing-tool"

            status = self._tool_status(self._manager(root, steamless=missing))

            self.assertEqual(status["status_code"], "absent")
            self.assertEqual(status["file_state"], "absent")
            self.assertTrue(status["path_configured"])
            self.assertFalse(status["path_detected"])
            self.assertFalse(status["available"])
            self.assertEqual(status["path_display"], str(missing.resolve(strict=False)))

    def test_legacy_relative_path_is_resolved_from_project_root(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            executable = root / "local-tools" / "tool"
            executable.parent.mkdir()
            executable.write_text("#!/bin/sh\nexit 0\n")
            executable.chmod(0o755)
            manager = self._manager(root, steamless=Path("local-tools/tool"))

            status = self._tool_status(manager)

            self.assertEqual(status["file_state"], "trouve")
            self.assertEqual(status["path_display"], str(executable.resolve()))
            self.assertTrue(status["available"])

    def test_legacy_relative_missing_path_remains_distinguishable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manager = self._manager(root, steamless=Path("local-tools/missing"))

            status = self._tool_status(manager)

            self.assertEqual(status["status_code"], "absent")
            self.assertEqual(status["file_state"], "absent")
            self.assertEqual(status["path_display"], str(root.resolve() / "local-tools" / "missing"))

    def test_windows_executable_found_on_macos_reports_missing_runtime(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            executable = root / "Steamless.CLI.exe"
            executable.write_bytes(b"MZ")
            manager = self._manager(root, steamless=executable)

            with patch("detenir_core.integrations.third_party.steamless_adapter.sys.platform", "darwin"), patch(
                "detenir_core.integrations.third_party.steamless_adapter.shutil.which", return_value=None
            ), patch("detenir_core.integrations.third_party.base_adapter.subprocess.Popen") as popen:
                status = self._tool_status(manager)

            popen.assert_not_called()
            self.assertEqual(status["file_state"], "trouve")
            self.assertEqual(status["status_code"], "runtime_manquant")
            self.assertEqual(status["runtime_state"], "manquant")
            self.assertEqual(status["runtime_name"], "Wine")
            self.assertEqual(status["version_state"], "non_interrogee")
            self.assertFalse(status["available"])
            self.assertNotIn("Introuvable", status["status"])

    def test_windows_executable_is_ready_when_runtime_is_available(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            executable = root / "Steamless.CLI.exe"
            executable.write_bytes(b"MZ")
            manager = self._manager(root, steamless=executable)

            with patch("detenir_core.integrations.third_party.steamless_adapter.sys.platform", "darwin"), patch(
                "detenir_core.integrations.third_party.steamless_adapter.shutil.which", return_value="/fake/wine"
            ), patch("detenir_core.integrations.third_party.base_adapter.subprocess.Popen") as popen:
                status = self._tool_status(manager)

            popen.assert_not_called()
            self.assertEqual(status["status_code"], "pret")
            self.assertEqual(status["runtime_state"], "disponible")
            self.assertTrue(status["available"])
            self.assertEqual(status["version_state"], "non_interrogee")
            self.assertIsNone(status["version"])

    def test_parameter_normalization_returns_a_copy_with_a_stable_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            executable = root / "tools" / "tool"
            executable.parent.mkdir()
            executable.write_text("tool")
            manager = self._manager(root)
            original = {
                "third_party": {
                    "steamless": {"enabled": True, "executable_path": "tools/tool"},
                    "steamautocrack": {"enabled": False, "executable_path": None},
                }
            }

            normalized = manager.normaliser_parametres(original)

            self.assertEqual(original["third_party"]["steamless"]["executable_path"], "tools/tool")
            self.assertEqual(
                normalized["third_party"]["steamless"]["executable_path"],
                str(executable.resolve()),
            )

    def test_settings_api_persists_a_stable_absolute_tool_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            executable = root / "tools" / "tool"
            executable.parent.mkdir()
            executable.write_text("tool")
            params = ParametresManager(str(root / "parametres.json"))
            manager = ThirdPartyManager(params, project_root=root)
            api = Api.__new__(Api)
            api.parametres_mgr = params
            api.third_party_mgr = manager

            saved = api.sauvegarder_parametres({
                "third_party": {
                    "steamless": {"enabled": True, "executable_path": "tools/tool"},
                },
            })

            self.assertEqual(
                saved["third_party"]["steamless"]["executable_path"],
                str(executable.resolve()),
            )
            self.assertEqual(
                params.get_parametres()["third_party"]["steamless"]["executable_path"],
                str(executable.resolve()),
            )

    def test_parameter_normalization_rejects_non_regular_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manager = self._manager(root)
            payload = {"third_party": {"steamless": {"executable_path": str(root)}}}

            with self.assertRaisesRegex(ValueError, "fichier régulier"):
                manager.normaliser_parametres(payload)

            if os.name != "nt":
                executable = root / "tool"
                executable.write_text("tool")
                link = root / "tool-link"
                link.symlink_to(executable)
                payload["third_party"]["steamless"]["executable_path"] = str(link)
                with self.assertRaisesRegex(ValueError, "symbolique"):
                    manager.normaliser_parametres(payload)

    def test_disabled_tools_do_not_probe_version(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = self._manager(Path(directory))
            with patch("detenir_core.integrations.third_party.base_adapter.subprocess.Popen") as popen:
                status = manager.get_status()
            popen.assert_not_called()
            self.assertFalse(status["tools"][0]["path_configured"])
            self.assertNotIn("executable_path", status["tools"][0])

    def test_command_is_explicit_and_runtime_aware(self):
        adapter = SteamlessAdapter("/tmp/Steamless.CLI.dll")
        with patch("detenir_core.integrations.third_party.steamless_adapter.shutil.which", return_value="/usr/bin/dotnet"):
            with patch.object(adapter, "validate_executable", return_value=(True, None)):
                self.assertEqual(
                    adapter.build_command("/tmp/staging", ["--exp", "/tmp/staging/game.exe"]),
                    ["/usr/bin/dotnet", "/tmp/Steamless.CLI.dll", "--exp", "/tmp/staging/game.exe"],
                )

    def test_symlink_source_is_rejected_and_failure_staging_is_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root / "game"; source.mkdir()
            target = root / "outside"; target.mkdir()
            (target / "secret.exe").write_bytes(b"MZ")
            (source / "link").symlink_to(target, target_is_directory=True)
            cli = root / "cli"; cli.write_text("#!/bin/sh\nexit 7\n"); cli.chmod(0o755)
            manager = self._manager(root, steamless=cli)
            context = {"dossier_source": str(source), "sources_donnees": [{"plateforme": "steam", "identifiant": "42"}], "composants": []}
            with self.assertRaises(ValueError):
                manager.run_tool("steamless", context)

    def test_absolute_and_parent_component_paths_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root / "game"; source.mkdir()
            cli = root / "cli"; cli.write_text("#!/bin/sh\nexit 0\n"); cli.chmod(0o755)
            manager = self._manager(root, steamless=cli)
            for component_path in ("/tmp/game.exe", "../game.exe", "a/../../game.exe"):
                context = {"dossier_source": str(source), "sources_donnees": [{"plateforme": "steam", "identifiant": "42"}], "composants": [{"chemin": component_path}]}
                with self.assertRaises(ValueError):
                    manager.run_tool("steamless", context)

    def test_arrr_off_never_executes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); cli = root / "cli"; cli.write_text("#!/bin/sh\nexit 0\n"); cli.chmod(0o755)
            params = ParametresManager(str(root / "params.json"))
            params.sauvegarder_parametres({"third_party": {"steamless": {"enabled": True, "executable_path": str(cli)}}})
            manager = ThirdPartyManager(params, project_root=root)
            with patch("detenir_core.integrations.third_party.base_adapter.subprocess.Popen") as popen:
                self.assertEqual(manager.get_available_tools_for({"plateforme": "gog"}), [])
                with self.assertRaises(PermissionError):
                    manager.run_tool("steamless", {"plateforme": "gog"})
            popen.assert_not_called()

    def test_non_steam_context_never_executes_when_arrr_is_on(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); cli = root / "cli"; cli.write_text("#!/bin/sh\nexit 0\n"); cli.chmod(0o755)
            manager = self._manager(root, steamless=cli)
            with patch("detenir_core.integrations.third_party.base_adapter.subprocess.Popen") as popen:
                self.assertEqual(manager.get_available_tools_for({"plateforme": "gog"}), [])
                with self.assertRaises(PermissionError):
                    manager.run_tool("steamless", {"plateforme": "gog"})
            popen.assert_not_called()

    def test_enabled_status_never_executes_version_automatically(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); cli = root / "cli"; cli.write_text("#!/bin/sh\nexit 0\n"); cli.chmod(0o755)
            manager = self._manager(root, steamless=cli)
            with patch("detenir_core.integrations.third_party.base_adapter.subprocess.Popen") as popen:
                status = manager.get_status()
            popen.assert_not_called()
            steamless = next(tool for tool in status["tools"] if tool["tool_id"] == "steamless")
            self.assertTrue(steamless["path_configured"])
            self.assertTrue(steamless["path_detected"])
            self.assertEqual(steamless["version_state"], "non_interrogee")

    def test_sac_uses_wine_for_windows_cli_on_posix(self):
        from detenir_core.integrations.third_party.steamautocrack_adapter import SteamAutoCrackAdapter
        adapter = SteamAutoCrackAdapter("/tmp/SAC.exe")
        with patch("detenir_core.integrations.third_party.steamautocrack_adapter.sys.platform", "darwin"), patch("detenir_core.integrations.third_party.steamautocrack_adapter.shutil.which", return_value="/usr/bin/wine"):
            self.assertEqual(adapter.build_command("/tmp/staging", {"app_id": "42"})[:2], ["/usr/bin/wine", "/tmp/SAC.exe"])

    def test_sac_exe_is_unavailable_without_wine_even_if_executable(self):
        from detenir_core.integrations.third_party.steamautocrack_adapter import SteamAutoCrackAdapter
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / "SAC.exe"
            executable.write_bytes(b"MZ")
            executable.chmod(0o755)
            adapter = SteamAutoCrackAdapter(str(executable))
            with patch("detenir_core.integrations.third_party.steamautocrack_adapter.sys.platform", "darwin"), patch("detenir_core.integrations.third_party.steamautocrack_adapter.shutil.which", return_value=None):
                valid, error = adapter.validate_executable()
            self.assertFalse(valid)
            self.assertIn("Wine", error)

    def test_timeout_and_process_error_are_structured(self):
        adapter = SteamlessAdapter("/tmp/tool")
        with tempfile.TemporaryDirectory() as staging:
            with patch.object(adapter, "validate_executable", return_value=(True, None)), patch.object(adapter, "_execute", side_effect=subprocess.TimeoutExpired("tool", 1)):
                result = adapter.run(staging, ["--probe"])
            self.assertFalse(result["success"])
            self.assertIsNone(result["exit_code"])
            self.assertTrue(result["error"])

            with patch.object(adapter, "validate_executable", return_value=(True, None)), patch.object(adapter, "_execute", side_effect=OSError("process failed")):
                process_error = adapter.run(staging, ["--probe"])
            self.assertFalse(process_error["success"])
            self.assertIn("process failed", process_error["error"])

    def test_timeout_terminates_the_spawned_process_group(self):
        if os.name == "nt":
            self.skipTest("Le comportement POSIX du groupe de processus est testé ici.")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sentinel = root / "child-survived"
            tool = root / "tool"
            tool.write_text(f"#!/bin/sh\n(sleep 1; printf alive > '{sentinel}') &\nsleep 10\n")
            tool.chmod(0o755)
            adapter = BaseThirdPartyAdapter(str(tool), timeout=1)

            with self.assertRaises(subprocess.TimeoutExpired):
                adapter._execute([str(tool)], root, timeout=0.1)
            time.sleep(1.2)

            self.assertFalse(sentinel.exists())

    def test_subprocess_environment_excludes_secrets_and_python_state(self):
        environment = BaseThirdPartyAdapter._safe_environment({
            "PATH": "/usr/bin",
            "HOME": "/tmp/home",
            "SECRET_TOKEN": "secret",
            "PYTHONPATH": "/tmp/internal",
            "OPENAI_API_KEY": "secret",
        })
        self.assertEqual(environment["PATH"], "/usr/bin")
        self.assertEqual(environment["HOME"], "/tmp/home")
        self.assertNotIn("SECRET_TOKEN", environment)
        self.assertNotIn("PYTHONPATH", environment)
        self.assertNotIn("OPENAI_API_KEY", environment)

    def test_staging_survives_manager_restart_and_can_be_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root / "game"; source.mkdir(); (source / "game.exe").write_bytes(b"MZ")
            cli = root / "cli"; cli.write_text("#!/bin/sh\nexit 0\n"); cli.chmod(0o755)
            params = self._manager(root, steamless=cli)
            context = {"dossier_source": str(source), "sources_donnees": [{"plateforme": "steam", "identifiant": "42"}], "composants": [{"chemin": "game.exe"}]}
            first = params.run_tool("steamless", context)
            second = ThirdPartyManager(ParametresManager(str(root / "parametres.json")), project_root=root)
            stagings = second.list_stagings()
            self.assertEqual(stagings[0]["staging_id"], first["staging_id"])
            self.assertEqual(stagings[0]["tool_id"], "steamless")
            self.assertTrue(stagings[0]["validation"]["valid"])
            self.assertTrue(second.reject_staging(first["staging_id"]))

    def test_run_result_is_bounded_and_event_is_durable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root / "game"; source.mkdir()
            exe = source / "game.exe"; exe.write_bytes(b"MZ")
            cli = root / "cli"
            cli.write_text("#!/bin/sh\nif [ \"$1\" = \"--version\" ]; then echo '1.2.3'; else printf '%*s' 2000000 x; fi\n")
            cli.chmod(0o755)
            manager = self._manager(root, steamless=cli)
            context = {"dossier_source": str(source), "sources_donnees": [{"plateforme": "steam", "identifiant": "42"}], "composants": [{"chemin": "game.exe"}]}
            result = manager.run_tool("steamless", context)
            self.assertLessEqual(len(result["stdout"]), 1024 * 1024)
            self.assertIn("staging_id", result)
            events = (root / "data" / "rapports" / "third_party-events.jsonl").read_text().splitlines()
            self.assertEqual(json.loads(events[-1])["type"], "THIRD_PARTY_TOOL_RUN")
            self.assertIsNotNone(json.loads(events[-1])["version"])
            self.assertTrue(manager.reject_staging(result["staging_id"]))

    def test_journal_redacts_absolute_paths_from_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manager = self._manager(root)
            manager._record_run("steamless", {"success": False, "error": f"failure in {root / 'secret' / 'game.exe'}"})
            event = json.loads((root / "data" / "rapports" / "third_party-events.jsonl").read_text().splitlines()[-1])
            self.assertNotIn(str(root), event["error"])
            self.assertIn("<path>", event["error"])

    def test_staging_must_validate_before_transactional_publication(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root / "game"; source.mkdir()
            (source / "game.exe").write_bytes(b"MZ")
            cli = root / "cli"; cli.write_text("#!/bin/sh\nexit 0\n"); cli.chmod(0o755)
            manager = self._manager(root, steamless=cli)
            context = {"dossier_source": str(source), "sources_donnees": [{"plateforme": "steam", "identifiant": "42"}], "composants": [{"chemin": "game.exe"}]}
            result = manager.run_tool("steamless", context)
            destination = root / "published"

            published = manager.publish_staging(result["staging_id"], destination)

            self.assertTrue(published["success"])
            self.assertEqual((destination / "game.exe").read_bytes(), b"MZ")
            self.assertFalse((destination / ".detenir-staging.json").exists())
            self.assertEqual(manager.list_stagings(), [])
            events = [json.loads(line)["event"] for line in (root / "data" / "rapports" / "third_party-events.jsonl").read_text().splitlines()]
            self.assertIn("THIRD_PARTY_STAGING_PUBLISHED", events)

    def test_changed_staging_is_refused_at_publication(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root / "game"; source.mkdir()
            (source / "game.exe").write_bytes(b"MZ")
            cli = root / "cli"; cli.write_text("#!/bin/sh\nexit 0\n"); cli.chmod(0o755)
            manager = self._manager(root, steamless=cli)
            context = {"dossier_source": str(source), "sources_donnees": [{"plateforme": "steam", "identifiant": "42"}], "composants": [{"chemin": "game.exe"}]}
            result = manager.run_tool("steamless", context)
            manager._stagings[result["staging_id"]].joinpath("game.exe").write_bytes(b"tampered")

            with self.assertRaises(ValueError):
                manager.publish_staging(result["staging_id"], root / "published")

            self.assertFalse((root / "published").exists())

    def test_tool_created_symlink_is_rejected_and_staging_removed(self):
        if os.name == "nt":
            self.skipTest("Création de symlink non privilégiée testée sur POSIX.")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root / "game"; source.mkdir(); (source / "game.exe").write_bytes(b"MZ")
            cli = root / "cli"
            cli.write_text("#!/bin/sh\nif [ \"$1\" = \"--version\" ]; then exit 0; fi\nln -s /tmp \"$(dirname \"$4\")/outside-link\"\n")
            cli.chmod(0o755)
            manager = self._manager(root, steamless=cli)
            context = {"dossier_source": str(source), "sources_donnees": [{"plateforme": "steam", "identifiant": "42"}], "composants": [{"chemin": "game.exe"}]}

            result = manager.run_tool("steamless", context)

            self.assertFalse(result["success"])
            self.assertIn("symbolique", result["error"])
            self.assertEqual(manager.list_stagings(), [])
            staging_parent = root / "data" / "cache" / "third_party"
            self.assertFalse(staging_parent.exists() and any(staging_parent.iterdir()))

    def test_injected_symlink_pointing_outside_refuses_publication(self):
        if os.name == "nt":
            self.skipTest("Création de symlink non privilégiée testée sur POSIX.")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root / "game"; source.mkdir(); (source / "game.exe").write_bytes(b"MZ")
            secret = root / "secret"; secret.write_text("private")
            cli = root / "cli"; cli.write_text("#!/bin/sh\nexit 0\n"); cli.chmod(0o755)
            manager = self._manager(root, steamless=cli)
            context = {"dossier_source": str(source), "sources_donnees": [{"plateforme": "steam", "identifiant": "42"}], "composants": [{"chemin": "game.exe"}]}
            result = manager.run_tool("steamless", context)
            staging = manager._stagings[result["staging_id"]]
            (staging / "leak").symlink_to(secret)

            validation = manager.validate_staging(result["staging_id"])
            with self.assertRaises(ValueError):
                manager.publish_staging(result["staging_id"], root / "published")

            self.assertFalse(validation["valid"])
            self.assertIn("symbolique", validation["error"])
            self.assertFalse((root / "published").exists())
            self.assertTrue(staging.exists(), "un refus de publication conserve le staging récupérable")

    def test_special_file_refuses_publication_when_supported(self):
        if not hasattr(os, "mkfifo"):
            self.skipTest("Les FIFO ne sont pas disponibles sur cette plateforme.")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root / "game"; source.mkdir(); (source / "game.exe").write_bytes(b"MZ")
            cli = root / "cli"; cli.write_text("#!/bin/sh\nexit 0\n"); cli.chmod(0o755)
            manager = self._manager(root, steamless=cli)
            context = {"dossier_source": str(source), "sources_donnees": [{"plateforme": "steam", "identifiant": "42"}], "composants": [{"chemin": "game.exe"}]}
            result = manager.run_tool("steamless", context)
            os.mkfifo(manager._stagings[result["staging_id"]] / "pipe")

            validation = manager.validate_staging(result["staging_id"])
            with self.assertRaises(ValueError):
                manager.publish_staging(result["staging_id"], root / "published")

            self.assertFalse(validation["valid"])
            self.assertIn("spécial", validation["error"])
            self.assertFalse((root / "published").exists())

    def test_hardlink_refuses_publication_when_supported(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root / "game"; source.mkdir(); (source / "game.exe").write_bytes(b"MZ")
            cli = root / "cli"; cli.write_text("#!/bin/sh\nexit 0\n"); cli.chmod(0o755)
            manager = self._manager(root, steamless=cli)
            context = {"dossier_source": str(source), "sources_donnees": [{"plateforme": "steam", "identifiant": "42"}], "composants": [{"chemin": "game.exe"}]}
            result = manager.run_tool("steamless", context)
            staging = manager._stagings[result["staging_id"]]
            try:
                os.link(staging / "game.exe", staging / "hardlink.exe")
            except OSError as error:
                self.skipTest(f"Lien physique indisponible : {error}")

            validation = manager.validate_staging(result["staging_id"])

            self.assertFalse(validation["valid"])
            self.assertIn("physique", validation["error"])

    def test_mutation_between_copy_and_second_validation_refuses_publication(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root / "game"; source.mkdir(); (source / "game.exe").write_bytes(b"MZ")
            cli = root / "cli"; cli.write_text("#!/bin/sh\nexit 0\n"); cli.chmod(0o755)
            manager = self._manager(root, steamless=cli)
            context = {"dossier_source": str(source), "sources_donnees": [{"plateforme": "steam", "identifiant": "42"}], "composants": [{"chemin": "game.exe"}]}
            result = manager.run_tool("steamless", context)
            original_copytree = shutil.copytree

            def copy_then_mutate(*args, **kwargs):
                copied = original_copytree(*args, **kwargs)
                manager._stagings[result["staging_id"]].joinpath("game.exe").write_bytes(b"changed")
                return copied

            with patch("detenir_core.integrations.third_party.manager.shutil.copytree", side_effect=copy_then_mutate):
                with self.assertRaises(ValueError):
                    manager.publish_staging(result["staging_id"], root / "published")

            self.assertFalse((root / "published").exists())
            self.assertIn(result["staging_id"], manager._stagings)

    def test_sha256_divergence_after_copy_refuses_publication(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root / "game"; source.mkdir(); (source / "game.exe").write_bytes(b"MZ")
            cli = root / "cli"; cli.write_text("#!/bin/sh\nexit 0\n"); cli.chmod(0o755)
            manager = self._manager(root, steamless=cli)
            context = {"dossier_source": str(source), "sources_donnees": [{"plateforme": "steam", "identifiant": "42"}], "composants": [{"chemin": "game.exe"}]}
            result = manager.run_tool("steamless", context)
            original_copytree = shutil.copytree

            def corrupt_copy(*args, **kwargs):
                copied = original_copytree(*args, **kwargs)
                Path(copied, "game.exe").write_bytes(b"corrupted")
                return copied

            with patch("detenir_core.integrations.third_party.manager.shutil.copytree", side_effect=corrupt_copy):
                with self.assertRaises(ValueError):
                    manager.publish_staging(result["staging_id"], root / "published")

            self.assertFalse((root / "published").exists())
            events = [json.loads(line)["event"] for line in (root / "data" / "rapports" / "third_party-events.jsonl").read_text().splitlines()]
            self.assertIn("THIRD_PARTY_STAGING_VERIFICATION_FAILED", events)
            self.assertIn("THIRD_PARTY_STAGING_ROLLBACK", events)
            self.assertIn("THIRD_PARTY_STAGING_PUBLISH_REFUSED", events)

    def test_rejection_is_journaled(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root / "game"; source.mkdir(); (source / "game.exe").write_bytes(b"MZ")
            cli = root / "cli"; cli.write_text("#!/bin/sh\nexit 0\n"); cli.chmod(0o755)
            manager = self._manager(root, steamless=cli)
            context = {"dossier_source": str(source), "sources_donnees": [{"plateforme": "steam", "identifiant": "42"}], "composants": [{"chemin": "game.exe"}]}
            result = manager.run_tool("steamless", context)

            self.assertTrue(manager.reject_staging(result["staging_id"]))

            events = [json.loads(line)["event"] for line in (root / "data" / "rapports" / "third_party-events.jsonl").read_text().splitlines()]
            self.assertIn("THIRD_PARTY_STAGING_REJECTED", events)

    def test_system_junk_is_ignored_by_validation_and_publication(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root / "game"; source.mkdir(); (source / "game.exe").write_bytes(b"MZ")
            cli = root / "cli"; cli.write_text("#!/bin/sh\nexit 0\n"); cli.chmod(0o755)
            manager = self._manager(root, steamless=cli)
            context = {"dossier_source": str(source), "sources_donnees": [{"plateforme": "steam", "identifiant": "42"}], "composants": [{"chemin": "game.exe"}]}
            result = manager.run_tool("steamless", context)
            manager._stagings[result["staging_id"]].joinpath(".DS_Store").write_bytes(b"finder")

            validation = manager.validate_staging(result["staging_id"])
            published = manager.publish_staging(result["staging_id"], root / "published")

            self.assertTrue(validation["valid"])
            self.assertTrue(published["success"])
            self.assertFalse((root / "published" / ".DS_Store").exists())

    def test_publication_api_uses_the_background_operation_pipeline(self):
        class FakeManager:
            @staticmethod
            def publish_staging(staging_id, destination):
                return {"success": True, "staging_id": staging_id, "destination": destination}

            @staticmethod
            def _redact_error(error):
                return str(error)

        api = Api.__new__(Api)
        api.third_party_mgr = FakeManager()
        api._operations = {}
        api._operations_lock = threading.Lock()
        api._operations_ecriture_lock = threading.RLock()
        api._console = lambda *args, **kwargs: None

        operation = api.publier_staging_outil_tiers("staging", "/tmp/destination")
        deadline = time.time() + 2
        status = api.get_operation_status(operation["id"])
        while status["statut"] == "en_cours" and time.time() < deadline:
            time.sleep(0.01)
            status = api.get_operation_status(operation["id"])

        self.assertEqual(status["statut"], "terminee")
        self.assertTrue(status["resultat"]["succes"])

    def test_touching_a_file_does_not_report_a_false_modification(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root / "game"; source.mkdir()
            exe = source / "game.exe"; exe.write_bytes(b"MZ-unchanged")
            cli = root / "cli"
            cli.write_text("#!/bin/sh\ntouch \"$4\"\n")
            cli.chmod(0o755)
            manager = self._manager(root, steamless=cli)
            context = {"dossier_source": str(source), "sources_donnees": [{"plateforme": "steam", "identifiant": "42"}], "composants": [{"chemin": "game.exe"}]}

            result = manager.run_tool("steamless", context)

            self.assertTrue(result["success"])
            self.assertEqual(result["modified_files"], [])
            self.assertTrue(manager.reject_staging(result["staging_id"]))


if __name__ == "__main__":
    unittest.main()
