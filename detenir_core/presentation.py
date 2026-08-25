"""Résolution commune des données d’interface d’un Exemplaire."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, Optional


def _ratio_artwork(artwork: Dict[str, Any]) -> Optional[float]:
    ratio = artwork.get("aspect_ratio")
    if ratio is None and artwork.get("width") and artwork.get("height"):
        try:
            ratio = float(artwork["width"]) / float(artwork["height"])
        except (TypeError, ValueError, ZeroDivisionError):
            return None
    try:
        return float(ratio) if ratio is not None else None
    except (TypeError, ValueError):
        return None


def _cover_portrait_valide(presentation: Dict[str, Any]) -> bool:
    artwork = presentation.get("artwork")
    if not isinstance(artwork, dict) or artwork.get("type") != "cover":
        return False
    ratio = _ratio_artwork(artwork)
    source = str(presentation.get("cover_data_url") or "")
    return ratio is not None and 0.55 <= ratio <= 0.75 and source.startswith("data:image/")


def _fusionner_presentations(*presentations: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    resultat: Dict[str, Any] = {}
    cover = None
    for presentation in presentations:
        if not isinstance(presentation, dict):
            continue
        for cle in ("game_key", "applied_at"):
            if presentation.get(cle) is not None:
                resultat[cle] = deepcopy(presentation[cle])
        for cle in ("fields", "provenance"):
            valeurs = presentation.get(cle)
            if isinstance(valeurs, dict):
                resultat[cle] = {**resultat.get(cle, {}), **deepcopy(valeurs)}
        if isinstance(presentation.get("artwork"), dict):
            resultat["artwork"] = deepcopy(presentation["artwork"])
        if _cover_portrait_valide(presentation):
            cover = {
                "artwork": deepcopy(presentation["artwork"]),
                "cover_data_url": presentation["cover_data_url"],
            }
    if cover:
        resultat.update(cover)
    else:
        resultat.pop("cover_data_url", None)
    return resultat or None


def decorer_exemplaire(metadata_service, exemplaire):
    """Résout la même présentation en Bibliothèque et dans la Fiche.

    Un premier cache indexé par le titre peut contenir l’identifiant externe
    choisi par l’utilisateur. Une seconde lecture locale suit cet identifiant
    afin de retrouver la cover mise en cache, sans requête réseau et sans
    enregistrer de données d’interface dans le format de l’Exemplaire.
    """
    resultat = deepcopy(exemplaire)
    if not isinstance(exemplaire, dict):
        return resultat
    try:
        presentation_locale = metadata_service.presentation(exemplaire)
    except (OSError, ValueError):
        presentation_locale = None

    champs = presentation_locale.get("fields") if isinstance(presentation_locale, dict) else {}
    identifiants = champs.get("external_ids") if isinstance(champs, dict) else None
    presentation_liee = None
    if isinstance(identifiants, dict) and identifiants:
        sonde = deepcopy(exemplaire)
        sonde["metadata_ui"] = {"fields": {"external_ids": deepcopy(identifiants)}}
        try:
            presentation_liee = metadata_service.presentation(sonde)
        except (OSError, ValueError):
            presentation_liee = None

    presentation = _fusionner_presentations(presentation_locale, presentation_liee)
    if presentation:
        resultat["metadata_ui"] = presentation
    return resultat
