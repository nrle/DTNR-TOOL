"""Chemins persistants, migration V1 et verrou mono-instance de Détenir."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import threading


DATA_DIR_ENV = "DETENIR_DATA_DIR"
DATA_SCHEMA_VERSION = 1
DATA_MARKER = ".detenir-data.json"
_LOCK_REGISTRY = {}
_LOCK_REGISTRY_GUARD = threading.Lock()


class DataRootError(RuntimeError):
    """Erreur empêchant l'utilisation sûre de la racine persistante."""

    code = "data_root_error"


class DataRootConflictError(DataRootError):
    code = "data_root_conflict"


class DataRootLockedError(DataRootError):
    code = "data_root_locked"


def _absolu(chemin):
    return Path(chemin).expanduser().resolve()


def racine_donnees_par_defaut(platform=None, environnement=None, home=None):
    """Retourne la racine conventionnelle sans créer de dossier."""
    environnement = os.environ if environnement is None else environnement
    override = str(environnement.get(DATA_DIR_ENV) or "").strip()
    if override:
        return _absolu(override)

    platform = platform or sys.platform
    home = _absolu(home or Path.home())
    if platform == "darwin":
        return home / "Library" / "Application Support" / "Detenir"
    if platform.startswith("win"):
        local = environnement.get("LOCALAPPDATA")
        return _absolu(local) / "Detenir" if local else home / "AppData" / "Local" / "Detenir"
    xdg = str(environnement.get("XDG_DATA_HOME") or "").strip()
    return (_absolu(xdg) if xdg else home / ".local" / "share") / "detenir"


@dataclass(frozen=True)
class CheminsDonnees:
    racine: Path

    @classmethod
    def creer(cls, racine=None, **plateforme):
        cible = _absolu(racine) if racine is not None else racine_donnees_par_defaut(**plateforme)
        if cible == Path(cible.anchor):
            raise ValueError("La racine de données Détenir ne peut pas être la racine du système.")
        if cible.exists() and not cible.is_dir():
            raise ValueError("La racine de données Détenir désigne un fichier.")
        return cls(cible)

    @property
    def collection(self): return self.racine / "collection.json"

    @property
    def parametres(self): return self.racine / "parametres.json"

    @property
    def audits(self): return self.racine / "audits.json"

    @property
    def exemplaires(self): return self.racine / "exemplaires"

    @property
    def versions(self): return self.racine / "versions"

    @property
    def cache(self): return self.racine / "cache"

    @property
    def cache_metadata(self): return self.cache / "metadata"

    @property
    def cache_sources(self): return self.cache / "sources"

    @property
    def cache_exemplaires(self): return self.cache / "exemplaires"

    @property
    def cache_outils_tiers(self): return self.cache / "third_party"

    @property
    def rapports(self): return self.racine / "rapports"

    @property
    def exports(self): return self.racine / "exports"

    @property
    def sauvegardes(self): return self.racine / "sauvegardes"

    @property
    def marqueur(self): return self.racine / DATA_MARKER


def ancienne_racine_donnees(racine_projet=None):
    projet = _absolu(racine_projet or Path(__file__).resolve().parents[1])
    return projet / "data"


def _ignore_migration(dossier, noms):
    relatif = Path(dossier).name
    ignores = set()
    if relatif == "data":
        ignores.update(
            nom for nom in noms
            if nom.startswith((".collection-", ".parametres-", ".audits-"))
        )
    if relatif == "versions":
        ignores.update(nom for nom in noms if nom.startswith(".versions-"))
    if "metadata" in Path(dossier).parts or "sources" in Path(dossier).parts:
        ignores.update(nom for nom in noms if nom.startswith(".") and nom.endswith((".json", ".asset")))
    if relatif and len(relatif) == 2 and all(caractere in "0123456789abcdef" for caractere in relatif):
        ignores.update(nom for nom in noms if ".tmp-" in nom)
    # Les stagings Arrrr sont temporaires, expérimentaux et récupérables depuis
    # leur source. Ils ne sont pas publiés comme données durables par migration.
    if relatif == "cache" and "third_party" in noms:
        ignores.add("third_party")
    return ignores


