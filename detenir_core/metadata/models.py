"""Modèles normalisés échangés entre les providers Metadata V1."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional


METADATA_FIELDS = (
    "title",
    "developer",
    "publisher",
    "release_date",
    "summary",
    "external_ids",
    "genres",
    "platforms",
)
ARTWORK_TYPES = frozenset({
    "cover", "logo", "hero", "box_front", "box_back", "screenshot", "screenshots",
})


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalized_text(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(character for character in text if not unicodedata.combining(character))
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _stable_id(prefix: str, *values: Any) -> str:
    serialized = json.dumps(values, ensure_ascii=False, sort_keys=True, default=str)
    return f"{prefix}-{hashlib.sha256(serialized.encode('utf-8')).hexdigest()[:16]}"


def _clean_external_ids(value: Any) -> Dict[str, str]:
    if not isinstance(value, dict):
        return {}
    result = {}
    for provider, identifier in value.items():
        name = str(provider or "").strip().lower()
        identifier = str(identifier or "").strip()
        if name and identifier:
            result[name] = identifier
    return result


@dataclass
class GameIdentity:
    """Identité locale : elle reste prioritaire sur toute donnée distante."""

    title: str = ""
    platform: Optional[str] = None
    external_ids: Dict[str, str] = field(default_factory=dict)
    local_fields: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, value: Any) -> "GameIdentity":
        if isinstance(value, cls):
            return value
        if not isinstance(value, dict):
            raise ValueError("Identité de jeu invalide")
        title = str(value.get("title") or value.get("titre") or "").strip()
        platform = str(value.get("platform") or value.get("plateforme") or "").strip().lower() or None
        local_fields = dict(value.get("local_fields") or value.get("champs_locaux") or {})
        if title and not local_fields.get("title"):
            local_fields["title"] = title
        return cls(
            title=title,
            platform=platform,
            external_ids=_clean_external_ids(value.get("external_ids")),
            local_fields={key: val for key, val in local_fields.items() if key in METADATA_FIELDS},
        )

    def cache_key(self) -> str:
        for provider in ("steam", "gog", "epic", "pcgamingwiki"):
            identifier = self.external_ids.get(provider)
            if identifier:
                safe = re.sub(r"[^a-zA-Z0-9_-]+", "-", identifier).strip("-")[:96]
                if safe:
                    return f"{provider}-{safe.lower()}"
        normalized = normalized_text(self.title) or "jeu-inconnu"
        slug = re.sub(r"\s+", "-", normalized)[:72]
        cache_identity = f"{normalized}|{normalized_text(self.platform)}"
        digest = hashlib.sha256(cache_identity.encode("utf-8")).hexdigest()[:10]
        return f"title-{slug}-{digest}"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "title": self.title,
            "platform": self.platform,
            "external_ids": dict(self.external_ids),
            "local_fields": dict(self.local_fields),
        }


@dataclass
class MetadataCandidate:
    field: str
    value: Any
    provider: str
    source_url: str
    confidence: str
    retrieved_at: str
    external_id: str
    id: str = ""

    def __post_init__(self):
        if self.field not in METADATA_FIELDS:
            raise ValueError(f"Champ de métadonnées inconnu : {self.field}")
        if not self.id:
            self.id = _stable_id(
                "metadata", self.provider, self.field, self.value,
                self.source_url, self.external_id,
            )

    @classmethod
    def from_dict(cls, value: Dict[str, Any]) -> "MetadataCandidate":
        return cls(
            id=str(value.get("id") or ""),
            field=str(value.get("field") or ""),
            value=value.get("value"),
            provider=str(value.get("provider") or ""),
            source_url=str(value.get("source_url") or ""),
            confidence=str(value.get("confidence") or "unknown"),
            retrieved_at=str(value.get("retrieved_at") or utc_now_iso()),
            external_id=str(value.get("external_id") or ""),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "field": self.field,
            "value": self.value,
            "provider": self.provider,
            "source_url": self.source_url,
            "confidence": self.confidence,
            "retrieved_at": self.retrieved_at,
            "external_id": self.external_id,
        }


@dataclass
class ArtworkCandidate:
    type: str
    url: str
    provider: str
    source_url: str
    external_id: str
    width: Optional[int] = None
    height: Optional[int] = None
    aspect_ratio: Optional[float] = None
    retrieved_at: str = field(default_factory=utc_now_iso)
    id: str = ""
    cache_file: Optional[str] = None
    data_url: Optional[str] = None

    def __post_init__(self):
        if self.type not in ARTWORK_TYPES:
            raise ValueError(f"Type de visuel inconnu : {self.type}")
        if not re.match(r"^https://", str(self.url or ""), re.IGNORECASE):
            raise ValueError("Une URL de visuel doit utiliser HTTPS")
        try:
            self.width = int(self.width) if self.width is not None else None
            self.height = int(self.height) if self.height is not None else None
        except (TypeError, ValueError):
            self.width = self.height = None
        if self.width is not None and self.width <= 0:
            self.width = None
        if self.height is not None and self.height <= 0:
            self.height = None
        try:
            self.aspect_ratio = (
                round(float(self.aspect_ratio), 6)
                if self.aspect_ratio is not None else None
            )
        except (TypeError, ValueError):
            self.aspect_ratio = None
        if not self.aspect_ratio or self.aspect_ratio <= 0:
            self.aspect_ratio = None
        if self.width and self.height:
            self.aspect_ratio = round(self.width / self.height, 6)
        if not self.id:
            self.id = _stable_id(
                "artwork", self.provider, self.type, self.url, self.external_id,
            )

    @classmethod
    def from_dict(cls, value: Dict[str, Any]) -> "ArtworkCandidate":
        return cls(
            id=str(value.get("id") or ""),
            type=str(value.get("type") or "cover"),
            url=str(value.get("url") or ""),
            provider=str(value.get("provider") or ""),
            source_url=str(value.get("source_url") or ""),
            width=value.get("width"),
            height=value.get("height"),
            aspect_ratio=value.get("aspect_ratio"),
            external_id=str(value.get("external_id") or ""),
            retrieved_at=str(value.get("retrieved_at") or utc_now_iso()),
            cache_file=value.get("cache_file"),
            data_url=value.get("data_url"),
        )

    def to_dict(self, include_data=True) -> Dict[str, Any]:
        value = {
            "id": self.id,
            "type": self.type,
            "url": self.url,
            "provider": self.provider,
            "source_url": self.source_url,
            "width": self.width,
            "height": self.height,
            "aspect_ratio": self.aspect_ratio,
            "external_id": self.external_id,
            "retrieved_at": self.retrieved_at,
            "cache_file": self.cache_file,
        }
        if include_data and self.data_url:
            value["data_url"] = self.data_url
        return value


@dataclass
class ProviderGame:
    provider: str
    external_id: str
    title: str
    source_url: str
    confidence: str = "medium"
    retrieved_at: str = field(default_factory=utc_now_iso)
    external_ids: Dict[str, str] = field(default_factory=dict)
    metadata: List[MetadataCandidate] = field(default_factory=list)
    artwork: List[ArtworkCandidate] = field(default_factory=list)
    complete: bool = True
    id: str = ""

    def __post_init__(self):
        self.external_ids = _clean_external_ids(self.external_ids)
        if not self.id:
            self.id = _stable_id("game", self.provider, self.external_id, self.title)

    @classmethod
    def from_dict(cls, value: Dict[str, Any]) -> "ProviderGame":
        return cls(
            id=str(value.get("id") or ""),
            provider=str(value.get("provider") or ""),
            external_id=str(value.get("external_id") or ""),
            title=str(value.get("title") or ""),
            source_url=str(value.get("source_url") or ""),
            confidence=str(value.get("confidence") or "medium"),
            retrieved_at=str(value.get("retrieved_at") or utc_now_iso()),
            external_ids=_clean_external_ids(value.get("external_ids")),
            metadata=[MetadataCandidate.from_dict(item) for item in value.get("metadata") or []],
            artwork=[ArtworkCandidate.from_dict(item) for item in value.get("artwork") or []],
            complete=bool(value.get("complete", True)),
        )

    def values(self, field_name: str) -> Iterable[MetadataCandidate]:
        return (item for item in self.metadata if item.field == field_name)

    def to_dict(self, include_artwork_data=True) -> Dict[str, Any]:
        return {
            "id": self.id,
            "provider": self.provider,
            "external_id": self.external_id,
            "title": self.title,
            "source_url": self.source_url,
            "confidence": self.confidence,
            "retrieved_at": self.retrieved_at,
            "external_ids": dict(self.external_ids),
            "metadata": [item.to_dict() for item in self.metadata],
            "artwork": [item.to_dict(include_data=include_artwork_data) for item in self.artwork],
            "complete": self.complete,
        }
