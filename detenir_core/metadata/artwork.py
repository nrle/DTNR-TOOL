"""Téléchargement borné et lecture locale des visuels de cache."""

from __future__ import annotations

import base64
from copy import deepcopy
import os
import tempfile

from .cache import MetadataCache
from .models import ArtworkCandidate
from .network import HttpClient


EXTENSIONS = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "image/gif": "gif",
}
MIME_BY_EXTENSION = {extension: mime for mime, extension in EXTENSIONS.items()}


def _jpeg_dimensions(data):
    if not data.startswith(b"\xff\xd8"):
        return None
    position = 2
    start_of_frame = {
        0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
        0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF,
    }
    while position + 8 < len(data):
        if data[position] != 0xFF:
            position += 1
            continue
        while position < len(data) and data[position] == 0xFF:
            position += 1
        if position >= len(data):
            break
        marker = data[position]
        position += 1
        if marker in {0x01, *range(0xD0, 0xDA)}:
            continue
        if position + 2 > len(data):
            break
        length = int.from_bytes(data[position:position + 2], "big")
        if length < 2 or position + length > len(data):
            break
        if marker in start_of_frame and length >= 7:
            height = int.from_bytes(data[position + 3:position + 5], "big")
            width = int.from_bytes(data[position + 5:position + 7], "big")
            return (width, height) if width and height else None
        position += length
    return None


def _webp_dimensions(data):
    if len(data) < 30 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    kind = data[12:16]
    if kind == b"VP8X":
        return (
            1 + int.from_bytes(data[24:27], "little"),
            1 + int.from_bytes(data[27:30], "little"),
        )
    if kind == b"VP8L" and len(data) >= 25 and data[20] == 0x2F:
        bits = int.from_bytes(data[21:25], "little")
        return 1 + (bits & 0x3FFF), 1 + ((bits >> 14) & 0x3FFF)
    marker = data.find(b"\x9d\x01\x2a", 20)
    if kind == b"VP8 " and marker >= 0 and marker + 7 <= len(data):
        width = int.from_bytes(data[marker + 3:marker + 5], "little") & 0x3FFF
        height = int.from_bytes(data[marker + 5:marker + 7], "little") & 0x3FFF
        return (width, height) if width and height else None
    return None


def image_dimensions(data, content_type):
    """Lit les dimensions intrinsèques sans dépendance d’imagerie externe."""
    if content_type == "image/png" and len(data) >= 24 and data.startswith(b"\x89PNG\r\n\x1a\n"):
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if content_type == "image/gif" and len(data) >= 10 and data[:6] in {b"GIF87a", b"GIF89a"}:
        return int.from_bytes(data[6:8], "little"), int.from_bytes(data[8:10], "little")
    if content_type == "image/jpeg":
        return _jpeg_dimensions(data)
    if content_type == "image/webp":
        return _webp_dimensions(data)
    return None


def _with_measured_dimensions(candidate, data, content_type):
    dimensions = image_dimensions(data, content_type)
    if not dimensions:
        return candidate
    value = candidate.to_dict(include_data=False)
    value.update({"width": dimensions[0], "height": dimensions[1], "aspect_ratio": None})
    if candidate.type == "cover" and dimensions[0] >= dimensions[1]:
        # Dernier garde-fou : une bannière mal étiquetée reste exploitable comme
        # hero mais ne peut plus être appliquée silencieusement comme jaquette.
        value.update({"id": "", "type": "hero", "cache_file": None})
    return ArtworkCandidate.from_dict(value)


class ArtworkManager:
    def __init__(self, cache=None, client=None):
        self.cache = cache or MetadataCache()
        self.client = client or HttpClient(timeout=12)

    def _with_data_url(self, game_key, candidate):
        candidate = ArtworkCandidate.from_dict(candidate) if isinstance(candidate, dict) else candidate
        if not candidate.cache_file:
            return candidate
        try:
            path = self.cache.asset_path(game_key, candidate.cache_file)
            if not os.path.isfile(path):
                candidate.cache_file = None
                return candidate
            extension = os.path.splitext(path)[1].lower().lstrip(".")
            mime = MIME_BY_EXTENSION.get(extension)
            if not mime:
                return candidate
            with open(path, "rb") as stream:
                data = stream.read(8 * 1024 * 1024 + 1)
            if not data or len(data) > 8 * 1024 * 1024:
                return candidate
            measured = _with_measured_dimensions(candidate, data, mime)
            measured.cache_file = candidate.cache_file
            candidate = measured
            candidate.data_url = f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"
        except (OSError, ValueError):
            candidate.data_url = None
        return candidate

    def cache_candidate(self, game_key, candidate):
        candidate = ArtworkCandidate.from_dict(candidate) if isinstance(candidate, dict) else candidate
        if candidate.cache_file:
            hydrated = self._with_data_url(game_key, candidate)
            if hydrated.data_url:
                return hydrated
        data, content_type, _ = self.client.get_image(candidate.url)
        candidate = _with_measured_dimensions(candidate, data, content_type)
        extension = EXTENSIONS[content_type]
        filename = f"{candidate.id}.{extension}"
        directory = self.cache.directory(game_key)
        os.makedirs(directory, exist_ok=True)
        destination = self.cache.asset_path(game_key, filename)
        temporary = None
        try:
            descriptor, temporary = tempfile.mkstemp(prefix=f".{candidate.id}-", suffix=".asset", dir=directory)
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, destination)
        finally:
            if temporary and os.path.exists(temporary):
                os.unlink(temporary)
        candidate.cache_file = filename
        return self._with_data_url(game_key, candidate)

    def hydrate_preview(self, game_key, preview, maximum=3):
        result = deepcopy(preview)
        hydrated = []
        downloaded = 0
        for raw in result.get("artwork") or []:
            candidate = ArtworkCandidate.from_dict(raw)
            try:
                candidate = self._with_data_url(game_key, candidate)
                if not candidate.data_url and downloaded < maximum and candidate.type in {"cover", "logo"}:
                    candidate = self.cache_candidate(game_key, candidate)
                    downloaded += 1
            except Exception as error:
                value = candidate.to_dict(include_data=False)
                value["cache_error"] = str(error)
                hydrated.append(value)
                continue
            hydrated.append(candidate.to_dict(include_data=True))
        result["artwork"] = hydrated
        return result

    @staticmethod
    def without_embedded_data(preview):
        result = deepcopy(preview)
        for artwork in result.get("artwork") or []:
            artwork.pop("data_url", None)
        return result