def _inventaire(racine):
    inventaire = {}
    if not Path(racine).is_dir():
        return inventaire
    for dossier, sous_dossiers, fichiers in os.walk(racine, followlinks=False):
        sous_dossiers.sort()
        fichiers.sort()
        ignores = _ignore_migration(dossier, sous_dossiers)
        sous_dossiers[:] = [nom for nom in sous_dossiers if nom not in ignores]
        for nom in [*sous_dossiers, *fichiers]:
            chemin = Path(dossier) / nom
            relatif = chemin.relative_to(racine).as_posix()
            if _ignore_migration(dossier, [nom]):
                continue
            infos = chemin.lstat()
            if stat.S_ISLNK(infos.st_mode):
                raise DataRootError(f"Migration refusée : lien symbolique détecté ({relatif}).")
            if stat.S_ISDIR(infos.st_mode):
                continue
            if not stat.S_ISREG(infos.st_mode):
                raise DataRootError(f"Migration refusée : fichier spécial détecté ({relatif}).")
            calcul = hashlib.sha256()
            with chemin.open("rb") as flux:
                for bloc in iter(lambda: flux.read(1024 * 1024), b""):
                    calcul.update(bloc)
            inventaire[relatif] = {"size": infos.st_size, "sha256": calcul.hexdigest()}
    return inventaire


def _chemin_migre(valeur, ancienne, nouvelle):
    if not isinstance(valeur, str) or not os.path.isabs(valeur):
        return valeur
    try:
        relatif = Path(os.path.realpath(valeur)).relative_to(Path(os.path.realpath(ancienne)))
    except ValueError:
        return valeur
    return str(nouvelle / relatif)


def _adapter_chemins_indexes(staging, ancienne, nouvelle):
    """Adapte uniquement les chemins de dossiers gérés, jamais les provenances."""
    for nom in ("collection.json", "audits.json"):
        chemin = Path(staging) / nom
        if not chemin.is_file():
            continue
        with chemin.open(encoding="utf-8") as flux:
            donnees = json.load(flux)

        def parcourir(valeur):
            if isinstance(valeur, dict):
                return {
                    cle: _chemin_migre(item, ancienne, nouvelle) if cle == "dossier_exemplaire" else parcourir(item)
                    for cle, item in valeur.items()
                }
            if isinstance(valeur, list):
                return [parcourir(item) for item in valeur]
            return valeur

        donnees = parcourir(donnees)
        temporaire = chemin.with_name(f".{nom}.migration")
        with temporaire.open("w", encoding="utf-8") as flux:
            json.dump(donnees, flux, indent=2, ensure_ascii=False)
            flux.flush()
            os.fsync(flux.fileno())
        os.replace(temporaire, chemin)


def _ecrire_marqueur(racine, origine, inventaire):
    marqueur = Path(racine) / DATA_MARKER
    contenu = {
        "schema_version": DATA_SCHEMA_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "origin": origine,
        "migrated_files": len(inventaire),
    }
    with marqueur.open("w", encoding="utf-8") as flux:
        json.dump(contenu, flux, indent=2, ensure_ascii=False)
        flux.flush()
        os.fsync(flux.fileno())


def _lire_marqueur(chemin):
    try:
        with Path(chemin).open(encoding="utf-8") as flux:
            contenu = json.load(flux)
        if not isinstance(contenu, dict) or contenu.get("schema_version") != DATA_SCHEMA_VERSION:
            raise ValueError("version de marqueur invalide")
        return contenu
    except (OSError, ValueError, json.JSONDecodeError) as erreur:
        raise DataRootConflictError(f"Le marqueur de la racine Détenir est illisible : {erreur}") from erreur


