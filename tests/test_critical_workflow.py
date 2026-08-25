import os
import subprocess
import tempfile
import time
import unittest
import zipfile
import json
from pathlib import Path
from unittest.mock import patch

# Les Api() historiques de cette suite restent confinées hors du profil réel,
# y compris avec unittest (qui ne charge pas les fixtures pytest).
_TEST_DATA_HOME = tempfile.TemporaryDirectory()
os.environ["DETENIR_DATA_DIR"] = os.path.join(_TEST_DATA_HOME.name, "data")

from detenir_core.analyseur import analyser
from detenir_core.collection import SCHEMA_VERSION, CollectionManager
from detenir_core.constructeur import construire_bag, copier_ou_extraire_composant
from detenir_core.parametres import PARAMETRES_PAR_DEFAUT, ParametresManager
from detenir_core.validateur import valider
from main import Api
from detenir_core.sources.cache import CacheSources
from detenir_core.sources.detection import detecter_sources
from detenir_core.sources.gog_local import inspecter_installateur
from detenir_core.sources.service import enrichir_source
from detenir_core.audit import HistoriqueAudits, auditer_exemplaire, exporter_rapports
from detenir_core.comparaison import comparer_etat_contre_exemplaire
from detenir_core.journal import charger_etats_exemplaire, lire_evenements
from detenir_core.metadata.artwork import ArtworkManager
from detenir_core.metadata.cache import MetadataCache
from detenir_core.metadata.models import ArtworkCandidate, GameIdentity
from detenir_core.metadata.resolver import MetadataResolver
from detenir_core.metadata.service import MetadataService, identity_from_payload
from detenir_core.modeles import CompositionPlan, ExemplarState
from detenir_core.versions import GestionnaireVersions, approuver_changements


def lire_interface_statique():
    """Réunit le shell HTML et ses modules natifs pour tester le contrat UI."""
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    paths = [
        os.path.join(project_root, "static", "index.html"),
        os.path.join(project_root, "static", "js", "ui-core.js"),
        os.path.join(project_root, "static", "js", "api.js"),
        os.path.join(project_root, "static", "js", "views", "create.js"),
    ]
    return "\n".join(Path(path).read_text(encoding="utf-8") for path in paths)


class FailingSaveCollectionManager(CollectionManager):
    def sauvegarder_collection(self, collection):
        return False


