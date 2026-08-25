import json
import os
import tempfile
import re
from datetime import datetime, timezone

from detenir_core.chemins import CheminsDonnees


def _maintenant_iso():
    return datetime.now(timezone.utc).isoformat()


class CacheSources:
    """Cache JSON atomique, indépendant des exemplaires archivés."""

    def __init__(self, racine=None):
        if racine is None:
            racine = CheminsDonnees.creer().cache_sources
        self.racine = os.path.abspath(racine)

    def chemin(self, plateforme, identifiant):
        plateforme = str(plateforme).strip().lower()
        identifiant = str(identifiant).strip()
        if (
            not re.fullmatch(r"[a-z0-9_]{1,32}", plateforme)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,160}", identifiant)
        ):
            raise ValueError("Plateforme ou identifiant de source invalide")
        return os.path.join(self.racine, plateforme, f"{identifiant}.json")

    def lire(self, plateforme, identifiant):
        chemin = self.chemin(plateforme, identifiant)
        if not os.path.isfile(chemin):
            return None
        try:
            with open(chemin, encoding="utf-8") as fichier:
                valeur = json.load(fichier)
            return valeur if isinstance(valeur, dict) else None
        except (OSError, ValueError, json.JSONDecodeError):
            return None

    def ecrire(self, plateforme, identifiant, contenu):
        chemin = self.chemin(plateforme, identifiant)
        dossier = os.path.dirname(chemin)
        os.makedirs(dossier, exist_ok=True)
        enveloppe = {
            "schema_version": 1,
            "plateforme": str(plateforme).lower(),
            "identifiant": str(identifiant),
            "mis_en_cache_le": _maintenant_iso(),
            "contenu": contenu,
        }
        temporaire = None
        try:
            descripteur, temporaire = tempfile.mkstemp(
                prefix=f".{identifiant}-", suffix=".json", dir=dossier
            )
            with os.fdopen(descripteur, "w", encoding="utf-8") as fichier:
                json.dump(enveloppe, fichier, indent=2, ensure_ascii=False)
                fichier.flush()
                os.fsync(fichier.fileno())
            os.replace(temporaire, chemin)
            return enveloppe
        finally:
            if temporaire and os.path.exists(temporaire):
                os.unlink(temporaire)
