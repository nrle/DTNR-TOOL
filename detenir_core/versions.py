import hashlib
import json
import os
import shutil
import tempfile
import threading
import uuid
import re
import stat
from datetime import datetime, timezone
from pathlib import Path

from .audit import auditer_exemplaire
from .fichiers_systeme import (
    est_fichier_systeme_non_significatif,
    ignorer_fichiers_systeme,
)
from .securite import verifier_chemin_exemplaire_autorise

VERSION_SCHEMA = 1
MODES = {"complete", "deduplique"}
CATEGORIES_CHANGEMENT = {
    "mise_a_jour_officielle",
    "correctif_officiel",
    "ajout_documentaire",
    "ajout_communautaire",
    "memoire_joueur",
    "configuration_locale",
    "renommage_deplacement",
    "suppression_volontaire",
    "autre_volontaire",
}
_INDEX_LOCK = threading.Lock()


def _maintenant_iso():
    return datetime.now(timezone.utc).isoformat()


def _id_securise(valeur, libelle):
    valeur = str(valeur or "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,160}", valeur):
        raise ValueError(f"{libelle} invalide")
    return valeur


def _hachage(chemin):
    calcul = hashlib.sha256()
    with open(chemin, "rb") as fichier:
        while True:
            bloc = fichier.read(1024 * 1024)
            if not bloc:
                break
            calcul.update(bloc)
    return calcul.hexdigest()


def _iterer_fichiers(dossier):
    for racine, dossiers, fichiers in os.walk(dossier):
        dossiers.sort()
        for nom in sorted(fichiers):
            if est_fichier_systeme_non_significatif(nom):
                continue
            chemin = os.path.join(racine, nom)
            relatif = os.path.relpath(chemin, dossier).replace(os.sep, "/")
            yield relatif, chemin


