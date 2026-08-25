import inspect
import os
import tempfile
import time
import unittest
from unittest.mock import patch

_TEST_DATA_HOME = tempfile.TemporaryDirectory()
os.environ["DETENIR_DATA_DIR"] = os.path.join(_TEST_DATA_HOME.name, "data")

from detenir_core.console import (
    CATEGORIES_CONSOLE,
    NIVEAUX_CONSOLE,
    ConsoleBuffer,
    sanitiser_console,
)
from main import Api


class ConsoleBufferTests(unittest.TestCase):
    def test_entry_is_structured_and_retrieved_chronologically(self):
        buffer = ConsoleBuffer(max_entries=10)
        premiere = buffer.add("INFO", "analyse", "Analyse démarrée.")
        seconde = buffer.add("WARNING", "analyse", "Une ambiguïté demande une vérification.")

        self.assertEqual([item["id"] for item in buffer.get_entries()], [premiere["id"], seconde["id"]])
        self.assertEqual(seconde["level"], "WARNING")
        self.assertEqual(seconde["category"], "analyse")
        self.assertIn("timestamp", seconde)

    def test_memory_limit_discards_oldest_entries(self):
        buffer = ConsoleBuffer(max_entries=3)
        for index in range(8):
            buffer.add("INFO", "application", f"Événement {index}")

        self.assertEqual(len(buffer), 3)
        self.assertEqual([item["message"] for item in buffer.get_entries(limit=20)], [
            "Événement 5", "Événement 6", "Événement 7",
        ])

    def test_levels_categories_filters_and_external_tool_are_supported(self):
        buffer = ConsoleBuffer(max_entries=20)
        for level in ("DEBUG", "INFO", "WARNING", "ERROR", "SUCCESS"):
            buffer.add(level, "external_tool", level)

        self.assertEqual(NIVEAUX_CONSOLE, {"DEBUG", "INFO", "WARNING", "ERROR", "SUCCESS"})
        self.assertIn("external_tool", CATEGORIES_CONSOLE)
        self.assertEqual(
            [item["message"] for item in buffer.get_entries(level="WARNING")],
            ["WARNING"],
        )
        self.assertEqual(len(buffer.get_entries(category="external_tool")), 5)

    def test_clear_empties_buffer_without_reusing_event_ids(self):
        buffer = ConsoleBuffer(max_entries=10)
        ancienne = buffer.add("INFO", "application", "Avant")
        self.assertEqual(buffer.clear(), 1)
        self.assertEqual(buffer.get_entries(), [])
        nouvelle = buffer.add("INFO", "application", "Après")
        self.assertGreater(nouvelle["id"], ancienne["id"])

    def test_secrets_are_masked_in_messages_and_details(self):
        buffer = ConsoleBuffer(max_entries=10)
        entree = buffer.add(
            "ERROR",
            "external_tool",
            "Échec token=un-secret-connu Authorization: Bearer abc.def",
            details={"api_key": "cle-privee", "safe": "visible", "cookie": "session"},
        )
        rendu = str(entree)

        for secret in ("un-secret-connu", "abc.def", "cle-privee", "session"):
            self.assertNotIn(secret, rendu)
        self.assertEqual(entree["details"]["safe"], "visible")
        self.assertEqual(sanitiser_console("password: azerty"), "password: [MASQUÉ]")
        self.assertNotIn("valeur-json", sanitiser_console('{"token":"valeur-json"}'))
        self.assertNotIn("valeur-cli", sanitiser_console("outil --api-key valeur-cli"))
        self.assertTrue(sanitiser_console("x" * 5000).endswith("… [tronqué]"))


class ConsoleApiTests(unittest.TestCase):
    def setUp(self):
        self.api = Api()
        self.api.clear_console()

    def test_api_result_is_always_bounded_and_incremental(self):
        for index in range(700):
            self.api.console_buffer.add("INFO", "application", f"Entrée {index}")

        premier_lot = self.api.get_console_entries(limit=10_000)
        self.assertEqual(len(premier_lot["entries"]), 500)
        self.assertEqual(premier_lot["entries"][0]["message"], "Entrée 200")
        suivant = self.api.get_console_entries(after_id=premier_lot["last_id"], limit=50)
        self.assertEqual(suivant["entries"], [])

    def test_api_filters_level_and_clear_console(self):
        self.api.console_buffer.add("INFO", "audit", "Audit démarré")
        self.api.console_buffer.add("ERROR", "audit", "Audit en erreur")
        self.api.console_buffer.add("ERROR", "creation", "Création en erreur")

        erreurs_audit = self.api.get_console_entries(level="ERROR", category="audit")
        self.assertEqual([item["message"] for item in erreurs_audit["entries"]], ["Audit en erreur"])
        self.assertEqual(self.api.clear_console()["removed"], 3)
        self.assertEqual(self.api.get_console_entries()["entries"], [])

    def test_console_api_has_no_arbitrary_file_parameter(self):
        signature = inspect.signature(self.api.get_console_entries)
        self.assertEqual(
            list(signature.parameters),
            ["after_id", "limit", "level", "category"],
        )
        self.assertFalse(hasattr(self.api, "open_console_file"))
        self.assertNotIn("/etc/passwd", str(self.api.get_console_entries(after_id="/etc/passwd")))

    def test_background_operation_feeds_live_console_with_operation_id(self):
        def executer(progress):
            progress("Classification des fichiers…", 1, 1)
            return {"succes": True}

        operation = self.api._demarrer_operation("analyse", executer)
        for _ in range(100):
            if self.api.get_operation_status(operation["id"])["statut"] != "en_cours":
                break
            time.sleep(0.005)

        entrees = self.api.get_console_entries(category="analyse")["entries"]
        self.assertEqual(entrees[0]["message"], "Analyse démarrée.")
        self.assertIn("Classification des fichiers…", [item["message"] for item in entrees])
        self.assertEqual(entrees[-1]["level"], "SUCCESS")
        self.assertTrue(all(item["operation_id"] == operation["id"] for item in entrees))

    def test_external_console_window_is_shared_reused_and_recreated_after_close(self):
        class FakeEvent:
            def __init__(self):
                self.handlers = []
                self.closed = False

            def is_set(self):
                return self.closed

            def __iadd__(self, handler):
                self.handlers.append(handler)
                return self

            def trigger(self):
                self.closed = True
                for handler in self.handlers:
                    handler()

        class FakeWindow:
            def __init__(self):
                self.events = type("Events", (), {"closed": FakeEvent()})()
                self.shown = 0
                self.restored = 0

            def show(self):
                self.shown += 1

            def restore(self):
                self.restored += 1

        premiere, seconde = FakeWindow(), FakeWindow()
        with patch("main.webview.create_window", side_effect=[premiere, seconde]) as creer:
            resultat = self.api.ouvrir_console_externe()
            self.assertTrue(resultat["succes"])
            self.assertFalse(resultat["deja_ouverte"])
            parametres = creer.call_args.kwargs
            self.assertTrue(parametres["url"].endswith("#console-externe"))
            self.assertIs(parametres["js_api"], self.api)
            self.assertTrue(parametres["text_select"])

            resultat = self.api.ouvrir_console_externe()
            self.assertTrue(resultat["deja_ouverte"])
            self.assertEqual(creer.call_count, 1)
            self.assertEqual((premiere.restored, premiere.shown), (1, 1))

            premiere.events.closed.trigger()
            resultat = self.api.ouvrir_console_externe()
            self.assertFalse(resultat["deja_ouverte"])
            self.assertEqual(creer.call_count, 2)
            self.assertIs(self.api._console_window, seconde)


if __name__ == "__main__":
    unittest.main()
