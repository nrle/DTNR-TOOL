"""Cache atomique des métadonnées UI, séparé des Exemplaires BagIt."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import json
import os
import re
import tempfile
import threading

from detenir_core.chemins import CheminsDonnees


SCHEMA_VERSION = 1
_SAFE_KEY = re.compile(r"^[a-z0-9][a-z0-9_-]{0,127}$")


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


class MetadataCache:
    def __init__(self, root=None):
        if root is None:
            root = CheminsDonnees.creer().cache_metadata
        self.root = os.path.abspath(root)
        self._lock = threading.RLock()

    @staticmethod
    def validate_key(game_key):
        value = str(game_key or "").strip().lower()
        if not _SAFE_KEY.fullmatch(value):
            raise ValueError("Clé de cache metadata invalide")
        return value

    def directory(self, game_key):
        return os.path.join(self.root, self.validate_key(game_key))

    def metadata_path(self, game_key):
        return os.path.join(self.directory(game_key), "metadata.json")

    def read(self, game_key):
        path = self.metadata_path(game_key)
        if not os.path.isfile(path):
            return None
        try:
            with open(path, encoding="utf-8") as stream:
                value = json.load(stream)
            if not isinstance(value, dict) or value.get("schema_version") != SCHEMA_VERSION:
                return None
            return value
        except (OSError, ValueError, json.JSONDecodeError):
            return None

    def _write(self, game_key, value):
        directory = self.directory(game_key)
        os.makedirs(directory, exist_ok=True)
        path = self.metadata_path(game_key)
        temporary = None
        try:
            descriptor, temporary = tempfile.mkstemp(prefix=".metadata-", suffix=".json", dir=directory)
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                json.dump(value, stream, indent=2, ensure_ascii=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
            return deepcopy(value)
        finally:
            if temporary and os.path.exists(temporary):
                os.unlink(temporary)

    def update(self, game_key, **sections):
        game_key = self.validate_key(game_key)
        with self._lock:
            value = self.read(game_key) or {
                "schema_version": SCHEMA_VERSION,
                "game_key": game_key,
                "created_at": _now_iso(),
            }
            for name, content in sections.items():
                value[name] = deepcopy(content)
            value["updated_at"] = _now_iso()
            return self._write(game_key, value)

    def save_search(self, game_key, identity, result):
        return self.update(game_key, identity=identity, search=result)

    def save_preview(self, game_key, match_id, preview):
        with self._lock:
            value = self.read(game_key) or {
                "schema_version": SCHEMA_VERSION,
                "game_key": self.validate_key(game_key),
                "created_at": _now_iso(),
            }
            previews = dict(value.get("previews") or {})
            previews[str(match_id)] = deepcopy(preview)
            value["previews"] = previews
            value["updated_at"] = _now_iso()
            return self._write(game_key, value)

    def get_preview(self, game_key, match_id):
        value = self.read(game_key) or {}
        preview = (value.get("previews") or {}).get(str(match_id))
        return deepcopy(preview) if isinstance(preview, dict) else None

    def save_applied(self, game_key, applied):
        return self.update(game_key, applied=applied)

    def get_applied(self, game_key):
        value = self.read(game_key) or {}
        applied = value.get("applied")
        return deepcopy(applied) if isinstance(applied, dict) else None

    def asset_path(self, game_key, filename):
        game_directory = self.directory(game_key)
        filename = os.path.basename(str(filename or ""))
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,96}\.(?:jpg|png|webp|gif)", filename):
            raise ValueError("Nom d’asset metadata invalide")
        return os.path.join(game_directory, filename)

    def invalidate(self, game_key):
        """Invalide les résultats réseau tout en conservant l’application et les images."""
        with self._lock:
            value = self.read(game_key)
            if not value:
                return False
            value.pop("search", None)
            value.pop("previews", None)
            value["updated_at"] = _now_iso()
            self._write(game_key, value)
            return True
