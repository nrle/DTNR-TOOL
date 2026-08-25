"""Couche HTTP stdlib bornée et sans gestion de secrets."""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request

from detenir_core.version import APP_VERSION

USER_AGENT = f"Detenir/{APP_VERSION} (+https://github.com/nrle/detnr)"


class NetworkError(RuntimeError):
    pass


class InvalidResponseError(RuntimeError):
    pass


class HttpClient:
    def __init__(self, user_agent=USER_AGENT, timeout=10, max_json_bytes=4 * 1024 * 1024):
        self.user_agent = user_agent
        self.timeout = timeout
        self.max_json_bytes = max_json_bytes

    def _open(self, url, timeout=None):
        if not str(url).lower().startswith("https://"):
            raise ValueError("Seules les requêtes HTTPS sont autorisées")
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": self.user_agent,
                "Accept": "application/json, image/*;q=0.8, text/html;q=0.7, */*;q=0.5",
            },
        )
        try:
            response = urllib.request.urlopen(request, timeout=timeout or self.timeout)
            status = getattr(response, "status", None)
            if status is None:
                status = response.getcode()
            if status != 200:
                response.close()
                raise NetworkError(f"Le service distant a répondu HTTP {status}")
            final_url = response.geturl()
            if not str(final_url).lower().startswith("https://"):
                response.close()
                raise NetworkError("Le service distant a effectué une redirection non sécurisée")
            return response
        except urllib.error.HTTPError as error:
            raise NetworkError(f"Le service distant a répondu HTTP {error.code}") from error
        except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as error:
            raise NetworkError(f"Service distant inaccessible : {error}") from error

    @staticmethod
    def _read_bounded(response, limit):
        data = response.read(limit + 1)
        if len(data) > limit:
            raise InvalidResponseError("Réponse distante trop volumineuse")
        return data

    def get_json(self, url, timeout=None):
        with self._open(url, timeout=timeout) as response:
            data = self._read_bounded(response, self.max_json_bytes)
            final_url = response.geturl()
        try:
            value = json.loads(data.decode("utf-8"))
        except (UnicodeError, ValueError, json.JSONDecodeError) as error:
            raise InvalidResponseError("Réponse distante illisible") from error
        return value, final_url

    def resolve_url(self, url, timeout=None):
        with self._open(url, timeout=timeout) as response:
            final_url = response.geturl()
        return final_url

    def get_image(self, url, timeout=None, max_bytes=8 * 1024 * 1024):
        with self._open(url, timeout=timeout) as response:
            content_type = str(response.headers.get("Content-Type") or "").split(";", 1)[0].lower()
            if content_type not in {"image/jpeg", "image/png", "image/webp", "image/gif"}:
                raise InvalidResponseError("Le visuel distant n’est pas une image prise en charge")
            data = self._read_bounded(response, max_bytes)
            final_url = response.geturl()
        if not data:
            raise InvalidResponseError("Le visuel distant est vide")
        return data, content_type, final_url