class GestionnaireVersions:
    def __init__(self, racine_data):
        self.racine_data = os.path.abspath(racine_data)
        self.racine = os.path.join(self.racine_data, "versions")
        self.index_path = os.path.join(self.racine, "index.json")
        self.blobs = os.path.join(self.racine, "blobs")
        self.copies = os.path.join(self.racine, "copies")

    def verifier_chemin_exemplaire_autorise(self, chemin):
        return verifier_chemin_exemplaire_autorise(chemin, self.racine_data)

    def _charger(self):
        if not os.path.exists(self.index_path):
            return {"schema_version": VERSION_SCHEMA, "exemplaires": {}}
        try:
            with open(self.index_path, encoding="utf-8") as fichier:
                donnees = json.load(fichier)
            if not isinstance(donnees, dict) or not isinstance(donnees.get("exemplaires"), dict):
                raise ValueError("index de versions invalide")
            return donnees
        except (OSError, ValueError, json.JSONDecodeError) as erreur:
            raise RuntimeError(f"Index de versions illisible : {erreur}") from erreur

    def _sauvegarder(self, donnees):
        os.makedirs(self.racine, exist_ok=True)
        temporaire = None
        try:
            descripteur, temporaire = tempfile.mkstemp(
                prefix=".versions-", suffix=".json", dir=self.racine
            )
            with os.fdopen(descripteur, "w", encoding="utf-8") as fichier:
                json.dump(donnees, fichier, indent=2, ensure_ascii=False)
                fichier.flush()
                os.fsync(fichier.fileno())
            os.replace(temporaire, self.index_path)
        finally:
            if temporaire and os.path.exists(temporaire):
                os.unlink(temporaire)

    def lister(self, exemplaire_id):
        donnees = self._charger()
        return list(donnees["exemplaires"].get(str(exemplaire_id), []))

    def resumes(self):
        donnees = self._charger()
        return {
            item_id: {
                "nombre": len(versions),
                "derniere": versions[-1] if versions else None,
            }
            for item_id, versions in donnees["exemplaires"].items()
            if isinstance(versions, list)
        }

    @staticmethod
    def _empreintes_referencees(donnees):
        empreintes = set()
        for versions in donnees.get("exemplaires", {}).values():
            if not isinstance(versions, list):
                continue
            for version in versions:
                for infos in (version.get("fichiers") or {}).values():
                    empreinte = infos.get("sha256") if isinstance(infos, dict) else None
                    if isinstance(empreinte, str) and re.fullmatch(r"[0-9a-f]{64}", empreinte):
                        empreintes.add(empreinte)
        return empreintes

    def supprimer_exemplaire(self, exemplaire_id, progress_callback=None):
        """Retire versions et copies sans supprimer un blob encore partagé."""
        item_id = _id_securise(exemplaire_id, "Identifiant d’exemplaire")
        journal = progress_callback or (lambda *_: None)
        erreurs = []
        with _INDEX_LOCK:
            donnees = self._charger()
            versions = donnees["exemplaires"].pop(item_id, [])
            if versions:
                self._sauvegarder(donnees)
            journal("Index des versions mis à jour…", 3, 6)

            references = self._empreintes_referencees(donnees)
            blobs_supprimes = 0
            blobs_partages = 0
            if os.path.isdir(self.blobs):
                for dossier, _, fichiers in os.walk(self.blobs):
                    for nom in fichiers:
                        if not re.fullmatch(r"[0-9a-f]{64}", nom):
                            continue
                        if nom in references:
                            blobs_partages += 1
                            continue
                        chemin = os.path.join(dossier, nom)
                        try:
                            os.unlink(chemin)
                            blobs_supprimes += 1
                        except OSError as erreur:
                            erreurs.append(f"Bloc {nom[:12]}… : {erreur}")

            copies_supprimees = False
            dossier_copies = os.path.realpath(os.path.join(self.copies, item_id))
            racine_copies = os.path.realpath(self.copies)
            if os.path.commonpath([racine_copies, dossier_copies]) != racine_copies:
                raise RuntimeError("Chemin de copies de versions non sûr")
            if os.path.isdir(dossier_copies):
                try:
                    shutil.rmtree(dossier_copies)
                    copies_supprimees = True
                except OSError as erreur:
                    erreurs.append(f"Copies complètes : {erreur}")
            journal("Données de versions nettoyées…", 4, 6)
        return {
            "succes": not erreurs,
            "versions_supprimees": len(versions) if isinstance(versions, list) else 0,
            "copies_supprimees": copies_supprimees,
            "blobs_supprimes": blobs_supprimes,
            "blobs_partages_conserves": blobs_partages,
            "erreurs": erreurs,
        }

    def _copier_blob(self, chemin, empreinte):
        cible = os.path.join(self.blobs, empreinte[:2], empreinte)
        if not os.path.isfile(cible):
            os.makedirs(os.path.dirname(cible), exist_ok=True)
            temporaire = cible + f".tmp-{uuid.uuid4().hex}"
            shutil.copy2(chemin, temporaire)
            if _hachage(temporaire) != empreinte:
                os.unlink(temporaire)
                raise RuntimeError("Échec de vérification d’un fichier dédupliqué")
            try:
                os.replace(temporaire, cible)
            finally:
                if os.path.exists(temporaire):
                    os.unlink(temporaire)
        return cible

    def creer(self, exemplaire, mode, raison="Point de restauration", classifications=None):
        mode = str(mode)
        if mode not in MODES:
            raise ValueError("Mode de versionnement invalide")
        dossier = exemplaire.get("dossier_exemplaire")
        if not dossier or not os.path.isdir(dossier):
            raise ValueError("Dossier d’exemplaire introuvable")
        dossier = self.verifier_chemin_exemplaire_autorise(dossier)
        rapport = auditer_exemplaire(exemplaire)
        if rapport["statut"] != "sain":
            raise RuntimeError("Une version restaurable ne peut être créée qu’à partir d’un bag sain")

        item_id = _id_securise(exemplaire.get("id"), "Identifiant d’exemplaire")
        version_id = str(uuid.uuid4())
        enregistrement = {
            "schema_version": VERSION_SCHEMA,
            "id": version_id,
            "exemplaire_id": item_id,
            "titre": exemplaire.get("titre", "Sans titre"),
            "cree_le": _maintenant_iso(),
            "mode": mode,
            "raison": str(raison or "Point de restauration"),
            "classifications": classifications or {},
            "nombre_fichiers": 0,
            "taille_octets": 0,
        }

        if mode == "complete":
            cible = os.path.join(self.copies, item_id, version_id)
            os.makedirs(os.path.dirname(cible), exist_ok=True)
            shutil.copytree(dossier, cible, ignore=ignorer_fichiers_systeme)
            enregistrement["copie"] = os.path.relpath(cible, self.racine).replace(os.sep, "/")
            fichiers = list(_iterer_fichiers(cible))
            enregistrement["nombre_fichiers"] = len(fichiers)
            enregistrement["taille_octets"] = sum(os.path.getsize(path) for _, path in fichiers)
        else:
            inventaire = {}
            for relatif, chemin in _iterer_fichiers(dossier):
                empreinte = _hachage(chemin)
                taille = os.path.getsize(chemin)
                infos_stat = os.stat(chemin)
                self._copier_blob(chemin, empreinte)
                inventaire[relatif] = {
                    "sha256": empreinte,
                    "taille": taille,
                    "mode": stat.S_IMODE(infos_stat.st_mode),
                    "mtime_ns": infos_stat.st_mtime_ns,
                }
                enregistrement["taille_octets"] += taille
            enregistrement["nombre_fichiers"] = len(inventaire)
            enregistrement["fichiers"] = inventaire

        with _INDEX_LOCK:
            donnees = self._charger()
            donnees["exemplaires"].setdefault(item_id, []).append(enregistrement)
            donnees["mis_a_jour_le"] = _maintenant_iso()
            self._sauvegarder(donnees)
        return enregistrement

    def _reconstruire(self, version, destination):
        if version["mode"] == "complete":
            source = os.path.join(self.racine, *version["copie"].split("/"))
            if (
                os.path.commonpath([self.racine, os.path.abspath(source)]) != self.racine
                or not os.path.isdir(source)
            ):
                raise RuntimeError("Copie complète de la version introuvable")
            shutil.copytree(source, destination, dirs_exist_ok=True)
            return
        for relatif, infos in version.get("fichiers", {}).items():
            if ".." in Path(relatif).parts or Path(relatif).is_absolute():
                raise RuntimeError("Chemin non sûr dans l’inventaire de version")
            empreinte = infos["sha256"]
            if not re.fullmatch(r"[0-9a-f]{64}", str(empreinte)):
                raise RuntimeError(f"Empreinte de version invalide : {relatif}")
            blob = os.path.join(self.blobs, empreinte[:2], empreinte)
            if not os.path.isfile(blob) or _hachage(blob) != empreinte:
                raise RuntimeError(f"Bloc de version absent ou corrompu : {relatif}")
            cible = os.path.join(destination, *relatif.split("/"))
            os.makedirs(os.path.dirname(cible), exist_ok=True)
            shutil.copy2(blob, cible)
            if isinstance(infos.get("mode"), int):
                os.chmod(cible, infos["mode"])
            if isinstance(infos.get("mtime_ns"), int):
                os.utime(cible, ns=(infos["mtime_ns"], infos["mtime_ns"]))

    def restaurer(self, exemplaire, version_id):
        versions = self.lister(exemplaire.get("id"))
        version = next((item for item in versions if item.get("id") == str(version_id)), None)
        if not version:
            raise ValueError("Version demandée introuvable")
        dossier = self.verifier_chemin_exemplaire_autorise(
            exemplaire.get("dossier_exemplaire")
        )
        if not dossier or not os.path.isdir(os.path.dirname(dossier)):
            raise ValueError("Destination de l’exemplaire inaccessible")
        parent = os.path.dirname(dossier)
        staging = tempfile.mkdtemp(prefix=f".{os.path.basename(dossier)}.restore-", dir=parent)
        sauvegarde = f"{dossier}.avant-restauration-{uuid.uuid4().hex}"
        try:
            self._reconstruire(version, staging)
            rapport = auditer_exemplaire({
                "id": exemplaire.get("id"),
                "titre": exemplaire.get("titre"),
                "dossier_exemplaire": staging,
            })
            if rapport["statut"] != "sain":
                raise RuntimeError(f"Version reconstruite invalide : {rapport['resume']}")
            os.replace(dossier, sauvegarde)
            try:
                os.replace(staging, dossier)
            except Exception:
                os.replace(sauvegarde, dossier)
                raise
            shutil.rmtree(sauvegarde, ignore_errors=True)
            return version
        finally:
            if os.path.isdir(staging):
                shutil.rmtree(staging, ignore_errors=True)


