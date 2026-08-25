"""Export de support volontairement borné et expurgé."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import stat
import tempfile

from .version import APP_LICENSE_STATUS, APP_NAME, APP_RELEASE_STATUS, APP_VERSION


def diagnostic_exportable(diagnostic):
    """Conserve uniquement les informations nécessaires au support.

    Les chemins physiques, erreurs brutes, migrations, tokens et contenus de
    collection sont volontairement absents de ce contrat.
    """
    diagnostic = diagnostic if isinstance(diagnostic, dict) else {}
    racine = diagnostic.get("racine") if isinstance(diagnostic.get("racine"), dict) else {}
    collection = diagnostic.get("collection") if isinstance(diagnostic.get("collection"), dict) else {}
    systeme = diagnostic.get("systeme") if isinstance(diagnostic.get("systeme"), dict) else {}
    dependances = diagnostic.get("dependances") if isinstance(diagnostic.get("dependances"), dict) else {}
    return {
        "schema_version": 1,
        "exporte_le": datetime.now(timezone.utc).isoformat(),
        "application": {
            "nom": APP_NAME,
            "version": APP_VERSION,
            "statut": APP_RELEASE_STATUS,
            "licence": APP_LICENSE_STATUS,
        },
        "python": {"version": diagnostic.get("version_python")},
        "systeme": {
            "nom": systeme.get("nom"),
            "version": systeme.get("version"),
            "architecture": systeme.get("architecture"),
        },
        "donnees": {
            "emplacement_logique": "racine de données Détenir",
            "existe": bool(racine.get("existe")),
            "lecture": bool(racine.get("lecture")),
            "ecriture": bool(racine.get("ecriture")),
        },
        "collection": {
            "presente": bool(collection.get("presente")),
            "lisible": bool(collection.get("lisible")),
            "exemplaires_indexes": diagnostic.get("exemplaires_indexes"),
        },
        "dependances": {
            str(nom): {
                "paquet": valeur.get("paquet"),
                "disponible": bool(valeur.get("disponible")),
                "version": valeur.get("version"),
            }
            for nom, valeur in dependances.items()
            if isinstance(valeur, dict)
        },
        "recuperations_a_examiner": int(diagnostic.get("recuperations_a_examiner") or 0),
    }


def ecrire_diagnostic_export(diagnostic, destination, racine_donnees):
    """Écrit atomiquement un diagnostic hors de la racine persistante."""
    if not destination:
        raise ValueError("Destination du diagnostic manquante.")
    cible = Path(destination).expanduser()
    if cible.suffix.lower() != ".json":
        cible = cible.with_suffix(".json")
    cible = Path(os.path.abspath(cible))
    racine_reelle = os.path.realpath(os.path.abspath(racine_donnees))
    cible_reelle = os.path.realpath(cible)
    try:
        dans_donnees = os.path.commonpath([racine_reelle, cible_reelle]) == racine_reelle
    except ValueError:
        dans_donnees = False
    if dans_donnees:
        raise ValueError("L’export du diagnostic doit rester hors de la racine de données Détenir.")
    if cible.is_symlink():
        raise ValueError("La destination du diagnostic ne peut pas être un lien symbolique.")
    if cible.exists():
        mode = cible.lstat().st_mode
        if not stat.S_ISREG(mode):
            raise ValueError("La destination du diagnostic n’est pas un fichier ordinaire.")
    parent = cible.parent
    if not parent.is_dir():
        raise ValueError("Le dossier de destination du diagnostic est introuvable.")

    temporaire = None
    try:
        descripteur, temporaire = tempfile.mkstemp(prefix=".detenir-diagnostic-", suffix=".json", dir=parent)
        with os.fdopen(descripteur, "w", encoding="utf-8") as fichier:
            json.dump(diagnostic_exportable(diagnostic), fichier, indent=2, ensure_ascii=False)
            fichier.write("\n")
            fichier.flush()
            os.fsync(fichier.fileno())
        os.replace(temporaire, cible)
        temporaire = None
        return str(cible)
    finally:
        if temporaire and os.path.exists(temporaire):
            os.unlink(temporaire)
