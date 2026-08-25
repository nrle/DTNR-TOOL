"""Maintenance sûre des seules données temporaires reconstruisibles."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import stat
import uuid

from .chemins import CheminsDonnees
from .securite import verifier_chemin_dans_racine


CACHES_RECONSTRUISIBLES = ("metadata", "sources", "exemplaires")
CACHES_PROTEGES = ("third_party",)


class CacheMaintenanceError(RuntimeError):
    """Signale qu'un cache ne peut pas être nettoyé sans garantie suffisante."""


def _inventorier_cache(cible: Path, racine_cache: Path):
    """Valide un cache sans suivre de lien et retourne fichiers/octet."""
    verifier_chemin_dans_racine(cible, racine_cache)
    if cible.is_symlink():
        raise CacheMaintenanceError(f"Nettoyage refusé : lien symbolique ({cible.name}).")
    if not cible.exists():
        return 0, 0
    if not cible.is_dir():
        raise CacheMaintenanceError(f"Nettoyage refusé : cache non répertoire ({cible.name}).")

    fichiers = 0
    octets = 0
    for dossier, sous_dossiers, noms in os.walk(cible, followlinks=False):
        for nom in [*sous_dossiers, *noms]:
            chemin = Path(dossier) / nom
            infos = chemin.lstat()
            relatif = chemin.relative_to(racine_cache)
            if stat.S_ISLNK(infos.st_mode):
                raise CacheMaintenanceError(f"Nettoyage refusé : lien symbolique ({relatif}).")
            if stat.S_ISDIR(infos.st_mode):
                continue
            if not stat.S_ISREG(infos.st_mode):
                raise CacheMaintenanceError(f"Nettoyage refusé : fichier spécial ({relatif}).")
            fichiers += 1
            octets += infos.st_size
    return fichiers, octets


def vider_caches_reconstruisibles(chemins):
    """Supprime uniquement les caches explicitement reconstruisibles.

    Les cibles sont publiées dans une quarantaine atomique avant suppression.
    Le dossier ``third_party`` n'est jamais inclus : il peut contenir des
    données de récupération transactionnelle.
    """
    chemins = chemins if isinstance(chemins, CheminsDonnees) else CheminsDonnees.creer(chemins)
    racine = chemins.racine
    racine_cache = chemins.cache
    resultat = {
        "ok": False,
        "succes": False,
        "files_removed": 0,
        "bytes_freed": 0,
        "caches": list(CACHES_RECONSTRUISIBLES),
        "protected": list(CACHES_PROTEGES),
        "errors": [],
    }

    try:
        verifier_chemin_dans_racine(racine_cache, racine)
        if racine_cache.is_symlink():
            raise CacheMaintenanceError("Nettoyage refusé : la racine du cache est un lien symbolique.")
        if not racine_cache.exists():
            resultat.update(ok=True, succes=True)
            return resultat
        if not racine_cache.is_dir():
            raise CacheMaintenanceError("Nettoyage refusé : la racine du cache n'est pas un répertoire.")

        cibles = [
            (nom, getattr(chemins, f"cache_{nom}"))
            for nom in CACHES_RECONSTRUISIBLES
        ]
        inventaire = {}
        for nom, cible in cibles:
            inventaire[nom] = _inventorier_cache(cible, racine_cache)

        presentes = [(nom, cible) for nom, cible in cibles if cible.exists()]
        if not presentes:
            resultat.update(ok=True, succes=True)
            return resultat

        quarantaine = racine_cache / f".cleanup-{uuid.uuid4().hex}"
        verifier_chemin_dans_racine(quarantaine, racine_cache)
        quarantaine.mkdir(mode=0o700)
        deplaces = []
        try:
            for nom, cible in presentes:
                destination = quarantaine / nom
                os.replace(cible, destination)
                deplaces.append((cible, destination))
        except Exception:
            for cible, destination in reversed(deplaces):
                if destination.exists() and not cible.exists():
                    os.replace(destination, cible)
            quarantaine.rmdir()
            raise

        shutil.rmtree(quarantaine)
        resultat.update(
            ok=True,
            succes=True,
            files_removed=sum(inventaire[nom][0] for nom, _ in presentes),
            bytes_freed=sum(inventaire[nom][1] for nom, _ in presentes),
        )
    except (OSError, ValueError, CacheMaintenanceError) as erreur:
        resultat["errors"].append(str(erreur))
    return resultat


def mesurer_caches_reconstruisibles(chemins):
    """Mesure les mêmes cibles explicites que le nettoyage, sans les modifier."""
    chemins = chemins if isinstance(chemins, CheminsDonnees) else CheminsDonnees.creer(chemins)
    resultat = {
        "ok": False,
        "succes": False,
        "files": 0,
        "bytes": 0,
        "caches": list(CACHES_RECONSTRUISIBLES),
        "protected": list(CACHES_PROTEGES),
        "errors": [],
    }
    try:
        verifier_chemin_dans_racine(chemins.cache, chemins.racine)
        if chemins.cache.is_symlink():
            raise CacheMaintenanceError("Mesure refusée : la racine du cache est un lien symbolique.")
        if not chemins.cache.exists():
            resultat.update(ok=True, succes=True)
            return resultat
        if not chemins.cache.is_dir():
            raise CacheMaintenanceError("Mesure refusée : la racine du cache n'est pas un répertoire.")
        inventaire = [
            _inventorier_cache(getattr(chemins, f"cache_{nom}"), chemins.cache)
            for nom in CACHES_RECONSTRUISIBLES
        ]
        resultat.update(
            ok=True,
            succes=True,
            files=sum(item[0] for item in inventaire),
            bytes=sum(item[1] for item in inventaire),
        )
    except (OSError, ValueError, CacheMaintenanceError) as erreur:
        resultat["errors"].append(str(erreur))
    return resultat