def preparer_racine_donnees(chemins, ancienne=None, rechercher_ancienne=True):
    """Crée ou migre la racine par copie vérifiée et publication atomique."""
    chemins = chemins if isinstance(chemins, CheminsDonnees) else CheminsDonnees.creer(chemins)
    destination = chemins.racine
    ancienne = _absolu(ancienne or ancienne_racine_donnees()) if rechercher_ancienne else None
    if ancienne is not None and destination == ancienne:
        raise DataRootConflictError("La nouvelle racine doit être distincte de l’ancien dossier data.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    ancienne_presente = bool(ancienne and ancienne.is_dir() and any(ancienne.iterdir()))
    destination_presente = destination.is_dir() and any(destination.iterdir())

    if chemins.marqueur.is_file():
        _lire_marqueur(chemins.marqueur)
        return {"status": "ready", "root": str(destination), "legacy": str(ancienne) if ancienne else None}
    if destination_presente and ancienne_presente:
        raise DataRootConflictError(
            "L’ancien dossier data et la nouvelle racine contiennent tous deux des données. "
            "Aucune fusion automatique n’a été effectuée."
        )
    if destination_presente:
        _inventaire(destination)
        _ecrire_marqueur(destination, "existing", _inventaire(destination))
        return {"status": "adopted", "root": str(destination), "legacy": str(ancienne) if ancienne else None}
    if not ancienne_presente:
        destination.mkdir(parents=True, exist_ok=True)
        _ecrire_marqueur(destination, "new", {})
        return {"status": "created", "root": str(destination), "legacy": str(ancienne) if ancienne else None}

    staging = destination.parent / f".{destination.name}.migration-staging"
    if staging.exists():
        shutil.rmtree(staging)
    try:
        shutil.copytree(ancienne, staging, symlinks=True, ignore=_ignore_migration)
        source_inventory = _inventaire(ancienne)
        if _inventaire(staging) != source_inventory:
            raise DataRootError("La copie de migration ne correspond pas à l’ancien dossier data.")
        _adapter_chemins_indexes(staging, ancienne, destination)
        _ecrire_marqueur(staging, "legacy_copy", source_inventory)
        if destination.exists():
            os.rmdir(destination)
        os.replace(staging, destination)
    except Exception:
        # Le staging est conservé pour diagnostic ; la relance le reconstruira
        # depuis l’ancien dossier, qui n’est jamais modifié.
        raise
    return {"status": "migrated", "root": str(destination), "legacy": str(ancienne)}


class VerrouRacineDonnees:
    """Verrou fichier natif, réentrant uniquement dans le même processus."""

    def __init__(self, racine):
        self.racine = _absolu(racine)
        self.chemin = self.racine.parent / f".{self.racine.name}.instance.lock"
        self._registry_key = (os.getpid(), str(self.racine))
        self._released = True

    def acquire(self):
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        with _LOCK_REGISTRY_GUARD:
            partage = _LOCK_REGISTRY.get(self._registry_key)
            if partage:
                partage["references"] += 1
                self._released = False
                return self
            try:
                flux = self.chemin.open("a+b")
            except OSError as erreur:
                raise DataRootError(f"Le verrou de la racine Détenir est inaccessible : {erreur}") from erreur
            try:
                if os.name == "nt":
                    import msvcrt
                    flux.seek(0)
                    if flux.tell() == flux.seek(0, os.SEEK_END):
                        flux.write(b"0")
                        flux.flush()
                    flux.seek(0)
                    msvcrt.locking(flux.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(flux.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except (OSError, BlockingIOError) as erreur:
                flux.close()
                raise DataRootLockedError(
                    "Cette racine de données est déjà utilisée par une autre instance de Détenir."
                ) from erreur
            _LOCK_REGISTRY[self._registry_key] = {"stream": flux, "references": 1}
            self._released = False
        return self

    def release(self):
        if self._released:
            return
        with _LOCK_REGISTRY_GUARD:
            partage = _LOCK_REGISTRY.get(self._registry_key)
            if not partage:
                self._released = True
                return
            partage["references"] -= 1
            if partage["references"] <= 0:
                flux = partage["stream"]
                try:
                    if os.name == "nt":
                        import msvcrt
                        flux.seek(0)
                        msvcrt.locking(flux.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(flux.fileno(), fcntl.LOCK_UN)
                finally:
                    flux.close()
                    _LOCK_REGISTRY.pop(self._registry_key, None)
            self._released = True

    @property
    def held(self):
        return not self._released

    def __enter__(self): return self.acquire()

    def __exit__(self, *_): self.release()

    def __del__(self):
        try:
            self.release()
        except Exception:
            pass
