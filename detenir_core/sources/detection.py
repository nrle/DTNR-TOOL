import os
import re

from .epic_local import detecter_manifestes_externes, source_depuis_manifeste as source_epic
from .gog_local import (
    MANIFESTE_GOG,
    inspecter_installateur,
    source_depuis_manifeste as source_gog,
)

_APPID_FICHIER = re.compile(r"^\s*(\d{1,12})\s*$")
_EPIC_MANIFESTE = re.compile(r"\.(item|manifest)$", re.IGNORECASE)


def _preuve(plateforme, identifiant, methode, chemin, confiance):
    return {
        "plateforme": plateforme,
        "identifiant": str(identifiant),
        "methode": methode,
        "preuve": chemin,
        "confiance": confiance,
        "enrichissement": None,
    }


def detecter_sources(
    dossier_source,
    fichiers_relatifs,
    manifeste_steam=None,
    repertoires_manifestes_epic=None,
):
    """Détecte des identifiants prouvables sans effectuer de requête réseau."""
    resultats = []
    vus = set()

    def ajouter(source):
        cle = (source["plateforme"], source["identifiant"])
        if cle not in vus:
            vus.add(cle)
            resultats.append(source)

    if manifeste_steam and str(manifeste_steam.get("appid", "")).isdigit():
        ajouter(_preuve(
            "steam", manifeste_steam["appid"], "manifeste ACF correspondant au dossier",
            f"appmanifest_{manifeste_steam['appid']}.acf", "élevée",
        ))

    for relatif in fichiers_relatifs:
        nom = os.path.basename(relatif)
        chemin = os.path.join(dossier_source, relatif)
        nom_minuscule = nom.lower()

        if nom_minuscule == "steam_appid.txt":
            try:
                with open(chemin, encoding="ascii", errors="ignore") as fichier:
                    correspondance = _APPID_FICHIER.match(fichier.read(64))
                if correspondance:
                    ajouter(_preuve(
                        "steam", correspondance.group(1), "fichier steam_appid.txt",
                        relatif, "moyenne",
                    ))
            except OSError:
                pass

        if MANIFESTE_GOG.match(nom):
            source = source_gog(chemin, preuve=relatif)
            if source:
                ajouter(source)

        if _EPIC_MANIFESTE.search(nom):
            source = source_epic(chemin, preuve=relatif)
            if source:
                ajouter(source)

    for source in detecter_manifestes_externes(
        dossier_source, repertoires=repertoires_manifestes_epic
    ):
        ajouter(source)

    # Un jeu déjà prouvé par son manifeste local n'a pas besoin que chacun de
    # ses exécutables soit requalifié comme une source distincte. Sans
    # manifeste, chaque .exe reste une source locale explicitement décrite.
    if not any(source.get("source_type") == "installed_game" for source in resultats):
        for relatif in fichiers_relatifs:
            if os.path.splitext(relatif)[1].lower() != ".exe":
                continue
            source = inspecter_installateur(
                os.path.join(dossier_source, relatif), preuve=relatif
            )
            if source:
                ajouter(source)

    return resultats