def approuver_changements(exemplaire, rapport, classifications, note, gestionnaire, mode):
    if rapport.get("statut") != "altere":
        raise ValueError("Seul un audit altéré peut être approuvé")
    classifications = classifications if isinstance(classifications, dict) else {}
    chemins = (
        list(rapport.get("manquants") or [])
        + list(rapport.get("modifies") or [])
        + list(rapport.get("supplementaires") or [])
        + list(rapport.get("tags_manquants") or [])
        + list(rapport.get("tags_modifies") or [])
        + list(rapport.get("tags_supplementaires") or [])
        + [
            f"{item.get('ancien', '')} → {item.get('nouveau', '')}"
            for item in (rapport.get("deplacements") or [])
        ]
    )
    if not chemins:
        raise ValueError("Aucun changement de contenu à approuver")
    normalisees = {}
    for chemin in chemins:
        categorie = classifications.get(chemin)
        if categorie not in CATEGORIES_CHANGEMENT:
            raise ValueError(f"Classification manquante ou invalide pour {chemin}")
        normalisees[chemin] = categorie

    dossier = gestionnaire.verifier_chemin_exemplaire_autorise(
        exemplaire.get("dossier_exemplaire")
    )
    parent = os.path.dirname(dossier)
    staging = tempfile.mkdtemp(prefix=f".{os.path.basename(dossier)}.approval-", dir=parent)
    sauvegarde = f"{dossier}.avant-approbation-{uuid.uuid4().hex}"
    remplace = False
    try:
        shutil.copytree(
            dossier, staging, dirs_exist_ok=True, ignore=ignorer_fichiers_systeme
        )
        journal = os.path.join(staging, "JOURNAL.md")
        with open(journal, "a", encoding="utf-8") as fichier:
            fichier.write(
                f"\n## {_maintenant_iso()} — Modifications approuvées\n"
                f"{str(note or 'Modification volontaire approuvée.')}\n\n"
            )
            for chemin, categorie in normalisees.items():
                fichier.write(f"- {chemin} : {categorie}\n")
        changements_path = os.path.join(staging, "CHANGEMENTS.json")
        historique = []
        if os.path.isfile(changements_path):
            try:
                with open(changements_path, encoding="utf-8") as fichier:
                    historique = json.load(fichier).get("approbations", [])
            except Exception:
                historique = []
        historique.append({
            "approuve_le": _maintenant_iso(),
            "note": str(note or ""),
            "classifications": normalisees,
        })
        with open(changements_path, "w", encoding="utf-8") as fichier:
            json.dump(
                {"schema_version": VERSION_SCHEMA, "approbations": historique},
                fichier,
                indent=2,
                ensure_ascii=False,
            )
        import bagit
        metadata_dir = os.path.join(staging, "metadata")
        metadata_backup = None
        try:
            if os.path.isdir(metadata_dir):
                metadata_backup = tempfile.mkdtemp(
                    prefix=f".{os.path.basename(staging)}.metadata-",
                    dir=os.path.dirname(staging),
                )
                metadata_backup_dir = os.path.join(metadata_backup, "metadata")
                os.replace(metadata_dir, metadata_backup_dir)
            bagit.Bag(staging).save(manifests=True)
        finally:
            if metadata_backup and os.path.isdir(os.path.join(metadata_backup, "metadata")):
                os.makedirs(os.path.dirname(metadata_dir), exist_ok=True)
                os.replace(os.path.join(metadata_backup, "metadata"), metadata_dir)
                shutil.rmtree(metadata_backup, ignore_errors=True)
        verification = auditer_exemplaire({
            "id": exemplaire.get("id"),
            "titre": exemplaire.get("titre"),
            "dossier_exemplaire": staging,
        })
        if verification["statut"] != "sain":
            raise RuntimeError(f"Nouvelle référence invalide : {verification['resume']}")
        os.replace(dossier, sauvegarde)
        try:
            os.replace(staging, dossier)
            remplace = True
        except Exception:
            os.replace(sauvegarde, dossier)
            raise
        version = gestionnaire.creer(
            exemplaire,
            mode,
            raison="Modifications approuvées",
            classifications=normalisees,
        )
        shutil.rmtree(sauvegarde, ignore_errors=True)
        return version
    except Exception:
        if remplace and os.path.isdir(sauvegarde):
            if os.path.isdir(dossier):
                shutil.rmtree(dossier)
            os.replace(sauvegarde, dossier)
        elif os.path.isdir(sauvegarde) and not os.path.isdir(dossier):
            os.replace(sauvegarde, dossier)
        raise
    finally:
        if os.path.isdir(staging):
            shutil.rmtree(staging, ignore_errors=True)
