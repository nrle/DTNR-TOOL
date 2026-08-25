import os
import json
import shutil
import tempfile
import uuid
import zipfile
import threading
from datetime import datetime
from .journal import lire, charger_etats_exemplaire
from .audit import auditer_exemplaire
from .securite import verifier_chemin_exemplaire_autorise
from .chemins import CheminsDonnees

SCHEMA_VERSION = 1
_COLLECTION_LOCK = threading.RLock()


class CollectionManager:
    def __init__(self, filepath=None):
        if filepath is None:
            self.filepath = str(CheminsDonnees.creer().collection)
        else:
            self.filepath = filepath

    def charger_collection(self):
        """Charge la liste des œuvres sauvegardées depuis le fichier JSON."""
        if not os.path.exists(self.filepath):
            return []
        try:
            with open(self.filepath, "r", encoding="utf-8") as f:
                collection = json.load(f)
            if not isinstance(collection, list):
                raise ValueError("la racine JSON n'est pas une liste")
            return collection
        except (OSError, ValueError, json.JSONDecodeError) as error:
            raise RuntimeError(f"Collection illisible, aucune donnée n'a été modifiée : {error}") from error

    def charger_collection_verifiee(self):
        """Retourne les exemplaires présents sur disque sans effacer l'historique orphelin."""
        collection = self.charger_collection()
        exemplaires_presents = []
        for item in collection:
            dossier = item.get("dossier_exemplaire")
            if not dossier or not os.path.isdir(dossier):
                print(f"⚠️ Exemplaire orphelin masqué (dossier introuvable) : {item.get('titre')}", flush=True)
                continue
            exemplaires_presents.append(item)
        return exemplaires_presents

    def lister_orphelins(self):
        """Retourne les entrées conservées dont le dossier n'est plus disponible."""
        return [
            item for item in self.charger_collection()
            if not item.get("dossier_exemplaire") or not os.path.isdir(item["dossier_exemplaire"])
        ]

    def sauvegarder_collection(self, collection):
        """Sauvegarde atomiquement la collection complète dans le fichier JSON."""
        fichier_temporaire = None
        with _COLLECTION_LOCK:
            try:
                os.makedirs(os.path.dirname(self.filepath), exist_ok=True)
                descripteur, fichier_temporaire = tempfile.mkstemp(
                    prefix=".collection-", suffix=".json", dir=os.path.dirname(self.filepath)
                )
                with os.fdopen(descripteur, "w", encoding="utf-8") as f:
                    json.dump(collection, f, indent=4, ensure_ascii=False)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(fichier_temporaire, self.filepath)
                return True
            except Exception as e:
                print(f"Erreur de sauvegarde de la collection : {e}", flush=True)
                return False
            finally:
                if fichier_temporaire and os.path.exists(fichier_temporaire):
                    os.unlink(fichier_temporaire)

    def exporter_collection(self, dossier_destination=None):
        """Exporte une copie JSON lisible de la collection sans la modifier."""
        collection = self.charger_collection()
        dossier_destination = dossier_destination or os.path.join(
            os.path.dirname(self.filepath), "exports"
        )
        os.makedirs(dossier_destination, exist_ok=True)
        horodatage = datetime.now().strftime("%Y%m%d-%H%M%S")
        destination = os.path.join(dossier_destination, f"collection-{horodatage}.json")
        temporaire = None
        try:
            descripteur, temporaire = tempfile.mkstemp(
                prefix=".collection-export-", suffix=".json", dir=dossier_destination
            )
            with os.fdopen(descripteur, "w", encoding="utf-8") as fichier:
                json.dump(collection, fichier, indent=4, ensure_ascii=False)
                fichier.flush()
                os.fsync(fichier.fileno())
            os.replace(temporaire, destination)
            return destination
        finally:
            if temporaire and os.path.exists(temporaire):
                os.unlink(temporaire)

    def sauvegarder_donnees_locales(self, dossier_destination=None):
        """Crée une archive ZIP des données locales légères de Détenir.

        Les bags et versions peuvent être volumineux : ils ne sont pas copiés
        ici. L'archive contient l'index et les réglages nécessaires pour les
        retrouver, ainsi que les audits s'ils existent.
        """
        dossier_donnees = os.path.dirname(self.filepath)
        dossier_destination = dossier_destination or os.path.join(
            dossier_donnees, "sauvegardes"
        )
        os.makedirs(dossier_destination, exist_ok=True)
        horodatage = datetime.now().strftime("%Y%m%d-%H%M%S")
        destination = os.path.join(dossier_destination, f"detenir-sauvegarde-{horodatage}.zip")
        temporaire = None
        fichiers = [
            (self.filepath, "collection.json"),
            (os.path.join(dossier_donnees, "parametres.json"), "parametres.json"),
            (os.path.join(dossier_donnees, "audits.json"), "audits.json"),
        ]
        try:
            descripteur, temporaire = tempfile.mkstemp(
                prefix=".detenir-sauvegarde-", suffix=".zip", dir=dossier_destination
            )
            os.close(descripteur)
            with zipfile.ZipFile(temporaire, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for chemin, nom_archive in fichiers:
                    if os.path.isfile(chemin):
                        archive.write(chemin, nom_archive)
            os.replace(temporaire, destination)
            return destination
        finally:
            if temporaire and os.path.exists(temporaire):
                os.unlink(temporaire)

    def ajouter_oeuvre(self, config, chemin_exemplaire=""):
        """Ajoute un exemplaire dans la collection en respectant la structure HTML."""
        with _COLLECTION_LOCK:
            return self._ajouter_oeuvre(config, chemin_exemplaire)

    def _ajouter_oeuvre(self, config, chemin_exemplaire=""):
        collection = self.charger_collection()

        oeuvre_info = config.get("oeuvre", {})
        titre = oeuvre_info.get("titre", "Sans titre")

        # Identifiant unique slugifié ou généré
        item_id = str(config.get("id") or uuid.uuid4())

        date_crea = datetime.now().strftime("%d/%m/%Y")

        # Mise en forme des composants pour le passeport de l'exemplaire
        composants_fiches = []
        for c in config.get("composants", []):
            if isinstance(c, dict) and c.get("checked", True):
                composants_fiches.append({
                    "nom": c.get("nom") or c.get("chemin", ""),
                    "provenance": c.get("provenance", c.get("type", "inconnu")),
                    "type": c.get("type", "inconnu"),
                })

        oeuvre_data = {
            "schema_version": SCHEMA_VERSION,
            "id": item_id,
            "titre": titre,
            "editeur": oeuvre_info.get("developpeur", "Inconnu"),
            "version": oeuvre_info.get("version"),
            "langues": oeuvre_info.get("langues", []),
            "date": date_crea,
            "source": config.get("source", "GOG / Local"),
            "sources_donnees": config.get("sources_donnees", []),
            "support_materialisation": config.get("support_materialisation", ""),
            "statut": config.get("statut", "full"),
            "dossier_source": config.get("dossier_source", ""),
            "dossier_exemplaire": chemin_exemplaire,
            "composants": composants_fiches,
            "journal_texte": lire(os.path.join(chemin_exemplaire, "JOURNAL.md")) if chemin_exemplaire else ""
        }

        # Remplacement si l'exemplaire existe déjà avec le même ID
        collection = [item for item in collection if str(item.get("id")) != item_id]
        collection.append(oeuvre_data)

        if not self.sauvegarder_collection(collection):
            raise OSError("Impossible d'enregistrer la collection")
        return oeuvre_data

    def restaurer_orphelin(self, item_id, nouveau_dossier=None):
        """Rétablit uniquement le bag sain portant l'identité stable attendue."""
        with _COLLECTION_LOCK:
            collection = self.charger_collection()
            for item in collection:
                if str(item.get("id")) != str(item_id):
                    continue
                dossier = nouveau_dossier or item.get("dossier_exemplaire")
                if not dossier or not os.path.isdir(dossier):
                    return {"succes": False, "erreur": "Le dossier choisi est introuvable."}
                try:
                    dossier = self._chemin_exemplaire_autorise(dossier)
                    if os.path.islink(dossier):
                        raise ValueError("Un lien symbolique ne peut pas être réassocié.")
                    for racine, dossiers, fichiers in os.walk(dossier, followlinks=False):
                        if any(os.path.islink(os.path.join(racine, nom)) for nom in dossiers + fichiers):
                            raise ValueError("Le dossier contient un lien symbolique non autorisé.")
                    rapport = auditer_exemplaire({**item, "dossier_exemplaire": dossier})
                    if rapport.get("statut") != "sain":
                        raise ValueError(f"Le dossier n’est pas un BagIt sain : {rapport.get('resume', 'contrôle impossible')}")
                    etats = charger_etats_exemplaire(dossier)
                    identite = str(etats[-1].get("exemplar_id") or "") if etats else ""
                    attendue = os.path.basename(os.path.normpath(item.get("dossier_exemplaire") or ""))
                    candidate = os.path.basename(os.path.normpath(dossier))
                    identite_legacy = identite.startswith(f".{candidate}.staging-")
                    if not identite or (identite != candidate and not identite_legacy) or candidate != attendue:
                        raise ValueError("L’identité stable du dossier ne correspond pas à cet Exemplaire.")
                    item["dossier_exemplaire"] = dossier
                except (OSError, RuntimeError, ValueError) as erreur:
                    return {"succes": False, "erreur": str(erreur)}
                if not self.sauvegarder_collection(collection):
                    return {"succes": False, "erreur": "Impossible d’enregistrer la réassociation."}
                return {"succes": True, "dossier": dossier}
            return {"succes": False, "erreur": "Exemplaire introuvable dans la collection."}

    def supprimer_historique_orphelin(self, item_id):
        """Supprime seulement une entrée orpheline, jamais un dossier encore présent."""
        item = self.get_exemplaire(item_id)
        if not item or (item.get("dossier_exemplaire") and os.path.isdir(item["dossier_exemplaire"])):
            return False
        return self.supprimer_exemplaire(item_id)

    def _dossier_exemplaire_autorise(self, dossier):
        """Limite les suppressions aux exemplaires gérés par cette installation."""
        try:
            self._chemin_exemplaire_autorise(dossier)
            return True
        except ValueError:
            return False

    def _chemin_exemplaire_autorise(self, dossier):
        return verifier_chemin_exemplaire_autorise(
            dossier, os.path.dirname(os.path.abspath(self.filepath))
        )

    def recuperer_transactions_abandonnees(self):
        """Récupère seulement les backups dont la cible est absente.

        Les staging et les conflits sont laissés intacts et explicitement
        signalés : une récupération ne doit jamais supprimer la seule copie
        disponible ni choisir arbitrairement entre deux états.
        """
        racine = os.path.join(os.path.dirname(os.path.abspath(self.filepath)), "exemplaires")
        if not os.path.isdir(racine):
            return []
        with _COLLECTION_LOCK:
            return self._recuperer_transactions_abandonnees(racine)

    def _recuperer_transactions_abandonnees(self, racine):
        resultats = []
        for nom in sorted(os.listdir(racine)):
            chemin = os.path.join(racine, nom)
            if not os.path.isdir(chemin):
                continue
            if ".suppression-" in nom:
                marqueur = chemin + ".json"
                base = nom.split(".suppression-", 1)[0]
                resultat = {
                    "etat": "a_examiner",
                    "nature": "suppression",
                    "chemin": chemin,
                    "explication": "Une suppression précédente n’a pas terminé son nettoyage.",
                    "raison_non_automatique": "Détenir ne supprime jamais un dossier ambigu sans preuve transactionnelle.",
                }
                if os.path.isfile(marqueur):
                    try:
                        with open(marqueur, encoding="utf-8") as fichier:
                            transaction = json.load(fichier)
                        original = self._chemin_exemplaire_autorise(transaction.get("original_path"))
                        attendu = os.path.realpath(chemin)
                        declare = os.path.realpath(transaction.get("trash_path") or "")
                        item_present = self.get_exemplaire(transaction.get("item_id"))
                        if declare != attendu:
                            raise ValueError("Le marqueur ne désigne pas ce dossier.")
                        if item_present and not os.path.exists(original):
                            os.replace(chemin, original)
                            os.unlink(marqueur)
                            resultat.update(
                                etat="restaure", chemin=original,
                                explication="La suppression interrompue avant retrait de l’index a été annulée.",
                                raison_non_automatique="",
                            )
                        elif not item_present:
                            resultat.update(
                                etat="a_nettoyer",
                                recovery_id=os.path.basename(marqueur),
                                explication="L’Exemplaire est retiré de la collection, mais des fichiers restent à nettoyer.",
                                raison_non_automatique="Le nettoyage peut être volumineux et doit reprendre en tâche de fond.",
                            )
                    except (OSError, ValueError, json.JSONDecodeError) as erreur:
                        resultat["raison_non_automatique"] = f"Marqueur invalide ou incohérent : {erreur}"
                resultats.append(resultat)
                continue
            cible = None
            nature = None
            if nom.startswith(".") and ".backup-" in nom:
                cible = nom[1:].split(".backup-", 1)[0]
                nature = "backup_publication"
            elif ".avant-restauration-" in nom:
                cible = nom.split(".avant-restauration-", 1)[0].lstrip(".")
                nature = "backup_restauration"
            elif ".avant-approbation-" in nom:
                cible = nom.split(".avant-approbation-", 1)[0].lstrip(".")
                nature = "backup_approbation"
            elif nom.startswith(".") and ".staging-" in nom:
                resultats.append({
                    "etat": "a_examiner", "nature": "staging", "chemin": chemin,
                    "explication": "Une zone de travail temporaire est restée après une interruption.",
                    "raison_non_automatique": "Son contenu peut être la seule copie d’un travail non publié.",
                })
                continue
            else:
                continue

            destination = os.path.join(racine, cible) if cible else None
            if destination and not os.path.exists(destination):
                os.replace(chemin, destination)
                resultats.append({"etat": "restaure", "nature": nature, "chemin": destination,
                                  "explication": "La sauvegarde certaine a été restaurée automatiquement."})
            else:
                resultats.append({"etat": "a_examiner", "nature": nature, "chemin": chemin, "cible": destination,
                                  "explication": "Deux états concurrents existent pour le même Exemplaire.",
                                  "raison_non_automatique": "Détenir ne peut pas choisir de façon fiable lequel conserver."})
        return resultats

    @staticmethod
    def _ecrire_json_atomique(chemin, donnees):
        temporaire = None
        try:
            descripteur, temporaire = tempfile.mkstemp(prefix=".suppression-", suffix=".json", dir=os.path.dirname(chemin))
            with os.fdopen(descripteur, "w", encoding="utf-8") as fichier:
                json.dump(donnees, fichier, indent=2, ensure_ascii=False)
                fichier.flush()
                os.fsync(fichier.fileno())
            os.replace(temporaire, chemin)
        finally:
            if temporaire and os.path.exists(temporaire):
                os.unlink(temporaire)

    def preparer_suppression(self, item_id):
        """Retire atomiquement l'entrée et place son dossier en quarantaine."""
        with _COLLECTION_LOCK:
            collection = self.charger_collection()
            item = next((element for element in collection if str(element.get("id")) == str(item_id)), None)
            if not item:
                return {"succes": False, "erreur": "Exemplaire introuvable."}
            dossier = item.get("dossier_exemplaire")
            corbeille = marqueur = None
            if dossier and os.path.exists(dossier):
                dossier = self._chemin_exemplaire_autorise(dossier)
                corbeille = f"{dossier}.suppression-{uuid.uuid4().hex}"
                os.replace(dossier, corbeille)
                marqueur = corbeille + ".json"
                try:
                    self._ecrire_json_atomique(marqueur, {
                        "schema_version": 1, "item_id": str(item_id),
                        "original_path": dossier, "trash_path": corbeille,
                        "state": "prepared", "created_at": datetime.now().isoformat(),
                    })
                except Exception:
                    os.replace(corbeille, dossier)
                    raise
            nouvelle = [element for element in collection if str(element.get("id")) != str(item_id)]
            if not self.sauvegarder_collection(nouvelle):
                if corbeille and os.path.exists(corbeille):
                    os.replace(corbeille, dossier)
                if marqueur and os.path.exists(marqueur):
                    os.unlink(marqueur)
                return {"succes": False, "erreur": "Impossible de mettre à jour la collection."}
            if marqueur:
                self._ecrire_json_atomique(marqueur, {
                    "schema_version": 1, "item_id": str(item_id),
                    "original_path": dossier, "trash_path": corbeille,
                    "state": "index_removed", "created_at": datetime.now().isoformat(),
                })
            return {"succes": True, "item": item, "trash_path": corbeille, "marker_path": marqueur}

    def finaliser_suppression(self, transaction):
        corbeille = transaction.get("trash_path")
        marqueur = transaction.get("marker_path")
        if corbeille and os.path.exists(corbeille):
            racine = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(self.filepath)), "exemplaires"))
            cible = os.path.realpath(corbeille)
            if os.path.commonpath([racine, cible]) != racine or ".suppression-" not in os.path.basename(corbeille):
                raise ValueError("Dossier de nettoyage non sûr")
            shutil.rmtree(corbeille)
        if marqueur and os.path.isfile(marqueur):
            os.unlink(marqueur)
        return True

    def get_exemplaire(self, item_id):
        """Récupère un exemplaire unique par son ID."""
        collection = self.charger_collection()
        for item in collection:
            if str(item.get("id")) == str(item_id):
                return item
        return None

    def supprimer_exemplaire(self, item_id):
        """Supprime un exemplaire du fichier JSON ainsi que ses fichiers sur le disque."""
        with _COLLECTION_LOCK:
            return self._supprimer_exemplaire(item_id)

    def _supprimer_exemplaire(self, item_id):
        transaction = self.preparer_suppression(item_id)
        if not transaction.get("succes"):
            return False
        try:
            self.finaliser_suppression(transaction)
        except OSError as erreur:
            print(f"⚠️ Dossier retiré de la collection mais nettoyage incomplet : {erreur}", flush=True)
            return False
        return True
