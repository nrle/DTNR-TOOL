"""Provider Steam Store et façade de compatibilité de l’ancien connecteur."""

from __future__ import annotations

from html.parser import HTMLParser
import re
from typing import Any, Dict
import urllib.parse

from .base import MetadataProvider
from ..models import (
    ArtworkCandidate,
    GameIdentity,
    MetadataCandidate,
    ProviderGame,
    normalized_text,
    utc_now_iso,
)
from ..network import HttpClient, InvalidResponseError, NetworkError


URL_DETAILS = "https://store.steampowered.com/api/appdetails"
URL_SEARCH = "https://store.steampowered.com/search/results/"
URL_LIBRARY_COVER = (
    "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/"
    "{appid}/library_600x900_2x.jpg"
)
SEARCH_LIMIT = 10
SCREENSHOT_LIMIT = 5


class _SteamSearchParser(HTMLParser):
    """Extrait uniquement l’identité publique des jeux du fragment Steam."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.games = []
        self._current = None
        self._in_title = False
        self._title_parts = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "a":
            appid = str(attributes.get("data-ds-appid") or "").strip()
            if appid.isdigit():
                self._current = {"appid": appid}
                self._in_title = False
                self._title_parts = []
        elif self._current and tag == "span":
            classes = str(attributes.get("class") or "").split()
            if "title" in classes:
                self._in_title = True
                self._title_parts = []

    def handle_data(self, data):
        if self._current and self._in_title:
            self._title_parts.append(data)

    def handle_endtag(self, tag):
        if tag == "span" and self._in_title:
            self._in_title = False
        elif tag == "a" and self._current:
            title = " ".join("".join(self._title_parts).split())
            if title:
                self.games.append({**self._current, "title": title})
            self._current = None
            self._title_parts = []


def _search_terms(title):
    title = " ".join(str(title or "").split()).strip()
    if not title:
        return []
    terms = [title]
    # Les boutiques ajoutent souvent une mention d’édition absente du titre
    # canonique Steam (par exemple « POSTAL Classic And Uncut » -> « POSTAL »).
    simplified = re.sub(
        r"\s+(?:classic\s+and\s+uncut|game\s+of\s+the\s+year|goty|"
        r"complete|definitive|deluxe|enhanced|gold|remastered|special|ultimate)"
        r"(?:\s+edition)?\s*$",
        "",
        title,
        flags=re.IGNORECASE,
    ).strip(" -:–—")
    if simplified and normalized_text(simplified) != normalized_text(title):
        terms.append(simplified)
    return terms


def _parse_search_results(raw):
    if not isinstance(raw, dict) or raw.get("success") not in (1, True):
        raise InvalidResponseError("Réponse de recherche Steam invalide")
    fragment = raw.get("results_html")
    if not isinstance(fragment, str):
        raise InvalidResponseError("La recherche Steam ne contient aucun résultat lisible")
    parser = _SteamSearchParser()
    try:
        parser.feed(fragment)
        parser.close()
    except (TypeError, ValueError) as error:
        raise InvalidResponseError("Résultats de recherche Steam illisibles") from error
    return parser.games


def _dimensions_from_url(url, fallback=None):
    match = re.search(r"(?<!\d)(\d{2,5})x(\d{2,5})(?!\d)", str(url or ""))
    if match:
        return int(match.group(1)), int(match.group(2))
    return fallback or (None, None)


def _names(elements):
    return [
        str(element.get("description"))
        for element in (elements or [])
        if isinstance(element, dict) and element.get("description")
    ]


def _data_block(appid: str, raw: Any) -> Dict[str, Any]:
    block = raw.get(str(appid), {}) if isinstance(raw, dict) else {}
    if not block.get("success") or not isinstance(block.get("data"), dict):
        raise ValueError("Steam ne fournit pas de fiche publique pour cet AppID")
    return block["data"]


def normalize_legacy(appid, raw):
    """Conserve exactement le format utilisé historiquement par sources/."""
    data = _data_block(str(appid), raw)
    platforms = data.get("platforms") if isinstance(data.get("platforms"), dict) else {}
    return {
        "identifiant": str(appid),
        "titre": data.get("name", ""),
        "type": data.get("type", ""),
        "developpeurs": list(data.get("developers") or []),
        "editeurs": list(data.get("publishers") or []),
        "date_sortie": (data.get("release_date") or {}).get("date", ""),
        "plateformes": [name for name, present in platforms.items() if present],
        "langues": data.get("supported_languages", ""),
        "genres": _names(data.get("genres")),
        "categories": _names(data.get("categories")),
        "dlc": [str(item) for item in (data.get("dlc") or []) if str(item).isdigit()],
        "description_courte": data.get("short_description", ""),
        "image_entete": data.get("header_image", ""),
        "url_officielle": f"https://store.steampowered.com/app/{appid}/",
    }


def fetch_raw(appid, timeout=12, client=None):
    appid = str(appid).strip()
    if not appid.isdigit():
        raise ValueError("AppID Steam invalide")
    url = URL_DETAILS + "?" + urllib.parse.urlencode({"appids": appid, "l": "french"})
    raw, _ = (client or HttpClient(timeout=timeout)).get_json(url, timeout=timeout)
    _data_block(appid, raw)
    return raw, url


def fetch_legacy(appid, timeout=12, client=None):
    appid = str(appid).strip()
    raw, url = fetch_raw(appid, timeout=timeout, client=client)
    return {
        "schema_version": 1,
        "source": "Steam Store API",
        "plateforme": "steam",
        "identifiant": appid,
        "url_requete": url,
        "langue": "fr",
        "collecte_le": utc_now_iso(),
        "officielle": True,
        "metadonnees": normalize_legacy(appid, raw),
        "reponse_brute": raw,
    }


class SteamStoreProvider(MetadataProvider):
    id = "steam"
    label = "Steam Store"

    def __init__(self, client=None, timeout=12):
        self.client = client or HttpClient(timeout=timeout)
        self.timeout = timeout

    def search(self, identity: GameIdentity):
        appid = identity.external_ids.get("steam")
        if appid:
            return [self.get_game(appid)]
        terms = _search_terms(identity.title)
        if not terms:
            return []
        for term in terms:
            games = self._search_title(term)
            ranked = self._rank_title_matches(games, terms[-1])
            if ranked:
                return ranked
        return []

    def _search_title(self, title):
        parameters = {
            "query": "",
            "start": 0,
            "count": 50,
            "dynamic_data": "",
            "sort_by": "_ASC",
            "infinite": 1,
            "term": title,
            "category1": 998,
            "ignore_preferences": 1,
            "l": "french",
            "cc": "FR",
        }
        url = URL_SEARCH + "?" + urllib.parse.urlencode(parameters)
        raw, _ = self.client.get_json(url, timeout=self.timeout)
        return _parse_search_results(raw)

    def _library_cover(self, appid, source_url, retrieved_at):
        url = URL_LIBRARY_COVER.format(appid=appid)
        try:
            resolved = self.client.resolve_url(url, timeout=self.timeout)
        except (NetworkError, InvalidResponseError, ValueError):
            return None
        return ArtworkCandidate(
            type="cover",
            url=str(resolved),
            provider=self.id,
            source_url=source_url,
            width=600,
            height=900,
            external_id=appid,
            retrieved_at=retrieved_at,
        )

    @staticmethod
    def _rank_title_matches(games, reference_title):
        reference = normalized_text(reference_title)
        if not reference:
            return []
        phrase = f" {reference} "
        ranked = []
        for index, game in enumerate(games):
            title = str(game.get("title") or "").strip()
            appid = str(game.get("appid") or "").strip()
            candidate = normalized_text(title)
            if not appid.isdigit() or not candidate or phrase not in f" {candidate} ":
                continue
            if candidate == reference:
                score = 0
            elif candidate.startswith(reference + " "):
                score = 1
            else:
                score = 2
            ranked.append((score, index, appid, title))
        ranked.sort(key=lambda item: (item[0], item[1]))
        return [
            ProviderGame(
                provider="steam",
                external_id=appid,
                title=title,
                source_url=f"https://store.steampowered.com/app/{appid}/",
                confidence="medium",
                external_ids={"steam": appid},
                complete=False,
            )
            for _, _, appid, title in ranked[:SEARCH_LIMIT]
        ]

    def get_game(self, external_id: str) -> ProviderGame:
        appid = str(external_id or "").strip()
        raw, _ = fetch_raw(appid, timeout=self.timeout, client=self.client)
        data = _data_block(appid, raw)
        source_url = f"https://store.steampowered.com/app/{appid}/"
        retrieved_at = utc_now_iso()
        platforms = data.get("platforms") if isinstance(data.get("platforms"), dict) else {}
        values = {
            "title": data.get("name"),
            "developer": ", ".join(str(item) for item in data.get("developers") or []),
            "publisher": ", ".join(str(item) for item in data.get("publishers") or []),
            "release_date": (data.get("release_date") or {}).get("date"),
            "summary": data.get("short_description"),
            "external_ids": {"steam": appid},
            "genres": _names(data.get("genres")),
            "platforms": [name for name, present in platforms.items() if present],
        }
        metadata = [
            MetadataCandidate(
                field=field_name,
                value=value,
                provider=self.id,
                source_url=source_url,
                confidence="high",
                retrieved_at=retrieved_at,
                external_id=appid,
            )
            for field_name, value in values.items()
            if value not in (None, "", [], {})
        ]
        artwork = []
        library_cover = self._library_cover(appid, source_url, retrieved_at)
        if library_cover:
            artwork.append(library_cover)

        capsule_url = data.get("capsule_image") or data.get("capsule_imagev5")
        if capsule_url:
            width, height = _dimensions_from_url(capsule_url)
            artwork.append(ArtworkCandidate(
                type="hero",
                url=str(capsule_url),
                provider=self.id,
                source_url=source_url,
                width=width,
                height=height,
                external_id=appid,
                retrieved_at=retrieved_at,
            ))
        header_url = data.get("header_image")
        if header_url and header_url != capsule_url:
            width, height = _dimensions_from_url(header_url, fallback=(460, 215))
            artwork.append(ArtworkCandidate(
                type="hero",
                url=str(header_url),
                provider=self.id,
                source_url=source_url,
                width=width,
                height=height,
                external_id=appid,
                retrieved_at=retrieved_at,
            ))
        for raw_screenshot in (data.get("screenshots") or [])[:SCREENSHOT_LIMIT]:
            if not isinstance(raw_screenshot, dict):
                continue
            screenshot_url = str(raw_screenshot.get("path_full") or "").strip()
            if not screenshot_url.startswith("https://"):
                continue
            width, height = _dimensions_from_url(screenshot_url)
            artwork.append(ArtworkCandidate(
                type="screenshot",
                url=screenshot_url,
                provider=self.id,
                source_url=source_url,
                width=width,
                height=height,
                external_id=appid,
                retrieved_at=retrieved_at,
            ))
        title = str(data.get("name") or "").strip()
        if not title:
            raise InvalidResponseError("La fiche Steam ne contient aucun titre")
        return ProviderGame(
            provider=self.id,
            external_id=appid,
            title=title,
            source_url=source_url,
            confidence="high",
            retrieved_at=retrieved_at,
            external_ids={"steam": appid},
            metadata=metadata,
            artwork=artwork,
            complete=True,
        )

    def get_artwork(self, external_id: str):
        return self.get_game(external_id).artwork
