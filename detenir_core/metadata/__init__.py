"""Enrichissement optionnel des métadonnées d’interface de Détenir."""

from .models import ArtworkCandidate, GameIdentity, MetadataCandidate, ProviderGame
from .resolver import MetadataResolver
from .service import MetadataService

__all__ = [
    "ArtworkCandidate",
    "GameIdentity",
    "MetadataCandidate",
    "MetadataResolver",
    "MetadataService",
    "ProviderGame",
]
