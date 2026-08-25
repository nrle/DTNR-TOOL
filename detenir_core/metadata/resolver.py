"""Résolution d’identité, ambiguïtés et priorité aux preuves locales."""

from __future__ import annotations

from copy import deepcopy
import json
from typing import Iterable, List

from .cache import MetadataCache
from .models import (
    METADATA_FIELDS,
    GameIdentity,
    MetadataCandidate,
    ProviderGame,
    normalized_text,
    utc_now_iso,
)
from .providers import PCGamingWikiProvider, SteamStoreProvider


METADATA_SCHEMA_VERSION = 2


def _meaningful(value):
    return value not in (None, "", [], {}) and normalized_text(value) not in {
        "inconnu", "inconnue", "editeur developpeur inconnu", "non renseigne",
    }


def _comparable(value):
    if isinstance(value, dict):
        return json.dumps({str(k).lower(): str(v).lower() for k, v in sorted(value.items())}, sort_keys=True)
    if isinstance(value, (list, tuple, set)):
        return tuple(normalized_text(item) for item in value)
    return normalized_text(value)


class MetadataResolver:
    def __init__(self, providers=None, cache=None):
        self.providers = list(
            [SteamStoreProvider(), PCGamingWikiProvider()]
            if providers is None else providers
        )
        self.providers_by_id = {provider.id: provider for provider in self.providers}
        self.cache = cache or MetadataCache()

    @staticmethod
    def _search_payload(game_key, identity, matches, errors=None):
        return {
            "schema_version": METADATA_SCHEMA_VERSION,
            "game_key": game_key,
            "identity": identity.to_dict(),
            "matches": [game.to_dict(include_artwork_data=False) for game in matches],
            "errors": list(errors or []),
            "ambiguous": len(matches) > 1,
            "retrieved_at": utc_now_iso(),
        }

    def search(self, identity, force=False):
        identity = GameIdentity.from_dict(identity)
        game_key = identity.cache_key()
        cached_record = self.cache.read(game_key) or {}
        cached = cached_record.get("search")
        if not isinstance(cached, dict) or cached.get("schema_version") != METADATA_SCHEMA_VERSION:
            cached = None
        if isinstance(cached, dict) and not force:
            result = deepcopy(cached)
            result["from_cache"] = True
            return result

        matches, errors = [], []
        seen = set()
        for provider in self.providers:
            try:
                provider_matches = provider.search(identity)
                for game in provider_matches:
                    key = (game.provider, game.external_id)
                    if key not in seen:
                        seen.add(key)
                        matches.append(game)
            except Exception as error:
                errors.append({"provider": provider.id, "message": str(error)})

        if not matches and isinstance(cached, dict):
            result = deepcopy(cached)
            result["from_cache"] = True
            result["offline_warning"] = errors
            return result

        result = self._search_payload(game_key, identity, matches, errors)
        # Un échec réseau ne doit pas devenir un « aucun résultat » permanent.
        # Les recherches réellement vides restent, elles, mises en cache.
        if matches or not errors:
            self.cache.save_search(game_key, identity.to_dict(), result)
        return result

    @staticmethod
    def _shares_exact_identity(first: ProviderGame, second: ProviderGame):
        common = set(first.external_ids) & set(second.external_ids) & {"steam", "gog", "epic"}
        return any(first.external_ids[key] == second.external_ids[key] for key in common)

    @staticmethod
    def _normalized_artwork(candidate):
        ratio = candidate.aspect_ratio
        if ratio is None and candidate.width and candidate.height:
            ratio = candidate.width / candidate.height
        if candidate.type != "cover" or ratio is None or ratio < 1:
            return candidate
        value = candidate.to_dict(include_data=False)
        value.update({"id": "", "type": "hero"})
        return type(candidate).from_dict(value)

    @staticmethod
    def _artwork_sort_key(candidate):
        ratio = candidate.aspect_ratio
        if ratio is None and candidate.width and candidate.height:
            ratio = candidate.width / candidate.height
        area = (candidate.width or 0) * (candidate.height or 0)
        if candidate.type == "cover":
            ideal = ratio is not None and 0.55 <= ratio <= 0.75
            sufficient = (candidate.width or 0) >= 300 and (candidate.height or 0) >= 450
            distance = abs(ratio - (2 / 3)) if ratio is not None else 10
            return (0, 0 if ideal else 1, 0 if sufficient else 1, distance, -area)
        type_order = {"logo": 1, "hero": 2, "screenshot": 3, "screenshots": 3}
        return (type_order.get(candidate.type, 4), 0, 0, 0, -area)

    def _complete_game(self, raw):
        game = ProviderGame.from_dict(raw) if isinstance(raw, dict) else raw
        if game.complete:
            return game
        provider = self.providers_by_id.get(game.provider)
        if not provider:
            raise ValueError(f"Provider metadata indisponible : {game.provider}")
        completed = provider.get_game(game.external_id)
        completed.external_ids = {**game.external_ids, **completed.external_ids}
        completed.confidence = game.confidence
        completed.id = game.id
        return completed

    @staticmethod
    def _field_rows(identity: GameIdentity, games: Iterable[ProviderGame]):
        by_field = {name: [] for name in METADATA_FIELDS}
        seen = set()
        for game in games:
            for candidate in game.metadata:
                comparable = _comparable(candidate.value)
                key = (candidate.field, candidate.provider, comparable)
                if key in seen:
                    continue
                seen.add(key)
                by_field[candidate.field].append(candidate)

        rows = []
        for field_name in METADATA_FIELDS:
            candidates = by_field[field_name]
            local_value = identity.local_fields.get(field_name)
            local_exists = _meaningful(local_value)
            conflict = local_exists and any(
                _comparable(candidate.value) != _comparable(local_value)
                for candidate in candidates
            )
            if not local_exists and not candidates:
                continue
            rows.append({
                "field": field_name,
                "local_value": local_value if local_exists else None,
                "local_priority": local_exists,
                "conflict": conflict,
                "candidates": [candidate.to_dict() for candidate in candidates],
                "default_candidate_id": None if local_exists or not candidates else candidates[0].id,
            })
        return rows

    def preview(self, identity, match_id, force=False):
        identity = GameIdentity.from_dict(identity)
        game_key = identity.cache_key()
        cached = self.cache.get_preview(game_key, match_id)
        if not isinstance(cached, dict) or cached.get("schema_version") != METADATA_SCHEMA_VERSION:
            cached = None
        if cached and not force:
            result = deepcopy(cached)
            result["from_cache"] = True
            return result

        search = self.search(identity, force=False)
        raw_matches = search.get("matches") or []
        selected_raw = next((item for item in raw_matches if item.get("id") == match_id), None)
        if not selected_raw:
            raise ValueError("Candidat metadata introuvable ou expiré")

        errors = []
        try:
            selected = self._complete_game(selected_raw)
        except Exception:
            if cached:
                result = deepcopy(cached)
                result["from_cache"] = True
                result["offline_warning"] = True
                return result
            raise

        games: List[ProviderGame] = [selected]
        if identity.external_ids:
            for raw in raw_matches:
                if raw.get("id") == match_id or raw.get("provider") == selected.provider:
                    continue
                possible = ProviderGame.from_dict(raw)
                if not self._shares_exact_identity(selected, possible):
                    continue
                try:
                    games.append(self._complete_game(possible))
                except Exception as error:
                    errors.append({"provider": possible.provider, "message": str(error)})

        artwork = []
        seen_artwork = set()
        for game in games:
            for candidate in game.artwork:
                candidate = self._normalized_artwork(candidate)
                key = (candidate.type, candidate.url)
                if key not in seen_artwork:
                    seen_artwork.add(key)
                    artwork.append(candidate)
        artwork.sort(key=self._artwork_sort_key)

        preview = {
            "schema_version": METADATA_SCHEMA_VERSION,
            "game_key": game_key,
            "match_id": match_id,
            "title": selected.title,
            "identity": identity.to_dict(),
            "providers": [game.provider for game in games],
            "fields": self._field_rows(identity, games),
            "artwork": [candidate.to_dict(include_data=False) for candidate in artwork],
            "errors": errors,
            "retrieved_at": utc_now_iso(),
        }
        self.cache.save_preview(game_key, match_id, preview)
        return preview
