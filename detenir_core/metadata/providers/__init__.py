"""Providers distants disponibles dans Metadata V1."""

from .pcgamingwiki import PCGamingWikiProvider
from .steam_store import SteamStoreProvider

__all__ = ["PCGamingWikiProvider", "SteamStoreProvider"]
