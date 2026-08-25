"""Contrat minimal commun aux providers de métadonnées."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List

from ..models import ArtworkCandidate, GameIdentity, ProviderGame


class MetadataProvider(ABC):
    id = "provider"
    label = "Provider"

    @abstractmethod
    def search(self, identity: GameIdentity) -> List[ProviderGame]:
        """Retourne zéro ou plusieurs jeux candidats, sans en choisir un."""

    @abstractmethod
    def get_game(self, external_id: str) -> ProviderGame:
        """Retourne une fiche normalisée à partir de l’identifiant du provider."""

    @abstractmethod
    def get_artwork(self, external_id: str) -> List[ArtworkCandidate]:
        """Retourne les visuels disponibles sans les intégrer à un Exemplaire."""
