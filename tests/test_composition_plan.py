import unittest

from detenir_core.modeles import CompositionPlan, Component, Source
from detenir_core.analyseur import creer_plan_composition


class CompositionPlanTests(unittest.TestCase):
    def test_legacy_dict_round_trip_preserves_key_data(self):
        legacy = {
            "dossier_source": "/tmp/jeu",
            "oeuvre": {"titre": "Mon jeu", "developpeur": "Studio"},
            "source": "GOG / Local",
            "statut": "full",
            "dependances_detectees": ["Steam (steam_api.dll détecté)"],
            "sources_donnees": [
                {"plateforme": "gog", "identifiant": "42", "methode": "manifeste local"}
            ],
            "composants": [
                {
                    "nom": "jeu.exe",
                    "chemin": "jeu.exe",
                    "type": "fondamental",
                    "provenance": "GOG / Local",
                    "obligatoire": True,
                    "checked": True,
                }
            ],
        }

        plan = CompositionPlan.from_legacy(legacy)
        self.assertEqual(plan.oeuvre_titre, "Mon jeu")
        self.assertEqual(len(plan.sources), 1)
        self.assertEqual(plan.components[0].source_id, plan.sources[0].id)

        reconverti = plan.to_legacy()
        self.assertEqual(reconverti["oeuvre"]["titre"], "Mon jeu")
        self.assertEqual(reconverti["composants"][0]["nom"], "jeu.exe")
        self.assertEqual(reconverti["sources_donnees"][0]["plateforme"], "gog")

    def test_legacy_round_trip_preserves_selected_ui_metadata_for_documentation(self):
        metadata_ui = {
            "fields": {"publisher": "Running With Scissors"},
            "provenance": {"publisher": {"provider": "steam", "confidence": "high"}},
        }
        plan = CompositionPlan.from_legacy({
            "oeuvre": {"titre": "POSTAL"},
            "metadata_ui": metadata_ui,
        })
        self.assertEqual(plan.to_legacy()["metadata_ui"], metadata_ui)

    def test_multiple_sources_build_one_plan_and_keep_provenance(self):
        source_1 = Source(id="source_local_001", name="dossier installé", type="local_install", platform="windows")
        source_2 = Source(id="source_setup_002", name="setup.exe", type="installer", platform="windows")
        source_3 = Source(id="source_manual_003", name="manuel.pdf", type="manual", platform="windows")

        plan = CompositionPlan(
            dossier_source="/tmp/jeu",
            oeuvre_titre="Mon jeu",
            sources=[source_1, source_2, source_3],
            components=[
                Component(id="c1", name="jeu.exe", path="jeu.exe", type="fondamental", source_id="source_local_001"),
                Component(id="c2", name="setup.exe", path="setup.exe", type="installateur", source_id="source_setup_002"),
                Component(id="c3", name="manuel.pdf", path="manuel.pdf", type="documentaire", source_id="source_manual_003"),
            ],
            dependances_detectees=["Steam"],
        )

        legacy = plan.to_legacy()
        plan_roundtrip = CompositionPlan.from_legacy(legacy)
        self.assertEqual(len(plan_roundtrip.sources), 3)
        self.assertEqual([comp.source_id for comp in plan_roundtrip.components], ["source_local_001", "source_setup_002", "source_manual_003"])

    def test_three_heterogeneous_sources_keep_components_with_same_name_distinct(self):
        plan = CompositionPlan(
            oeuvre_titre="Jeu multi-source",
            sources=[
                Source(id="installation", name="Jeu installé", type="installation_locale", path="/games/jeu"),
                Source(id="installateur", name="setup.exe", type="installateur", path="/archives/setup.exe"),
                Source(id="document", name="manuel.pdf", type="document_manuel", path="/docs/manuel.pdf"),
            ],
            components=[
                Component(id="jeu-installe", name="jeu.exe", path="bin/jeu.exe", type="fondamental", source_id="installation"),
                Component(id="jeu-installeur", name="jeu.exe", path="payload/jeu.exe", type="fondamental", source_id="installateur"),
                Component(id="manuel", name="manuel.pdf", path="manuel.pdf", type="documentaire", source_id="document"),
            ],
        )
        self.assertTrue(plan.validate()["ok"])
        restored = CompositionPlan.from_dict(plan.to_dict())
        self.assertEqual(
            [(component.name, component.source_id) for component in restored.components],
            [("jeu.exe", "installation"), ("jeu.exe", "installateur"), ("manuel.pdf", "document")],
        )

    def test_mono_source_legacy_assigns_stable_source_id_without_regression(self):
        legacy = {
            "source": "Dossier local",
            "composants": [{"nom": "jeu.exe", "chemin": "jeu.exe", "type": "fondamental"}],
        }
        plan = creer_plan_composition(legacy)
        self.assertEqual(len(plan.sources), 1)
        self.assertEqual(plan.components[0].source_id, "source_default_001")
        restored = CompositionPlan.from_legacy(plan.to_legacy())
        self.assertEqual(restored.components[0].source_id, "source_default_001")

    def test_multi_source_legacy_without_association_remains_explicit_ambiguity(self):
        legacy = {
            "sources_donnees": [
                {"id": "source-a", "plateforme": "gog", "identifiant": "1"},
                {"id": "source-b", "plateforme": "steam", "identifiant": "2"},
            ],
            "composants": [{"nom": "jeu.exe", "chemin": "jeu.exe", "type": "fondamental"}],
        }
        plan = creer_plan_composition(legacy)
        self.assertIsNone(plan.components[0].source_id)
        self.assertTrue(any(item["code"] == "SOURCE_MANQUANTE" for item in plan.validate()["errors"]))

    def test_component_keeps_source_id_after_legacy_roundtrip(self):
        component = Component(
            id="cmp-1",
            name="manual.pdf",
            path="manual.pdf",
            type="documentaire",
            source_id="source_manual_003",
            provenance={"method": "manual_add"},
        )
        legacy = component.to_legacy()
        restored = Component.from_legacy(legacy)
        self.assertEqual(restored.source_id, "source_manual_003")
        self.assertEqual(restored.provenance["method"], "manual_add")

    def test_invalid_component_source_is_reported_explicitly(self):
        source = Source(id="source_local_001", name="dossier installé", type="local_install", platform="windows")
        component = Component(
            id="cmp-1",
            name="missing.exe",
            path="missing.exe",
            type="fondamental",
            source_id="source_missing_999",
            provenance={"method": "manual"},
        )
        plan = CompositionPlan(dossier_source="/tmp/jeu", sources=[source], components=[component])
        result = plan.validate()
        self.assertTrue(any(item["code"] == "SOURCE_INCONNUE" for item in result["errors"]))

    def test_duplicate_source_and_component_ids_are_reported(self):
        plan = CompositionPlan(
            sources=[
                Source(id="source-1", name="A", type="installation_locale"),
                Source(id="source-1", name="B", type="document_manuel"),
            ],
            components=[
                Component(id="component-1", name="jeu.exe", path="jeu.exe", type="fondamental", source_id="source-1"),
                Component(id="component-1", name="manuel.pdf", path="manuel.pdf", type="documentaire", source_id="source-1"),
            ],
        )
        codes = {item["code"] for item in plan.validate()["errors"]}
        self.assertIn("SOURCE_DUPLICATE", codes)
        self.assertIn("COMPONENT_DUPLICATE", codes)

    def test_association_incoherent_and_required_data_are_reported(self):
        plan = CompositionPlan(
            sources=[Source(id="source-1", name="Installation", type="installation_locale")],
            components=[Component(
                id="component-1", name="", path="", type="",
                source_id="source-1", source_name="Autre source",
                provenance={"source_id": "source-2"},
            )],
        )
        codes = {item["code"] for item in plan.validate()["errors"]}
        self.assertTrue({"COMPONENT_NOM_MANQUANT", "COMPONENT_CHEMIN_MANQUANT", "COMPONENT_TYPE_MANQUANT", "SOURCE_ASSOCIATION_INCOHERENTE"}.issubset(codes))

    def test_canonical_serialization_preserves_source_provenance(self):
        source = Source(
            id="document-1", name="Manuel", type="document_manuel",
            metadata={"auteur": "Joueur"}, provenance={"method": "manual_add"},
        )
        component = Component(
            id="component-1", name="manuel.pdf", path="manuel.pdf", type="documentaire",
            source_id="document-1", provenance={"source_id": "document-1", "method": "manual_add"},
        )
        plan = CompositionPlan(sources=[source], components=[component])
        restored = CompositionPlan.from_dict(plan.to_dict())
        self.assertEqual(restored.sources[0].metadata, {"auteur": "Joueur"})
        self.assertEqual(restored.components[0].provenance["source_id"], "document-1")
        legacy = restored.to_legacy()
        self.assertEqual(legacy["composants"][0]["source_id"], "document-1")

    def test_legacy_canonical_legacy_round_trip_keeps_all_source_links(self):
        legacy = {
            "oeuvre": {"titre": "Jeu archivé"},
            "sources": [
                {"id": "installation", "nom": "Jeu installé", "type": "installation_locale", "chemin": "/games/jeu"},
                {"id": "setup", "nom": "setup.exe", "type": "installateur", "chemin": "/archives/setup.exe"},
                {"id": "manuel", "nom": "manuel.pdf", "type": "document_manuel", "chemin": "/docs/manuel.pdf", "auteur": "Joueur"},
            ],
            "composants": [
                {"id": "cmp-installation", "nom": "jeu.exe", "chemin": "jeu.exe", "type": "fondamental", "source_id": "installation", "provenance": {"source_id": "installation"}},
                {"id": "cmp-setup", "nom": "jeu.exe", "chemin": "payload/jeu.exe", "type": "fondamental", "source_id": "setup", "provenance": {"source_id": "setup"}},
                {"id": "cmp-manuel", "nom": "manuel.pdf", "chemin": "manuel.pdf", "type": "documentaire", "source_id": "manuel", "provenance": {"source_id": "manuel"}},
            ],
        }
        plan = CompositionPlan.from_legacy(legacy)
        restored = CompositionPlan.from_dict(plan.to_dict())
        final = restored.to_legacy()
        self.assertEqual([source["id"] for source in final["sources"]], ["installation", "setup", "manuel"])
        self.assertEqual([component["source_id"] for component in final["composants"]], ["installation", "setup", "manuel"])
        self.assertEqual(final["sources"][2]["auteur"], "Joueur")

    def test_creer_plan_composition_builds_plan_from_legacy(self):
        legacy = {
            "dossier_source": "/tmp/jeu",
            "oeuvre": {"titre": "Mon jeu"},
            "source": "GOG / Local",
            "dependances_detectees": ["Steam"],
            "sources_donnees": [
                {"plateforme": "gog", "identifiant": "42", "methode": "manifeste local"},
                {"plateforme": "steam", "identifiant": "620", "methode": "steam_appid.txt"},
            ],
            "composants": [
                {"nom": "jeu.exe", "chemin": "jeu.exe", "type": "fondamental", "source_id": "gog_42", "provenance": "GOG / Local", "obligatoire": True, "checked": True},
                {"nom": "setup.exe", "chemin": "setup.exe", "type": "installateur", "source_id": "steam_620", "provenance": "GOG / Local", "obligatoire": False, "checked": True},
            ],
        }

        plan = creer_plan_composition(legacy)
        self.assertEqual(plan.oeuvre_titre, "Mon jeu")
        self.assertEqual(len(plan.sources), 2)
        self.assertEqual(len(plan.components), 2)
        self.assertTrue(all(comp.source_id for comp in plan.components))


if __name__ == "__main__":
    unittest.main()