class CriticalWorkflowTests(unittest.TestCase):
    def _api_et_plan_temporaire(self, temporary_directory):
        source = os.path.join(temporary_directory, "source-ui")
        data = os.path.join(temporary_directory, "data")
        destination = os.path.join(data, "exemplaires")
        os.makedirs(source)
        with open(os.path.join(source, "jeu.exe"), "wb") as fichier:
            fichier.write(b"version-ui-stable")
        api = Api()
        api.collection_mgr = CollectionManager(os.path.join(data, "collection.json"))
        api.parametres_mgr = ParametresManager(os.path.join(data, "parametres.json"))
        return api, source, destination, analyser(source)

    def test_ui_creation_finalizes_complete_exemplaire_before_publication(self):
        """Le flux ``publier=False`` utilisé par l'UI produit un bag complet."""
        with tempfile.TemporaryDirectory() as temporary_directory:
            api, source, destination, plan = self._api_et_plan_temporaire(temporary_directory)

            resultat = api.construire_exemplaire(plan, destination=destination)

            self.assertTrue(resultat["succes"])
            dossier = resultat["dossier_exemplaire"]
            for relatif in (
                "PASSEPORT.md",
                "JOURNAL.md",
                "metadata/states.json",
                "metadata/journal.json",
            ):
                self.assertTrue(os.path.isfile(os.path.join(dossier, relatif)), relatif)
            etats = charger_etats_exemplaire(dossier)
            evenements = lire_evenements(dossier)
            self.assertEqual(len(etats), 1)
            self.assertEqual(etats[0]["id"], "STATE-0001")
            self.assertEqual([item.type for item in evenements], ["EXEMPLAR_CREATED"])
            self.assertEqual(resultat["audit_post_publication"]["statut"], "sain")
            self.assertEqual(auditer_exemplaire({"dossier_exemplaire": dossier})["statut"], "sain")
            collection = api.collection_mgr.charger_collection()
            self.assertEqual(len(collection), 1)
            self.assertEqual(resultat["exemplaire_id"], collection[0]["id"])
            self.assertEqual(collection[0]["dossier_exemplaire"], dossier)
            self.assertEqual(len(api._gestionnaire_versions().lister(collection[0]["id"])), 1)
            with open(os.path.join(source, "jeu.exe"), "rb") as fichier:
                self.assertEqual(fichier.read(), b"version-ui-stable")

    def test_ui_creation_finalization_failure_keeps_source_and_collection_intact(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            api, source, destination, plan = self._api_et_plan_temporaire(temporary_directory)
            with patch(
                "detenir_core.constructeur.finaliser_metadonnees_exemplaire",
                side_effect=RuntimeError("métadonnées impossibles"),
            ):
                resultat = api.construire_exemplaire(plan, destination=destination)
            self.assertFalse(resultat["succes"])
            self.assertEqual(api.collection_mgr.charger_collection(), [])
            self.assertFalse(os.path.exists(os.path.join(destination, "Source Ui")))
            self.assertFalse(os.path.exists(os.path.join(destination, "Source_Ui")))
            self.assertFalse(os.path.isdir(destination) and any(".staging-" in nom for nom in os.listdir(destination)))
            with open(os.path.join(source, "jeu.exe"), "rb") as fichier:
                self.assertEqual(fichier.read(), b"version-ui-stable")

    def test_ui_creation_validation_failure_does_not_publish_or_index(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            api, _, destination, plan = self._api_et_plan_temporaire(temporary_directory)
            plan["composants"] = []

            resultat = api.construire_exemplaire(plan, destination=destination)

            self.assertFalse(resultat["succes"])
            self.assertEqual(api.collection_mgr.charger_collection(), [])
            self.assertFalse(os.path.isdir(destination) and os.listdir(destination))

    def test_ui_creation_publication_failure_does_not_index(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            api, source, destination, plan = self._api_et_plan_temporaire(temporary_directory)
            with patch("main.TransactionExemplaire.publier", side_effect=OSError("publication impossible")):
                resultat = api.construire_exemplaire(plan, destination=destination)
            self.assertFalse(resultat["succes"])
            self.assertEqual(api.collection_mgr.charger_collection(), [])
            self.assertFalse(os.path.isdir(destination) and any(".staging-" in nom for nom in os.listdir(destination)))
            with open(os.path.join(source, "jeu.exe"), "rb") as fichier:
                self.assertEqual(fichier.read(), b"version-ui-stable")

    def test_ui_creation_post_publication_audit_failure_rolls_back_before_indexing(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            api, source, destination, plan = self._api_et_plan_temporaire(temporary_directory)
            with patch("main.auditer_exemplaire", return_value={
                "statut": "erreur", "resume": "Contrôle final impossible",
            }):
                resultat = api.construire_exemplaire(plan, destination=destination)
            self.assertFalse(resultat["succes"])
            self.assertEqual(resultat["etape"], "audit post-publication")
            self.assertEqual(api.collection_mgr.charger_collection(), [])
            self.assertFalse(os.path.isdir(destination) and any(
                not nom.startswith(".") for nom in os.listdir(destination)
            ))
            with open(os.path.join(source, "jeu.exe"), "rb") as fichier:
                self.assertEqual(fichier.read(), b"version-ui-stable")

    def test_ui_creation_version_failure_is_explicit_warning_after_healthy_publication(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            api, _, destination, plan = self._api_et_plan_temporaire(temporary_directory)
            with patch.object(GestionnaireVersions, "creer", side_effect=RuntimeError("version indisponible")):
                resultat = api.construire_exemplaire(plan, destination=destination)
            self.assertTrue(resultat["succes"])
            self.assertIn("restauration initial", resultat["avertissement_version"])
            self.assertEqual(resultat["audit_post_publication"]["statut"], "sain")
            self.assertEqual(len(api.collection_mgr.charger_collection()), 1)

    def test_complete_version_can_restore_modified_bag(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            exemplaire = self._creer_bag_a_auditer(temporary_directory)
            gestionnaire = GestionnaireVersions(os.path.join(temporary_directory, "data"))
            version = gestionnaire.creer(exemplaire, "complete", "Version initiale")
            payload = os.path.join(
                exemplaire["dossier_exemplaire"], "data", "Jeu", "jeu.exe"
            )
            with open(payload, "wb") as file:
                file.write(b"corruption")

            gestionnaire.restaurer(exemplaire, version["id"])

            with open(payload, "rb") as file:
                self.assertEqual(file.read(), b"version-stable")
            self.assertEqual(auditer_exemplaire(exemplaire)["statut"], "sain")

    def test_deduplicated_version_can_restore_and_reuses_blobs(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            exemplaire = self._creer_bag_a_auditer(temporary_directory)
            gestionnaire = GestionnaireVersions(os.path.join(temporary_directory, "data"))
            premiere = gestionnaire.creer(exemplaire, "deduplique", "Version initiale")
            blobs_avant = [
                chemin
                for racine, _, fichiers in os.walk(gestionnaire.blobs)
                for chemin in [os.path.join(racine, nom) for nom in fichiers]
            ]
            gestionnaire.creer(exemplaire, "deduplique", "Même contenu")
            blobs_apres = [
                chemin
                for racine, _, fichiers in os.walk(gestionnaire.blobs)
                for chemin in [os.path.join(racine, nom) for nom in fichiers]
            ]
            self.assertEqual(len(blobs_apres), len(blobs_avant))

            payload = os.path.join(
                exemplaire["dossier_exemplaire"], "data", "Jeu", "jeu.exe"
            )
            os.unlink(payload)
            gestionnaire.restaurer(exemplaire, premiere["id"])
            self.assertEqual(auditer_exemplaire(exemplaire)["statut"], "sain")

    def test_approval_classifies_change_and_creates_new_healthy_version(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            exemplaire = self._creer_bag_a_auditer(temporary_directory)
            gestionnaire = GestionnaireVersions(os.path.join(temporary_directory, "data"))
            gestionnaire.creer(exemplaire, "deduplique", "Version initiale")
            payload = os.path.join(
                exemplaire["dossier_exemplaire"], "data", "Jeu", "jeu.exe"
            )
            with open(payload, "wb") as file:
                file.write(b"mise-a-jour-officielle")
            rapport = auditer_exemplaire(exemplaire)

            version = approuver_changements(
                exemplaire,
                rapport,
                {"data/Jeu/jeu.exe": "mise_a_jour_officielle"},
                "Mise à jour vérifiée auprès de l’éditeur.",
                gestionnaire,
                "deduplique",
            )

            self.assertEqual(version["classifications"]["data/Jeu/jeu.exe"], "mise_a_jour_officielle")
            self.assertEqual(auditer_exemplaire(exemplaire)["statut"], "sain")
            with open(
                os.path.join(exemplaire["dossier_exemplaire"], "CHANGEMENTS.json"),
                encoding="utf-8",
            ) as file:
                changements = json.load(file)
            self.assertEqual(
                changements["approbations"][0]["classifications"]["data/Jeu/jeu.exe"],
                "mise_a_jour_officielle",
            )

    def test_invalid_change_classification_does_not_rebaseline_bag(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            exemplaire = self._creer_bag_a_auditer(temporary_directory)
            gestionnaire = GestionnaireVersions(os.path.join(temporary_directory, "data"))
            payload = os.path.join(
                exemplaire["dossier_exemplaire"], "data", "Jeu", "jeu.exe"
            )
            with open(payload, "wb") as file:
                file.write(b"modification")
            rapport = auditer_exemplaire(exemplaire)

            with self.assertRaises(ValueError):
                approuver_changements(
                    exemplaire, rapport, {}, "", gestionnaire, "complete"
                )

            self.assertEqual(auditer_exemplaire(exemplaire)["statut"], "altere")
            self.assertEqual(gestionnaire.lister(exemplaire["id"]), [])

    def test_tag_document_change_is_identified_and_can_be_approved(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            exemplaire = self._creer_bag_a_auditer(temporary_directory)
            gestionnaire = GestionnaireVersions(os.path.join(temporary_directory, "data"))
            passeport = os.path.join(exemplaire["dossier_exemplaire"], "PASSEPORT.md")
            with open(passeport, "a", encoding="utf-8") as file:
                file.write("\nNote documentaire ajoutée.\n")
            rapport = auditer_exemplaire(exemplaire)
            self.assertEqual(rapport["tags_modifies"], ["PASSEPORT.md"])

            approuver_changements(
                exemplaire,
                rapport,
                {"PASSEPORT.md": "ajout_documentaire"},
                "Complément documentaire.",
                gestionnaire,
                "complete",
            )
            self.assertEqual(auditer_exemplaire(exemplaire)["statut"], "sain")

    def test_audit_recognizes_a_probable_file_move(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            exemplaire = self._creer_bag_a_auditer(temporary_directory)
            dossier = exemplaire["dossier_exemplaire"]
            ancien = os.path.join(dossier, "data", "Jeu", "jeu.exe")
            nouveau = os.path.join(dossier, "data", "officiel", "jeu-renomme.exe")
            os.makedirs(os.path.dirname(nouveau))
            os.replace(ancien, nouveau)

            rapport = auditer_exemplaire(exemplaire)

            self.assertEqual(rapport["manquants"], [])
            self.assertEqual(rapport["supplementaires"], [])
            self.assertEqual(rapport["deplacements"], [{
                "ancien": "data/Jeu/jeu.exe",
                "nouveau": "data/officiel/jeu-renomme.exe",
            }])

    def _creer_bag_a_auditer(self, temporary_directory):
        source = os.path.join(temporary_directory, "source-audit")
        destination = os.path.join(temporary_directory, "data", "exemplaires")
        os.makedirs(source)
        with open(os.path.join(source, "jeu.exe"), "wb") as file:
            file.write(b"version-stable")
        plan = analyser(source)
        succes, dossier = construire_bag(
            source,
            plan,
            destination_racine=destination,
            nom_custom="Jeu audité",
        )
        self.assertTrue(succes)
        return {
            "id": "audit-1",
            "titre": "Jeu audité",
            "dossier_exemplaire": dossier,
        }

    def test_healthy_bag_audit_is_read_only(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            exemplaire = self._creer_bag_a_auditer(temporary_directory)
            journal = os.path.join(exemplaire["dossier_exemplaire"], "JOURNAL.md")
            mtime_avant = os.stat(journal).st_mtime_ns

            rapport = auditer_exemplaire(exemplaire)

            self.assertEqual(rapport["statut"], "sain")
            self.assertGreater(rapport["nombre_fichiers"], 0)
            self.assertGreater(rapport["taille_octets"], 0)
            self.assertEqual(os.stat(journal).st_mtime_ns, mtime_avant)

    def test_materialisation_creates_verified_copy_and_keeps_managed_original(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            exemplaire = self._creer_bag_a_auditer(temporary_directory)
            api = Api()
            api.collection_mgr = CollectionManager(
                os.path.join(temporary_directory, "data", "collection.json")
            )
            self.assertTrue(api.collection_mgr.sauvegarder_collection([exemplaire]))
            destination = os.path.join(temporary_directory, "support")
            os.makedirs(destination)

            preparation = api.preparer_materialisation(exemplaire["id"], destination)
            operation = api.demarrer_materialisation(exemplaire["id"], destination)
            statut = api.get_operation_status(operation["id"])
            for _ in range(200):
                if statut["statut"] != "en_cours":
                    break
                time.sleep(0.01)
                statut = api.get_operation_status(operation["id"])
            resultat = statut["resultat"]

            self.assertTrue(preparation["succes"])
            self.assertTrue(preparation["pret"])
            self.assertEqual(
                preparation["cible"],
                os.path.join(os.path.realpath(destination), "Jeu_audité"),
            )
            self.assertTrue(resultat["succes"])
            self.assertEqual(resultat["rapport"]["statut"], "sain")
            self.assertEqual(
                [journal["texte"] for journal in statut["logs"]],
                [
                    "Contrôle de l’Exemplaire original…",
                    "Copie de l’Exemplaire…",
                    "Vérification de la copie…",
                    "Copie vérifiée créée.",
                ],
            )
            self.assertTrue(os.path.isdir(exemplaire["dossier_exemplaire"]))
            self.assertEqual(
                api.collection_mgr.get_exemplaire(exemplaire["id"])["dossier_exemplaire"],
                exemplaire["dossier_exemplaire"],
            )

    def test_materialisation_refuses_collision_and_destination_inside_data(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            exemplaire = self._creer_bag_a_auditer(temporary_directory)
            api = Api()
            api.collection_mgr = CollectionManager(
                os.path.join(temporary_directory, "data", "collection.json")
            )
            self.assertTrue(api.collection_mgr.sauvegarder_collection([exemplaire]))
            destination = os.path.join(temporary_directory, "support")
            os.makedirs(destination)
            self.assertTrue(api.materialiser_exemplaire(exemplaire["id"], destination)["succes"])

            collision = api.materialiser_exemplaire(exemplaire["id"], destination)
            dans_data = api.preparer_materialisation(
                exemplaire["id"], os.path.join(temporary_directory, "data")
            )

            self.assertFalse(collision["succes"])
            self.assertIn("contient déjà", collision["erreur"])
            self.assertFalse(dans_data["succes"])
            self.assertIn("en dehors de la racine de données", dans_data["erreur"])

    def test_interrupted_materialisation_leaves_no_partial_copy(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            exemplaire = self._creer_bag_a_auditer(temporary_directory)
            api = Api()
            api.collection_mgr = CollectionManager(
                os.path.join(temporary_directory, "data", "collection.json")
            )
            self.assertTrue(api.collection_mgr.sauvegarder_collection([exemplaire]))
            destination = os.path.join(temporary_directory, "support")
            os.makedirs(destination)

            with patch(
                "detenir_core.materialisation.shutil.copy2",
                side_effect=OSError("copie interrompue"),
            ):
                resultat = api.materialiser_exemplaire(exemplaire["id"], destination)

            self.assertFalse(resultat["succes"])
            self.assertFalse(os.path.exists(os.path.join(destination, "Jeu_audité")))
            self.assertFalse(any(".materialisation-" in nom for nom in os.listdir(destination)))
            self.assertEqual(auditer_exemplaire(exemplaire)["statut"], "sain")

    def test_audit_reports_modified_missing_and_extra_payload_files(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            exemplaire = self._creer_bag_a_auditer(temporary_directory)
            dossier = exemplaire["dossier_exemplaire"]
            payload = os.path.join(dossier, "data", "Jeu", "jeu.exe")

            with open(payload, "wb") as file:
                file.write(b"version-modifiee")
            rapport_modifie = auditer_exemplaire(exemplaire)
            self.assertEqual(rapport_modifie["statut"], "altere")
            self.assertEqual(rapport_modifie["modifies"], ["data/Jeu/jeu.exe"])

            os.unlink(payload)
            rapport_manquant = auditer_exemplaire(exemplaire)
            self.assertEqual(rapport_manquant["manquants"], ["data/Jeu/jeu.exe"])

            extra = os.path.join(dossier, "data", "officiel", "ajout.txt")
            os.makedirs(os.path.dirname(extra))
            with open(extra, "w", encoding="utf-8") as file:
                file.write("ajout")
            rapport_extra = auditer_exemplaire(exemplaire)
            self.assertEqual(rapport_extra["supplementaires"], ["data/officiel/ajout.txt"])

    def test_system_junk_files_do_not_change_audit_comparison_health_or_versions(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            exemplaire = self._creer_bag_a_auditer(temporary_directory)
            dossier = exemplaire["dossier_exemplaire"]
            etat = ExemplarState.from_exemplar(exemplaire["id"], dossier)
            audit_initial = auditer_exemplaire(exemplaire)
            comparaison_initiale = comparer_etat_contre_exemplaire(etat, dossier)
            parasites = (
                os.path.join(dossier, "data", "fondamental", ".DS_Store"),
                os.path.join(dossier, "data", "fondamental", "._jeu.exe"),
                os.path.join(dossier, "data", "Thumbs.db"),
                os.path.join(dossier, "desktop.ini"),
            )
            for chemin in parasites:
                os.makedirs(os.path.dirname(chemin), exist_ok=True)
                with open(chemin, "wb") as fichier:
                    fichier.write(b"cree-automatiquement-par-le-systeme")

            rapport = auditer_exemplaire(exemplaire)
            comparaison = comparer_etat_contre_exemplaire(etat, dossier)

            self.assertEqual(rapport["statut"], "sain")
            self.assertEqual(rapport["nombre_fichiers"], audit_initial["nombre_fichiers"])
            for champ in (
                "manquants", "modifies", "supplementaires", "deplacements",
                "tags_manquants", "tags_modifies", "tags_supplementaires",
            ):
                self.assertEqual(rapport[champ], [])
            self.assertEqual(comparaison.to_dict(), comparaison_initiale.to_dict())
            self.assertFalse(any(
                os.path.basename(difference.path) in {".DS_Store", "Thumbs.db", "desktop.ini"}
                or os.path.basename(difference.path).startswith("._")
                for difference in comparaison.differences
            ))
            self.assertTrue(all(os.path.isfile(chemin) for chemin in parasites))
            with self.assertRaises(ValueError):
                approuver_changements(
                    exemplaire,
                    rapport,
                    {},
                    "Aucun changement utile",
                    GestionnaireVersions(os.path.join(temporary_directory, "data")),
                    "deduplique",
                )

            version = GestionnaireVersions(
                os.path.join(temporary_directory, "data")
            ).creer(exemplaire, "deduplique", "Contrôle de l’inventaire")
            self.assertFalse(any(
                os.path.basename(chemin) in {".DS_Store", "Thumbs.db", "desktop.ini"}
                or os.path.basename(chemin).startswith("._")
                for chemin in version["fichiers"]
            ))

    def test_library_and_detail_share_postal_cover_from_offline_cache_after_restart(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            dossier = os.path.join(temporary_directory, "exemplaire-postal")
            os.makedirs(dossier)
            item = {
                "id": "postal-cache-test",
                "titre": "POSTAL Classic And Uncut",
                "editeur": "Inconnu",
                "dossier_exemplaire": dossier,
                "sources_donnees": [{
                    "plateforme": "gog",
                    "type": "local_installation",
                    "identifiant": "folder_local_postal",
                }],
            }
            collection = CollectionManager(
                os.path.join(temporary_directory, "data", "collection.json")
            )
            self.assertTrue(collection.sauvegarder_collection([item]))
            cache = MetadataCache(os.path.join(temporary_directory, "cache", "metadata"))
            cle_titre = identity_from_payload(item).cache_key()
            cache.save_applied(cle_titre, {
                "fields": {
                    "developer": "Running With Scissors",
                    "external_ids": {"steam": "232770"},
                },
                "provenance": {},
                "artwork": None,
            })
            identite_steam = GameIdentity(
                title=item["titre"], external_ids={"steam": "232770"}
            )
            cover = ArtworkCandidate(
                type="cover",
                url="https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/232770/library_600x900_2x.jpg",
                provider="steam",
                source_url="https://store.steampowered.com/app/232770/",
                external_id="232770",
                width=600,
                height=900,
            )
            fichier_cover = f"{cover.id}.png"
            os.makedirs(cache.directory(identite_steam.cache_key()), exist_ok=True)
            with open(cache.asset_path(identite_steam.cache_key(), fichier_cover), "wb") as fichier:
                fichier.write(
                    b"\x89PNG\r\n\x1a\n" + b"\x00" * 8
                    + (600).to_bytes(4, "big") + (900).to_bytes(4, "big")
                )
            artwork = cover.to_dict(include_data=False)
            artwork["cache_file"] = fichier_cover
            cache.save_applied(identite_steam.cache_key(), {
                "fields": {}, "provenance": {}, "artwork": artwork,
            })

            def api_hors_ligne():
                api = Api()
                api.collection_mgr = collection
                api.metadata_service = MetadataService(
                    cache=cache,
                    resolver=MetadataResolver([], cache=cache),
                    artwork=ArtworkManager(cache=cache),
                )
                return api

            premier = api_hors_ligne()
            bibliotheque = premier.get_collection()[0]
            fiche = premier.get_exemplaire(item["id"])
            redemarre = api_hors_ligne().get_exemplaire(item["id"])

            for presentation in (bibliotheque, fiche, redemarre):
                metadata = presentation["metadata_ui"]
                self.assertEqual(metadata["artwork"]["type"], "cover")
                self.assertEqual(metadata["artwork"]["aspect_ratio"], 0.666667)
                self.assertTrue(metadata["cover_data_url"].startswith("data:image/png;base64,"))
                self.assertEqual(metadata["fields"]["developer"], "Running With Scissors")
            self.assertNotIn("metadata_ui", collection.get_exemplaire(item["id"]))

    def test_missing_exemplaire_is_audited_without_exception(self):
        rapport = auditer_exemplaire({
            "id": "absent",
            "titre": "Disque débranché",
            "dossier_exemplaire": "/chemin/qui/nexiste/pas",
        })
        self.assertEqual(rapport["statut"], "introuvable")
        self.assertEqual(rapport["exemplaire_id"], "absent")

    def test_audit_history_is_atomic_and_keeps_latest_report(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            historique = HistoriqueAudits(os.path.join(temporary_directory, "audits.json"))
            historique.ajouter({
                "exemplaire_id": "jeu",
                "audite_le": "2026-01-01T00:00:00+00:00",
                "statut": "sain",
            })
            historique.ajouter({
                "exemplaire_id": "jeu",
                "audite_le": "2026-02-01T00:00:00+00:00",
                "statut": "altere",
            })
            self.assertEqual(historique.derniers()["jeu"]["statut"], "altere")

    def test_health_summary_ignores_audits_for_deleted_exemplaires(self):
        """L'historique reste complet sans gonfler la santé courante."""
        with tempfile.TemporaryDirectory() as temporary_directory:
            data = os.path.join(temporary_directory, "data")
            exemplaires = os.path.join(data, "exemplaires")
            collection = CollectionManager(os.path.join(data, "collection.json"))
            items = []
            for item_id, statut in (("garde", "sain"), ("supprime-1", "altere"), ("supprime-2", "introuvable")):
                dossier = os.path.join(exemplaires, item_id)
                os.makedirs(dossier)
                items.append({
                    "id": item_id,
                    "titre": item_id,
                    "dossier_exemplaire": dossier,
                })
            self.assertTrue(collection.sauvegarder_collection(items))

            api = Api()
            api.collection_mgr = collection
            historique = api._historique_audits()
            for item_id, statut in (("garde", "sain"), ("supprime-1", "altere"), ("supprime-2", "introuvable")):
                historique.ajouter({
                    "exemplaire_id": item_id,
                    "audite_le": "2026-08-23T00:00:00+00:00",
                    "statut": statut,
                })

            self.assertTrue(api.supprimer_exemplaire("supprime-1"))
            self.assertTrue(api.supprimer_exemplaire("supprime-2"))

            # La suppression coordonnée retire aussi les audits associés.
            self.assertEqual(len(api.get_derniers_audits()), 1)
            self.assertEqual(api.get_resume_sante_collection(), {
                "total": 1,
                "sain": 1,
                "altere": 0,
                "introuvable": 0,
                "inaccessible": 0,
                "erreur": 0,
                "non_audite": 0,
            })

    def test_internal_document_reader_is_whitelisted_and_read_only(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            data = os.path.join(temporary_directory, "data")
            dossier = os.path.join(data, "exemplaires", "jeu")
            os.makedirs(dossier)
            contenu_passeport = "# Passeport\n\nTexte <script>alert(1)</script>"
            contenu_journal = "# Journal\n\n- Construction terminée"
            for nom, contenu in (("PASSEPORT.md", contenu_passeport), ("JOURNAL.md", contenu_journal)):
                with open(os.path.join(dossier, nom), "w", encoding="utf-8") as fichier:
                    fichier.write(contenu)
            collection = CollectionManager(os.path.join(data, "collection.json"))
            self.assertTrue(collection.sauvegarder_collection([{
                "id": "jeu", "titre": "Jeu", "dossier_exemplaire": dossier,
            }]))
            api = Api()
            api.collection_mgr = collection

            self.assertEqual(api.lire_document_exemplaire("jeu", "PASSEPORT.md"), {
                "succes": True, "document": "PASSEPORT.md", "contenu": contenu_passeport,
            })
            self.assertEqual(api.lire_document_exemplaire("jeu", "JOURNAL.md")["contenu"], contenu_journal)
            self.assertFalse(api.lire_document_exemplaire("jeu", "../../collection.json")["succes"])
            self.assertFalse(api.lire_document_exemplaire("jeu", "INEXISTANT.md")["succes"])

    def test_internal_markdown_renderer_escapes_raw_html_and_rejects_unsafe_links(self):
        chemin_lecteur = os.path.join(
            os.path.dirname(__file__), "..", "static", "js", "components", "markdown-viewer.js"
        )
        with open(chemin_lecteur, encoding="utf-8") as fichier:
            lecteur = fichier.read()
        self.assertIn("function renderMarkdown(markdown)", lecteur)
        self.assertIn(r"^https?:\/\/", lecteur)
        script = (
            "global.window = global;\n"
            + lecteur
            + "\nprocess.stdout.write(DetenirMarkdownViewer.renderMarkdown(\"<script>alert(1)</script> [x](javascript:alert(1))\"));"
        )
        resultat = subprocess.run(
            ["node", "-e", script], check=True, capture_output=True, text=True
        ).stdout
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", resultat)
        self.assertNotIn("<script>", resultat)
        self.assertNotIn('<a href="javascript:', resultat)

    def test_audit_reports_export_to_json_and_markdown(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            rapports = [{
                "exemplaire_id": "jeu",
                "titre": "Jeu",
                "audite_le": "2026-01-01T00:00:00+00:00",
                "statut": "sain",
                "resume": "Valide",
                "nombre_fichiers": 1,
                "taille_octets": 12,
                "manquants": [],
                "modifies": [],
                "supplementaires": [],
                "erreurs": [],
            }]
            chemins = exporter_rapports(rapports, temporary_directory)
            self.assertTrue(os.path.isfile(chemins["json"]))
            self.assertTrue(os.path.isfile(chemins["markdown"]))
            with open(chemins["markdown"], encoding="utf-8") as file:
                self.assertIn("Jeu", file.read())

    def test_background_collection_audit_persists_and_exports_results(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            exemplaire = self._creer_bag_a_auditer(temporary_directory)
            collection_path = os.path.join(temporary_directory, "data", "collection.json")
            manager = CollectionManager(collection_path)
            manager.sauvegarder_collection([exemplaire])
            api = Api()
            api.collection_mgr = manager

            operation = api.demarrer_audit_collection()
            status = api.get_operation_status(operation["id"])
            for _ in range(100):
                if status["statut"] != "en_cours":
                    break
                time.sleep(0.01)
                status = api.get_operation_status(operation["id"])

            self.assertEqual(status["statut"], "terminee")
            self.assertEqual(status["resultat"]["resume"]["sain"], 1)
            self.assertEqual(api.get_derniers_audits()["audit-1"]["statut"], "sain")
            export = api.exporter_dernier_audit()
            self.assertTrue(export["succes"])
            self.assertTrue(os.path.isfile(export["chemins"]["json"]))

    def test_game_sources_are_detected_without_network(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            with open(os.path.join(temporary_directory, "steam_appid.txt"), "w", encoding="ascii") as file:
                file.write("620\n")
            with open(os.path.join(temporary_directory, "goggame-123.info"), "w", encoding="utf-8") as file:
                json.dump({"gameId": "123", "name": "Test GOG"}, file)

            sources = detecter_sources(
                temporary_directory,
                ["steam_appid.txt", "goggame-123.info"],
            )

            self.assertEqual(
                {(source["plateforme"], source["identifiant"]) for source in sources},
                {("steam", "620"), ("gog", "123")},
            )
            self.assertTrue(all(source["enrichissement"] is None for source in sources))
            gog = next(source for source in sources if source["plateforme"] == "gog")
            self.assertEqual(
                gog["donnees_locales"]["metadonnees"]["titre"],
                "Test GOG",
            )
            self.assertEqual(len(gog["donnees_locales"]["empreinte_sha256"]), 64)

    def test_gog_offline_installer_is_detected_from_internal_metadata(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            setup = os.path.join(temporary_directory, "setup.exe")
            with open(setup, "wb") as fichier:
                fichier.write(
                    b"MZ Inno Setup Setup Data CompanyName GOG.com "
                    b"https://www.gog.com/game/example goggame-1716751705"
                )
            with patch("detenir_core.sources.gog_local.shutil.which", return_value=None):
                sources = detecter_sources(temporary_directory, ["setup.exe"])

            self.assertEqual(len(sources), 1)
            source = sources[0]
            self.assertEqual(source["plateforme"], "gog")
            self.assertEqual(source["source_type"], "offline_installer")
            self.assertEqual(source["product_id"], "1716751705")
            self.assertEqual(source["detected_by"], "binary_metadata")
            self.assertEqual(source["confiance"], "élevée")
            self.assertIn("gog_product_id:1716751705", source["evidence"])

    def test_inno_installer_without_gog_evidence_remains_local(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            setup = os.path.join(temporary_directory, "setup.exe")
            with open(setup, "wb") as fichier:
                fichier.write(b"MZ Inno Setup Setup Data Publisher Example Studio")
            with patch("detenir_core.sources.gog_local.shutil.which", return_value=None):
                source = detecter_sources(temporary_directory, ["setup.exe"])[0]

            self.assertEqual(source["plateforme"], "unknown")
            self.assertEqual(source["source_type"], "local_installer")
            self.assertEqual(source["confiance"], "faible")
            self.assertIn("inno_setup_structure", source["evidence"])

    def test_unknown_executable_is_not_assigned_a_store(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            executable = os.path.join(temporary_directory, "game.exe")
            with open(executable, "wb") as fichier:
                fichier.write(b"MZ executable sans metadonnees de boutique")
            with patch("detenir_core.sources.gog_local.shutil.which", return_value=None):
                source = detecter_sources(temporary_directory, ["game.exe"])[0]

            self.assertEqual(source["plateforme"], "unknown")
            self.assertEqual(source["source_type"], "unknown_executable")

    def test_gog_in_filename_is_not_gog_evidence(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            executable = os.path.join(temporary_directory, "gog_setup.exe")
            with open(executable, "wb") as fichier:
                fichier.write(b"MZ fichier quelconque")
            with patch("detenir_core.sources.gog_local.shutil.which", return_value=None):
                source = detecter_sources(temporary_directory, ["gog_setup.exe"])[0]

            self.assertEqual(source["plateforme"], "unknown")
            self.assertEqual(source["source_type"], "local_installer")
            self.assertNotIn("gog_url_internal", source["evidence"])

    def test_gog_installer_detection_works_without_innoextract(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            executable = os.path.join(temporary_directory, "setup.exe")
            with open(executable, "wb") as fichier:
                fichier.write(b"MZ Inno Setup Setup Data CompanyName GOG.com goggame-123456")
            with patch("detenir_core.sources.gog_local.shutil.which", return_value=None), patch(
                "detenir_core.sources.gog_local.lire_version_pe",
                return_value={"CompanyName": "GOG.com"},
            ):
                source = inspecter_installateur(executable, preuve="setup.exe")

            self.assertEqual(source["plateforme"], "gog")
            self.assertFalse(source["donnees_locales"]["innoextract_disponible"])

    def test_real_postal_installer_metadata_is_a_probable_gog_source(self):
        """Fixture fidèle au VERSIONINFO observé sur le setup officiel 21993.

        Le binaire commercial ne fait pas partie du dépôt ; ce test conserve
        les métadonnées réellement lues, sans jamais exécuter ni extraire le
        setup.
        """
        with tempfile.TemporaryDirectory() as temporary_directory:
            nom = "setup_postal_classic_and_uncut_1.0_-_05.07.2018_(21993).exe"
            executable = os.path.join(temporary_directory, nom)
            with open(executable, "wb") as fichier:
                fichier.write(b"MZ Inno Setup Setup Data (5.5.7) (u)")
            version_reelle = {
                "CompanyName": "GOG.com",
                "ProductName": "POSTAL - Classic and Uncut",
                "FileDescription": "POSTAL - Classic and Uncut Setup",
                "ProductVersion": "1.0 - 05.07.2018.[51364520299296561]",
                "LegalCopyright": "2017 GOG Sp. z o.o. All rights reserved.",
            }
            with patch("detenir_core.sources.gog_local.shutil.which", return_value=None), patch(
                "detenir_core.sources.gog_local.lire_version_pe", return_value=version_reelle
            ):
                source = inspecter_installateur(executable, preuve=nom)

            self.assertEqual(source["plateforme"], "gog")
            self.assertEqual(source["source_type"], "probable_gog_installer")
            self.assertEqual(source["confiance"], "moyenne")
            self.assertEqual(source["name"], "POSTAL - Classic and Uncut")
            self.assertIn("pe_company_name:GOG.com", source["evidence"])
            self.assertIn("gog_filename_pattern", source["evidence"])

    def test_innoextract_gog_game_id_is_direct_high_confidence_evidence(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            executable = os.path.join(temporary_directory, "setup.exe")
            with open(executable, "wb") as fichier:
                fichier.write(b"MZ Inno Setup Setup Data")
            resultats = [
                subprocess.CompletedProcess([], 0, "Inno Setup 5.5.7", ""),
                subprocess.CompletedProcess([], 0, "21993\n", ""),
            ]
            with patch("detenir_core.sources.gog_local.shutil.which", return_value="/usr/bin/innoextract"), patch(
                "detenir_core.sources.gog_local.subprocess.run", side_effect=resultats
            ):
                source = inspecter_installateur(executable, preuve="setup.exe")

            self.assertEqual(source["source_type"], "offline_installer")
            self.assertEqual(source["product_id"], "21993")
            self.assertEqual(source["confiance"], "élevée")
            self.assertEqual(source["detected_by"], "innoextract_gog_game_id")

    def test_invalid_innoextract_output_does_not_create_gog_provenance(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            executable = os.path.join(temporary_directory, "setup.exe")
            with open(executable, "wb") as fichier:
                fichier.write(b"MZ Inno Setup Setup Data")
            resultat_invalide = subprocess.CompletedProcess(
                args=["innoextract", "--list", executable], returncode=1, stdout="", stderr="invalid"
            )
            with patch("detenir_core.sources.gog_local.shutil.which", return_value="/usr/bin/innoextract"), patch(
                "detenir_core.sources.gog_local.subprocess.run", return_value=resultat_invalide
            ):
                source = inspecter_installateur(executable, preuve="setup.exe")

            self.assertEqual(source["plateforme"], "unknown")
            self.assertEqual(source["source_type"], "local_installer")
            self.assertNotIn("innoextract_list", source["evidence"])

    def test_installed_gog_game_keeps_monosource_manifest_behavior(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            with open(os.path.join(temporary_directory, "goggame-123.info"), "w", encoding="utf-8") as fichier:
                json.dump({"gameId": "123", "name": "Jeu GOG"}, fichier)
            with open(os.path.join(temporary_directory, "game.exe"), "wb") as fichier:
                fichier.write(b"MZ jeu local")
            plan = analyser(temporary_directory)

            self.assertEqual(plan["oeuvre"]["titre"], "Jeu GOG")
            self.assertEqual(len(plan["sources_donnees"]), 1)
            self.assertEqual(plan["sources_donnees"][0]["source_type"], "installed_game")
            self.assertEqual(plan["composants"][0]["source_id"], "gog_installed_123")

    def test_multisource_composition_combines_folder_installer_and_manual_file(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            dossier = os.path.join(temporary_directory, "installation")
            os.makedirs(dossier)
            with open(os.path.join(dossier, "jeu.exe"), "wb") as fichier:
                fichier.write(b"jeu")
            setup = os.path.join(temporary_directory, "setup.exe")
            manuel = os.path.join(temporary_directory, "manual.pdf")
            for chemin in (setup, manuel):
                with open(chemin, "wb") as fichier:
                    fichier.write(b"contenu")
            detection_gog = {
                "name": "POSTAL - Classic and Uncut", "plateforme": "gog",
                "source_type": "probable_gog_installer", "detected_by": "pe_version_info",
                "confiance": "moyenne", "product_id": "21993",
                "evidence": ["inno_setup_structure", "pe_company_name:GOG.com"],
            }
            api = Api()
            with patch("main.inspecter_installateur", return_value=detection_gog):
                plan = api.analyser_sources([
                    {"kind": "folder", "path": dossier},
                    {"kind": "installer", "path": setup},
                    {"kind": "manual", "path": manuel},
                ])

            self.assertNotIn("erreur", plan)
            self.assertEqual(len(plan["sources"]), 3)
            self.assertEqual(len({source["id"] for source in plan["sources"]}), 3)
            self.assertEqual(len(plan["composants"]), 3)
            self.assertTrue(all(composant["source_id"] for composant in plan["composants"]))
            self.assertEqual(CompositionPlan.from_legacy(plan).validate()["errors"], [])
            gog = next(source for source in plan["sources"] if source["plateforme"] == "gog")
            self.assertEqual(gog["product_id"], "21993")
            self.assertEqual(gog["confidence"], "moyenne")
            self.assertEqual(gog["detected_by"], "pe_version_info")
            self.assertIn("pe_company_name:GOG.com", gog["evidence"])

    def test_multisource_duplicate_component_names_remain_distinct_and_ambiguous(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            dossier = os.path.join(temporary_directory, "installation")
            os.makedirs(dossier)
            with open(os.path.join(dossier, "manual.pdf"), "wb") as fichier:
                fichier.write(b"manuel installe")
            manuel = os.path.join(temporary_directory, "manual.pdf")
            with open(manuel, "wb") as fichier:
                fichier.write(b"manuel separe")
            plan = Api().analyser_sources([
                {"kind": "folder", "path": dossier},
                {"kind": "manual", "path": manuel},
            ])

            doublons = [item for item in plan["composants"] if item["nom"] == "manual.pdf"]
            self.assertEqual(len(doublons), 2)
            self.assertNotEqual(doublons[0]["source_id"], doublons[1]["source_id"])
            self.assertTrue(any("même composant" in item for item in plan["ambiguites"]))

    def test_multisource_construction_copies_sources_and_preserves_provenance(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            dossier = os.path.join(temporary_directory, "installation")
            os.makedirs(dossier)
            with open(os.path.join(dossier, "jeu.exe"), "wb") as fichier:
                fichier.write(b"jeu")
            manuel = os.path.join(temporary_directory, "manual.pdf")
            with open(manuel, "wb") as fichier:
                fichier.write(b"manuel")
            api = Api()
            api.collection_mgr = CollectionManager(os.path.join(temporary_directory, "data", "collection.json"))
            api.parametres_mgr = ParametresManager(os.path.join(temporary_directory, "data", "parametres.json"))
            plan = api.analyser_sources([
                {"kind": "folder", "path": dossier}, {"kind": "manual", "path": manuel},
            ])
            destination = os.path.join(temporary_directory, "data", "exemplaires")

            resultat = api._construire_exemplaire(plan, destination=destination)

            self.assertTrue(resultat["succes"])
            exemplaire = resultat["dossier_exemplaire"]
            with open(os.path.join(exemplaire, "data", "Jeu", "jeu.exe"), "rb") as fichier:
                self.assertEqual(fichier.read(), b"jeu")
            with open(os.path.join(exemplaire, "data", "Documentation", "manual.pdf"), "rb") as fichier:
                self.assertEqual(fichier.read(), b"manuel")
            with open(os.path.join(exemplaire, "SOURCES.json"), encoding="utf-8") as fichier:
                provenance = json.load(fichier)
            self.assertEqual(len(provenance["sources"]), 2)
            self.assertEqual({item["source_id"] for item in provenance["components"]}, {
                item["id"] for item in plan["sources"]
            })
            self.assertTrue(os.path.isfile(os.path.join(exemplaire, "metadata", "states.json")))
            self.assertTrue(os.path.isfile(os.path.join(exemplaire, "metadata", "journal.json")))
            self.assertEqual(resultat["audit_post_publication"]["statut"], "sain")
            collection = api.collection_mgr.charger_collection()
            self.assertEqual(len(collection), 1)
            self.assertEqual(len(api._gestionnaire_versions().lister(collection[0]["id"])), 1)
            etat = charger_etats_exemplaire(exemplaire)[0]
            self.assertEqual(etat["metadata"]["source_count"], 2)
            self.assertEqual(etat["metadata"]["component_count"], 2)
            self.assertEqual(len(etat["tracked_files"]), 2)
            evenement = lire_evenements(exemplaire)[0]
            self.assertEqual(evenement.metadata["source_count"], 2)
            self.assertEqual(evenement.metadata["component_count"], 2)

    def test_multisource_two_folders_copy_both_payloads(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            dossier_a = os.path.join(temporary_directory, "installation-a")
            dossier_b = os.path.join(temporary_directory, "installation-b")
            os.makedirs(dossier_a)
            os.makedirs(dossier_b)
            with open(os.path.join(dossier_a, "jeu-a.exe"), "wb") as fichier:
                fichier.write(b"a")
            with open(os.path.join(dossier_b, "jeu-b.exe"), "wb") as fichier:
                fichier.write(b"b")
            plan = Api().analyser_sources([
                {"kind": "folder", "path": dossier_a},
                {"kind": "folder", "path": dossier_b},
            ])
            plan_canonique = CompositionPlan.from_legacy(plan)

            succes, exemplaire = construire_bag(
                "", plan_canonique, destination_racine=os.path.join(temporary_directory, "bags"), nom_custom="Deux dossiers"
            )

            self.assertTrue(succes)
            self.assertTrue(os.path.isfile(os.path.join(exemplaire, "data", "Jeu", "jeu-a.exe")))
            self.assertTrue(os.path.isfile(os.path.join(exemplaire, "data", "Jeu", "jeu-b.exe")))

    def test_multisource_folder_installer_and_manual_build_one_valid_bag(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            dossier = os.path.join(temporary_directory, "Postal")
            os.makedirs(dossier)
            with open(os.path.join(dossier, "postal.exe"), "wb") as fichier:
                fichier.write(b"postal")
            installateur = os.path.join(temporary_directory, "setup_postal.exe")
            manuel = os.path.join(temporary_directory, "manual.pdf")
            with open(installateur, "wb") as fichier:
                fichier.write(b"setup")
            with open(manuel, "wb") as fichier:
                fichier.write(b"manuel")
            detection_gog = {
                "name": "Postal installer", "source_type": "probable_gog_installer",
                "plateforme": "gog", "product_id": "1207658691", "confiance": "moyenne",
                "detected_by": "pe_version_info", "evidence": ["ProductName=Postal"],
            }
            api = Api()
            api.collection_mgr = CollectionManager(os.path.join(temporary_directory, "data", "collection.json"))
            api.parametres_mgr = ParametresManager(os.path.join(temporary_directory, "data", "parametres.json"))
            with patch("main.inspecter_installateur", return_value=detection_gog):
                plan = api.analyser_sources([
                    {"kind": "folder", "path": dossier},
                    {"kind": "installer", "path": installateur},
                    {"kind": "manual", "path": manuel},
                ])

            resultat = api._construire_exemplaire(
                plan, destination=os.path.join(temporary_directory, "data", "exemplaires")
            )

            self.assertTrue(resultat["succes"])
            exemplaire = resultat["dossier_exemplaire"]
            for relatif in (
                "data/Jeu/postal.exe",
                "data/Jeu/setup_postal.exe",
                "data/Documentation/manual.pdf",
            ):
                self.assertTrue(os.path.isfile(os.path.join(exemplaire, relatif)), relatif)
            with open(os.path.join(exemplaire, "SOURCES.json"), encoding="utf-8") as fichier:
                sources = json.load(fichier)
            self.assertEqual(len(sources["sources"]), 3)
            installateur_final = next(item for item in sources["sources"] if item["id"].startswith("source_installer_"))
            self.assertEqual(installateur_final["platform"], "gog")
            self.assertEqual(installateur_final["product_id"], "1207658691")
            self.assertEqual(installateur_final["confidence"], "moyenne")
            self.assertEqual(installateur_final["detected_by"], "pe_version_info")
            self.assertEqual(installateur_final["evidence"], ["ProductName=Postal"])
            composant_installateur = next(item for item in sources["components"] if item["name"] == "setup_postal.exe")
            self.assertEqual(composant_installateur["source_id"], installateur_final["id"])
            self.assertEqual(composant_installateur["product_id"], "1207658691")
            with open(os.path.join(exemplaire, "PASSEPORT.md"), encoding="utf-8") as fichier:
                passeport = fichier.read()
            self.assertIn("Sources : 3", passeport)
            self.assertIn("### Postal installer", passeport)
            self.assertIn("Identifiant produit : 1207658691", passeport)
            self.assertEqual(auditer_exemplaire({"dossier_exemplaire": exemplaire})["statut"], "sain")
            collection = api.collection_mgr.charger_collection()
            self.assertEqual(len(collection), 1)
            self.assertEqual(len(api._gestionnaire_versions().lister(collection[0]["id"])), 1)

    def test_multisource_collision_uses_distinct_deterministic_destinations(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            dossier = os.path.join(temporary_directory, "installation")
            os.makedirs(dossier)
            with open(os.path.join(dossier, "manual.pdf"), "wb") as fichier:
                fichier.write(b"installe")
            manuel = os.path.join(temporary_directory, "manual.pdf")
            with open(manuel, "wb") as fichier:
                fichier.write(b"separe")
            plan = Api().analyser_sources([{"kind": "folder", "path": dossier}, {"kind": "manual", "path": manuel}])
            succes, exemplaire = construire_bag(dossier, plan, destination_racine=os.path.join(temporary_directory, "bags"), nom_custom="Deux manuels")
            self.assertTrue(succes)
            copies = []
            for racine, _, fichiers in os.walk(os.path.join(exemplaire, "data")):
                for nom in fichiers:
                    if nom == "manual.pdf":
                        copies.append(os.path.join(racine, nom))
            self.assertEqual(len(copies), 2)
            contenus = set()
            for chemin in copies:
                with open(chemin, "rb") as fichier:
                    contenus.add(fichier.read())
            self.assertEqual(contenus, {b"installe", b"separe"})

    def test_multisource_real_collision_and_identical_duplication_are_refused_before_staging(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            dossier = os.path.join(temporary_directory, "installation")
            os.makedirs(os.path.join(dossier, "a"))
            os.makedirs(os.path.join(dossier, "b"))
            with open(os.path.join(dossier, "a", "foo.dll"), "wb") as fichier:
                fichier.write(b"a")
            with open(os.path.join(dossier, "b", "foo.dll"), "wb") as fichier:
                fichier.write(b"b")
            plan = Api().analyser_sources([{"kind": "folder", "path": dossier}])
            composants = [item for item in plan["composants"] if item["nom"].endswith("foo.dll")]
            self.assertEqual(len(composants), 2)
            destination = os.path.join(temporary_directory, "bags")
            with self.assertRaisesRegex(ValueError, "Collision de destination"):
                construire_bag(dossier, plan, destination_racine=destination, nom_custom="Collision")
            self.assertFalse(any(".staging-" in nom for nom in os.listdir(destination)))

            with open(os.path.join(dossier, "b", "foo.dll"), "wb") as fichier:
                fichier.write(b"a")
            plan = Api().analyser_sources([{"kind": "folder", "path": dossier}])
            with self.assertRaisesRegex(ValueError, "Duplication de contenu"):
                construire_bag(dossier, plan, destination_racine=destination, nom_custom="Duplication")
            self.assertFalse(any(".staging-" in nom for nom in os.listdir(destination)))

    def test_multisource_refuses_missing_or_escaping_source_before_staging(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            dossier = os.path.join(temporary_directory, "installation")
            os.makedirs(dossier)
            with open(os.path.join(dossier, "jeu.exe"), "wb") as fichier:
                fichier.write(b"jeu")
            plan = Api().analyser_sources([{"kind": "folder", "path": dossier}])
            # Une source explicite convertit ce plan en contrat multi-source.
            plan["sources"].append({"id": "manuel", "name": "manuel", "type": "manual_file", "path": os.path.join(temporary_directory, "absent.pdf")})
            plan["composants"].append({"id": "manuel", "nom": "absent.pdf", "chemin": "absent.pdf", "type": "documentaire", "source_id": "manuel"})
            destination = os.path.join(temporary_directory, "bags")
            with self.assertRaises(FileNotFoundError):
                construire_bag(dossier, plan, destination_racine=destination, nom_custom="Erreur")
            self.assertFalse(any(".staging-" in nom for nom in os.listdir(destination)))

            plan["sources"][-1]["path"] = os.path.join(temporary_directory, "manuel.pdf")
            with open(plan["sources"][-1]["path"], "wb") as fichier:
                fichier.write(b"manuel")
            plan["composants"][-1]["chemin"] = "../hors.pdf"
            with self.assertRaises(ValueError):
                construire_bag(dossier, plan, destination_racine=destination, nom_custom="Erreur")
            self.assertFalse(any(".staging-" in nom for nom in os.listdir(destination)))

    def test_multisource_refuses_component_or_source_changed_after_analysis(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            dossier = os.path.join(temporary_directory, "installation")
            os.makedirs(dossier)
            executable = os.path.join(dossier, "jeu.exe")
            with open(executable, "wb") as fichier:
                fichier.write(b"jeu")
            manuel = os.path.join(temporary_directory, "manual.pdf")
            with open(manuel, "wb") as fichier:
                fichier.write(b"manuel")
            plan = Api().analyser_sources([
                {"kind": "folder", "path": dossier}, {"kind": "manual", "path": manuel},
            ])
            destination = os.path.join(temporary_directory, "bags")

            os.unlink(manuel)
            with self.assertRaises(FileNotFoundError):
                construire_bag("", plan, destination_racine=destination, nom_custom="Source supprimée")
            self.assertFalse(any(".staging-" in nom for nom in os.listdir(destination)))

            with open(manuel, "wb") as fichier:
                fichier.write(b"manuel modifie")
            with self.assertRaisesRegex(RuntimeError, "taille du fichier a changé"):
                construire_bag("", plan, destination_racine=destination, nom_custom="Source modifiée")
            self.assertFalse(any(".staging-" in nom for nom in os.listdir(destination)))

    def test_source_mtime_keeps_exact_value_through_javascript_contract(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            dossier = os.path.join(temporary_directory, "installation")
            os.makedirs(dossier)
            archive = os.path.join(dossier, "postal_series_avatars.zip")
            with zipfile.ZipFile(archive, "w") as fichier_zip:
                fichier_zip.writestr("avatar.png", b"image")
            horodatage = 1_700_000_000_123_456_789
            os.utime(archive, ns=(horodatage, horodatage))
            mtime_reel = os.stat(archive).st_mtime_ns

            plan = Api().analyser_sources([{"kind": "folder", "path": dossier}])
            composant = next(
                item for item in plan["composants"]
                if item["nom"] == "postal_series_avatars.zip"
            )
            plan_apres_interface = json.loads(json.dumps(plan))
            destination = os.path.join(temporary_directory, "bags")

            self.assertEqual(composant["source_mtime_ns"], str(mtime_reel))
            self.assertIsInstance(composant["source_mtime_ns"], str)
            self.assertGreater(mtime_reel, 2 ** 53)
            succes, exemplaire = construire_bag(
                "", plan_apres_interface,
                destination_racine=destination,
                nom_custom="Postal",
            )
            self.assertTrue(succes)
            self.assertTrue(os.path.isdir(exemplaire))

    def test_multisource_refuses_missing_component_and_escaping_symlink(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            dossier_a = os.path.join(temporary_directory, "a")
            dossier_b = os.path.join(temporary_directory, "b")
            os.makedirs(dossier_a)
            os.makedirs(dossier_b)
            with open(os.path.join(dossier_a, "a.exe"), "wb") as fichier:
                fichier.write(b"a")
            with open(os.path.join(dossier_b, "b.exe"), "wb") as fichier:
                fichier.write(b"b")
            plan = Api().analyser_sources([
                {"kind": "folder", "path": dossier_a}, {"kind": "folder", "path": dossier_b},
            ])
            destination = os.path.join(temporary_directory, "bags")
            plan["composants"][0]["chemin"] = "absent.exe"
            with self.assertRaisesRegex(FileNotFoundError, "Composant introuvable"):
                construire_bag("", plan, destination_racine=destination, nom_custom="Absent")
            self.assertFalse(any(".staging-" in nom for nom in os.listdir(destination)))

            exterieur = os.path.join(temporary_directory, "secret.exe")
            with open(exterieur, "wb") as fichier:
                fichier.write(b"secret")
            lien = os.path.join(dossier_a, "lien.exe")
            try:
                os.symlink(exterieur, lien)
            except (OSError, NotImplementedError):
                self.skipTest("Liens symboliques indisponibles sur cette plateforme")
            plan = Api().analyser_sources([
                {"kind": "folder", "path": dossier_a}, {"kind": "folder", "path": dossier_b},
            ])
            with self.assertRaisesRegex(ValueError, "hors du dossier source"):
                construire_bag("", plan, destination_racine=destination, nom_custom="Lien")
            self.assertFalse(any(".staging-" in nom for nom in os.listdir(destination)))

    def test_multisource_copy_interruption_publishes_nothing(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            dossier = os.path.join(temporary_directory, "installation")
            os.makedirs(dossier)
            with open(os.path.join(dossier, "jeu.exe"), "wb") as fichier:
                fichier.write(b"jeu")
            manuel = os.path.join(temporary_directory, "manual.pdf")
            with open(manuel, "wb") as fichier:
                fichier.write(b"manuel")
            plan = Api().analyser_sources([
                {"kind": "folder", "path": dossier}, {"kind": "manual", "path": manuel},
            ])
            destination = os.path.join(temporary_directory, "bags")
            with patch("detenir_core.constructeur.shutil.copy2", side_effect=OSError("copie interrompue")):
                with self.assertRaisesRegex(RuntimeError, "copie interrompue"):
                    construire_bag("", plan, destination_racine=destination, nom_custom="Interrompu")
            self.assertFalse(os.path.exists(os.path.join(destination, "Interrompu")))
            self.assertFalse(any(".staging-" in nom for nom in os.listdir(destination)))

    def test_single_source_composition_keeps_the_existing_build_path(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            dossier = os.path.join(temporary_directory, "installation")
            os.makedirs(dossier)
            with open(os.path.join(dossier, "jeu.exe"), "wb") as fichier:
                fichier.write(b"jeu")
            api = Api()
            api.collection_mgr = CollectionManager(os.path.join(temporary_directory, "data", "collection.json"))
            api.parametres_mgr = ParametresManager(os.path.join(temporary_directory, "data", "parametres.json"))
            plan = api.analyser_sources([{"kind": "folder", "path": dossier}])

            resultat = api._construire_exemplaire(
                plan, destination=os.path.join(temporary_directory, "data", "exemplaires")
            )

            self.assertTrue(resultat["succes"])
            self.assertTrue(os.path.isfile(os.path.join(resultat["dossier_exemplaire"], "PASSEPORT.md")))

    def test_initial_construction_documents_selected_metadata_without_cached_cover(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            dossier = os.path.join(temporary_directory, "installation")
            os.makedirs(dossier)
            with open(os.path.join(dossier, "postal.exe"), "wb") as fichier:
                fichier.write(b"postal")
            api = Api()
            api.collection_mgr = CollectionManager(os.path.join(temporary_directory, "data", "collection.json"))
            api.parametres_mgr = ParametresManager(os.path.join(temporary_directory, "data", "parametres.json"))
            plan = api.analyser_sources([{"kind": "folder", "path": dossier}])
            plan["metadata_ui"] = {
                "fields": {"publisher": "Running With Scissors", "release_date": "1997-11-14"},
                "provenance": {
                    "publisher": {
                        "provider": "steam", "confidence": "high", "external_id": "232770",
                        "source_url": "https://store.steampowered.com/app/232770/",
                        "retrieved_at": "2026-08-24T12:00:00+00:00",
                    },
                },
                "artwork": {"cache_file": "cover.jpg"},
                "cover_data_url": "data:image/jpeg;base64,cover-cache",
            }

            resultat = api._construire_exemplaire(
                plan, destination=os.path.join(temporary_directory, "data", "exemplaires")
            )

            self.assertTrue(resultat["succes"])
            with open(os.path.join(resultat["dossier_exemplaire"], "PASSEPORT.md"), encoding="utf-8") as fichier:
                passeport = fichier.read()
            self.assertIn("## Métadonnées descriptives choisies", passeport)
            self.assertIn("Valeur : Running With Scissors", passeport)
            self.assertIn("Provider : Steam Store", passeport)
            self.assertNotIn("cover.jpg", passeport)
            self.assertNotIn("data:image", passeport)

    def test_multisource_ui_contract_keeps_legacy_dossier_and_exposes_source_actions(self):
        interface = lire_interface_statique()
        self.assertIn("function sourcesDuBrouillon", interface)
        self.assertIn("draft.dossier", interface)
        self.assertIn('data-add-source="folder"', interface)
        self.assertIn('data-add-source="installer"', interface)
        self.assertIn('data-add-source="manual"', interface)
        self.assertIn("demarrer_analyse_sources", interface)
        self.assertIn("Ambiguïtés à examiner", interface)

    def test_gog_base_game_and_dlc_are_documented_separately(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            with open(
                os.path.join(temporary_directory, "goggame-100.info"),
                "w",
                encoding="utf-8",
            ) as file:
                json.dump({
                    "gameId": "100",
                    "rootGameId": "100",
                    "name": "Jeu GOG",
                    "version": "1.2",
                }, file)
            with open(
                os.path.join(temporary_directory, "goggame-101.info"),
                "w",
                encoding="utf-8",
            ) as file:
                json.dump({
                    "gameId": "101",
                    "rootGameId": "100",
                    "name": "Extension",
                }, file)

            sources = detecter_sources(
                temporary_directory,
                ["goggame-100.info", "goggame-101.info"],
                repertoires_manifestes_epic=[],
            )

            self.assertEqual([source["identifiant"] for source in sources], ["100", "101"])
            self.assertEqual(
                sources[0]["donnees_locales"]["metadonnees"]["type_produit"], "jeu"
            )
            self.assertEqual(
                sources[1]["donnees_locales"]["metadonnees"]["type_produit"], "dlc"
            )

            plan = analyser(temporary_directory)
            self.assertEqual(plan["oeuvre"]["titre"], "Jeu GOG")

    def test_epic_external_manifest_must_match_install_location(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            dossier_jeu = os.path.join(temporary_directory, "Epic Games", "MonJeu")
            manifestes = os.path.join(temporary_directory, "Manifests")
            os.makedirs(dossier_jeu)
            os.makedirs(manifestes)
            with open(
                os.path.join(manifestes, "mon-jeu.item"), "w", encoding="utf-8"
            ) as file:
                json.dump({
                    "CatalogItemId": "catalogue-123",
                    "AppName": "MonJeu",
                    "DisplayName": "Mon jeu Epic",
                    "AppVersion": "2.0",
                    "InstallLocation": dossier_jeu,
                    "LaunchExecutable": "MonJeu.exe",
                }, file)
            with open(
                os.path.join(manifestes, "autre.item"), "w", encoding="utf-8"
            ) as file:
                json.dump({
                    "CatalogItemId": "autre-456",
                    "InstallLocation": os.path.join(temporary_directory, "AutreJeu"),
                }, file)

            sources = detecter_sources(
                dossier_jeu,
                [],
                repertoires_manifestes_epic=[manifestes],
            )

            self.assertEqual(len(sources), 1)
            self.assertEqual(sources[0]["identifiant"], "catalogue-123")
            self.assertEqual(
                sources[0]["donnees_locales"]["metadonnees"]["titre"],
                "Mon jeu Epic",
            )
            self.assertEqual(sources[0]["confiance"], "élevée")

    def test_epic_manifest_enriches_plan_and_is_preserved_in_bag(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            dossier_jeu = os.path.join(temporary_directory, "Epic Games", "MonJeu")
            program_data = os.path.join(temporary_directory, "ProgramData")
            manifestes = os.path.join(
                program_data, "Epic", "EpicGamesLauncher", "Data", "Manifests"
            )
            destination = os.path.join(temporary_directory, "data", "exemplaires")
            os.makedirs(dossier_jeu)
            os.makedirs(manifestes)
            with open(os.path.join(dossier_jeu, "MonJeu.exe"), "wb") as file:
                file.write(b"jeu")
            with open(
                os.path.join(manifestes, "mon-jeu.item"), "w", encoding="utf-8"
            ) as file:
                json.dump({
                    "CatalogItemId": "catalogue-123",
                    "DisplayName": "Mon jeu Epic",
                    "InstallLocation": dossier_jeu,
                    "AppVersion": "2.0",
                }, file)

            with patch.dict(os.environ, {"PROGRAMDATA": program_data}):
                plan = analyser(dossier_jeu)
            self.assertEqual(plan["oeuvre"]["titre"], "Mon jeu Epic")
            self.assertIn("Epic Games Store", plan["source"])

            succes, exemplaire = construire_bag(
                dossier_jeu,
                plan,
                destination_racine=destination,
                nom_custom="Mon jeu Epic",
            )
            self.assertTrue(succes)
            with open(os.path.join(exemplaire, "SOURCES.json"), encoding="utf-8") as file:
                sources = json.load(file)["sources"]
            self.assertEqual(
                sources[0]["donnees_locales"]["manifeste_brut"]["AppVersion"],
                "2.0",
            )
            self.assertEqual(
                len(sources[0]["donnees_locales"]["empreinte_sha256"]),
                64,
            )

    def test_source_cache_is_atomic_and_corruption_is_not_used(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            cache = CacheSources(temporary_directory)
            saved = cache.ecrire("steam", "620", {"source": "test"})
            self.assertEqual(saved["contenu"]["source"], "test")
            self.assertEqual(cache.lire("steam", "620")["contenu"]["source"], "test")
            cache.ecrire("epic", "Catalog_Item-123", {"source": "test Epic"})
            self.assertEqual(
                cache.lire("epic", "Catalog_Item-123")["contenu"]["source"],
                "test Epic",
            )

            with open(cache.chemin("steam", "620"), "w", encoding="utf-8") as file:
                file.write("{corrompu")
            self.assertIsNone(cache.lire("steam", "620"))

    def test_enrichment_uses_cache_and_preserves_it_on_network_failure(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            cache = CacheSources(temporary_directory)
            cached = {"source": "Steam Store API", "metadonnees": {"titre": "Portal 2"}}
            cache.ecrire("steam", "620", cached)

            resultat = enrichir_source("steam", "620", cache=cache)
            self.assertTrue(resultat["succes"])
            self.assertTrue(resultat["depuis_cache"])
            self.assertEqual(resultat["enrichissement"]["metadonnees"]["titre"], "Portal 2")

            with patch(
                "detenir_core.sources.service.recuperer_steam",
                side_effect=RuntimeError("hors ligne"),
            ):
                resultat = enrichir_source("steam", "620", cache=cache, forcer=True)
            self.assertTrue(resultat["succes"])
            self.assertTrue(resultat["depuis_cache"])
            self.assertEqual(resultat["avertissement"], "hors ligne")

    def test_source_provenance_is_written_inside_bag(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            source = os.path.join(temporary_directory, "jeu")
            destination = os.path.join(temporary_directory, "exemplaires")
            os.makedirs(source)
            with open(os.path.join(source, "jeu.exe"), "wb") as file:
                file.write(b"jeu")
            plan = analyser(source)
            plan["sources_donnees"] = [{
                "plateforme": "steam",
                "identifiant": "620",
                "methode": "test",
                "preuve": "steam_appid.txt",
                "confiance": "élevée",
                "enrichissement": {
                    "source": "Steam Store API",
                    "collecte_le": "2026-07-29T12:00:00+00:00",
                    "metadonnees": {"titre": "Portal 2"},
                },
            }]

            succes, exemplaire = construire_bag(
                source, plan, destination_racine=destination, nom_custom="Jeu"
            )

            self.assertTrue(succes)
            with open(os.path.join(exemplaire, "SOURCES.json"), encoding="utf-8") as file:
                sources = json.load(file)
            self.assertEqual(sources["sources"][0]["identifiant"], "620")
            with open(os.path.join(exemplaire, "PASSEPORT.md"), encoding="utf-8") as file:
                self.assertIn("## Sources de données", file.read())
            import bagit
            self.assertTrue(bagit.Bag(exemplaire).is_valid())

    def test_failed_rebuild_preserves_existing_exemplaire(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            source = os.path.join(temporary_directory, "mon-jeu")
            destination = os.path.join(temporary_directory, "exemplaires")
            os.makedirs(source)
            with open(os.path.join(source, "jeu.exe"), "wb") as file:
                file.write(b"version-originale")

            plan = analyser(source)
            succes, exemplaire = construire_bag(source, plan, destination_racine=destination, nom_custom="Mon jeu")
            self.assertTrue(succes)
            payload = os.path.join(exemplaire, "data", "Jeu", "jeu.exe")
            with open(payload, "rb") as file:
                self.assertEqual(file.read(), b"version-originale")
            self.assertTrue(os.path.isfile(os.path.join(exemplaire, "PASSEPORT.md")))
            self.assertTrue(os.path.isfile(os.path.join(exemplaire, "JOURNAL.md")))
            self.assertTrue(all(resultat["ok"] for resultat in valider(exemplaire, plan["composants"])))

            plan_invalide = dict(plan)
            plan_invalide["composants"] = plan["composants"] + [{
                "nom": "inexistant.exe",
                "chemin": "inexistant.exe",
                "type": "fondamental",
                "provenance": "test",
                "obligatoire": True,
                "checked": True,
            }]
            with self.assertRaises(RuntimeError):
                construire_bag(source, plan_invalide, destination_racine=destination, nom_custom="Mon jeu")

            with open(payload, "rb") as file:
                self.assertEqual(file.read(), b"version-originale")
            self.assertFalse(any(".staging-" in name for name in os.listdir(destination)))

    def test_collection_hides_orphan_but_keeps_its_history(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            filepath = os.path.join(temporary_directory, "collection.json")
            manager = CollectionManager(filepath)
            orphan = {"id": "orphan", "titre": "Jeu archivé", "dossier_exemplaire": "/absent"}

            self.assertTrue(manager.sauvegarder_collection([orphan]))
            self.assertEqual(manager.charger_collection_verifiee(), [])
            self.assertEqual(manager.charger_collection(), [orphan])

    def test_orphan_can_be_restored_or_its_history_deleted(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            filepath = os.path.join(temporary_directory, "data", "collection.json")
            manager = CollectionManager(filepath)
            exemplaire = self._creer_bag_a_auditer(temporary_directory)
            restored_path = exemplaire["dossier_exemplaire"]
            nom = os.path.basename(restored_path)
            orphan = {"id": "orphan", "titre": "Jeu archivé", "dossier_exemplaire": os.path.join("/support-indisponible", nom)}
            manager.sauvegarder_collection([orphan])

            self.assertEqual(manager.lister_orphelins(), [orphan])
            resultat = manager.restaurer_orphelin("orphan", restored_path)
            self.assertTrue(resultat["succes"], resultat)
            self.assertEqual(manager.charger_collection_verifiee()[0]["id"], "orphan")

            import shutil
            shutil.rmtree(restored_path)
            self.assertTrue(manager.supprimer_historique_orphelin("orphan"))
            self.assertEqual(manager.charger_collection(), [])

    def test_orphan_reassociation_refuses_unrelated_or_invalid_folder(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            data = os.path.join(temporary_directory, "data")
            manager = CollectionManager(os.path.join(data, "collection.json"))
            manager.sauvegarder_collection([{
                "id": "orphan", "titre": "Jeu archivé",
                "dossier_exemplaire": "/support-indisponible/jeu-attendu",
            }])
            unrelated = os.path.join(data, "exemplaires", "autre-jeu")
            os.makedirs(unrelated)
            resultat = manager.restaurer_orphelin("orphan", unrelated)
            self.assertFalse(resultat["succes"])
            self.assertIn("BagIt", resultat["erreur"])

    def test_corrupt_collection_is_never_silently_replaced(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            filepath = os.path.join(temporary_directory, "collection.json")
            with open(filepath, "w", encoding="utf-8") as file:
                file.write("{invalide")
            manager = CollectionManager(filepath)

            with self.assertRaises(RuntimeError):
                manager.ajouter_oeuvre({"oeuvre": {"titre": "Nouveau"}}, "/tmp/nouveau")
            with open(filepath, encoding="utf-8") as file:
                self.assertEqual(file.read(), "{invalide")

    def test_collection_atomic_write_keeps_previous_index_if_replace_fails(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            filepath = os.path.join(temporary_directory, "collection.json")
            manager = CollectionManager(filepath)
            original = [{"id": "avant", "titre": "Avant"}]
            self.assertTrue(manager.sauvegarder_collection(original))

            with patch("detenir_core.collection.os.replace", side_effect=OSError("disque indisponible")):
                self.assertFalse(manager.sauvegarder_collection([{"id": "apres", "titre": "Après"}]))

            self.assertEqual(manager.charger_collection(), original)
            self.assertFalse(any(name.startswith(".collection-") for name in os.listdir(temporary_directory)))

    def test_component_cannot_escape_source_directory(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            source = os.path.join(temporary_directory, "source")
            output = os.path.join(temporary_directory, "output")
            os.makedirs(source)

            with self.assertRaises(ValueError):
                copier_ou_extraire_composant(source, {
                    "nom": "../secret.txt",
                    "chemin": "../secret.txt",
                    "type": "officiel",
                }, output)

    def test_zip_extraction_preserves_tree_and_ignores_unsafe_members(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            source = os.path.join(temporary_directory, "source")
            output = os.path.join(temporary_directory, "output")
            os.makedirs(source)
            archive_path = os.path.join(source, "bonus.zip")
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("art/cover.png", b"cover")
                archive.writestr("docs/readme.txt", b"readme")
                archive.writestr("../hors-dossier.txt", b"unsafe")

            copier_ou_extraire_composant(source, {
                "nom": "bonus.zip",
                "chemin": "bonus.zip",
                "type": "media",
            }, output)

            self.assertTrue(os.path.isfile(os.path.join(output, "media", "art", "cover.png")))
            self.assertTrue(os.path.isfile(os.path.join(output, "media", "docs", "readme.txt")))
            self.assertFalse(os.path.exists(os.path.join(temporary_directory, "hors-dossier.txt")))

    def test_replacement_keeps_one_valid_collection_entry(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            source = os.path.join(temporary_directory, "jeu")
            destination = os.path.join(temporary_directory, "exemplaires")
            os.makedirs(source)
            executable = os.path.join(source, "jeu.exe")
            with open(executable, "wb") as file:
                file.write(b"premiere-version")

            api = Api()
            api.collection_mgr = CollectionManager(os.path.join(temporary_directory, "collection.json"))
            plan = analyser(source)
            premier = api.construire_exemplaire(plan, destination=destination)
            self.assertTrue(premier["succes"])
            original = api.collection_mgr.charger_collection()[0]

            with open(executable, "wb") as file:
                file.write(b"seconde-version")
            remplace = api.remplacer_exemplaire(original["id"], plan, destination=destination)

            self.assertTrue(remplace["succes"])
            self.assertEqual(len(api.collection_mgr.charger_collection()), 1)
            payload = os.path.join(remplace["dossier_exemplaire"], "data", "Jeu", "jeu.exe")
            with open(payload, "rb") as file:
                self.assertEqual(file.read(), b"seconde-version")

    def test_collection_write_failure_restores_previous_bag(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            source = os.path.join(temporary_directory, "jeu")
            destination = os.path.join(temporary_directory, "exemplaires")
            collection_path = os.path.join(temporary_directory, "collection.json")
            os.makedirs(source)
            executable = os.path.join(source, "jeu.exe")
            with open(executable, "wb") as file:
                file.write(b"version-stable")

            api = Api()
            api.collection_mgr = CollectionManager(collection_path)
            plan = analyser(source)
            initial = api.construire_exemplaire(plan, destination=destination)
            self.assertTrue(initial["succes"])
            original = api.collection_mgr.charger_collection()[0]
            self.assertEqual(api.get_resume_versions()[original["id"]]["nombre"], 1)

            with open(executable, "wb") as file:
                file.write(b"version-a-annuler")
            plan["id"] = original["id"]
            api.collection_mgr = FailingSaveCollectionManager(collection_path)
            resultat = api.construire_exemplaire(plan, destination=destination)

            self.assertFalse(resultat["succes"])
            payload = os.path.join(initial["dossier_exemplaire"], "data", "Jeu", "jeu.exe")
            with open(payload, "rb") as file:
                self.assertEqual(file.read(), b"version-stable")

    def test_new_entries_receive_distinct_identifiers(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            manager = CollectionManager(os.path.join(temporary_directory, "collection.json"))
            config = {"oeuvre": {"titre": "Même titre"}, "composants": []}
            first = manager.ajouter_oeuvre(config, "/tmp/one")
            second = manager.ajouter_oeuvre(config, "/tmp/two")

            self.assertNotEqual(first["id"], second["id"])
            self.assertEqual(first["schema_version"], SCHEMA_VERSION)
            self.assertEqual(len(manager.charger_collection()), 2)

    def test_collection_preserves_local_source_metadata(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            collection_path = os.path.join(temporary_directory, "collection.json")
            manager = CollectionManager(collection_path)
            source = {
                "plateforme": "gog",
                "identifiant": "1716751705",
                "methode": "manifeste GOG local",
                "preuve": "goggame-1716751705.info",
                "confiance": "élevée",
                "donnees_locales": {
                    "empreinte_sha256": "a" * 64,
                    "metadonnees": {"titre": "TUNIC", "version": 1},
                },
                "enrichissement": None,
            }
            entree = manager.ajouter_oeuvre({
                "oeuvre": {
                    "titre": "TUNIC",
                    "developpeur": "Inconnu",
                    "version": 1,
                    "langues": ["en-US"],
                },
                "sources_donnees": [source],
                "composants": [],
            })

            self.assertEqual(entree["version"], 1)
            self.assertEqual(entree["langues"], ["en-US"])
            self.assertEqual(
                entree["sources_donnees"][0]["identifiant"],
                "1716751705",
            )
            self.assertEqual(
                manager.charger_collection()[0]["sources_donnees"][0][
                    "donnees_locales"
                ]["metadonnees"]["titre"],
                "TUNIC",
            )

    def test_deletion_updates_collection_only_after_safe_disk_removal(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            filepath = os.path.join(temporary_directory, "data", "collection.json")
            exemplaire = os.path.join(temporary_directory, "data", "exemplaires", "jeu")
            os.makedirs(exemplaire)
            manager = CollectionManager(filepath)
            entry = manager.ajouter_oeuvre({"oeuvre": {"titre": "Jeu"}}, exemplaire)

            self.assertTrue(manager.supprimer_exemplaire(entry["id"]))
            self.assertFalse(os.path.exists(exemplaire))
            self.assertEqual(manager.charger_collection(), [])

    def test_parametres_are_normalized_and_persisted(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            manager = ParametresManager(os.path.join(temporary_directory, "parametres.json"))
            self.assertEqual(manager.get_parametres(), PARAMETRES_PAR_DEFAUT)
            saved = manager.sauvegarder_parametres({
                "theme": "sombre",
                "comportement_drm": "documenter_alerter",
                "support_materialisation": "Disque externe",
                "validation": {"integrite": False},
            })
            self.assertEqual(saved["theme"], "sombre")
            self.assertFalse(saved["validation"]["integrite"])
            self.assertTrue(saved["validation"]["coherence"])
            self.assertEqual(saved["mode_versions"], "deduplique")
            self.assertEqual(manager.get_parametres(), saved)

    def test_disabled_validation_criterion_does_not_block_preparation(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            source = os.path.join(temporary_directory, "jeu")
            destination = os.path.join(temporary_directory, "exemplaires")
            os.makedirs(source)
            with open(os.path.join(source, "jeu.exe"), "wb") as file:
                file.write(b"jeu")
            plan = analyser(source)
            plan["composants"][0].pop("provenance")
            transaction = construire_bag(
                source,
                plan,
                destination_racine=destination,
                nom_custom="Jeu",
                publier=False,
                criteres_actifs={"provenance": False},
            )
            self.assertFalse(next(item for item in transaction.validation if item["nom"] == "Provenance")["ok"])
            transaction.annuler()

    def test_progress_callbacks_report_real_analysis_and_build_steps(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            source = os.path.join(temporary_directory, "jeu")
            destination = os.path.join(temporary_directory, "exemplaires")
            os.makedirs(source)
            with open(os.path.join(source, "jeu.exe"), "wb") as file:
                file.write(b"jeu")
            steps = []
            plan = analyser(source, progress_callback=lambda *step: steps.append(step))
            self.assertEqual([step[0] for step in steps], ["Scan du dossier…", "Classification des fichiers…"])
            construire_bag(source, plan, destination_racine=destination, progress_callback=lambda *step: steps.append(step))
            self.assertIn("Construction du bag BagIt…", [step[0] for step in steps])
            self.assertIn("Vérification de la validation…", [step[0] for step in steps])

    def test_background_analysis_exposes_real_progress_without_ui_callback(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            source = os.path.join(temporary_directory, "jeu")
            os.makedirs(source)
            with open(os.path.join(source, "jeu.exe"), "wb") as file:
                file.write(b"jeu")

            api = Api()
            operation = api.demarrer_analyse(source)
            status = api.get_operation_status(operation["id"])
            for _ in range(50):
                if status["statut"] != "en_cours":
                    break
                time.sleep(0.01)
                status = api.get_operation_status(operation["id"])

            self.assertEqual(status["statut"], "terminee")
            self.assertEqual(status["resultat"]["oeuvre"]["titre"], "Jeu")
            self.assertEqual([log["texte"] for log in status["logs"]], ["Scan du dossier…", "Classification des fichiers…"])

    def test_component_navigation_uses_native_groups_and_client_side_filtering(self):
        interface = lire_interface_statique()

        self.assertIn('function construireGroupesHTML(composants)', interface)
        self.assertIn('<details class="comp-group"', interface)
        self.assertIn('id="f-comp-search"', interface)
        self.assertIn('recherche.oninput = filtrer;', interface)
        self.assertIn('id="btn-comp-include-all"', interface)
        self.assertIn('id="btn-comp-exclude-all"', interface)

    def test_collection_export_and_local_backup_preserve_indexes(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            data_directory = os.path.join(temporary_directory, "data")
            os.makedirs(data_directory)
            manager = CollectionManager(os.path.join(data_directory, "collection.json"))
            collection = [{"id": "ex-1", "titre": "Jeu", "dossier_exemplaire": "/tmp/jeu"}]
            self.assertTrue(manager.sauvegarder_collection(collection))
            with open(os.path.join(data_directory, "parametres.json"), "w", encoding="utf-8") as file:
                json.dump({"theme": "sable"}, file)
            with open(os.path.join(data_directory, "audits.json"), "w", encoding="utf-8") as file:
                json.dump({"audits": {}}, file)

            export = manager.exporter_collection()
            with open(export, encoding="utf-8") as file:
                self.assertEqual(json.load(file), collection)

            sauvegarde = manager.sauvegarder_donnees_locales()
            with zipfile.ZipFile(sauvegarde) as archive:
                self.assertEqual(set(archive.namelist()), {
                    "collection.json", "parametres.json", "audits.json"
                })

    def test_concurrent_constructions_are_serialized_without_losing_collection_entries(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            data_directory = os.path.join(temporary_directory, "data")
            destination = os.path.join(data_directory, "exemplaires")
            source_a = os.path.join(temporary_directory, "source-a")
            source_b = os.path.join(temporary_directory, "source-b")
            for source, executable in ((source_a, "a.exe"), (source_b, "b.exe")):
                os.makedirs(source)
                with open(os.path.join(source, executable), "wb") as fichier:
                    fichier.write(executable.encode("ascii"))

            api = Api()
            api.collection_mgr = CollectionManager(os.path.join(data_directory, "collection.json"))
            plan_a, plan_b = analyser(source_a), analyser(source_b)
            plan_a["oeuvre"]["titre"] = "Jeu A"
            plan_b["oeuvre"]["titre"] = "Jeu B"

            operations = [
                api.demarrer_construction(plan_a, destination=destination),
                api.demarrer_construction(plan_b, destination=destination),
            ]
            statuts = []
            for operation in operations:
                statut = api.get_operation_status(operation["id"])
                for _ in range(300):
                    if statut["statut"] != "en_cours":
                        break
                    time.sleep(0.01)
                    statut = api.get_operation_status(operation["id"])
                statuts.append(statut)

            self.assertTrue(all(statut["statut"] == "terminee" for statut in statuts))
            self.assertTrue(all(statut["resultat"]["succes"] for statut in statuts))
            self.assertEqual(
                {item["titre"] for item in api.collection_mgr.charger_collection()},
                {"Jeu A", "Jeu B"},
            )

    def test_versions_and_approvals_refuse_external_exemplaire_path(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            exemplaire = self._creer_bag_a_auditer(temporary_directory)
            gestionnaire = GestionnaireVersions(os.path.join(temporary_directory, "data"))
            version = gestionnaire.creer(exemplaire, "complete", "Version initiale")
            externe = os.path.join(temporary_directory, "dossier-externe")
            os.makedirs(externe)
            marqueur = os.path.join(externe, "ne-pas-remplacer.txt")
            with open(marqueur, "w", encoding="utf-8") as fichier:
                fichier.write("intact")
            externe_exemplaire = {**exemplaire, "dossier_exemplaire": externe}

            with self.assertRaises(ValueError):
                gestionnaire.restaurer(externe_exemplaire, version["id"])
            with self.assertRaises(ValueError):
                approuver_changements(
                    externe_exemplaire,
                    {"statut": "altere", "modifies": ["data/fondamental/jeu.exe"]},
                    {"data/fondamental/jeu.exe": "mise_a_jour_officielle"},
                    "Tentative externe",
                    gestionnaire,
                    "complete",
                )
            with open(marqueur, encoding="utf-8") as fichier:
                self.assertEqual(fichier.read(), "intact")

    def test_recovery_restores_only_unambiguous_backup_and_preserves_others(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            data_directory = os.path.join(temporary_directory, "data")
            root = os.path.join(data_directory, "exemplaires")
            os.makedirs(root)
            backup = os.path.join(root, ".Jeu.backup-interrompu")
            os.makedirs(backup)
            with open(os.path.join(backup, "preuve.txt"), "w", encoding="utf-8") as fichier:
                fichier.write("copie unique")
            staging = os.path.join(root, ".Autre.staging-interrompu")
            os.makedirs(staging)
            cible = os.path.join(root, "Conflit")
            conflict = os.path.join(root, "Conflit.avant-restauration-interrompu")
            os.makedirs(cible)
            os.makedirs(conflict)

            resultats = CollectionManager(
                os.path.join(data_directory, "collection.json")
            ).recuperer_transactions_abandonnees()

            self.assertTrue(os.path.isdir(os.path.join(root, "Jeu")))
            self.assertFalse(os.path.exists(backup))
            self.assertTrue(os.path.isdir(staging))
            self.assertTrue(os.path.isdir(conflict))
            self.assertTrue(any(item["nature"] == "staging" and item["etat"] == "a_examiner" and item["chemin"] == staging for item in resultats))
            self.assertTrue(any(item["nature"] == "backup_restauration" and item["etat"] == "a_examiner" for item in resultats))

    def test_version_cleanup_keeps_shared_blob_and_removes_unreferenced_blob(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            manager = GestionnaireVersions(temporary_directory)
            shared = "a" * 64
            unique = "b" * 64
            for digest in (shared, unique):
                path = os.path.join(manager.blobs, digest[:2], digest)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "wb") as file:
                    file.write(digest.encode())
            manager._sauvegarder({
                "schema_version": 1,
                "exemplaires": {
                    "retire": [{"id": "v1", "fichiers": {"a": {"sha256": shared}, "b": {"sha256": unique}}}],
                    "garde": [{"id": "v2", "fichiers": {"a": {"sha256": shared}}}],
                },
            })

            resultat = manager.supprimer_exemplaire("retire")

            self.assertTrue(resultat["succes"])
            self.assertTrue(os.path.isfile(os.path.join(manager.blobs, shared[:2], shared)))
            self.assertFalse(os.path.exists(os.path.join(manager.blobs, unique[:2], unique)))
            self.assertNotIn("retire", manager._charger()["exemplaires"])

    def test_interrupted_deletion_is_reported_and_can_be_retried(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            data = os.path.join(temporary_directory, "data")
            manager = CollectionManager(os.path.join(data, "collection.json"))
            dossier = os.path.join(data, "exemplaires", "jeu")
            os.makedirs(dossier)
            manager.sauvegarder_collection([{"id": "jeu", "titre": "Jeu", "dossier_exemplaire": dossier}])
            transaction = manager.preparer_suppression("jeu")

            recuperations = manager.recuperer_transactions_abandonnees()

            reprise = next(item for item in recuperations if item.get("nature") == "suppression")
            self.assertEqual(reprise["etat"], "a_nettoyer")
            self.assertTrue(os.path.isdir(transaction["trash_path"]))
            manager.finaliser_suppression(transaction)
            self.assertFalse(os.path.exists(transaction["trash_path"]))

    def test_legacy_deletion_trace_stays_ambiguous(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            data = os.path.join(temporary_directory, "data")
            trace = os.path.join(data, "exemplaires", "jeu.suppression-ancienne")
            os.makedirs(trace)
            resultats = CollectionManager(os.path.join(data, "collection.json")).recuperer_transactions_abandonnees()
            resultat = next(item for item in resultats if item.get("nature") == "suppression")
            self.assertEqual(resultat["etat"], "a_examiner")
            self.assertTrue(os.path.isdir(trace))

    def test_background_deletion_cleans_versions_audits_and_exemplar_cache(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            data = os.path.join(temporary_directory, "data")
            api = Api(data_root=data, migrate_legacy=False)
            try:
                dossier = os.path.join(data, "exemplaires", "jeu")
                os.makedirs(dossier)
                item = {"id": "jeu", "titre": "Jeu", "dossier_exemplaire": dossier}
                api.collection_mgr.sauvegarder_collection([item])
                api._historique_audits().ajouter({"exemplaire_id": "jeu", "statut": "sain"})
                versions = api._gestionnaire_versions()
                copie = os.path.join(versions.copies, "jeu", "v1")
                os.makedirs(copie, exist_ok=True)
                versions._sauvegarder({"schema_version": 1, "exemplaires": {"jeu": [{"id": "v1", "mode": "complete", "copie": "copies/jeu/v1"}]}})
                cache = os.path.join(data, "cache", "exemplaires", "jeu")
                os.makedirs(cache)
                operation = api.demarrer_suppression_exemplaire("jeu")
                deadline = time.time() + 3
                statut = api.get_operation_status(operation["id"])
                while statut["statut"] == "en_cours" and time.time() < deadline:
                    time.sleep(0.01)
                    statut = api.get_operation_status(operation["id"])
                self.assertTrue(statut["resultat"]["succes"], statut)
                self.assertIsNone(api.collection_mgr.get_exemplaire("jeu"))
                self.assertFalse(os.path.exists(dossier))
                self.assertEqual(api._gestionnaire_versions().lister("jeu"), [])
                self.assertNotIn("jeu", api._historique_audits().charger()["audits"])
                self.assertFalse(os.path.exists(cache))
            finally:
                api.close()

    def test_final_cleanup_failure_is_partial_and_recoverable(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            data = os.path.join(temporary_directory, "data")
            api = Api(data_root=data, migrate_legacy=False)
            try:
                dossier = os.path.join(data, "exemplaires", "jeu")
                os.makedirs(dossier)
                api.collection_mgr.sauvegarder_collection([{"id": "jeu", "titre": "Jeu", "dossier_exemplaire": dossier}])
                with patch.object(api.collection_mgr, "finaliser_suppression", side_effect=OSError("support occupé")):
                    resultat = api._supprimer_exemplaire_cycle_vie("jeu")
                self.assertFalse(resultat["succes"])
                self.assertTrue(resultat["partiel"])
                self.assertTrue(resultat["recuperation_requise"])
                self.assertTrue(any(item.get("etat") == "a_nettoyer" for item in api.get_recuperations_demarrage()))
            finally:
                api.close()

    def test_valid_bag_with_other_stable_identity_is_refused(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            exemplaire = self._creer_bag_a_auditer(temporary_directory)
            candidate = exemplaire["dossier_exemplaire"]
            manager = CollectionManager(os.path.join(temporary_directory, "data", "collection.json"))
            manager.sauvegarder_collection([{
                "id": "orphan", "titre": "Autre jeu",
                "dossier_exemplaire": "/support-indisponible/identite-differente",
            }])
            resultat = manager.restaurer_orphelin("orphan", candidate)
            self.assertFalse(resultat["succes"])
            self.assertIn("identité stable", resultat["erreur"])

    def test_shared_metadata_cache_is_not_deleted_with_exemplar(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            data = os.path.join(temporary_directory, "data")
            api = Api(data_root=data, migrate_legacy=False)
            try:
                dossier = os.path.join(data, "exemplaires", "jeu")
                os.makedirs(dossier)
                api.collection_mgr.sauvegarder_collection([{"id": "jeu", "titre": "Jeu", "dossier_exemplaire": dossier}])
                shared = os.path.join(data, "cache", "metadata", "shared.json")
                os.makedirs(os.path.dirname(shared), exist_ok=True)
                with open(shared, "w", encoding="utf-8") as file:
                    file.write("{}")
                resultat = api._supprimer_exemplaire_cycle_vie("jeu")
                self.assertTrue(resultat["succes"])
                self.assertTrue(resultat["caches_partages_conserves"])
                self.assertTrue(os.path.isfile(shared))
            finally:
                api.close()

    def test_deletion_interrupted_before_index_update_restores_folder(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            data = os.path.join(temporary_directory, "data")
            manager = CollectionManager(os.path.join(data, "collection.json"))
            dossier = os.path.join(data, "exemplaires", "jeu")
            os.makedirs(dossier)
            item = {"id": "jeu", "titre": "Jeu", "dossier_exemplaire": dossier}
            manager.sauvegarder_collection([item])
            transaction = manager.preparer_suppression("jeu")
            manager.sauvegarder_collection([item])
            resultats = manager.recuperer_transactions_abandonnees()
            self.assertTrue(any(resultat.get("etat") == "restaure" for resultat in resultats))
            self.assertTrue(os.path.isdir(dossier))
            self.assertFalse(os.path.exists(transaction["trash_path"]))

    def test_version_index_failure_never_deletes_physical_data(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            manager = GestionnaireVersions(temporary_directory)
            digest = "c" * 64
            blob = os.path.join(manager.blobs, digest[:2], digest)
            os.makedirs(os.path.dirname(blob), exist_ok=True)
            with open(blob, "wb") as file:
                file.write(b"conserver")
            manager._sauvegarder({"schema_version": 1, "exemplaires": {"jeu": [{"id": "v", "fichiers": {"jeu": {"sha256": digest}}}]}})
            with patch.object(manager, "_sauvegarder", side_effect=OSError("index verrouillé")):
                with self.assertRaises(OSError):
                    manager.supprimer_exemplaire("jeu")
            self.assertTrue(os.path.isfile(blob))
            self.assertIn("jeu", manager._charger()["exemplaires"])

    def test_local_gog_and_epic_sources_have_an_explicit_ui_action(self):
        interface = lire_interface_statique()

        self.assertIn("data-apply-local-source", interface)
        self.assertIn("Appliquer les données", interface)
        self.assertIn("Information locale vérifiée", interface)
        self.assertIn("SHA-256 :", interface)
        self.assertIn("Aucune provenance de plateforme prouvée", interface)
        self.assertIn("Moteur local connecté", interface)
        self.assertIn("Le moteur Python de Détenir n’est pas connecté", interface)
        self.assertIn("Informations de provenance conservées", interface)


if __name__ == "__main__":
    unittest.main()
