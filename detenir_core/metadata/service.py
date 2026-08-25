"""Façade Metadata V1 utilisée par l’API pywebview."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Dict, Iterable

from .artwork import ArtworkManager
from .cache import MetadataCache
from .models import GameIdentity
from .resolver import MetadataResolver


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def _source_nodes(payload: Dict[str, Any]) -> Iterable[Dict[str, Any]]:
    queue = []
    for key in ("sources", "sources_donnees"):
        value = payload.get(key)
        if isinstance(value, list):
            queue.extend(item for item in value if isinstance(item, dict))
    seen = set()
    while queue:
        source = queue.pop(0)
        marker = id(source)
        if marker in seen:
            continue
        seen.add(marker)
        yield source
        for key in ("detections", "sources", "sources_donnees"):
            nested = source.get(key)
            if isinstance(nested, list):
                queue.extend(item for item in nested if isinstance(item, dict))
        for key in ("detection", "metadata"):
            nested = source.get(key)
            if isinstance(nested, dict):
                queue.append(nested)


def _store_identifier(source, platform):
    """Distingue un identifiant de boutique d’un identifiant technique local."""
    explicit_keys = {
        "gog": ("product_id", "gog_game_id"),
        "steam": ("appid", "steam_appid"),
        "epic": ("catalog_item_id",),
    }
    for key in explicit_keys.get(platform, ()):
        value = str(source.get(key) or "").strip()
        if value:
            return value

    fallback = str(source.get("identifiant") or "").strip()
    if platform in {"gog", "steam"}:
        # Les IDs produits de ces deux boutiques sont numériques. Les valeurs
        # folder_…, source_… ou les empreintes d’installateur ne le sont pas.
        return fallback if fallback.isdigit() else None
    if platform == "epic" and fallback:
        technical_prefixes = ("folder_", "source_", "file_", "manual_")
        return fallback if not fallback.lower().startswith(technical_prefixes) else None
    return None


def _is_usable_cover(artwork):
    if not isinstance(artwork, dict) or artwork.get("type") != "cover":
        return False
    ratio = artwork.get("aspect_ratio")
    if ratio is None and artwork.get("width") and artwork.get("height"):
        try:
            ratio = float(artwork["width"]) / float(artwork["height"])
        except (TypeError, ValueError, ZeroDivisionError):
            ratio = None
    try:
        return ratio is None or 0 < float(ratio) < 1
    except (TypeError, ValueError):
        return False


def identity_from_payload(payload):
    if isinstance(payload, GameIdentity):
        return payload
    if not isinstance(payload, dict):
        raise ValueError("Informations locales manquantes pour l’enrichissement")
    if "local_fields" in payload or "external_ids" in payload:
        return GameIdentity.from_dict(payload)

    work = payload.get("oeuvre") if isinstance(payload.get("oeuvre"), dict) else {}
    game = payload.get("jeu") if isinstance(payload.get("jeu"), dict) else {}
    title = str(
        work.get("titre") or game.get("titre") or payload.get("titre") or payload.get("title") or ""
    ).strip()
    developer = work.get("developpeur") or game.get("developpeur") or payload.get("developpeur")
    publisher = work.get("editeur") or game.get("editeur") or payload.get("publisher") or payload.get("editeur")
    release_date = work.get("release_date") or work.get("date_sortie") or payload.get("release_date")
    summary = work.get("summary") or work.get("resume") or payload.get("summary")
    external_ids = dict(payload.get("external_ids") or {})
    platforms = []

    for source in _source_nodes(payload):
        platform = str(source.get("plateforme") or source.get("platform") or "").strip().lower()
        if platform and platform not in {"unknown", "local"} and platform not in platforms:
            platforms.append(platform)
        identifier = _store_identifier(source, platform)
        if identifier and platform:
            external_ids.setdefault(platform, str(identifier))

    local_fields = {"title": title}
    if developer:
        local_fields["developer"] = developer
    if publisher:
        local_fields["publisher"] = publisher
    if release_date:
        local_fields["release_date"] = release_date
    if summary:
        local_fields["summary"] = summary
    if external_ids:
        local_fields["external_ids"] = dict(external_ids)
    if platforms:
        local_fields["platforms"] = list(platforms)
    metadata_ui = payload.get("metadata_ui") if isinstance(payload.get("metadata_ui"), dict) else {}
    applied_fields = metadata_ui.get("fields") if isinstance(metadata_ui.get("fields"), dict) else {}
    local_fields.update(applied_fields)
    if isinstance(applied_fields.get("external_ids"), dict):
        external_ids.update({str(key): str(value) for key, value in applied_fields["external_ids"].items()})
        local_fields["external_ids"] = dict(external_ids)
    if not title and not external_ids:
        raise ValueError("Aucun titre ou identifiant externe n’est disponible")
    return GameIdentity(
        title=title,
        platform=platforms[0] if platforms else None,
        external_ids=external_ids,
        local_fields=local_fields,
    )


class MetadataService:
    def __init__(self, cache=None, resolver=None, artwork=None):
        self.cache = cache or MetadataCache()
        self.resolver = resolver or MetadataResolver(cache=self.cache)
        self.artwork = artwork or ArtworkManager(cache=self.cache)

    def search(self, payload, force=False):
        identity = identity_from_payload(payload)
        return self.resolver.search(identity, force=force)

    @staticmethod
    def _exact_match(identity, raw_match):
        identifiers = raw_match.get("external_ids") if isinstance(raw_match, dict) else {}
        if not isinstance(identifiers, dict):
            return False
        common = set(identity.external_ids) & set(identifiers)
        return any(str(identity.external_ids[key]) == str(identifiers[key]) for key in common)

    def automatic_prefill(self, payload):
        """Prépare un enrichissement prudent sans valider un choix utilisateur.

        Le cache explicitement appliqué a priorité. Sinon, un candidat n'est
        retenu que s'il est unique et fiable, ou relié par un identifiant de
        boutique exact. Les valeurs locales présentes restent prioritaires.
        """
        identity = identity_from_payload(payload)
        applied = self.presentation(identity)
        if applied:
            applied = deepcopy(applied)
            applied_fields = applied.get("fields") if isinstance(applied.get("fields"), dict) else {}
            applied_provenance = applied.get("provenance") if isinstance(applied.get("provenance"), dict) else {}
            protected = {
                field for field, value in identity.local_fields.items()
                if value not in (None, "", [], {})
            }
            applied["fields"] = {
                field: value for field, value in applied_fields.items() if field not in protected
            }
            applied["provenance"] = {
                field: value for field, value in applied_provenance.items() if field not in protected
            }
            applied["automatic"] = True
            return {
                "status": "ready",
                "source": "applied_cache",
                "from_cache": True,
                "ambiguous": False,
                "presentation": applied,
                "matches": [],
                "errors": [],
            }

        search = self.resolver.search(identity, force=False)
        matches = list(search.get("matches") or [])
        exact = [item for item in matches if self._exact_match(identity, item)]
        selected = exact[0] if len(exact) == 1 else None
        if selected is None and len(matches) == 1 and str(matches[0].get("confidence") or "").lower() == "high":
            selected = matches[0]
        if selected is None:
            return {
                "status": "ambiguous" if matches else "unavailable",
                "source": "cache" if search.get("from_cache") else "provider",
                "from_cache": bool(search.get("from_cache")),
                "ambiguous": bool(matches),
                "presentation": None,
                "matches": matches,
                "errors": list(search.get("errors") or search.get("offline_warning") or []),
            }

        preview = self.preview(identity, selected["id"], force=False)
        fields, provenance = {}, {}
        for row in preview.get("fields") or []:
            # Une identité locale, y compris un titre reconnu, est une preuve
            # plus forte qu'une suggestion distante et n'est pas réécrite.
            if row.get("local_value") not in (None, "", [], {}):
                continue
            candidate_id = row.get("default_candidate_id")
            candidate = next(
                (item for item in row.get("candidates") or [] if item.get("id") == candidate_id),
                None,
            )
            if not candidate:
                continue
            field = row.get("field")
            fields[field] = deepcopy(candidate.get("value"))
            provenance[field] = {
                key: candidate.get(key)
                for key in ("provider", "retrieved_at", "external_id", "source_url", "confidence")
            }

        artwork = next(
            (item for item in preview.get("artwork") or [] if _is_usable_cover(item) and item.get("data_url")),
            None,
        )
        presentation = {
            "game_key": identity.cache_key(),
            "fields": fields,
            "provenance": provenance,
            "automatic": True,
            "match_id": selected["id"],
        }
        if artwork:
            presentation["artwork"] = {
                key: deepcopy(value) for key, value in artwork.items() if key != "data_url"
            }
            presentation["cover_data_url"] = artwork["data_url"]
        return {
            "status": "ready",
            "source": "cache" if search.get("from_cache") or preview.get("from_cache") else "provider",
            "from_cache": bool(search.get("from_cache") or preview.get("from_cache")),
            "ambiguous": False,
            "presentation": presentation,
            "matches": matches,
            "errors": list(search.get("errors") or preview.get("errors") or []),
        }

    def preview(self, payload, match_id, force=False):
        identity = identity_from_payload(payload)
        preview = self.resolver.preview(identity, str(match_id), force=force)
        hydrated = self.artwork.hydrate_preview(identity.cache_key(), preview)
        self.cache.save_preview(
            identity.cache_key(), match_id,
            self.artwork.without_embedded_data(hydrated),
        )
        return hydrated

    def apply(self, payload, match_id, selection):
        identity = identity_from_payload(payload)
        preview = self.preview(identity, match_id, force=False)
        selection = selection if isinstance(selection, dict) else {}
        selected_fields = selection.get("fields") if isinstance(selection.get("fields"), dict) else {}
        selected_values, selected_provenance = {}, {}
        for row in preview.get("fields") or []:
            candidate_id = selected_fields.get(row.get("field"))
            if not candidate_id:
                continue
            candidate = next(
                (item for item in row.get("candidates") or [] if item.get("id") == candidate_id),
                None,
            )
            if not candidate:
                raise ValueError(f"Choix metadata invalide pour {row.get('field')}")
            field_name = row["field"]
            selected_values[field_name] = deepcopy(candidate.get("value"))
            selected_provenance[field_name] = {
                key: candidate.get(key)
                for key in ("provider", "retrieved_at", "external_id", "source_url", "confidence")
            }

        selected_artwork = None
        artwork_id = selection.get("artwork")
        if artwork_id:
            selected_artwork = next(
                (item for item in preview.get("artwork") or [] if item.get("id") == artwork_id),
                None,
            )
            if not selected_artwork:
                raise ValueError("Choix de cover invalide")
            selected_artwork = deepcopy(selected_artwork)
            selected_artwork.pop("data_url", None)
            if not _is_usable_cover(selected_artwork):
                raise ValueError("Le visuel choisi n’est pas une cover portrait")
            if not selected_artwork.get("cache_file"):
                selected_artwork = self.artwork.cache_candidate(identity.cache_key(), selected_artwork).to_dict(False)
            if not _is_usable_cover(selected_artwork):
                raise ValueError("Le visuel téléchargé n’est pas une cover portrait")

        if not selected_values and not selected_artwork:
            raise ValueError("Aucune métadonnée n’a été sélectionnée")
        previous = self.cache.get_applied(identity.cache_key()) or {}
        fields = {**(previous.get("fields") or {}), **selected_values}
        provenance = {**(previous.get("provenance") or {}), **selected_provenance}
        selected_artwork = selected_artwork or previous.get("artwork")
        applied = {
            "match_id": str(match_id),
            "fields": fields,
            "provenance": provenance,
            "artwork": selected_artwork,
            "applied_at": _now_iso(),
        }
        self.cache.save_applied(identity.cache_key(), applied)
        return self.presentation(identity)

    def presentation(self, payload):
        identity = identity_from_payload(payload)
        applied = self.cache.get_applied(identity.cache_key())
        if not applied:
            return None
        result = {
            "game_key": identity.cache_key(),
            "fields": deepcopy(applied.get("fields") or {}),
            "provenance": deepcopy(applied.get("provenance") or {}),
            "applied_at": applied.get("applied_at"),
        }
        artwork = applied.get("artwork")
        if isinstance(artwork, dict):
            result["artwork"] = deepcopy(artwork)
            if _is_usable_cover(artwork):
                hydrated = self.artwork._with_data_url(identity.cache_key(), artwork)
                result["artwork"] = hydrated.to_dict(include_data=False)
                if _is_usable_cover(result["artwork"]):
                    result["cover_data_url"] = hydrated.data_url
        return result

    def decorate(self, payload):
        result = deepcopy(payload)
        try:
            presentation = self.presentation(payload)
        except ValueError:
            presentation = None
        if presentation:
            result["metadata_ui"] = presentation
        return result
