import os
import sys
import threading
import uuid
import hashlib
import subprocess
import shutil
import tempfile
import html
import json
import platform
from pathlib import Path

from detenir_core.diagnostic_demarrage import (
    DependancesManquantesError,
    diagnostiquer_environnement,
    verifier_dependances_obligatoires,
)

try:
    verifier_dependances_obligatoires()
except DependancesManquantesError as erreur:
    print(str(erreur), file=sys.stderr, flush=True)
    raise SystemExit(1) from erreur

import webview
import bottle
from detenir_core.analyseur import analyser
from detenir_core.constructeur import TransactionExemplaire, construire_bag
from detenir_core.modeles import Component, CompositionPlan, Source
from detenir_core.sources.gog_local import inspecter_installateur
from detenir_core.collection import CollectionManager
from detenir_core.console import ConsoleBuffer
from detenir_core.parametres import ParametresManager
from detenir_core.validateur import CRITERES_PAR_NOM
from detenir_core.sources import enrichir_source
from detenir_core.audit import (
    HistoriqueAudits,
    auditer_exemplaire,
    exporter_rapports,
    resumer_audits,
)
from detenir_core.materialisation import materialiser_copie, preparer_copie
from detenir_core.versions import GestionnaireVersions, approuver_changements
from detenir_core.metadata import MetadataService
from detenir_core.presentation import decorer_exemplaire
from detenir_core.integrations.third_party import ThirdPartyManager
from detenir_core.chemins import (
    CheminsDonnees,
    DATA_DIR_ENV,
    DataRootError,
    VerrouRacineDonnees,
    preparer_racine_donnees,
)
from detenir_core.metadata.cache import MetadataCache
from detenir_core.maintenance import mesurer_caches_reconstruisibles, vider_caches_reconstruisibles
from detenir_core.support import ecrire_diagnostic_export
from detenir_core.version import APP_LICENSE_STATUS, APP_NAME, APP_RELEASE_STATUS, APP_VERSION


DOCUMENTS_MARKDOWN_EXEMPLAIRE = frozenset({"PASSEPORT.md", "JOURNAL.md"})
DOCUMENTS_MARKDOWN_AIDE = frozenset({
    "COMPRENDRE_MON_EXEMPLAIRE.md",
    "UNDERSTANDING_YOUR_EXEMPLAR.md",
    "INSTALLATION.md",
    "DEVELOPPEMENT.md",
})


def resolve_resource_root():
    """Racine commune aux sources et aux ressources déployées par PyInstaller."""
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)).resolve()


