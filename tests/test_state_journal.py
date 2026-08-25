import json
import os
import tempfile
import unittest

from detenir_core.modeles import ExemplarState, JournalEvent
from detenir_core.journal import (
    ajouter_entree,
    charger_etats_exemplaire,
    ecrire_evenement,
    enregistrer_etat_exemplaire,
    lire_evenements,
)


class ExemplarStateJournalTests(unittest.TestCase):
    def test_creation_d_etat_initial(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            dossier = os.path.join(tmpdir, "exemplaire")
            os.makedirs(os.path.join(dossier, "data"), exist_ok=True)
            with open(os.path.join(dossier, "data", "jeu.exe"), "wb") as f:
                f.write(b"test")
            state = ExemplarState.from_exemplar(
                exemplar_id="ex-42",
                dossier=dossier,
                game_version="2.1",
                components=[{"nom": "jeu.exe", "type": "fondamental"}],
                metadata={"titre": "Cyberpunk 2077"},
            )
            self.assertEqual(state.id, "STATE-0001")
            self.assertEqual(state.exemplar_id, "ex-42")
            self.assertEqual(state.game_version, "2.1")
            self.assertEqual(state.components[0]["nom"], "jeu.exe")
            self.assertGreater(state.size_bytes, 0)

    def test_evenement_initial_exemplar_created(self):
        event = JournalEvent(
            type="EXEMPLAR_CREATED",
            date="2026-08-14T00:00:00Z",
            message="Exemplaire créé",
            after_state_id="STATE-0001",
            metadata={"exemplar_id": "ex-42"},
            origin="constructeur",
        )
        self.assertEqual(event.before_state_id, None)
        self.assertEqual(event.after_state_id, "STATE-0001")
        self.assertIn("EXEMPLAR_CREATED", event.to_markdown())

    def test_serialisation_etat_json(self):
        state = ExemplarState(
            id="STATE-0002",
            created_at="2026-08-14T12:00:00Z",
            exemplar_id="ex-42",
            game_version="2.2",
            components=[{"nom": "jeu.exe", "type": "fondamental"}],
            tracked_files=[{"path": "data/jeu.exe", "sha256": "abc"}],
            size_bytes=123,
            available_hashes={"sha256": {"data/jeu.exe": "abc"}},
            platform_variants=[{"platform": "windows", "identifier": "windows-pc"}],
            dependencies=[{"name": "steam_api.dll", "kind": "runtime"}],
            metadata={"titre": "Cyberpunk 2077"},
        )
        dumped = state.to_dict()
        restored = ExemplarState.from_dict(dumped)
        self.assertEqual(restored.id, "STATE-0002")
        self.assertEqual(restored.metadata["titre"], "Cyberpunk 2077")
        self.assertEqual(restored.platform_variants[0]["platform"], "windows")

    def test_journal_event_produit_une_entree_humaine(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = os.path.join(tmpdir, "JOURNAL.md")
            event = JournalEvent(
                id="evt-001",
                type="UPDATE_APPLIED",
                date="2026-08-14T00:00:00Z",
                message="Mise à jour appliquée",
                before_state_id="STATE-0001",
                after_state_id="STATE-0002",
                metadata={"version": "2.2"},
                origin="system",
            )
            ecrire_evenement(journal, event)
            with open(journal, encoding="utf-8") as fichier:
                contenu = fichier.read()
            self.assertIn("UPDATE_APPLIED", contenu)
            self.assertIn("STATE-0001", contenu)
            self.assertIn("STATE-0002", contenu)

    def test_legacy_exemplar_without_structured_states_remains_usable(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            dossier = os.path.join(tmpdir, "legacy_exemplar")
            os.makedirs(dossier, exist_ok=True)
            with open(os.path.join(dossier, "JOURNAL.md"), "w", encoding="utf-8") as f:
                f.write("## Legacy\nAncienne entrée\n")
            events = lire_evenements(dossier)
            self.assertEqual(events, [])
            self.assertTrue(os.path.exists(os.path.join(dossier, "JOURNAL.md")))

    def test_state_journal_backward_compatibility(self):
        legacy_comment = ajouter_entree("/tmp/legacy-journal.txt", "Création legacy", "Exemple")
        self.assertTrue(isinstance(legacy_comment, str) or legacy_comment is None)

    def test_structured_json_is_atomic_and_corruption_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            dossier = os.path.join(tmpdir, "exemplaire")
            metadata = os.path.join(dossier, "metadata")
            os.makedirs(metadata)
            journal = os.path.join(metadata, "journal.json")
            states = os.path.join(metadata, "states.json")
            with open(journal, "w", encoding="utf-8") as fichier:
                fichier.write("{journal invalide")
            with open(states, "w", encoding="utf-8") as fichier:
                fichier.write("{etats invalides")

            event = JournalEvent(type="TEST", message="ne pas écraser")
            with self.assertRaises(RuntimeError):
                ecrire_evenement(journal, event)
            with self.assertRaises(RuntimeError):
                lire_evenements(dossier)
            with self.assertRaises(RuntimeError):
                enregistrer_etat_exemplaire(dossier, ExemplarState())
            with self.assertRaises(RuntimeError):
                charger_etats_exemplaire(dossier)
            with open(journal, encoding="utf-8") as fichier:
                self.assertEqual(fichier.read(), "{journal invalide")
            with open(states, encoding="utf-8") as fichier:
                self.assertEqual(fichier.read(), "{etats invalides")

            os.unlink(journal)
            os.unlink(states)
            ecrire_evenement(journal, event)
            enregistrer_etat_exemplaire(dossier, ExemplarState())
            self.assertEqual(len(lire_evenements(dossier)), 1)
            self.assertEqual(len(charger_etats_exemplaire(dossier)), 1)
            self.assertFalse(any(name.startswith(".metadata-") for name in os.listdir(metadata)))


if __name__ == "__main__":
    unittest.main()
