import os
import tempfile
import unittest

import bagit

from detenir_core.audit import auditer_exemplaire
from detenir_core.constructeur import construire_bag
from detenir_core.materialisation import materialiser_copie
from detenir_core.modeles import Component, CompositionPlan, Source
from detenir_core.versions import GestionnaireVersions


class ExemplarStructureCompatibilityTests(unittest.TestCase):
    def _item(self, dossier, item_id):
        return {
            "id": item_id,
            "titre": item_id,
            "dossier_exemplaire": dossier,
        }

    def _exercise_lifecycle(self, data_root, dossier, item_id, payload):
        item = self._item(dossier, item_id)
        self.assertEqual(auditer_exemplaire(item)["statut"], "sain")
        manager = GestionnaireVersions(data_root)
        version = manager.creer(item, "deduplique", "Fixture de compatibilité")
        with open(payload, "wb") as stream:
            stream.write(b"contenu modifie")
        manager.restaurer(item, version["id"])
        self.assertEqual(auditer_exemplaire(item)["statut"], "sain")
        destination = os.path.join(os.path.dirname(data_root), f"copies-{item_id}")
        os.makedirs(destination)
        result = materialiser_copie(dossier, destination, item)
        self.assertTrue(result["succes"])
        self.assertTrue(bagit.Bag(result["destination"]).is_valid())

    def test_legacy_structure_remains_auditable_versionable_restorable_and_materializable(self):
        with tempfile.TemporaryDirectory() as temporary:
            data_root = os.path.join(temporary, "data")
            dossier = os.path.join(data_root, "exemplaires", "legacy")
            for category, filename in (
                ("fondamental", "jeu.exe"),
                ("documentaire", "manuel.pdf"),
                ("media", "cover.png"),
            ):
                path = os.path.join(dossier, category, filename)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "wb") as stream:
                    stream.write(filename.encode("utf-8"))
            bagit.make_bag(dossier, {"Title": "Fixture legacy"})
            payload = os.path.join(dossier, "data", "fondamental", "jeu.exe")
            self._exercise_lifecycle(data_root, dossier, "legacy", payload)

    def test_new_structure_complete_creation_version_restore_materialize_scenario(self):
        with tempfile.TemporaryDirectory() as temporary:
            data_root = os.path.join(temporary, "data")
            source_root = os.path.join(temporary, "sources")
            os.makedirs(source_root)
            definitions = (
                ("jeu.exe", "fondamental"),
                ("manuel.pdf", "documentaire"),
                ("cover.png", "media"),
                ("soundtrack.zip", "memoire"),
                ("patch.mod", "communautaire"),
            )
            for filename, _category in definitions:
                with open(os.path.join(source_root, filename), "wb") as stream:
                    stream.write(filename.encode("utf-8"))
            source = Source(
                id="source-v2", name="Fixture V2", type="local_installation",
                path=source_root, detected_by="fixture", confidence="high",
            )
            plan = CompositionPlan(
                dossier_source=source_root,
                sources=[source],
                components=[Component(
                    id=f"component-{index}", name=filename, path=filename,
                    type=category, source_id=source.id,
                    provenance={"source_id": source.id, "method": "fixture"},
                    obligatoire=category == "fondamental", checked=True,
                ) for index, (filename, category) in enumerate(definitions)],
                jeu={"titre": "Fixture V2", "developpeur": "Tests Détenir"},
                source="Fixture locale",
            )
            success, dossier = construire_bag(
                source_root,
                plan,
                destination_racine=os.path.join(data_root, "exemplaires"),
                nom_custom="Fixture V2",
            )
            self.assertTrue(success)
            self.assertEqual(
                set(os.listdir(os.path.join(dossier, "data"))),
                {"Jeu", "Documentation", "Médias", "Bonus", "Mods"},
            )
            self.assertTrue(os.path.isfile(os.path.join(dossier, "LIRE-MOI.md")))
            with open(os.path.join(dossier, "LIRE-MOI.md"), encoding="utf-8") as stream:
                accueil = stream.read()
            self.assertIn("## Français", accueil)
            self.assertIn("## English", accueil)
            self.assertIn("stable\nphysical names", accueil)
            with open(os.path.join(dossier, "bag-info.txt"), encoding="utf-8") as stream:
                self.assertIn("Detenir-Structure-Version: 2", stream.read())
            self.assertTrue(bagit.Bag(dossier).is_valid())
            for manifest in (
                "manifest-sha256.txt", "manifest-sha512.txt",
                "tagmanifest-sha256.txt", "tagmanifest-sha512.txt",
            ):
                self.assertTrue(os.path.isfile(os.path.join(dossier, manifest)), manifest)
            with open(os.path.join(dossier, "tagmanifest-sha256.txt"), encoding="utf-8") as stream:
                self.assertIn("LIRE-MOI.md", stream.read())
            payload = os.path.join(dossier, "data", "Jeu", "jeu.exe")
            self._exercise_lifecycle(data_root, dossier, "fixture-v2", payload)


if __name__ == "__main__":
    unittest.main()