class Api:
    _OPERATIONS_CONSOLE = {
        "analyse": ("analyse", "Analyse démarrée.", "Analyse terminée."),
        "analyse_sources": ("analyse", "Analyse des éléments démarrée.", "Analyse des éléments terminée."),
        "construction": ("creation", "Création de l’Exemplaire démarrée.", "Exemplaire créé."),
        "audit_collection": ("audit", "Audit de la collection démarré.", "Audit de la collection terminé."),
        "audit_exemplaire": ("audit", "Audit de l’Exemplaire démarré.", "Audit de l’Exemplaire terminé."),
        "creation_version": ("versions", "Création d’une version démarrée.", "Version créée."),
        "approbation_changements": ("versions", "Approbation des changements démarrée.", "Nouvelle référence approuvée."),
        "restauration_version": ("restauration", "Restauration démarrée.", "Restauration terminée."),
        "materialisation": ("materialisation", "Matérialisation démarrée.", "Copie vérifiée créée."),
        "suppression": ("maintenance", "Suppression coordonnée démarrée.", "Suppression coordonnée terminée."),
        "external_tool": ("external_tool", "Opération d’outil tiers démarrée.", "Opération d’outil tiers terminée."),
    }

    def rechercher_doublon(self, plan):
        """
        Analyse le fichier JSON de la bibliothèque pour détecter
        si un exemplaire similaire existe déjà.
        """
        try:
            collection = self.collection_mgr.charger_collection()
            if not isinstance(plan, dict):
                return None

            titre_cherche = (
                plan.get("oeuvre", {}).get("titre")
                or plan.get("titre")
                or ""
            ).strip().lower()

            if not titre_cherche:
                return None

            # Parcours du fichier JSON de la collection
            for item in collection:
                titre_existant = (
                    item.get("oeuvre", {}).get("titre")
                    or item.get("titre")
                    or ""
                ).strip().lower()

                if titre_existant == titre_cherche:
                    print(f"⚠️ [API] Doublon détecté dans la bibliothèque JSON pour : {titre_cherche}")
                    return item  # Renvoie l'exemplaire similaire trouvé dans la base

            return None
        except Exception as e:
            print(f"❌ [API] Erreur dans rechercher_doublon : {e}", flush=True)
            return None

    def __init__(self, data_root=None, legacy_data_root=None, migrate_legacy=True):
        self.data_paths = CheminsDonnees.creer(data_root)
        self._data_lock = VerrouRacineDonnees(self.data_paths.racine).acquire()
        try:
            override_explicite = data_root is not None or bool(os.environ.get(DATA_DIR_ENV))
            self._migration_donnees = preparer_racine_donnees(
                self.data_paths,
                ancienne=legacy_data_root,
                rechercher_ancienne=bool(migrate_legacy and (legacy_data_root is not None or not override_explicite)),
            )
        except Exception as erreur:
            self._data_lock.release()
            if isinstance(erreur, DataRootError):
                raise
            raise DataRootError(f"Préparation de la racine de données impossible : {erreur}") from erreur
        self.collection_mgr = CollectionManager(str(self.data_paths.collection))
        self.parametres_mgr = ParametresManager(str(self.data_paths.parametres))
        self._operations_ecriture_lock = threading.RLock()
        self.third_party_mgr = ThirdPartyManager(
            self.parametres_mgr,
            project_root=resolve_resource_root(),
            write_lock=self._operations_ecriture_lock,
            data_root=self.data_paths.racine,
        )
        self.metadata_service = MetadataService(cache=MetadataCache(self.data_paths.cache_metadata))
        self.console_buffer = ConsoleBuffer(max_entries=1000)
        self._operations = {}
        self._operations_lock = threading.Lock()
        self._console_window = None
        self._console_window_lock = threading.RLock()
        self._collection_error = None
        self._recuperations_demarrage = self._indexer_recuperations(
            self.collection_mgr.recuperer_transactions_abandonnees()
        )
        self._console("INFO", "application", "Détenir a démarré.")
        if self._recuperations_demarrage:
            self._console(
                "WARNING",
                "maintenance",
                f"{len(self._recuperations_demarrage)} récupération(s) après un arrêt inattendu à examiner.",
            )

    def close(self):
        """Libère explicitement le verrou natif de la racine utilisateur."""
        verrou = getattr(self, "_data_lock", None)
        if verrou:
            verrou.release()

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass

    def _chemins_donnees_actifs(self):
        """Conserve l'injection historique des managers dans les tests/intégrations."""
        racine_manager = Path(self.collection_mgr.filepath).resolve().parent
        return self.data_paths if racine_manager == self.data_paths.racine else CheminsDonnees.creer(racine_manager)

    def _console(self, level, category, message, details=None, operation_id=None):
        """Journalise sans jamais laisser la Console interrompre une opération."""
        try:
            return self.console_buffer.add(
                level,
                category,
                message,
                details=details,
                operation_id=operation_id,
            )
        except Exception as erreur:
            print(f"⚠️ [Console] Événement ignoré : {erreur}", flush=True)
            return None

    def get_console_entries(self, after_id=0, limit=200, level=None, category=None):
        """Retourne un lot borné d'événements mémoire, jamais le contenu d'un fichier."""
        entrees = self.console_buffer.get_entries(
            after_id=after_id,
            limit=limit,
            level=level,
            category=category,
        )
        try:
            curseur = max(0, int(after_id or 0))
        except (TypeError, ValueError):
            curseur = 0
        return {
            "entries": entrees,
            "last_id": entrees[-1]["id"] if entrees else curseur,
            "max_entries": self.console_buffer.max_entries,
        }

    def clear_console(self):
        """Vide uniquement le buffer de la session courante."""
        return {"succes": True, "removed": self.console_buffer.clear()}

    def vider_cache(self):
        """Vide les caches reconstruisibles sans accepter de chemin client."""
        with self._operations_ecriture_lock:
            resultat = vider_caches_reconstruisibles(self._chemins_donnees_actifs())
        if resultat["succes"]:
            self._console(
                "INFO",
                "maintenance",
                f"Caches vidés : {resultat['files_removed']} fichier(s), {resultat['bytes_freed']} octet(s).",
            )
        else:
            self._console(
                "ERROR",
                "maintenance",
                "Nettoyage des caches refusé : " + "; ".join(resultat["errors"]),
            )
        return resultat

    def get_cache_size(self):
        """Mesure à la demande les seuls caches que ``vider_cache`` supprime."""
        with self._operations_ecriture_lock:
            return mesurer_caches_reconstruisibles(self._chemins_donnees_actifs())

    def get_about(self):
        """Informations locales affichables sans lecture de contenu utilisateur."""
        return {
            "succes": True,
            "nom": APP_NAME,
            "version": APP_VERSION,
            "statut": APP_RELEASE_STATUS,
            "dossier_donnees": str(self._chemins_donnees_actifs().racine),
            "licence": APP_LICENSE_STATUS,
        }

    def confirmer_fermeture_si_operation(self, window=None):
        """Annule la fermeture si l'utilisateur refuse d'interrompre un travail."""
        with self._operations_lock:
            actives = [
                operation for operation in self._operations.values()
                if operation.get("statut") == "en_cours"
            ]
        if not actives:
            return True
        if window is None or not hasattr(window, "create_confirmation_dialog"):
            return False
        try:
            return bool(window.create_confirmation_dialog(
                "Opération en cours",
                "Une opération est encore en cours.\n"
                "Fermer Détenir maintenant peut interrompre cette opération.",
            ))
        except Exception as erreur:
            self._console("WARNING", "application", f"Confirmation de fermeture indisponible : {erreur}")
            return False

    def ouvrir_console_externe(self):
        """Ouvre une unique fenêtre native dédiée au même buffer de Console."""
        try:
            with self._console_window_lock:
                fenetre = self._console_window
                if fenetre is not None and not fenetre.events.closed.is_set():
                    try:
                        fenetre.restore()
                        fenetre.show()
                        return {"succes": True, "deja_ouverte": True}
                    except Exception:
                        # La fermeture native peut précéder brièvement
                        # l'événement ``closed``. Une nouvelle fenêtre peut
                        # alors être créée au lieu de conserver une référence
                        # devenue inutilisable.
                        self._console_window = None

                url = Path(resolve_html_path()).resolve().as_uri() + "#console-externe"
                if webview.windows:
                    url_principale = webview.windows[0].get_current_url()
                    if url_principale:
                        url = url_principale.split("#", 1)[0] + "#console-externe"
                fenetre = webview.create_window(
                    title="Console Détenir",
                    url=url,
                    js_api=self,
                    width=760,
                    height=700,
                    min_size=(480, 420),
                    resizable=True,
                    text_select=True,
                )
                if fenetre is None:
                    raise RuntimeError("La fenêtre Console n’a pas pu être créée.")

                def oublier_fenetre():
                    with self._console_window_lock:
                        if self._console_window is fenetre:
                            self._console_window = None

                self._console_window = fenetre
                fenetre.events.closed += oublier_fenetre
                self._console(
                    "INFO",
                    "application",
                    "Console ouverte dans une fenêtre séparée.",
                )
                return {"succes": True, "deja_ouverte": False}
        except Exception as erreur:
            self._console("ERROR", "application", f"Ouverture de la Console impossible : {erreur}")
            return {"succes": False, "erreur": str(erreur)}

    @staticmethod
    def _criteres_actifs(parametres):
        return parametres.get("validation", {}) if isinstance(parametres, dict) else {}

    def _demarrer_operation(self, type_operation, fonction, exclusif=False):
        """Exécute une opération longue sans bloquer la réponse JavaScript.

        Le frontend récupère ensuite les étapes via get_operation_status().
        """
        operation_id = str(uuid.uuid4())
        categorie, message_debut, message_succes = self._OPERATIONS_CONSOLE.get(
            type_operation,
            ("application", "Opération démarrée.", "Opération terminée."),
        )
        with self._operations_lock:
            self._operations[operation_id] = {
                "id": operation_id,
                "type": type_operation,
                "statut": "en_cours",
                "logs": [],
                "resultat": None,
            }
        self._console("INFO", categorie, message_debut, operation_id=operation_id)
        if exclusif and getattr(self, "_collection_error", None):
            message = "Opération refusée : la bibliothèque est en mode protection."
            with self._operations_lock:
                self._operations[operation_id].update(
                    statut="echec",
                    resultat={"succes": False, "erreur": message, "error": "collection_unreadable"},
                )
            self._console("ERROR", categorie, message, operation_id=operation_id)
            return {"id": operation_id}

        def journaliser(texte, etape_actuelle, etape_totale):
            with self._operations_lock:
                operation = self._operations.get(operation_id)
                if operation:
                    operation["logs"].append({
                        "texte": str(texte),
                        "etape_actuelle": etape_actuelle,
                        "etape_totale": etape_totale,
                    })
            niveau = "ERROR" if str(texte).lower().startswith(("échec", "erreur")) else "INFO"
            self._console(niveau, categorie, texte, operation_id=operation_id)

        def executer():
            try:
                if exclusif:
                    with self._operations_ecriture_lock:
                        resultat = fonction(journaliser)
                else:
                    resultat = fonction(journaliser)
                with self._operations_lock:
                    operation = self._operations[operation_id]
                    operation["resultat"] = resultat
                    operation["statut"] = "terminee"
                if isinstance(resultat, dict) and (
                    resultat.get("succes") is False or resultat.get("erreur") or resultat.get("error")
                ):
                    message = resultat.get("erreur") or resultat.get("error") or resultat.get("message")
                    self._console(
                        "ERROR",
                        categorie,
                        message or "L’opération s’est terminée avec une erreur.",
                        operation_id=operation_id,
                    )
                else:
                    self._console("SUCCESS", categorie, message_succes, operation_id=operation_id)
            except Exception as erreur:
                journaliser(f"Échec de l'opération : {erreur}", 1, 1)
                with self._operations_lock:
                    operation = self._operations[operation_id]
                    operation["resultat"] = {"erreur": str(erreur), "succes": False}
                    operation["statut"] = "echec"

        threading.Thread(target=executer, daemon=True).start()
        return {"id": operation_id}

    def get_operation_status(self, operation_id):
        with self._operations_lock:
            operation = self._operations.get(str(operation_id))
            if not operation:
                return {"statut": "inconnue", "logs": [], "resultat": None}
            return {
                "id": operation["id"],
                "type": operation["type"],
                "statut": operation["statut"],
                "logs": list(operation["logs"]),
                "resultat": operation["resultat"],
            }

    def get_recuperations_demarrage(self):
        """Expose les transactions récupérées ou à examiner au lancement."""
        return list(self._recuperations_demarrage)

    @staticmethod
    def _indexer_recuperations(recuperations):
        resultats = []
        for recuperation in recuperations:
            copie = dict(recuperation)
            if not copie.get("recovery_id"):
                cle = f"{copie.get('nature', '')}|{copie.get('chemin', '')}"
                copie["recovery_id"] = "recovery-" + hashlib.sha256(cle.encode("utf-8")).hexdigest()[:16]
            resultats.append(copie)
        return resultats

    def reanalyser_recuperations(self):
        """Réanalyse en lecture seule les traces de transactions interrompues."""
        self._recuperations_demarrage = self._indexer_recuperations(
            self.collection_mgr.recuperer_transactions_abandonnees()
        )
        return list(self._recuperations_demarrage)

    def _recuperation_par_id(self, recovery_id):
        return next((item for item in self._recuperations_demarrage
                     if item.get("recovery_id") == str(recovery_id)), None)

    def ouvrir_emplacement_recuperation(self, recovery_id):
        """Ouvre le parent d'une récupération inventoriée, jamais un chemin libre."""
        try:
            recuperation = self._recuperation_par_id(recovery_id)
            if not recuperation:
                raise ValueError("Récupération inconnue.")
            chemin = self.collection_mgr._chemin_exemplaire_autorise(recuperation.get("chemin"))
            dossier = chemin if os.path.isdir(chemin) else os.path.dirname(chemin)
            if sys.platform == "darwin":
                subprocess.Popen(["open", dossier])
            elif os.name == "nt":
                os.startfile(dossier)
            else:
                subprocess.Popen(["xdg-open", dossier])
            return {"succes": True}
        except Exception as erreur:
            return {"succes": False, "erreur": str(erreur)}

    def _verifier_destination_exemplaires(self, destination):
        if destination is None:
            return str(self._chemins_donnees_actifs().exemplaires)
        racine_attendue = str(self._chemins_donnees_actifs().exemplaires)
        if os.path.realpath(os.path.abspath(destination)) != os.path.realpath(racine_attendue):
            raise ValueError("La destination doit être l’espace d’exemplaires Détenir")
        return racine_attendue

    @staticmethod
    def _presenter_validation(validation, criteres_actifs):
        resultats = []
        for resultat in validation:
            copie = dict(resultat)
            cle = CRITERES_PAR_NOM.get(copie.get("nom"))
            if cle and not criteres_actifs.get(cle, True):
                copie["desactive"] = True
            resultats.append(copie)
        return resultats

    def pick_folder(self):
        """Ouvre un sélecteur de dossier natif macOS / Windows / Linux."""
        try:
            window = webview.windows[0]
            result = window.create_file_dialog(webview.FileDialog.FOLDER)
            if result and len(result) > 0:
                return result[0]
        except Exception as e:
            print(f"❌ [API] Erreur dans pick_folder : {e}", flush=True)
        return None

    def pick_file(self):
        """Ouvre un sélecteur de fichier natif, sans interpréter son contenu."""
        try:
            window = webview.windows[0]
            result = window.create_file_dialog(webview.FileDialog.OPEN)
            if result and len(result) > 0:
                return result[0]
        except Exception as e:
            print(f"❌ [API] Erreur dans pick_file : {e}", flush=True)
        return None

    def _analyser_dossier(self, dossier, progress_callback=None):
        """Analyse le dossier sélectionné."""
        if not dossier or not os.path.exists(dossier):
            if progress_callback:
                progress_callback("Échec de l'analyse : dossier invalide ou inexistant.", 1, 3)
            return {"erreur": "Dossier invalide ou inexistant."}
        try:
            self._console(
                "INFO",
                "analyse",
                "Type d’entrée : installation locale.",
                details={"emplacement": os.path.abspath(dossier)},
            )
            plan = analyser(dossier, progress_callback=progress_callback)
            parametres = self.parametres_mgr.get_parametres()
            plan["support_materialisation"] = parametres.get("support_materialisation", "")
            plan["comportement_drm"] = parametres.get("comportement_drm", "ignorer")
            if plan.get("dependances_detectees") and plan["comportement_drm"] == "documenter_alerter":
                plan["alerte_drm"] = "Des dépendances serveur/DRM ont été détectées et documentées."
            titre = plan.get("oeuvre", {}).get("titre") or "jeu non reconnu"
            detections = plan.get("sources_donnees") or []
            detection = next(
                (item for item in detections if item.get("plateforme") not in (None, "", "unknown")),
                detections[0] if detections else {},
            )
            plateforme = str(detection.get("plateforme") or "unknown").lower()
            provenance = {
                "gog": "GOG", "steam": "Steam", "epic": "Epic",
            }.get(plateforme, "Locale / inconnue")
            plan["outils_tiers_eligibles"] = self.third_party_mgr.get_available_tools_for(plan)
            self._console("INFO", "analyse", f"Jeu reconnu : {titre}.")
            self._console("INFO", "analyse", f"Provenance détectée : {provenance}.")
            self._console(
                "INFO",
                "analyse",
                f"{len(plan.get('composants') or [])} composant(s) analysé(s).",
            )
            if plan.get("ambiguites"):
                self._console(
                    "WARNING",
                    "analyse",
                    f"{len(plan['ambiguites'])} ambiguïté(s) importante(s) à vérifier.",
                )
            return plan
        except Exception as e:
            if progress_callback:
                progress_callback(f"Échec de l'analyse : {e}", 3, 3)
            self._console("ERROR", "analyse", f"Analyse impossible : {e}")
            print(f"❌ [API] Erreur lors de l'analyse : {e}", flush=True)
            return {"erreur": f"Erreur lors de l'analyse : {str(e)}"}

    def analyser_dossier(self, dossier):
        """Point d'entrée synchrone conservé pour la compatibilité."""
        return self._analyser_dossier(dossier)

    def demarrer_analyse(self, dossier):
        return self._demarrer_operation("analyse", lambda journal: self._analyser_dossier(dossier, journal))

    @staticmethod
    def _source_id_stable(chemin, genre):
        empreinte = hashlib.sha256(
            f"{genre}|{os.path.realpath(os.path.abspath(chemin))}".encode("utf-8")
        ).hexdigest()[:16]
        return f"source_{genre}_{empreinte}"

    @staticmethod
    def _type_composant_manuel(chemin):
        return "documentaire" if os.path.splitext(chemin)[1].lower() in {
            ".pdf", ".txt", ".doc", ".docx", ".rtf", ".epub"
        } else "officiel"

    @staticmethod
    def _reference_fichier_source(chemin):
        """Référence légère utilisée pour détecter un changement après analyse."""
        if not os.path.isfile(chemin):
            return {}
        statut = os.stat(chemin)
        # Un timestamp nanoseconde dépasse la précision entière de JavaScript.
        # Une chaîne conserve donc sa valeur exacte pendant l'aller-retour
        # Python → pywebview → JavaScript → Python.
        return {"source_size": statut.st_size, "source_mtime_ns": str(statut.st_mtime_ns)}

    def _analyser_source_composition(self, definition):
        """Normalise une source physique en Source + Components du plan commun."""
        if not isinstance(definition, dict):
            raise ValueError("Définition de source invalide")
        chemin = definition.get("path") or definition.get("chemin") or definition.get("dossier")
        genre = definition.get("kind") or definition.get("type") or "folder"
        if not chemin or not os.path.exists(chemin):
            raise ValueError("Source introuvable ou inaccessible")
        chemin = os.path.abspath(chemin)

        if genre == "folder":
            if not os.path.isdir(chemin):
                raise ValueError("Une source dossier doit désigner un dossier")
            analyse = analyser(chemin)
            detection = next(
                (item for item in analyse.get("sources_donnees", []) if item.get("plateforme") != "unknown"),
                None,
            ) or {}
            meta = detection.get("donnees_locales", {}).get("metadonnees", {})
            nom = meta.get("titre") or analyse.get("oeuvre", {}).get("titre") or os.path.basename(chemin)
            source = Source(
                id=self._source_id_stable(chemin, "folder"), name=nom,
                type="local_installation", platform=detection.get("plateforme", "unknown"), path=chemin,
                detected_by=detection.get("detected_by") or detection.get("methode") or "folder_analysis",
                confidence=detection.get("confiance") or "unknown",
                metadata={
                    "source_type": "local_installation",
                    "detections": analyse.get("sources_donnees", []),
                    "product_id": detection.get("product_id"),
                    "evidence": detection.get("evidence", []),
                },
            )
            composants = []
            for composant_legacy in analyse.get("composants", []):
                chemin_composant = os.path.join(chemin, composant_legacy.get("chemin") or composant_legacy.get("nom") or "")
                composants.append(Component.from_legacy({
                    **composant_legacy,
                    **self._reference_fichier_source(chemin_composant),
                    "source_id": source.id,
                    "source_name": source.name,
                    "provenance": {"source_id": source.id, "method": source.detected_by},
                }))
            return source, [item for item in composants if item], analyse

        if not os.path.isfile(chemin):
            raise ValueError("Une source fichier doit désigner un fichier")
        nom_fichier = os.path.basename(chemin)
        if genre == "installer":
            detection = inspecter_installateur(chemin, preuve=chemin) if chemin.lower().endswith(".exe") else None
            detection = detection or {}
            source = Source(
                id=self._source_id_stable(chemin, "installer"),
                name=detection.get("name") or nom_fichier, type=detection.get("source_type") or "local_installer",
                platform=detection.get("plateforme", "unknown"), path=chemin,
                detected_by=detection.get("detected_by") or "file_analysis",
                confidence=detection.get("confiance") or "unknown",
                metadata={
                    "source_type": detection.get("source_type") or "local_installer",
                    "product_id": detection.get("product_id"),
                    "evidence": detection.get("evidence", []),
                    "detection": detection,
                },
            )
            composant_type, obligatoire = "fondamental", True
        elif genre == "manual":
            source = Source(
                id=self._source_id_stable(chemin, "manual"), name=nom_fichier,
                type="manual_file", platform="unknown", path=chemin,
                detected_by="manual_add", confidence="manual",
                metadata={"source_type": "manual_file", "evidence": ["user_selected_file"]},
            )
            composant_type, obligatoire = self._type_composant_manuel(chemin), False
        else:
            raise ValueError("Type de source non pris en charge")
        composant = Component.from_legacy({
            "nom": nom_fichier, "chemin": nom_fichier, "type": composant_type,
            "source_id": source.id, "source_name": source.name,
            "provenance": {"source_id": source.id, "method": source.detected_by},
            "obligatoire": obligatoire, "checked": True, "source_path": chemin,
            **self._reference_fichier_source(chemin),
        })
        return source, [composant], {"oeuvre": {"titre": source.name}}

    def analyser_sources(self, definitions):
        """Compose plusieurs analyses indépendantes en un CompositionPlan unique."""
        if not isinstance(definitions, list) or not definitions:
            return {"erreur": "Ajoute au moins une source à analyser."}
        try:
            self._console(
                "INFO",
                "analyse",
                f"Analyse de {len(definitions)} élément(s) sélectionné(s).",
                details={
                    "types": [
                        definition.get("kind") or definition.get("type") or "folder"
                        for definition in definitions if isinstance(definition, dict)
                    ]
                },
            )
            sources, composants, titres = [], [], []
            for definition in definitions:
                source, composants_source, analyse = self._analyser_source_composition(definition)
                if any(item.id == source.id for item in sources):
                    raise ValueError("La même source a été ajoutée plusieurs fois")
                sources.append(source)
                composants.extend(composants_source)
                titre = analyse.get("oeuvre", {}).get("titre")
                if titre and titre not in titres:
                    titres.append(titre)
            ambiguites = []
            par_nom = {}
            for composant in composants:
                par_nom.setdefault(composant.name.lower(), []).append(composant)
            for doublons in par_nom.values():
                if len({item.source_id for item in doublons}) > 1:
                    ambiguites.append(
                        f"Deux sources semblent contenir le même composant : {doublons[0].name}."
                    )
            plan = CompositionPlan(
                dossier_source=sources[0].path if len(sources) == 1 and sources[0].type == "local_installation" else None,
                oeuvre_titre=titres[0] if titres else sources[0].name,
                jeu={"titre": titres[0] if titres else sources[0].name, "developpeur": "Éditeur / Développeur Inconnu"},
                sources=sources, components=composants, source=" / ".join(source.name for source in sources),
                statut="full", ambiguites=ambiguites,
            )
            validation = plan.validate()
            ambiguites.extend(item["detail"] for item in validation["errors"])
            plan.ambiguites = list(dict.fromkeys(ambiguites))
            self._console(
                "INFO",
                "analyse",
                f"{len(composants)} composant(s) réparti(s) entre {len(sources)} élément(s).",
            )
            if ambiguites:
                self._console(
                    "WARNING",
                    "analyse",
                    f"{len(ambiguites)} ambiguïté(s) de composition à examiner.",
                )
            return plan.to_legacy()
        except Exception as erreur:
            self._console("ERROR", "analyse", f"Analyse des éléments impossible : {erreur}")
            return {"erreur": f"Analyse des sources impossible : {erreur}"}

    def demarrer_analyse_sources(self, definitions):
        return self._demarrer_operation(
            "analyse_sources", lambda journal: self.analyser_sources(definitions), exclusif=False
        )

    def enrichir_source(self, plateforme, identifiant, forcer=False):
        """Enrichit explicitement une source détectée ; aucun appel réseau au scan."""
        try:
            return enrichir_source(plateforme, identifiant, forcer=bool(forcer))
        except Exception as erreur:
            return {"succes": False, "erreur": str(erreur)}

    def rechercher_metadonnees(self, identite, forcer=False):
        """Recherche facultative : aucun scan ou parcours local ne l’appelle implicitement."""
        self._console("INFO", "metadata", "Recherche de métadonnées…")
        try:
            resultat = self.metadata_service.search(identite, force=bool(forcer))
            par_provider = {}
            for candidat in resultat.get("matches") or []:
                par_provider[candidat.get("provider")] = par_provider.get(candidat.get("provider"), 0) + 1
            for provider, nombre in par_provider.items():
                self._console(
                    "SUCCESS", "metadata",
                    f"{provider} : {nombre} résultat{'s' if nombre > 1 else ''} trouvé{'s' if nombre > 1 else ''}.",
                )
            for erreur in resultat.get("errors") or []:
                self._console(
                    "WARNING", "metadata",
                    f"{erreur.get('provider', 'Provider')} indisponible : {erreur.get('message', 'erreur inconnue')}",
                )
            if not resultat.get("matches"):
                self._console("WARNING", "metadata", "Aucun résultat de métadonnées trouvé.")
            return {"succes": True, **resultat}
        except Exception as erreur:
            self._console("ERROR", "metadata", f"Recherche de métadonnées impossible : {erreur}")
            return {"succes": False, "erreur": str(erreur), "matches": []}

    def preparer_metadonnees_automatiques(self, identite):
        """Préremplit la création sans rendre Metadata V1 bloquant."""
        try:
            return {"succes": True, **self.metadata_service.automatic_prefill(identite)}
        except Exception as erreur:
            self._console("WARNING", "metadata", f"Préremplissage en ligne indisponible : {erreur}")
            return {
                "succes": True,
                "status": "unavailable",
                "presentation": None,
                "matches": [],
                "errors": [{"provider": "metadata", "message": str(erreur)}],
            }

    def previsualiser_metadonnees(self, identite, match_id, forcer=False):
        """Prépare les choix sans appliquer silencieusement aucune valeur distante."""
        try:
            resultat = self.metadata_service.preview(identite, match_id, force=bool(forcer))
            self._console(
                "INFO", "metadata",
                f"Prévisualisation préparée depuis {', '.join(resultat.get('providers') or ['provider distant'])}.",
            )
            if any(item.get("cache_file") for item in resultat.get("artwork") or []):
                self._console("SUCCESS", "metadata", "Cover mise en cache.")
            return {"succes": True, **resultat}
        except Exception as erreur:
            self._console("ERROR", "metadata", f"Prévisualisation impossible : {erreur}")
            return {"succes": False, "erreur": str(erreur)}

    def appliquer_metadonnees(self, identite, match_id, selection):
        """Applique uniquement les candidats explicitement sélectionnés au cache UI."""
        try:
            presentation = self.metadata_service.apply(identite, match_id, selection)
            self._console("SUCCESS", "metadata", "Enrichissement appliqué.")
            return {"succes": True, "presentation": presentation}
        except Exception as erreur:
            self._console("ERROR", "metadata", f"Application des métadonnées impossible : {erreur}")
            return {"succes": False, "erreur": str(erreur)}

    def _historique_audits(self):
        return HistoriqueAudits(str(self._chemins_donnees_actifs().audits))

    def _gestionnaire_versions(self):
        return GestionnaireVersions(str(self._chemins_donnees_actifs().racine))

    def get_derniers_audits(self):
        try:
            return self._historique_audits().derniers()
        except Exception as erreur:
            return {"erreur": str(erreur)}

    def get_resume_sante_collection(self):
        """Résume uniquement les exemplaires encore présents dans la collection.

        L'historique conserve volontairement les anciens audits, y compris
        ceux d'entrées supprimées. Il ne doit pas fausser les statistiques de
        santé affichées pour l'état actuel de la bibliothèque.
        """
        try:
            items = self.collection_mgr.charger_collection_verifiee()
            derniers = self._historique_audits().derniers()
            compteurs = {
                "total": len(items),
                "sain": 0,
                "altere": 0,
                "introuvable": 0,
                "inaccessible": 0,
                "erreur": 0,
                "non_audite": 0,
            }
            for item in items:
                rapport = derniers.get(str(item.get("id")))
                statut = rapport.get("statut") if isinstance(rapport, dict) else None
                if statut in compteurs and statut != "total":
                    compteurs[statut] += 1
                else:
                    compteurs["non_audite"] += 1
            return compteurs
        except Exception as erreur:
            return {"erreur": str(erreur)}

    def _auditer_items(self, items, progress_callback=None):
        historique = self._historique_audits()
        rapports = []
        total = len(items)
        self._console("INFO", "audit", f"{total} Exemplaire(s) à contrôler.")
        for index, item in enumerate(items, 1):
            if progress_callback:
                progress_callback(
                    f"Audit de {item.get('titre', 'l’exemplaire')}…",
                    index,
                    max(1, total),
                )
            rapport = auditer_exemplaire(item)
            historique.ajouter(rapport)
            rapports.append(rapport)
            nombre_differences = sum(
                len(rapport.get(cle) or [])
                for cle in (
                    "manquants", "modifies", "supplementaires", "erreurs",
                    "tags_manquants", "tags_modifies", "tags_supplementaires",
                )
            )
            statut = rapport.get("statut") or "inconnu"
            niveau = "SUCCESS" if statut == "sain" else "ERROR" if statut in {
                "erreur", "introuvable", "inaccessible"
            } else "WARNING"
            self._console(
                niveau,
                "audit",
                f"Audit de {item.get('titre', 'l’Exemplaire')} : {statut}, "
                f"{nombre_differences} différence(s).",
            )
        return {
            "succes": True,
            "resume": resumer_audits(rapports),
            "rapports": rapports,
        }

    def demarrer_audit_collection(self):
        return self._demarrer_operation(
            "audit_collection",
            lambda journal: self._auditer_items(
                self.collection_mgr.charger_collection(),
                journal,
            ),
        )

    def demarrer_audit_exemplaire(self, item_id):
        def executer(journal):
            item = self.collection_mgr.get_exemplaire(item_id)
            if not item:
                raise ValueError("Exemplaire introuvable dans la collection")
            return self._auditer_items([item], journal)

        return self._demarrer_operation("audit_exemplaire", executer)

    def exporter_dernier_audit(self):
        try:
            rapports = list(self._historique_audits().derniers().values())
            if not rapports:
                return {"succes": False, "erreur": "Aucun audit disponible à exporter"}
            chemins = exporter_rapports(rapports, str(self._chemins_donnees_actifs().rapports))
            return {"succes": True, "chemins": chemins}
        except Exception as erreur:
            return {"succes": False, "erreur": str(erreur)}

    def get_resume_versions(self):
        try:
            return self._gestionnaire_versions().resumes()
        except Exception as erreur:
            return {"erreur": str(erreur)}

    def get_versions(self, item_id):
        try:
            return self._gestionnaire_versions().lister(item_id)
        except Exception as erreur:
            return {"erreur": str(erreur)}

    def demarrer_creation_version(self, item_id, mode=None, raison="Point de restauration"):
        def executer(journal):
            item = self.collection_mgr.get_exemplaire(item_id)
            if not item:
                raise ValueError("Exemplaire introuvable")
            mode_effectif = mode or self.parametres_mgr.get_parametres().get(
                "mode_versions", "deduplique"
            )
            self._console(
                "INFO",
                "versions",
                "Méthode de version : "
                + ("copie complète." if mode_effectif == "complete" else "stockage dédupliqué."),
            )
            journal("Création du point de restauration…", 1, 1)
            version = self._gestionnaire_versions().creer(
                item, mode_effectif, raison=raison
            )
            return {"succes": True, "version": version}

        return self._demarrer_operation("creation_version", executer, exclusif=True)

    def demarrer_approbation_changements(
        self, item_id, classifications, note="", mode=None
    ):
        def executer(journal):
            item = self.collection_mgr.get_exemplaire(item_id)
            if not item:
                raise ValueError("Exemplaire introuvable")
            rapport = self._historique_audits().derniers().get(str(item_id))
            if not rapport:
                raise ValueError("Aucun audit disponible pour cet exemplaire")
            mode_effectif = mode or self.parametres_mgr.get_parametres().get(
                "mode_versions", "deduplique"
            )
            self._console(
                "INFO",
                "versions",
                "Méthode de version : "
                + ("copie complète." if mode_effectif == "complete" else "stockage dédupliqué."),
            )
            journal("Préparation transactionnelle de la nouvelle référence…", 1, 3)
            version = approuver_changements(
                item,
                rapport,
                classifications,
                note,
                self._gestionnaire_versions(),
                mode_effectif,
            )
            journal("Contrôle de la nouvelle version…", 2, 3)
            nouveau_rapport = auditer_exemplaire(item)
            self._historique_audits().ajouter(nouveau_rapport)
            journal("Nouvelle version approuvée et enregistrée.", 3, 3)
            return {
                "succes": True,
                "version": version,
                "rapport": nouveau_rapport,
            }

        return self._demarrer_operation("approbation_changements", executer, exclusif=True)

    def demarrer_restauration_version(self, item_id, version_id):
        def executer(journal):
            item = self.collection_mgr.get_exemplaire(item_id)
            if not item:
                raise ValueError("Exemplaire introuvable")
            self._console("INFO", "restauration", "Prévalidation de la version sélectionnée.")
            journal("Reconstruction de la version sélectionnée…", 1, 3)
            version = self._gestionnaire_versions().restaurer(item, version_id)
            journal("Vérification de la version restaurée…", 2, 3)
            rapport = auditer_exemplaire(item)
            self._historique_audits().ajouter(rapport)
            if rapport["statut"] != "sain":
                raise RuntimeError("La version restaurée n’est pas saine")
            journal("Restauration terminée.", 3, 3)
            return {"succes": True, "version": version, "rapport": rapport}

        return self._demarrer_operation("restauration_version", executer, exclusif=True)

    def _construire_exemplaire(self, plan, destination=None, nom_custom=None, progress_callback=None):
        """Construit l'exemplaire et prépare le rapport de validation pour l'interface."""
        print("\n📥 [API] Appel à 'construire_exemplaire' reçu...", flush=True)
        transaction = None
        etape = "préparation de la construction"
        try:
            destination = self._verifier_destination_exemplaires(destination)
            parametres = self.parametres_mgr.get_parametres()
            criteres_actifs = self._criteres_actifs(parametres)
            dossier_source = ""
            if isinstance(plan, dict):
                dossier_source = (
                    plan.get("dossier")
                    or plan.get("dossier_source")
                    or plan.get("dossierSource")
                    or plan.get("path", "")
                )

            composants = (plan.get("composants") or []) if isinstance(plan, dict) else []
            composants_retenus = [item for item in composants if item.get("checked", True)]
            sources = (plan.get("sources") or []) if isinstance(plan, dict) else []
            nombre_sources = len(sources) or (1 if dossier_source else 0)
            self._console(
                "INFO",
                "creation",
                f"Composition : {len(composants_retenus)} contenu(s), {nombre_sources} source(s).",
            )
            self._console(
                "INFO",
                "creation",
                "Prévalidation de la composition et des sources…",
            )

            titre = plan.get("oeuvre", {}).get("titre") if isinstance(plan, dict) else nom_custom

            etape = "copie et préparation du bag"
            self._console("INFO", "creation", "Construction du staging…")
            transaction = construire_bag(
                dossier_source=dossier_source,
                plan_ou_composants=plan,
                destination_racine=destination,
                nom_custom=titre or nom_custom,
                publier=False,
                progress_callback=progress_callback,
                criteres_actifs=criteres_actifs,
            )
            if not isinstance(transaction, TransactionExemplaire):
                raise RuntimeError("La préparation de l'exemplaire a renvoyé un résultat invalide")

            self._console(
                "INFO",
                "creation",
                "Vérification BagIt : contrôle des fichiers copiés et de leurs empreintes.",
            )

            etape = "validation de l'exemplaire"
            validation = self._presenter_validation(transaction.validation or [], criteres_actifs)
            if not all(resultat["ok"] or resultat.get("desactive") for resultat in validation):
                self._console(
                    "ERROR",
                    "creation",
                    "La prévalidation a échoué ; le staging va être supprimé.",
                )
                transaction.annuler()
                self._console("WARNING", "creation", "Rollback terminé, aucun Exemplaire publié.")
                return {
                    "succes": False,
                    "validation": validation,
                    "message": "L'exemplaire a échoué à la validation et n'a pas été ajouté à la collection."
                }
            self._console("INFO", "creation", "Prévalidation terminée.")

            # Publication et indexation forment une seule opération logique :
            # le staging finalisé est publié, contrôlé, puis seulement indexé.
            # En cas d'échec avant l'indexation, annuler() restaure l'ancien bag.
            etape = "publication de l'exemplaire"
            self._console("INFO", "creation", "Publication de l’Exemplaire…")
            chemin_exemplaire = transaction.publier()
            etape = "audit post-publication"
            self._console("INFO", "creation", "Audit post-publication…")
            rapport_post_publication = auditer_exemplaire({
                "id": plan.get("id", "") if isinstance(plan, dict) else "",
                "titre": titre or nom_custom or "Exemplaire sans titre",
                "dossier_exemplaire": chemin_exemplaire,
            })
            if rapport_post_publication.get("statut") != "sain":
                # Rien n'est encore indexé : le rollback restaure l'ancien
                # exemplaire sans laisser la collection pointer vers un bag
                # qui n'a pas passé son contrôle final.
                self._console("ERROR", "creation", "L’audit post-publication a échoué.")
                transaction.annuler()
                self._console("WARNING", "creation", "Rollback de la publication terminé.")
                return {
                    "succes": False,
                    "etape": etape,
                    "message": "L’exemplaire publié n’a pas passé le contrôle d’intégrité final.",
                    "audit_post_publication": rapport_post_publication,
                    "validation": validation,
                }
            etape = "mise à jour de la collection"
            entree = self.collection_mgr.ajouter_oeuvre(plan, chemin_exemplaire)

            avertissement_version = None
            try:
                mode_versions = parametres.get("mode_versions", "deduplique")
                self._console("INFO", "creation", "Création de la version initiale…")
                self._gestionnaire_versions().creer(
                    entree,
                    mode_versions,
                    raison="Version initiale après construction",
                )
            except Exception as erreur_version:
                self._console(
                    "WARNING",
                    "creation",
                    f"Version initiale non créée : {erreur_version}",
                )
                avertissement_version = (
                    "Exemplaire créé, mais le point de restauration initial "
                    f"n’a pas pu être enregistré : {erreur_version}"
                )

            # La publication, l'audit et l'indexation sont désormais acquis.
            # La suppression d'une éventuelle sauvegarde de remplacement est
            # alors sans risque. Une version initiale indisponible reste un
            # avertissement explicite : le bag et son index demeurent sains.
            transaction.finaliser()

            return {
                "succes": True,
                "validation": validation,
                "exemplaire_id": entree["id"],
                "dossier_exemplaire": chemin_exemplaire,
                "message": "Exemplaire BagIt généré avec succès !",
                "avertissement_version": avertissement_version,
                "audit_post_publication": rapport_post_publication,
            }
        except Exception as e:
            if transaction and not transaction.finalise:
                try:
                    transaction.annuler()
                    self._console("WARNING", "creation", "Rollback terminé après l’erreur.")
                except Exception as rollback_error:
                    self._console("ERROR", "creation", f"Rollback incomplet : {rollback_error}")
                    print(f"❌ [API] Erreur d'annulation : {rollback_error}", flush=True)
            self._console("ERROR", "creation", f"Création interrompue : {e}")
            print(f"❌ [API] Erreur dans construire_exemplaire : {e}", flush=True)
            if progress_callback:
                progress_callback(f"Échec de la construction : {e}", 5, 5)
            return {
                "succes": False,
                "etape": etape,
                "conseil": (
                    "Vérifie que le dossier source est toujours accessible, que les fichiers "
                    "sélectionnés existent et que le disque de destination dispose d’espace libre."
                ),
                "validation": [
                    {
                        "ok": False,
                        "nom": f"Échec pendant la {etape}",
                        "detail": str(e),
                    }
                ],
                "error": str(e)
            }

    def construire_exemplaire(self, plan, destination=None, nom_custom=None):
        """Point d'entrée synchrone conservé pour la compatibilité."""
        if self._collection_error:
            return {"succes": False, "error": "collection_unreadable", "message": "Bibliothèque en mode protection."}
        with self._operations_ecriture_lock:
            return self._construire_exemplaire(plan, destination, nom_custom)

    def demarrer_construction(self, plan, destination=None, nom_custom=None, replace_id=None):
        if replace_id:
            return self._demarrer_operation(
                "construction",
                lambda journal: self._remplacer_exemplaire(replace_id, plan, destination, nom_custom, journal),
                exclusif=True,
            )
        return self._demarrer_operation(
            "construction",
            lambda journal: self._construire_exemplaire(plan, destination, nom_custom, journal),
            exclusif=True,
        )

    def ajouter_exemplaire(self, jeu_data):
        """Ajoute un nouvel exemplaire dans la base/fichier de données."""
        titre = jeu_data.get("titre") if isinstance(jeu_data, dict) else jeu_data
        print(f"Ajout d'un nouvel exemplaire : {titre}")
        if self._collection_error:
            return False
        try:
            with self._operations_ecriture_lock:
                if hasattr(self.collection_mgr, 'ajouter_oeuvre'):
                    chemin = jeu_data.get("chemin", "") if isinstance(jeu_data, dict) else ""
                    return self.collection_mgr.ajouter_oeuvre(jeu_data, chemin)
                return True
        except Exception as e:
            print(f"❌ [API] Erreur dans ajouter_exemplaire : {e}", flush=True)
            return False

    def _remplacer_exemplaire(self, replace_id, plan, destination=None, nom_custom=None, progress_callback=None):
        """Remplace un exemplaire existant en reconstruisant réellement le bag,
        avec le même identifiant que l'ancien (pour que la collection le remplace, pas le duplique)."""
        try:
            print(f"\n♻️ [API] Remplacement de l'exemplaire {replace_id}...", flush=True)

            ancien = self.collection_mgr.get_exemplaire(replace_id)
            if ancien:
                self.collection_mgr._chemin_exemplaire_autorise(ancien.get("dossier_exemplaire"))

            if isinstance(plan, dict):
                plan["id"] = replace_id

            resultat = self._construire_exemplaire(plan, destination, nom_custom, progress_callback)
            ancien_dossier = ancien.get("dossier_exemplaire") if ancien else None
            nouveau_dossier = resultat.get("dossier_exemplaire") if resultat else None
            if (resultat.get("succes") and ancien_dossier and nouveau_dossier
                    and os.path.abspath(ancien_dossier) != os.path.abspath(nouveau_dossier)
                    and os.path.isdir(ancien_dossier)
                    and self.collection_mgr._dossier_exemplaire_autorise(ancien_dossier)):
                import shutil
                shutil.rmtree(ancien_dossier)
            return resultat
        except Exception as e:
            print(f"❌ [API] Erreur dans remplacer_exemplaire : {e}", flush=True)
            return {
                "succes": False,
                "validation": [{"ok": False, "nom": "Erreur système", "detail": str(e)}],
                "error": str(e)
            }

    def remplacer_exemplaire(self, replace_id, plan, destination=None, nom_custom=None):
        """Point d'entrée synchrone conservé pour la compatibilité."""
        if self._collection_error:
            return {"succes": False, "error": "collection_unreadable", "message": "Bibliothèque en mode protection."}
        with self._operations_ecriture_lock:
            return self._remplacer_exemplaire(replace_id, plan, destination, nom_custom)

    def creer_paquet(self, config):
        """Conservé pour rétrocompatibilité."""
        return self.construire_exemplaire(config)

    def get_collection(self):
        """Récupère la collection d'exemplaires, en filtrant ceux dont le dossier n'existe plus."""
        try:
            items = [
                decorer_exemplaire(self.metadata_service, item)
                for item in self.collection_mgr.charger_collection_verifiee()
            ]
            self._collection_error = None
            return items
        except Exception as e:
            print(f"❌ [API] Erreur get_collection : {e}", flush=True)
            self._collection_error = {
                "code": "collection_unreadable",
                "message": "Impossible de lire la bibliothèque. Aucun Exemplaire n’a été supprimé.",
                "technical_detail": str(e),
                "location": "racine de données Détenir",
                "recoverable": True,
            }
            return {"ok": False, "error": dict(self._collection_error)}

    def get_parametres(self):
        try:
            return self.parametres_mgr.get_parametres()
        except Exception as e:
            print(f"❌ [API] Erreur get_parametres : {e}", flush=True)
            return {}

    def get_locales(self):
        """Charge une seule fois les catalogues locaux autorisés pour le frontend."""
        try:
            dossier = (resolve_resource_root() / "static" / "locales").resolve()
            resultat = {}
            for langue in ("fr", "en"):
                chemin = (dossier / f"{langue}.json").resolve()
                if chemin.parent != dossier:
                    raise ValueError("Catalogue de langue non autorisé.")
                resultat[langue] = json.loads(chemin.read_text(encoding="utf-8"))
            return resultat
        except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as erreur:
            print(f"❌ [API] Erreur get_locales : {erreur}", flush=True)
            return {"erreur": str(erreur)}

    def sauvegarder_parametres(self, parametres):
        try:
            parametres = self.third_party_mgr.normaliser_parametres(parametres)
            return self.parametres_mgr.sauvegarder_parametres(parametres)
        except Exception as e:
            print(f"❌ [API] Erreur sauvegarder_parametres : {e}", flush=True)
            return {"erreur": str(e)}

    def get_third_party_status(self):
        """Retourne uniquement l'état de détection des intégrations optionnelles."""
        try:
            return self.third_party_mgr.get_status()
        except Exception as erreur:
            self._console("ERROR", "external_tool", f"Détection des outils tiers impossible : {erreur}")
            return {"arrr_enabled": False, "warning_acknowledged": False, "tools": [], "error": str(erreur)}

    def lancer_outil_tiers(self, tool_id, context):
        """Lance explicitement un outil tiers dans une opération isolée."""
        def executer(journal):
            try:
                journal(f"Lancement manuel de {tool_id} en staging…", 1, 1)
                resultat = self.third_party_mgr.run_tool(tool_id, context)
                for ligne in resultat.get("logs", []):
                    journal(ligne, 1, 1)
                return {"succes": resultat.get("success", False), **resultat}
            except (OSError, PermissionError, ValueError) as erreur:
                return {"succes": False, "erreur": self.third_party_mgr._redact_error(erreur)}

        try:
            return self._demarrer_operation("external_tool", executer, exclusif=True)
        except (PermissionError, ValueError) as erreur:
            return {"succes": False, "erreur": str(erreur)}

    def rejeter_staging_outil_tiers(self, staging_id):
        try:
            with self._operations_ecriture_lock:
                return {"succes": self.third_party_mgr.reject_staging(staging_id)}
        except Exception as erreur:
            return {"succes": False, "erreur": str(erreur)}

    def publier_staging_outil_tiers(self, staging_id, destination):
        """Valide puis publie un staging vers un dossier vide choisi explicitement."""
        def publier(journal):
            try:
                journal("Validation du staging…", 1, 3)
                resultat = self.third_party_mgr.publish_staging(staging_id, destination)
                journal("Vérification de la copie temporaire…", 2, 3)
                journal("Publication terminée.", 3, 3)
                return {"succes": True, **resultat}
            except (OSError, ValueError) as erreur:
                return {"succes": False, "erreur": self.third_party_mgr._redact_error(erreur)}

        return self._demarrer_operation("external_tool", publier, exclusif=True)

    def get_stagings_outils_tiers(self):
        try:
            return self.third_party_mgr.list_stagings()
        except Exception as erreur:
            return {"erreur": self.third_party_mgr._redact_error(erreur)}

    def get_exemplaire(self, item_id):
        """Récupère un exemplaire par son identifiant."""
        try:
            item = self.collection_mgr.get_exemplaire(item_id)
            return decorer_exemplaire(self.metadata_service, item) if item else None
        except Exception as e:
            print(f"❌ [API] Erreur get_exemplaire : {e}", flush=True)
            return None

    def get_orphelins(self):
        """Expose les exemplaires masqués dont le dossier doit être restauré ou supprimé."""
        try:
            return self.collection_mgr.lister_orphelins()
        except Exception as e:
            print(f"❌ [API] Erreur get_orphelins : {e}", flush=True)
            return []

    def restaurer_orphelin(self, item_id, nouveau_dossier=None):
        if self._collection_error:
            return {"succes": False, "erreur": "La collection est en mode protection."}
        try:
            with self._operations_ecriture_lock:
                return self.collection_mgr.restaurer_orphelin(item_id, nouveau_dossier)
        except Exception as e:
            print(f"❌ [API] Erreur restaurer_orphelin : {e}", flush=True)
            return {"succes": False, "erreur": str(e)}

    def supprimer_historique_orphelin(self, item_id):
        if self._collection_error:
            return False
        try:
            with self._operations_ecriture_lock:
                item = self.collection_mgr.get_exemplaire(item_id)
                if not item or (item.get("dossier_exemplaire") and os.path.isdir(item["dossier_exemplaire"])):
                    return False
                return bool(self._supprimer_exemplaire_cycle_vie(item_id).get("succes"))
        except Exception as e:
            print(f"❌ [API] Erreur supprimer_historique_orphelin : {e}", flush=True)
            return False

    def supprimer_exemplaire(self, item_id):
        """Point d'entrée synchrone historique pour les intégrations."""
        if self._collection_error:
            return False
        try:
            with self._operations_ecriture_lock:
                return bool(self._supprimer_exemplaire_cycle_vie(item_id).get("succes"))
        except Exception as e:
            print(f"❌ [API] Erreur supprimer_exemplaire : {e}", flush=True)
            return False

    def _nettoyer_cache_exemplaire(self, item_id):
        """Ne touche qu'au cache explicitement indexé par exemplaire."""
        racine = os.path.realpath(os.path.join(str(self._chemins_donnees_actifs().cache), "exemplaires"))
        cible = os.path.realpath(os.path.join(racine, str(item_id)))
        if os.path.commonpath([racine, cible]) != racine or os.path.basename(cible) != str(item_id):
            raise ValueError("Identifiant de cache non sûr")
        if os.path.islink(cible):
            raise ValueError("Cache d’exemplaire lié symboliquement")
        if os.path.isdir(cible):
            shutil.rmtree(cible)
            return True
        return False

    def _supprimer_exemplaire_cycle_vie(self, item_id, progress_callback=None, transaction=None):
        journal = progress_callback or (lambda *_: None)
        erreurs = []
        transaction = transaction or self.collection_mgr.preparer_suppression(item_id)
        if not transaction.get("succes"):
            return transaction
        journal("Exemplaire retiré de la bibliothèque…", 2, 6)
        try:
            versions = self._gestionnaire_versions().supprimer_exemplaire(item_id, journal)
            erreurs.extend(versions.get("erreurs") or [])
        except Exception as erreur:
            versions = {"succes": False, "erreurs": [str(erreur)]}
            erreurs.append(f"Versions : {erreur}")
        try:
            audits_supprimes = self._historique_audits().supprimer_exemplaire(item_id)
            journal("Historique d’audits nettoyé…", 5, 6)
        except Exception as erreur:
            audits_supprimes = 0
            erreurs.append(f"Audits : {erreur}")
        try:
            cache_supprime = self._nettoyer_cache_exemplaire(item_id)
        except Exception as erreur:
            cache_supprime = False
            erreurs.append(f"Cache d’exemplaire : {erreur}")
        if not erreurs:
            try:
                self.collection_mgr.finaliser_suppression(transaction)
            except Exception as erreur:
                erreurs.append(f"Dossier de l’Exemplaire : {erreur}")
        journal("Nettoyage terminé." if not erreurs else "Nettoyage incomplet, récupération conservée.", 6, 6)
        self._recuperations_demarrage = self._indexer_recuperations(
            self.collection_mgr.recuperer_transactions_abandonnees()
        )
        return {
            "succes": not erreurs,
            "partiel": bool(erreurs),
            "exemplaire_retire": True,
            "versions": versions,
            "audits_supprimes": audits_supprimes,
            "cache_exemplaire_supprime": cache_supprime,
            "caches_partages_conserves": True,
            "erreurs": erreurs,
            "erreur": "; ".join(erreurs) if erreurs else None,
            "recuperation_requise": bool(erreurs),
        }

    def demarrer_suppression_exemplaire(self, item_id):
        return self._demarrer_operation(
            "suppression",
            lambda journal: self._supprimer_exemplaire_cycle_vie(item_id, journal),
            exclusif=True,
        )

    def demarrer_recuperation_suppression(self, recovery_id):
        recuperation = self._recuperation_par_id(recovery_id)
        if not recuperation or recuperation.get("etat") != "a_nettoyer":
            return self._demarrer_operation(
                "suppression",
                lambda _: {"succes": False, "erreur": "Cette récupération ne peut pas être nettoyée automatiquement."},
                exclusif=True,
            )
        marqueur = os.path.join(os.path.dirname(recuperation["chemin"]), str(recovery_id))
        try:
            with open(marqueur, encoding="utf-8") as fichier:
                donnees = __import__("json").load(fichier)
            transaction = {
                "succes": True,
                "item": {"id": donnees.get("item_id")},
                "trash_path": donnees.get("trash_path"),
                "marker_path": marqueur,
            }
            item_id = donnees.get("item_id")
        except Exception as erreur:
            return self._demarrer_operation(
                "suppression",
                lambda _: {"succes": False, "erreur": f"Marqueur illisible : {erreur}"},
                exclusif=True,
            )
        return self._demarrer_operation(
            "suppression",
            lambda journal: self._supprimer_exemplaire_cycle_vie(item_id, journal, transaction),
            exclusif=True,
        )

    def exporter_collection(self):
        """Produit une copie JSON portable de l'index de collection."""
        try:
            self._console("INFO", "maintenance", "Export de l’index de collection…")
            chemin = self.collection_mgr.exporter_collection()
            self._console("SUCCESS", "maintenance", "Export de l’index terminé.")
            return {"succes": True, "chemin": chemin}
        except Exception as erreur:
            self._console("ERROR", "maintenance", f"Export impossible : {erreur}")
            return {"succes": False, "erreur": str(erreur)}

    def sauvegarder_donnees_locales(self):
        """Archive les index et réglages locaux, sans recopier les bags volumineux."""
        try:
            self._console("INFO", "maintenance", "Sauvegarde des données locales…")
            chemin = self.collection_mgr.sauvegarder_donnees_locales()
            self._console("SUCCESS", "maintenance", "Sauvegarde des données locales terminée.")
            return {"succes": True, "chemin": chemin}
        except Exception as erreur:
            self._console("ERROR", "maintenance", f"Sauvegarde impossible : {erreur}")
            return {"succes": False, "erreur": str(erreur)}

    def ouvrir_dossier_exemplaire(self, item_id):
        """Demande au système d'ouvrir le dossier local d'un exemplaire."""
        try:
            exemplaire = self.collection_mgr.get_exemplaire(item_id)
            dossier = exemplaire.get("dossier_exemplaire") if exemplaire else None
            if not dossier or not os.path.isdir(dossier):
                return {"succes": False, "erreur": "Le dossier de cet exemplaire est introuvable."}
            if sys.platform == "darwin":
                subprocess.Popen(["open", dossier])
            elif os.name == "nt":
                os.startfile(dossier)
            else:
                subprocess.Popen(["xdg-open", dossier])
            return {"succes": True}
        except Exception as erreur:
            return {"succes": False, "erreur": str(erreur)}

    def _resoudre_document_exemplaire(self, item_id, document):
        """Résout un document du contexte Exemplaire à partir d'une liste fermée.

        Le futur outil Documentation pourra étendre explicitement ce contexte,
        sans transformer l'API en lecteur de chemin arbitraire.
        """
        if document not in DOCUMENTS_MARKDOWN_EXEMPLAIRE:
            raise ValueError("Document non autorisé.")
        exemplaire = self.collection_mgr.get_exemplaire(item_id)
        dossier = self.collection_mgr._chemin_exemplaire_autorise(
            exemplaire.get("dossier_exemplaire") if exemplaire else None
        )
        chemin = os.path.realpath(os.path.join(dossier, document))
        if os.path.commonpath([os.path.realpath(dossier), chemin]) != os.path.realpath(dossier):
            raise ValueError("Document non autorisé.")
        if not os.path.isfile(chemin):
            raise FileNotFoundError("Document introuvable dans l’Exemplaire.")
        return chemin

    def ouvrir_document_exemplaire(self, item_id, document):
        """Ouvre un document humain livré avec un exemplaire BagIt.

        La liste fermée évite que l'interface transforme cette méthode en
        ouvreur de chemin arbitraire.
        """
        try:
            chemin = self._resoudre_document_exemplaire(item_id, document)
            if sys.platform == "darwin":
                subprocess.Popen(["open", chemin])
            elif os.name == "nt":
                os.startfile(chemin)
            else:
                subprocess.Popen(["xdg-open", chemin])
            return {"succes": True}
        except Exception as erreur:
            return {"succes": False, "erreur": str(erreur)}

    def lire_document_exemplaire(self, item_id, document):
        """Lit un document humain autorisé pour le lecteur interne, sans écrire.

        ``document`` est volontairement une valeur de liste blanche : cette
        API ne peut pas servir de lecteur de fichiers arbitraires.
        """
        try:
            chemin = self._resoudre_document_exemplaire(item_id, document)
            with open(chemin, "r", encoding="utf-8") as fichier:
                contenu = fichier.read()
            return {"succes": True, "document": document, "contenu": contenu}
        except (OSError, UnicodeError) as erreur:
            return {"succes": False, "erreur": f"Document illisible : {erreur}"}
        except Exception as erreur:
            return {"succes": False, "erreur": str(erreur)}

    def lire_document_aide(self, document):
        """Lit une page d'aide embarquée depuis une liste blanche fermée."""
        try:
            if document not in DOCUMENTS_MARKDOWN_AIDE:
                raise ValueError("Document d’aide non autorisé.")
            dossier = (resolve_resource_root() / "docs").resolve()
            chemin = (dossier / document).resolve()
            if chemin.parent != dossier or not chemin.is_file():
                raise FileNotFoundError("Document d’aide introuvable.")
            contenu = chemin.read_text(encoding="utf-8")
            return {"succes": True, "document": document, "contenu": contenu}
        except (OSError, UnicodeError) as erreur:
            return {"succes": False, "erreur": f"Document d’aide illisible : {erreur}"}
        except Exception as erreur:
            return {"succes": False, "erreur": str(erreur)}

    def preparer_materialisation(self, item_id, destination):
        """Prépare une copie externe sans modifier l'Exemplaire géré."""
        try:
            self._console(
                "INFO",
                "materialisation",
                f"Destination choisie : {os.path.abspath(destination) if destination else 'non renseignée'}.",
            )
            self._console("INFO", "materialisation", "Préparation de la destination…")
            exemplaire = self.collection_mgr.get_exemplaire(item_id)
            dossier = self.collection_mgr._chemin_exemplaire_autorise(
                exemplaire.get("dossier_exemplaire") if exemplaire else None
            )
            self._verifier_destination_materialisation(destination)
            resultat = preparer_copie(dossier, destination)
            self._console("SUCCESS", "materialisation", "La destination est prête.")
            return resultat
        except Exception as erreur:
            self._console("ERROR", "materialisation", f"Destination refusée : {erreur}")
            return {"succes": False, "erreur": str(erreur)}

    def _verifier_destination_materialisation(self, destination):
        if not destination:
            raise ValueError("Choisis un dossier de destination accessible.")
        racine_data = os.path.realpath(self._chemins_donnees_actifs().racine)
        cible = os.path.realpath(os.path.abspath(destination))
        try:
            dans_data = os.path.commonpath([racine_data, cible]) == racine_data
        except ValueError:
            dans_data = False
        if dans_data:
            raise ValueError("Choisis une destination en dehors de la racine de données Détenir.")
        return cible

    def _materialiser_exemplaire(self, item_id, destination, progress_callback=None):
        try:
            self._console(
                "INFO",
                "materialisation",
                f"Copie vers {os.path.abspath(destination) if destination else 'une destination non renseignée'}.",
            )
            exemplaire = self.collection_mgr.get_exemplaire(item_id)
            if not exemplaire:
                raise ValueError("Exemplaire introuvable.")
            dossier = self.collection_mgr._chemin_exemplaire_autorise(
                exemplaire.get("dossier_exemplaire")
            )
            self._verifier_destination_materialisation(destination)
            return materialiser_copie(
                dossier,
                destination,
                exemplaire=exemplaire,
                progress_callback=progress_callback,
            )
        except Exception as erreur:
            self._console("INFO", "materialisation", "Nettoyage des fichiers temporaires…")
            self._console("ERROR", "materialisation", f"Matérialisation interrompue : {erreur}")
            return {"succes": False, "erreur": str(erreur)}

    def materialiser_exemplaire(self, item_id, destination):
        """Point d'entrée synchrone conservé pour les contrôles et intégrations."""
        with self._operations_ecriture_lock:
            return self._materialiser_exemplaire(item_id, destination)

    def demarrer_materialisation(self, item_id, destination):
        return self._demarrer_operation(
            "materialisation",
            lambda journal: self._materialiser_exemplaire(item_id, destination, journal),
            exclusif=True,
        )

    def get_diagnostic(self):
        """Diagnostic local, volontairement concis et sans modification."""
        self._console("INFO", "maintenance", "Diagnostic local démarré.")
        chemins = self._chemins_donnees_actifs()
        racine = chemins.racine
        environnement = diagnostiquer_environnement(racine)
        lecture = racine.is_dir() and os.access(racine, os.R_OK)
        ecriture = False
        erreur_ecriture = None
        try:
            descripteur, temporaire = tempfile.mkstemp(prefix=".diagnostic-", dir=racine)
            os.close(descripteur)
            os.unlink(temporaire)
            ecriture = True
        except OSError as erreur:
            erreur_ecriture = str(erreur)
        collection_presente = chemins.collection.is_file()
        collection_lisible = True
        erreur_collection = None
        nombre = 0
        try:
            nombre = len(self.collection_mgr.charger_collection())
        except Exception as erreur:
            collection_lisible = False
            erreur_collection = str(erreur)
        resultat = {
            "succes": True,
            "dossier_donnees": str(racine),
            "racine": {
                "existe": racine.is_dir(),
                "lecture": lecture,
                "ecriture": ecriture,
                "erreur_ecriture": erreur_ecriture,
            },
            "collection": {
                "presente": collection_presente,
                "lisible": collection_lisible,
                "erreur": erreur_collection,
            },
            "verrou": {
                "etat": "occupe_par_cette_instance" if self._data_lock.held else "indisponible",
                "chemin_logique": "verrou de la racine Détenir",
            },
            "migration": dict(self._migration_donnees),
            "exemplaires_indexes": nombre if collection_lisible else None,
            "recuperations_a_examiner": len(self._recuperations_demarrage),
            "version_python": sys.version.split()[0],
            "version_detenir": APP_VERSION,
            "systeme": {
                "nom": platform.system(),
                "version": platform.release(),
                "architecture": platform.machine(),
            },
            "dependances": environnement["dependances"],
        }
        niveau = "SUCCESS" if lecture and ecriture and collection_lisible else "WARNING"
        self._console(niveau, "maintenance", "Diagnostic local terminé.")
        return resultat

    def _choisir_destination_diagnostic(self):
        """Sélecteur natif : aucun chemin d'export ne provient du JavaScript."""
        window = webview.windows[0]
        resultat = window.create_file_dialog(
            webview.FileDialog.SAVE,
            save_filename="detenir-diagnostic.json",
            file_types=("Fichier JSON (*.json)",),
        )
        return resultat[0] if resultat else None

    def exporter_diagnostic(self):
        """Exporte un sous-ensemble expurgé du diagnostic vers un fichier choisi."""
        try:
            destination = self._choisir_destination_diagnostic()
            if not destination:
                return {"succes": False, "annule": True}
            chemin = ecrire_diagnostic_export(
                self.get_diagnostic(),
                destination,
                self._chemins_donnees_actifs().racine,
            )
            self._console("SUCCESS", "maintenance", "Diagnostic de support exporté.")
            return {"succes": True, "chemin": chemin}
        except Exception as erreur:
            self._console("ERROR", "maintenance", f"Export du diagnostic impossible : {erreur}")
            return {"succes": False, "erreur": str(erreur)}

    def ouvrir_dossier_donnees(self):
        """Ouvre uniquement la racine persistante déterminée par Détenir."""
        try:
            dossier = str(self._chemins_donnees_actifs().racine)
            if sys.platform == "darwin":
                subprocess.Popen(["open", dossier])
            elif os.name == "nt":
                os.startfile(dossier)
            else:
                subprocess.Popen(["xdg-open", dossier])
            return {"succes": True, "dossier": dossier}
        except Exception as erreur:
            return {"succes": False, "erreur": str(erreur)}


