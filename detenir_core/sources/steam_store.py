"""Façade historique du provider Steam Metadata V1."""

from detenir_core.metadata.providers.steam_store import (
    URL_DETAILS,
    fetch_legacy,
    normalize_legacy,
)


normaliser = normalize_legacy
recuperer = fetch_legacy

__all__ = ["URL_DETAILS", "normaliser", "recuperer"]
