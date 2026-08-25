"""Provider PCGamingWiki public, sans identifiant ni Bot Password."""

from __future__ import annotations

import threading
import time
import urllib.parse

from .base import MetadataProvider
from ..models import (
    ArtworkCandidate,
    GameIdentity,
    MetadataCandidate,
    ProviderGame,
    utc_now_iso,
)
from ..network import HttpClient, InvalidResponseError, NetworkError


BASE_URL = "https://www.pcgamingwiki.com"
API_URL = BASE_URL + "/w/api.php"


class _RateLimiter:
    """Respecte la limite publique de 30 requêtes par minute."""

    def __init__(self, minimum_interval=2.05, clock=None, sleeper=None):
        self.minimum_interval = max(0.0, float(minimum_interval))
        self.clock = clock or time.monotonic
        self.sleeper = sleeper or time.sleep
        self._last_request = None
        self._lock = threading.Lock()

    def wait(self):
        with self._lock:
            now = self.clock()
            if self._last_request is not None:
                remaining = self.minimum_interval - (now - self._last_request)
                if remaining > 0:
                    self.sleeper(remaining)
                    now = self.clock()
            self._last_request = now


def _https_url(value):
    value = str(value or "").strip()
    if value.startswith("//"):
        return "https:" + value
    return value if value.lower().startswith("https://") else ""


class PCGamingWikiProvider(MetadataProvider):
    id = "pcgamingwiki"
    label = "PCGamingWiki"

    def __init__(self, client=None, timeout=10, minimum_interval=2.05):
        self.client = client or HttpClient(timeout=timeout)
        self.timeout = timeout
        self.rate_limiter = _RateLimiter(minimum_interval=minimum_interval)

    def _json(self, params):
        self.rate_limiter.wait()
        url = API_URL + "?" + urllib.parse.urlencode(params)
        return self.client.get_json(url, timeout=self.timeout)[0]

    def _resolve_external_id(self, platform, identifier):
        if platform == "steam":
            path, params = "/api/appid.php", {"appid": identifier}
        elif platform == "gog":
            path, params = "/api/gog.php", {"page": identifier}
        else:
            return None
        self.rate_limiter.wait()
        requested = BASE_URL + path + "?" + urllib.parse.urlencode(params)
        final_url = self.client.resolve_url(requested, timeout=self.timeout)
        parsed = urllib.parse.urlparse(final_url)
        if "/wiki/" not in parsed.path:
            return None
        page = urllib.parse.unquote(parsed.path.split("/wiki/", 1)[1]).replace("_", " ").strip()
        if not page or page.lower().startswith(("special:", "pcgamingwiki:")):
            return None
        return page, final_url

    def search(self, identity: GameIdentity):
        exact_error = None
        for platform in ("steam", "gog"):
            identifier = identity.external_ids.get(platform)
            if not identifier:
                continue
            try:
                resolved = self._resolve_external_id(platform, identifier)
            except (NetworkError, InvalidResponseError) as error:
                exact_error = error
                continue
            if resolved:
                page, source_url = resolved
                return [ProviderGame(
                    provider=self.id,
                    external_id=page,
                    title=page,
                    source_url=source_url,
                    confidence="high",
                    external_ids={platform: identifier, "pcgamingwiki": page},
                    complete=False,
                )]

        if not identity.title:
            if exact_error:
                raise exact_error
            return []
        try:
            raw = self._json({
                "action": "opensearch",
                "search": identity.title,
                "redirects": "resolve",
                "limit": 5,
                "namespace": 0,
                "format": "json",
            })
        except (NetworkError, InvalidResponseError) as error:
            if exact_error:
                raise NetworkError(
                    f"résolution exacte impossible ({exact_error}) ; recherche textuelle impossible ({error})"
                ) from error
            raise
        if not isinstance(raw, list) or len(raw) < 4:
            raise InvalidResponseError("Réponse de recherche PCGamingWiki invalide")
        titles = raw[1] if isinstance(raw[1], list) else []
        urls = raw[3] if isinstance(raw[3], list) else []
        games = []
        for index, title in enumerate(titles[:5]):
            title = str(title or "").strip()
            if not title:
                continue
            source_url = _https_url(urls[index] if index < len(urls) else "")
            if not source_url:
                source_url = BASE_URL + "/wiki/" + urllib.parse.quote(title.replace(" ", "_"))
            games.append(ProviderGame(
                provider=self.id,
                external_id=title,
                title=title,
                source_url=source_url,
                confidence="medium",
                external_ids={"pcgamingwiki": title},
                complete=False,
            ))
        if not games and exact_error:
            raise exact_error
        return games

    def get_game(self, external_id: str) -> ProviderGame:
        page_name = str(external_id or "").strip()
        if not page_name:
            raise ValueError("Page PCGamingWiki non renseignée")
        raw = self._json({
            "action": "query",
            "titles": page_name,
            "redirects": 1,
            "prop": "pageimages|extracts|info",
            "piprop": "original|thumbnail",
            "pithumbsize": 600,
            "exintro": 1,
            "explaintext": 1,
            "inprop": "url",
            "format": "json",
        })
        pages = ((raw or {}).get("query") or {}).get("pages") if isinstance(raw, dict) else None
        if not isinstance(pages, dict) or not pages:
            raise InvalidResponseError("Fiche PCGamingWiki introuvable")
        page = next(iter(pages.values()))
        if not isinstance(page, dict) or page.get("missing") is not None:
            raise ValueError("PCGamingWiki ne fournit pas de fiche pour ce jeu")
        title = str(page.get("title") or page_name).strip()
        source_url = _https_url(page.get("fullurl")) or (
            BASE_URL + "/wiki/" + urllib.parse.quote(title.replace(" ", "_"))
        )
        retrieved_at = utc_now_iso()
        values = {
            "title": title,
            "summary": str(page.get("extract") or "").strip(),
            "external_ids": {"pcgamingwiki": title},
        }
        metadata = [
            MetadataCandidate(
                field=field_name,
                value=value,
                provider=self.id,
                source_url=source_url,
                confidence="medium",
                retrieved_at=retrieved_at,
                external_id=title,
            )
            for field_name, value in values.items()
            if value not in (None, "", [], {})
        ]
        image = page.get("original") if isinstance(page.get("original"), dict) else page.get("thumbnail")
        artwork = []
        if isinstance(image, dict) and _https_url(image.get("source")):
            artwork.append(ArtworkCandidate(
                type="cover",
                url=_https_url(image.get("source")),
                provider=self.id,
                source_url=source_url,
                width=image.get("width"),
                height=image.get("height"),
                external_id=title,
                retrieved_at=retrieved_at,
            ))
        return ProviderGame(
            provider=self.id,
            external_id=title,
            title=title,
            source_url=source_url,
            confidence="medium",
            retrieved_at=retrieved_at,
            external_ids={"pcgamingwiki": title},
            metadata=metadata,
            artwork=artwork,
            complete=True,
        )

    def get_artwork(self, external_id: str):
        return self.get_game(external_id).artwork
