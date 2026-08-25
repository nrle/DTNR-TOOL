"""Diagnostic de démarrage sans dépendance externe ni ouverture de fenêtre."""

from __future__ import annotations

import importlib.metadata
import importlib.util
import os
from pathlib import Path
import platform
import sys

from .chemins import CheminsDonnees


DEPENDANCES_OBLIGATOIRES = {
    "webview": "pywebview",
    "bagit": "bagit",
}


class DependancesManquantesError(RuntimeError):
    """Signale un environnement Python incomplet avant le chargement de l'UI."""


def dependances_manquantes(trouveur=None):
    trouveur = trouveur or importlib.util.find_spec
    return [
        paquet
        for module, paquet in DEPENDANCES_OBLIGATOIRES.items()
        if trouveur(module) is None
    ]


def message_dependances_manquantes(paquets):
    liste = ", ".join(paquets)
    return (
        f"Détenir ne peut pas démarrer : dépendance(s) absente(s) : {liste}.\n\n"
        "Installez les dépendances avec le même interpréteur Python :\n"
        f"{sys.executable} -m pip install -r requirements.txt\n\n"
        "Puis vérifiez l'environnement avec :\n"
        f"{sys.executable} scripts/diagnostic_environment.py"
    )


def verifier_dependances_obligatoires(trouveur=None):
    absentes = dependances_manquantes(trouveur=trouveur)
    if absentes:
        raise DependancesManquantesError(message_dependances_manquantes(absentes))
    return True


def _version_distribution(nom):
    try:
        return importlib.metadata.version(nom)
    except importlib.metadata.PackageNotFoundError:
        return None


def diagnostiquer_environnement(data_root=None):
    """Décrit l'environnement sans créer la racine ni migrer de données."""
    chemins = CheminsDonnees.creer(data_root)
    racine = chemins.racine
    point_controle = racine if racine.exists() else racine.parent
    return {
        "ok": not dependances_manquantes(),
        "python": {
            "version": platform.python_version(),
            "executable": sys.executable,
        },
        "dependances": {
            module: {
                "paquet": paquet,
                "disponible": importlib.util.find_spec(module) is not None,
                "version": _version_distribution(paquet),
            }
            for module, paquet in DEPENDANCES_OBLIGATOIRES.items()
        },
        "donnees": {
            "racine": str(racine),
            "existe": racine.is_dir(),
            "point_controle": str(point_controle),
            "lecture": point_controle.is_dir() and os.access(point_controle, os.R_OK),
            "ecriture": point_controle.is_dir() and os.access(point_controle, os.W_OK),
        },
    }
