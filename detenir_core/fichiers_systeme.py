"""Règles communes pour les fichiers parasites créés automatiquement par l’OS."""

from __future__ import annotations

import os
from typing import Iterable, Tuple


FICHIERS_SYSTEME_IGNORES = frozenset({
    ".DS_Store",
    ".localized",
    "Thumbs.db",
    "desktop.ini",
})
_NOMS_INSENSIBLES_A_LA_CASSE = frozenset({"thumbs.db", "desktop.ini"})


def est_fichier_systeme_non_significatif(chemin_ou_nom) -> bool:
    """Reconnaît un fichier OS sans effectuer ni proposer sa suppression."""
    nom = str(os.fspath(chemin_ou_nom) if chemin_ou_nom is not None else "")
    nom = nom.replace("\\", "/").rsplit("/", 1)[-1]
    return (
        nom in FICHIERS_SYSTEME_IGNORES
        or nom.lower() in _NOMS_INSENSIBLES_A_LA_CASSE
        or nom.startswith("._")
    )


def filtrer_fichiers_significatifs(noms: Iterable[str]) -> Tuple[str, ...]:
    return tuple(nom for nom in noms if not est_fichier_systeme_non_significatif(nom))


def ignorer_fichiers_systeme(_dossier: str, noms: Iterable[str]) -> Tuple[str, ...]:
    """Callback ``shutil.copytree`` : les copies techniques restent propres."""
    return tuple(nom for nom in noms if est_fichier_systeme_non_significatif(nom))