def resolve_html_path():
    """Détermine le chemin absolu vers le fichier HTML."""
    base_dir = str(resolve_resource_root())

    # Check dans le dossier static/
    static_html = os.path.join(base_dir, 'static', 'index.html')
    if os.path.exists(static_html):
        return static_html

    # Check à la racine
    root_html = os.path.join(base_dir, 'index.html')
    if os.path.exists(root_html):
        return root_html

    return 'static/index.html'


def creer_application_web():
    """Sert l'interface avec une route d'accueil explicite et reproductible."""
    racine_static = Path(resolve_html_path()).resolve().parent
    application = bottle.Bottle()

    @application.route('/')
    @application.route('/<file:path>')
    def servir_interface(file='index.html'):
        return bottle.static_file(file, root=str(racine_static))

    return application


if __name__ == '__main__':
    try:
        api = Api()
    except DataRootError as erreur:
        webview.create_window(
            title="Détenir — démarrage impossible",
            html=(
                "<main style='font-family:sans-serif;max-width:620px;margin:48px auto;padding:24px'>"
                "<h1>Détenir ne peut pas démarrer</h1>"
                f"<p>{html.escape(str(erreur))}</p>"
                "<p>Aucune donnée n’a été écrasée. Fermez l’autre instance ou examinez les dossiers en conflit.</p>"
                "</main>"
            ),
            width=620,
            height=420,
        )
        webview.start(debug=False)
    else:
        fenetre_principale = webview.create_window(
            title='Détenir',
            url=creer_application_web(),
            js_api=api,
            width=540,
            height=820,
            resizable=True
        )
        fenetre_principale.events.closing += api.confirmer_fermeture_si_operation
        try:
            webview.start(debug=False)
        finally:
            api.close()
