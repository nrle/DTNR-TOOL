import json
import os
import tempfile

from .chemins import CheminsDonnees


PARAMETRES_PAR_DEFAUT = {
    "schema_version": 1,
    "langue": "en",
    "comportement_drm": "ignorer",
    "support_materialisation": "",
    "theme": "sable",
    "mode_versions": "deduplique",
    "third_party": {
        "arrr_enabled": False,
        "warning_acknowledged": False,
        "steamless": {"enabled": False, "executable_path": None},
        "steamautocrack": {"enabled": False, "executable_path": None},
    },
    "validation": {
        "coherence": True,
        "provenance": True,
        "completude": True,
        "integrite": True,
        "contenu_minimal": True,
    },
}


class ParametresManager:
    """Stockage local, atomique et rétrocompatible des préférences de l'application."""

    def __init__(self, filepath=None):
        if filepath is None:
            filepath = str(CheminsDonnees.creer().parametres)
        self.filepath = filepath

    @staticmethod
    def _fusionner_parametres(parametres):
        resultat = {
            **PARAMETRES_PAR_DEFAUT,
            "validation": dict(PARAMETRES_PAR_DEFAUT["validation"]),
            "third_party": {
                "arrr_enabled": False,
                "warning_acknowledged": False,
                "steamless": {"enabled": False, "executable_path": None},
                "steamautocrack": {"enabled": False, "executable_path": None},
            },
        }
        if not isinstance(parametres, dict):
            return resultat

        for cle in ("langue", "comportement_drm", "support_materialisation", "theme", "mode_versions"):
            if cle in parametres:
                resultat[cle] = parametres[cle]
        if isinstance(parametres.get("validation"), dict):
            for cle in resultat["validation"]:
                if cle in parametres["validation"]:
                    resultat["validation"][cle] = bool(parametres["validation"][cle])

        tiers = parametres.get("third_party")
        if isinstance(tiers, dict):
            resultat["third_party"]["arrr_enabled"] = bool(tiers.get("arrr_enabled", False))
            resultat["third_party"]["warning_acknowledged"] = bool(tiers.get("warning_acknowledged", False))
            for outil in ("steamless", "steamautocrack"):
                configuration = tiers.get(outil)
                if not isinstance(configuration, dict):
                    continue
                resultat["third_party"][outil]["enabled"] = bool(configuration.get("enabled", False))
                chemin = configuration.get("executable_path")
                resultat["third_party"][outil]["executable_path"] = str(chemin) if chemin else None

        if resultat["comportement_drm"] not in {"ignorer", "documenter", "documenter_alerter"}:
            resultat["comportement_drm"] = PARAMETRES_PAR_DEFAUT["comportement_drm"]
        if resultat["theme"] not in {"sable", "clair", "sombre", "symmetry"}:
            resultat["theme"] = PARAMETRES_PAR_DEFAUT["theme"]
        if resultat["mode_versions"] not in {"complete", "deduplique"}:
            resultat["mode_versions"] = PARAMETRES_PAR_DEFAUT["mode_versions"]
        if resultat["langue"] not in {"fr", "en"}:
            resultat["langue"] = PARAMETRES_PAR_DEFAUT["langue"]
        resultat["support_materialisation"] = str(resultat["support_materialisation"] or "")
        return resultat

    def get_parametres(self):
        if not os.path.exists(self.filepath):
            return self._fusionner_parametres({})
        try:
            with open(self.filepath, encoding="utf-8") as fichier:
                return self._fusionner_parametres(json.load(fichier))
        except (OSError, ValueError, json.JSONDecodeError) as erreur:
            raise RuntimeError(f"Paramètres illisibles, aucune donnée n'a été modifiée : {erreur}") from erreur

    def sauvegarder_parametres(self, parametres):
        parametres_normalises = self._fusionner_parametres(parametres)
        dossier = os.path.dirname(os.path.abspath(self.filepath))
        temporaire = None
        try:
            os.makedirs(dossier, exist_ok=True)
            descripteur, temporaire = tempfile.mkstemp(prefix=".parametres-", suffix=".json", dir=dossier)
            with os.fdopen(descripteur, "w", encoding="utf-8") as fichier:
                json.dump(parametres_normalises, fichier, indent=2, ensure_ascii=False)
                fichier.flush()
                os.fsync(fichier.fileno())
            os.replace(temporaire, self.filepath)
            return parametres_normalises
        finally:
            if temporaire and os.path.exists(temporaire):
                os.unlink(temporaire)
