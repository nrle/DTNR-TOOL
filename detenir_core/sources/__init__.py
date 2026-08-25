"""Détection et enrichissement de sources de métadonnées de jeux."""

from .detection import detecter_sources
from .service import enrichir_source

__all__ = ["detecter_sources", "enrichir_source"]
