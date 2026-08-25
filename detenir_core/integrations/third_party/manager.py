"""Orchestration opt-in et staging des outils tiers."""

import os
import copy
import json
import re
import shutil
import stat
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import PurePath
from pathlib import Path

from detenir_core.fichiers_systeme import (
    est_fichier_systeme_non_significatif,
    ignorer_fichiers_systeme,
)
from detenir_core.chemins import CheminsDonnees

from .base_adapter import BaseThirdPartyAdapter
from .steamautocrack_adapter import SteamAutoCrackAdapter
from .steamless_adapter import SteamlessAdapter


class ThirdPartyManager:
    _ADAPTERS = {"steamless": SteamlessAdapter, "steamautocrack": SteamAutoCrackAdapter}
    _DISCOVERY_NAMES = {
        "steamless": ("Steamless.CLI", "Steamless.CLI.exe", "steamless", "steamless.exe"),
        "steamautocrack": ("SAC", "SAC.exe", "SteamAutoCrack", "SteamAutoCrack.exe"),
    }

    def __init__(self, parametres_manager, project_root=None, timeout=300, write_lock=None, data_root=None):
        self.parametres_manager = parametres_manager
        project_root_argument = project_root
        self.project_root = Path(project_root or Path(__file__).resolve().parents[3]).expanduser().resolve()
        self.third_party_root = self.project_root / "third_party"
        self.data_root = Path(data_root) if data_root else (
            self.project_root / "data" if project_root_argument is not None
            else CheminsDonnees.creer().racine
        )
        self.timeout = timeout
        self.write_lock = write_lock or threading.RLock()
        self._stagings = {}
        self._load_stagings()

    def _load_stagings(self):
        parent = self.data_root / "cache" / "third_party"
        if not parent.is_dir():
            return
        try:
            stagings = list(parent.iterdir())
        except OSError:
            return
        for staging in stagings:
            manifest = staging / ".detenir-staging.json"
            if not staging.is_dir() or staging.is_symlink():
                continue
            try:
                data = self._read_manifest(manifest)
                if data.get("staging_id") and data.get("tool_id"):
                    self._stagings[str(data["staging_id"])] = staging
            except (OSError, ValueError, TypeError):
                continue

    @staticmethod
    def _read_manifest(manifest):
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(manifest, flags)
        try:
            manifest_stat = os.fstat(descriptor)
            if not stat.S_ISREG(manifest_stat.st_mode) or getattr(manifest_stat, "st_nlink", 1) > 1:
                raise ValueError("Manifest de staging non régulier.")
            if manifest_stat.st_size > 16 * 1024 * 1024:
                raise ValueError("Manifest de staging disproportionné.")
            with os.fdopen(descriptor, "r", encoding="utf-8") as stream:
                descriptor = None
                payload = json.load(stream)
                final_stat = os.fstat(stream.fileno())
            if (
                final_stat.st_size != manifest_stat.st_size
                or final_stat.st_mtime_ns != manifest_stat.st_mtime_ns
                or getattr(final_stat, "st_nlink", 1) > 1
            ):
                raise ValueError("Le manifest a changé pendant sa lecture.")
            return payload
        finally:
            if descriptor is not None:
                os.close(descriptor)

    def _configuration(self):
        return self.parametres_manager.get_parametres().get("third_party", {})

    def _resolve_configured_path(self, configured_path):
        """Résout un ancien chemin relatif depuis la racine stable du projet."""
        path = Path(str(configured_path)).expanduser()
        if not path.is_absolute():
            path = self.project_root / path
        path = Path(os.path.abspath(str(path)))
        # Canonicalise les parents (notamment /var -> /private/var sur macOS)
        # sans déréférencer le dernier composant : un exécutable qui est lui-même
        # un symlink doit encore pouvoir être identifié et refusé par lstat().
        return path.parent.resolve(strict=False) / path.name

    @staticmethod
    def _is_regular_file_no_follow(path):
        try:
            return stat.S_ISREG(os.lstat(path).st_mode)
        except OSError:
            return False

    def normaliser_parametres(self, parametres):
        """Renvoie une copie avec des chemins tiers absolus et stables.

        Les chemins absents restent enregistrables afin de pouvoir présenter
        l'état « fichier absent ». En revanche, un dossier, un lien symbolique
        ou un fichier spécial existant est refusé.
        """
        normalises = copy.deepcopy(parametres)
        if not isinstance(normalises, dict):
            return normalises
        third_party = normalises.get("third_party")
        if not isinstance(third_party, dict):
            return normalises
        for tool_id in self._ADAPTERS:
            config = third_party.get(tool_id)
            if not isinstance(config, dict):
                continue
            configured_path = config.get("executable_path")
            if not configured_path:
                config["executable_path"] = None
                continue
            path = self._resolve_configured_path(configured_path)
            try:
                path_stat = os.lstat(path)
            except FileNotFoundError:
                config["executable_path"] = str(path.resolve(strict=False))
                continue
            except OSError as error:
                raise ValueError(f"Chemin de {tool_id} inaccessible : {error}") from error
            if stat.S_ISLNK(path_stat.st_mode):
                raise ValueError(f"Le chemin de {tool_id} ne peut pas être un lien symbolique.")
            if not stat.S_ISREG(path_stat.st_mode):
                raise ValueError(f"Le chemin de {tool_id} doit désigner un fichier régulier.")
            config["executable_path"] = str(path.resolve(strict=True))
        return normalises

    def _configured_path(self, tool_id, config):
        if config.get("executable_path"):
            return str(self._resolve_configured_path(config["executable_path"]))
        directories = [self.third_party_root / tool_id, self.third_party_root / tool_id.capitalize()]
        if tool_id == "steamless":
            directories.extend([
                self.third_party_root,
                self.third_party_root / "linux" / "deps" / "Steamless",
            ])
        if tool_id == "steamautocrack":
            directories.append(self.third_party_root / "SteamAutoCrack" / "cli")
        for directory in directories:
            for name in self._DISCOVERY_NAMES[tool_id] + (("Steamless.CLI.dll",) if tool_id == "steamless" else ("SteamAutoCrack.CLI.exe",)):
                candidate = directory / name
                if self._is_regular_file_no_follow(candidate):
                    return str(candidate)
        for name in self._DISCOVERY_NAMES[tool_id]:
            candidate = self.third_party_root / tool_id / name
            if self._is_regular_file_no_follow(candidate):
                return str(candidate)
        return None

    def _adapter(self, tool_id):
        adapter_type = self._ADAPTERS.get(tool_id)
        if adapter_type is None:
            raise ValueError(f"Outil tiers inconnu : {tool_id}")
        config = self._configuration().get(tool_id, {})
        return adapter_type(self._configured_path(tool_id, config), timeout=self.timeout), bool(config.get("enabled", False))

    @staticmethod
    def _is_steam_context(context):
        if not isinstance(context, dict):
            return False
        if str(context.get("plateforme", "")).lower() == "steam":
            return True
        sources = context.get("sources_donnees", context.get("sources", [])) or []
        return any(isinstance(source, dict) and str(source.get("plateforme", source.get("platform", ""))).lower() == "steam" for source in sources)

    def get_available_tools_for(self, context):
        configuration = self._configuration()
        if not configuration.get("arrr_enabled") or not configuration.get("warning_acknowledged") or not self._is_steam_context(context):
            return []
        result = []
        for tool_id in self._ADAPTERS:
            adapter, enabled = self._adapter(tool_id)
            status = adapter.status(enabled=enabled, detect_version=False).to_dict()
            if enabled and status["available"]:
                result.append(status)
        return result

    @staticmethod
    def _safe_source(source):
        if not source:
            raise ValueError("Le dossier source est absent.")
        path = Path(source).expanduser()
        if not path.is_dir() or path.is_symlink():
            raise ValueError("Le dossier source est invalide ou symbolique.")
        for root, dirs, files in os.walk(path, followlinks=False):
            if any(os.path.islink(os.path.join(root, name)) for name in dirs):
                raise ValueError("Le dossier source contient un lien symbolique.")
            dirs[:] = list(dirs)
            if any(os.path.islink(os.path.join(root, name)) for name in files):
                raise ValueError("Le dossier source contient un lien symbolique.")
        return path.resolve()

    def _arguments_for(self, tool_id, context, staging):
        if tool_id == "steamautocrack":
            return {"app_id": self._steam_app_id(context), "arguments": []}
        candidates = []
        for component in context.get("composants", []):
            relative = component.get("chemin") or component.get("nom")
            if relative and str(relative).lower().endswith(".exe"):
                relative_text = str(relative).replace("\\", "/")
                relative_path = PurePath(relative_text)
                if relative_path.is_absolute() or ".." in relative_path.parts:
                    raise ValueError("Chemin de composant hors du staging.")
                staging_root = os.path.realpath(str(staging))
                candidate = Path(os.path.realpath(os.path.join(staging_root, *relative_path.parts)))
                if os.path.commonpath([staging_root, str(candidate)]) != staging_root:
                    raise ValueError("Chemin de composant hors du staging.")
                if candidate.is_file() and not candidate.is_symlink():
                    candidates.append(candidate)
        if not candidates:
            raise ValueError("Aucun exécutable principal explicite pour Steamless.")
        target = max(candidates, key=lambda path: path.stat().st_size)
        return ["--exp", "--realign", "--recalcchecksum", str(target)]

    @staticmethod
    def _steam_app_id(context):
        for source in context.get("sources_donnees", []):
            if source.get("plateforme") == "steam" and str(source.get("identifiant", "")).isdigit():
                return str(source["identifiant"])
        raise ValueError("Identifiant Steam absent du contexte.")

    def get_status(self):
        configuration = self._configuration()
        tools = []
        for tool_id in self._ADAPTERS:
            adapter, enabled = self._adapter(tool_id)
            # La détection d'état ne doit jamais exécuter le binaire, même avec
            # Arrrr et l'outil individuel activés. La version est interrogée
            # uniquement pendant un lancement demandé explicitement.
            status = adapter.status(enabled=enabled, detect_version=False).to_dict()
            executable_path = status.pop("executable_path", None)
            explicit_path = configuration.get(tool_id, {}).get("executable_path")
            status["path_configured"] = bool(explicit_path)
            status["path_detected"] = status["file_state"] == "trouve"
            status["version_state"] = "non_interrogee" if status["path_detected"] else "indisponible"
            if executable_path and explicit_path:
                status["path_display"] = str(self._resolve_configured_path(executable_path))
            elif executable_path:
                try:
                    status["path_display"] = str(Path(executable_path).relative_to(self.project_root))
                except ValueError:
                    status["path_display"] = str(Path(executable_path))
            else:
                status["path_display"] = None
            tools.append(status)
        return {"arrr_enabled": bool(configuration.get("arrr_enabled", False)), "warning_acknowledged": bool(configuration.get("warning_acknowledged", False)), "tools": tools}

    def run_tool(self, tool_id, context):
        with self.write_lock:
            return self._run_tool(tool_id, context)

    def _run_tool(self, tool_id, context):
        configuration = self._configuration()
        if not configuration.get("arrr_enabled") or not configuration.get("warning_acknowledged"):
            raise PermissionError("L'intégration Arrrr n'est pas activée ou confirmée.")
        if not self._is_steam_context(context):
            raise PermissionError("Cet outil est réservé aux contextes Steam détectés.")
        adapter, enabled = self._adapter(tool_id)
        if not enabled:
            raise PermissionError(f"L'outil {tool_id} est désactivé.")
        if not isinstance(context, dict):
            raise ValueError("Contexte d'outil tiers invalide.")
        context = {
            "dossier_source": context.get("dossier_source"),
            "sources_donnees": context.get("sources_donnees") or [],
            "composants": context.get("composants") or [],
        }
        source = self._safe_source(context.get("dossier_source"))
        staging_parent = self.data_root / "cache" / "third_party"
        staging_parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=f"{tool_id}-", dir=staging_parent))
        token = uuid.uuid4().hex
        try:
            staging.rmdir()
            shutil.copytree(
                source,
                staging,
                symlinks=True,
                ignore=ignorer_fichiers_systeme,
            )
            execution_arguments = self._arguments_for(tool_id, context, staging)
            version, _ = adapter.detect_version()
            result = adapter.run(staging, execution_arguments)
            result["version"] = version
            self._record_run(tool_id, result)
            if not result.get("success"):
                shutil.rmtree(staging, ignore_errors=True)
                return result
            manifest = {
                "staging_id": token,
                "tool_id": tool_id,
                "version": version,
                "snapshot": adapter._snapshot(staging),
            }
            (staging / ".detenir-staging.json").write_text(json.dumps(manifest), encoding="utf-8")
            self._stagings[token] = staging
            result["staging_id"] = token
            return result
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise

    def _record_run(self, tool_id, result):
        self._append_event({
            "event": "THIRD_PARTY_TOOL_RUN",
            "type": "THIRD_PARTY_TOOL_RUN",
            "tool": tool_id,
            "tool_id": tool_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "version": result.get("version"),
            "success": bool(result.get("success")),
            "exit_code": result.get("exit_code"),
            "files_before": result.get("files_before", 0),
            "files_after": result.get("files_after", 0),
            "target": "<staging>",
            "created_files": result.get("created_files", []),
            "modified_files": result.get("modified_files", []),
            "deleted_files": result.get("deleted_files", []),
            "error": result.get("error"),
        })

    def _append_event(self, event):
        journal = self.data_root / "rapports" / "third_party-events.jsonl"
        journal.parent.mkdir(parents=True, exist_ok=True)
        payload = {"timestamp": datetime.now(timezone.utc).isoformat(), **event}
        payload["error"] = self._redact_error(payload.get("error"))
        with journal.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def _record_staging_event(self, event_name, staging_id, success, error=None, **details):
        staging = self._stagings.get(str(staging_id))
        tool_id = details.pop("tool_id", None)
        version = details.pop("version", None)
        if staging is not None:
            try:
                manifest = self._read_manifest(staging / ".detenir-staging.json")
                tool_id = tool_id or manifest.get("tool_id")
                version = version or manifest.get("version")
            except (OSError, ValueError, TypeError):
                pass
        self._append_event({
            "event": event_name,
            "type": event_name,
            "tool": tool_id,
            "tool_id": tool_id,
            "version": version,
            "staging_id": str(staging_id),
            "success": bool(success),
            "target": "<destination>" if details.pop("has_destination", False) else "<staging>",
            "error": error,
            **details,
        })

    def _redact_error(self, error):
        if not error:
            return error
        cleaned = str(error)
        for known_path in (self.project_root, self.third_party_root, Path.home()):
            cleaned = cleaned.replace(str(known_path), "<path>")
        cleaned = re.sub(r"(?<![\w.])(?:[A-Za-z]:[\\/]|/)[^\s'\";,]+", "<path>", cleaned)
        return cleaned

    def _validate_staging_details(self, staging_id):
        staging = self._stagings.get(str(staging_id))
        if staging is None or not staging.is_dir() or staging.is_symlink():
            return {"valid": False, "error": "Staging introuvable."}, None
        try:
            manifest = self._read_manifest(staging / ".detenir-staging.json")
            current = BaseThirdPartyAdapter._snapshot(staging)
            if ".detenir-staging.json" not in current:
                return {"valid": False, "error": "Manifest de staging absent."}, None
            current.pop(".detenir-staging.json")
            if manifest != self._read_manifest(staging / ".detenir-staging.json"):
                return {"valid": False, "error": "Le manifest a changé pendant la validation."}, None
            self._adapter(manifest["tool_id"])
            expected = manifest.get("snapshot")
            if not isinstance(expected, dict) or current != expected:
                return {"valid": False, "error": "Le staging a changé depuis son exécution."}, None
            return {
                "valid": True,
                "tool_id": manifest["tool_id"],
                "version": manifest.get("version"),
            }, current
        except ValueError as error:
            return {"valid": False, "error": str(error)}, None
        except (OSError, KeyError, TypeError, json.JSONDecodeError):
            return {"valid": False, "error": "Manifest de staging invalide."}, None

    def validate_staging(self, staging_id):
        with self.write_lock:
            validation, _ = self._validate_staging_details(staging_id)
            return validation

    def publish_staging(self, staging_id, destination):
        with self.write_lock:
            return self._publish_staging(staging_id, destination)

    @staticmethod
    def _publication_ignore(_directory, names):
        return tuple(
            name for name in names
            if name == ".detenir-staging.json" or est_fichier_systeme_non_significatif(name)
        )

    @staticmethod
    def _copy_regular_file_no_follow(source, destination):
        """Copie un fichier régulier sans jamais ouvrir un symlink comme source."""
        source_path = Path(source)
        destination_path = Path(destination)
        source_descriptor = None
        destination_descriptor = None
        try:
            source_stat = os.lstat(source_path)
            if not stat.S_ISREG(source_stat.st_mode) or getattr(source_stat, "st_nlink", 1) > 1:
                raise ValueError(f"Entrée source non régulière pendant la copie : {source_path.name}")
            source_flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
            source_descriptor = os.open(source_path, source_flags)
            opened_stat = os.fstat(source_descriptor)
            if (
                not stat.S_ISREG(opened_stat.st_mode)
                or getattr(opened_stat, "st_nlink", 1) > 1
                or (opened_stat.st_dev, opened_stat.st_ino) != (source_stat.st_dev, source_stat.st_ino)
            ):
                raise ValueError(f"La source a changé pendant la copie : {source_path.name}")

            destination_flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
            destination_descriptor = os.open(destination_path, destination_flags, stat.S_IMODE(opened_stat.st_mode))
            with os.fdopen(source_descriptor, "rb") as source_stream, os.fdopen(destination_descriptor, "wb") as destination_stream:
                source_descriptor = None
                destination_descriptor = None
                shutil.copyfileobj(source_stream, destination_stream, length=1024 * 1024)
                destination_stream.flush()
                os.fsync(destination_stream.fileno())
                final_stat = os.fstat(source_stream.fileno())
            if (
                final_stat.st_size != opened_stat.st_size
                or final_stat.st_mtime_ns != opened_stat.st_mtime_ns
                or getattr(final_stat, "st_nlink", 1) > 1
            ):
                raise ValueError(f"La source a changé pendant la copie : {source_path.name}")
            try:
                os.utime(
                    destination_path,
                    ns=(opened_stat.st_atime_ns, opened_stat.st_mtime_ns),
                    follow_symlinks=False,
                )
            except (NotImplementedError, OSError):
                pass
            return str(destination_path)
        except Exception:
            try:
                destination_path.unlink()
            except FileNotFoundError:
                pass
            raise
        finally:
            if source_descriptor is not None:
                os.close(source_descriptor)
            if destination_descriptor is not None:
                os.close(destination_descriptor)

    def _publish_staging(self, staging_id, destination):
        validation, expected_snapshot = self._validate_staging_details(staging_id)
        if not validation["valid"]:
            self._record_staging_event(
                "THIRD_PARTY_STAGING_VERIFICATION_FAILED",
                staging_id,
                False,
                validation["error"],
                has_destination=True,
            )
            self._record_staging_event(
                "THIRD_PARTY_STAGING_PUBLISH_REFUSED",
                staging_id,
                False,
                validation["error"],
                has_destination=True,
            )
            raise ValueError(validation["error"])
        try:
            if not destination:
                raise ValueError("La destination de publication est absente.")
            target = Path(destination).expanduser().resolve()
        except (OSError, TypeError, ValueError) as error:
            self._record_staging_event(
                "THIRD_PARTY_STAGING_PUBLISH_REFUSED",
                staging_id,
                False,
                error,
                has_destination=True,
            )
            raise ValueError("La destination de publication est invalide.") from error
        staging = self._stagings[str(staging_id)].resolve()
        if target == staging or staging in target.parents or target in staging.parents:
            error = "La destination doit être extérieure au staging."
            self._record_staging_event(
                "THIRD_PARTY_STAGING_PUBLISH_REFUSED",
                staging_id,
                False,
                error,
                has_destination=True,
            )
            raise ValueError(error)
        if target.exists() and (not target.is_dir() or any(target.iterdir())):
            error = "La destination doit être un dossier vide ou inexistant."
            self._record_staging_event(
                "THIRD_PARTY_STAGING_PUBLISH_REFUSED",
                staging_id,
                False,
                error,
                has_destination=True,
            )
            raise ValueError(error)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = Path(tempfile.mkdtemp(prefix=f".{target.name}.publish-", dir=target.parent))
        except OSError as error:
            self._record_staging_event(
                "THIRD_PARTY_STAGING_PUBLISH_REFUSED",
                staging_id,
                False,
                error,
                has_destination=True,
            )
            raise
        target_existed = target.exists()
        try:
            temporary.rmdir()
            shutil.copytree(
                staging,
                temporary,
                symlinks=True,
                ignore=self._publication_ignore,
                copy_function=self._copy_regular_file_no_follow,
            )
            copied_snapshot = BaseThirdPartyAdapter._snapshot(temporary)
            if copied_snapshot != expected_snapshot:
                raise ValueError("La copie temporaire diverge du staging validé.")
            second_validation, second_snapshot = self._validate_staging_details(staging_id)
            if not second_validation["valid"] or second_snapshot != expected_snapshot:
                raise ValueError("Le staging a changé pendant sa publication.")
            if target.exists():
                target.rmdir()
            os.replace(temporary, target)
        except Exception as error:
            shutil.rmtree(temporary, ignore_errors=True)
            if target_existed and not target.exists():
                target.mkdir(parents=True, exist_ok=True)
            if isinstance(error, ValueError):
                self._record_staging_event(
                    "THIRD_PARTY_STAGING_VERIFICATION_FAILED",
                    staging_id,
                    False,
                    error,
                    has_destination=True,
                )
            self._record_staging_event(
                "THIRD_PARTY_STAGING_ROLLBACK",
                staging_id,
                True,
                error,
                has_destination=True,
            )
            self._record_staging_event(
                "THIRD_PARTY_STAGING_PUBLISH_REFUSED",
                staging_id,
                False,
                error,
                has_destination=True,
            )
            raise
        staging_removed = self._reject_staging(staging_id, record_event=False)
        self._record_staging_event(
            "THIRD_PARTY_STAGING_PUBLISHED",
            staging_id,
            True,
            has_destination=True,
            tool_id=validation.get("tool_id"),
            version=validation.get("version"),
            staging_removed=staging_removed,
        )
        return {
            "success": True,
            "destination": str(target),
            "staging_removed": staging_removed,
            **validation,
        }

    def reject_staging(self, staging_id):
        with self.write_lock:
            return self._reject_staging(staging_id, record_event=True)

    def _reject_staging(self, staging_id, record_event):
        token = str(staging_id)
        staging = self._stagings.get(token)
        if staging is None:
            if record_event:
                self._record_staging_event(
                    "THIRD_PARTY_STAGING_REJECT_REFUSED",
                    token,
                    False,
                    "Staging introuvable.",
                )
            return False
        tool_id = None
        version = None
        try:
            manifest = self._read_manifest(staging / ".detenir-staging.json")
            tool_id = manifest.get("tool_id")
            version = manifest.get("version")
        except (OSError, ValueError, TypeError):
            pass
        try:
            shutil.rmtree(staging)
        except FileNotFoundError:
            pass
        except OSError as error:
            if record_event:
                self._record_staging_event(
                    "THIRD_PARTY_STAGING_REJECT_REFUSED",
                    token,
                    False,
                    error,
                    tool_id=tool_id,
                    version=version,
                )
            return False
        self._stagings.pop(token, None)
        if record_event:
            self._record_staging_event(
                "THIRD_PARTY_STAGING_REJECTED",
                token,
                True,
                tool_id=tool_id,
                version=version,
            )
        return True

    def list_stagings(self):
        with self.write_lock:
            result = []
            for token, path in self._stagings.items():
                if not path.is_dir() or path.is_symlink():
                    continue
                try:
                    tool_id = self._read_manifest(path / ".detenir-staging.json").get("tool_id")
                except (OSError, ValueError, TypeError):
                    continue
                validation, _ = self._validate_staging_details(token)
                result.append({"staging_id": token, "tool_id": tool_id, "validation": validation})
            return result
