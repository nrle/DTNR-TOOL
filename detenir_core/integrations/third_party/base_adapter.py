"""Contrat commun des wrappers CLI tiers."""

import os
import hashlib
import signal
import shutil
import stat
import subprocess
import tempfile
import threading
from pathlib import Path

from detenir_core.fichiers_systeme import est_fichier_systeme_non_significatif

from .models import ToolExecutionResult, ToolStatus


class BaseThirdPartyAdapter:
    tool_id = "third_party"
    label = "Outil tiers"
    version_arguments = ("--version",)
    max_output_bytes = 1024 * 1024
    _SAFE_ENVIRONMENT_KEYS = frozenset({
        "APPDATA",
        "COMSPEC",
        "DISPLAY",
        "HOME",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "LOCALAPPDATA",
        "PATH",
        "PATHEXT",
        "SYSTEMDRIVE",
        "SYSTEMROOT",
        "TEMP",
        "TMP",
        "TMPDIR",
        "USERPROFILE",
        "WINDIR",
        "WINEARCH",
        "WINEPREFIX",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
    })

    @staticmethod
    def _clean_output(value, staging):
        cleaned = (value or "").replace(str(Path(staging).resolve()), "<staging>")
        return cleaned[:BaseThirdPartyAdapter.max_output_bytes]

    def _clean_error(self, value, staging=None):
        cleaned = str(value or "")
        if staging:
            cleaned = self._clean_output(cleaned, staging)
        if self.executable_path:
            cleaned = cleaned.replace(str(Path(self.executable_path).expanduser()), "<executable>")
        return cleaned[:self.max_output_bytes]

    def __init__(self, executable_path=None, timeout=300):
        self.executable_path = str(executable_path) if executable_path else None
        self.timeout = max(1, int(timeout))

    def validate_executable(self):
        inspection = self.inspect_executable()
        return bool(inspection["available"]), inspection["error"]

    def _runtime_compatibility(self, chemin):
        """Décrit passivement le mode d'exécution, sans lancer l'outil."""
        suffix = chemin.suffix.lower()
        if os.name == "nt":
            return "non_requis", None, None
        if suffix in {".exe", ".bat", ".cmd", ".dll"}:
            return (
                "incompatible",
                None,
                "Le fichier trouvé utilise un format Windows sans runtime configuré pour cet adaptateur.",
            )
        if os.name != "nt" and not os.access(str(chemin), os.X_OK):
            return "incompatible", None, "Le fichier trouvé n'est pas exécutable sur cette plateforme."
        return "non_requis", None, None

    def inspect_executable(self):
        """Sépare présence, nature du fichier et compatibilité du runtime."""
        if not self.executable_path:
            return {
                "available": False,
                "status_code": "non_configure",
                "file_state": "non_configure",
                "runtime_state": "inconnu",
                "runtime_name": None,
                "error": "Chemin de l'exécutable non configuré.",
            }

        chemin = Path(self.executable_path).expanduser()
        try:
            file_stat = os.lstat(chemin)
        except FileNotFoundError:
            return {
                "available": False,
                "status_code": "absent",
                "file_state": "absent",
                "runtime_state": "inconnu",
                "runtime_name": None,
                "error": "Le chemin configuré ne désigne plus un fichier présent.",
            }
        except OSError as error:
            return {
                "available": False,
                "status_code": "chemin_invalide",
                "file_state": "invalide",
                "runtime_state": "inconnu",
                "runtime_name": None,
                "error": f"Chemin d'exécutable inaccessible : {error}",
            }

        if stat.S_ISLNK(file_stat.st_mode):
            error = "Un lien symbolique ne peut pas être utilisé comme exécutable tiers."
            return {
                "available": False,
                "status_code": "chemin_invalide",
                "file_state": "invalide",
                "runtime_state": "inconnu",
                "runtime_name": None,
                "error": error,
            }
        if not stat.S_ISREG(file_stat.st_mode):
            error = "Le chemin configuré doit désigner un fichier régulier."
            return {
                "available": False,
                "status_code": "chemin_invalide",
                "file_state": "invalide",
                "runtime_state": "inconnu",
                "runtime_name": None,
                "error": error,
            }

        runtime_state, runtime_name, runtime_error = self._runtime_compatibility(chemin)
        available = runtime_state in {"non_requis", "disponible"}
        if available:
            status_code = "pret"
        elif runtime_state == "manquant":
            status_code = "runtime_manquant"
        elif runtime_state == "incompatible":
            status_code = "incompatible"
        else:
            status_code = "trouve"
        return {
            "available": available,
            "status_code": status_code,
            "file_state": "trouve",
            "runtime_state": runtime_state,
            "runtime_name": runtime_name,
            "error": runtime_error,
        }

    def detect_version(self):
        valide, erreur = self.validate_executable()
        if not valide:
            return None, erreur
        try:
            completed = self._execute([*self.command_prefix(), *self.version_arguments], os.path.dirname(self.executable_path) or None, timeout=min(self.timeout, 15))
            sortie = (completed.stdout or completed.stderr).strip()
            return sortie.splitlines()[0][:256] if sortie else None, None
        except (OSError, subprocess.TimeoutExpired) as erreur_execution:
            return None, self._clean_error(erreur_execution)

    def status(self, enabled=False, detect_version=False):
        inspection = self.inspect_executable()
        version = None
        erreur = inspection["error"]
        if inspection["available"] and detect_version:
            version, version_error = self.detect_version()
            erreur = erreur or version_error
        return ToolStatus(
            tool_id=self.tool_id,
            label=self.label,
            enabled=bool(enabled),
            available=inspection["available"],
            executable_path=self.executable_path,
            version=version,
            error=erreur,
            status_code=inspection["status_code"],
            file_state=inspection["file_state"],
            runtime_state=inspection["runtime_state"],
            runtime_name=inspection["runtime_name"],
        )

    def build_command(self, staging_directory, arguments=None):
        return [self.executable_path, *(arguments or [])]

    def command_prefix(self):
        return [self.executable_path]

    @classmethod
    def _safe_environment(cls, environment=None):
        """Construit un environnement minimal sans secrets ni état Python interne."""
        source = os.environ if environment is None else environment
        safe = {
            str(key): str(value)
            for key, value in source.items()
            if str(key).upper() in cls._SAFE_ENVIRONMENT_KEYS
        }
        if not any(key.upper() == "PATH" for key in safe):
            safe["PATH"] = os.defpath
        if os.name == "nt":
            safe.setdefault("TEMP", tempfile.gettempdir())
            safe.setdefault("TMP", tempfile.gettempdir())
        else:
            safe.setdefault("TMPDIR", tempfile.gettempdir())
        return safe

    @staticmethod
    def _terminate_process_tree(process, environment):
        """Termine uniquement l'arbre créé pour l'opération courante."""
        if os.name == "nt":
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                    timeout=5,
                    env=environment,
                )
            except (OSError, subprocess.SubprocessError):
                pass
        else:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except (OSError, ProcessLookupError):
                pass
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (OSError, ProcessLookupError):
                pass

        if process.poll() is None:
            try:
                process.kill()
            except OSError:
                pass
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass

    def _execute(self, command, cwd, environment=None, timeout=None):
        safe_environment = self._safe_environment(environment)
        popen_options = {
            "cwd": str(cwd),
            "env": safe_environment,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
        }
        if os.name == "nt":
            popen_options["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            popen_options["start_new_session"] = True
        process = subprocess.Popen(command, **popen_options)
        captured = {"stdout": bytearray(), "stderr": bytearray()}

        def drain(name, stream):
            try:
                for chunk in iter(lambda: stream.read(64 * 1024), b""):
                    remaining = self.max_output_bytes - len(captured[name])
                    if remaining > 0:
                        captured[name].extend(chunk[:remaining])
            finally:
                stream.close()

        threads = [
            threading.Thread(target=drain, args=("stdout", process.stdout), daemon=True),
            threading.Thread(target=drain, args=("stderr", process.stderr), daemon=True),
        ]
        for thread in threads:
            thread.start()
        try:
            process.wait(timeout=timeout or self.timeout)
        except subprocess.TimeoutExpired:
            self._terminate_process_tree(process, safe_environment)
            raise
        finally:
            for thread in threads:
                thread.join(timeout=3)
            for stream in (process.stdout, process.stderr):
                if stream and not stream.closed:
                    try:
                        stream.close()
                    except OSError:
                        pass
        stdout = bytes(captured["stdout"]).decode("utf-8", errors="replace")
        stderr = bytes(captured["stderr"]).decode("utf-8", errors="replace")
        return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)

    def run(self, staging_directory, arguments=None):
        valide, erreur = self.validate_executable()
        if not valide:
            return ToolExecutionResult(False, self.tool_id, logs=[erreur], error=erreur).to_dict()
        staging = Path(staging_directory).resolve()
        if not staging.is_dir():
            message = "Le dossier de staging est introuvable."
            return ToolExecutionResult(False, self.tool_id, logs=[message], error=message).to_dict()
        try:
            avant = self._snapshot(staging)
            completed = self._execute(self.build_command(str(staging), arguments), staging)
            stdout = self._clean_output(completed.stdout, staging)
            stderr = self._clean_output(completed.stderr, staging)
            apres = self._snapshot(staging)
            created = sorted(set(apres) - set(avant))
            modified = sorted(path for path in set(apres) & set(avant) if apres[path] != avant[path])
            deleted = sorted(set(avant) - set(apres))
            result = ToolExecutionResult(completed.returncode == 0, self.tool_id, completed.returncode, [line for line in (stdout + stderr).splitlines() if line], stdout, stderr, created, modified, deleted, len(avant), len(apres))
            return result.to_dict()
        except subprocess.TimeoutExpired as timeout_error:
            message = f"Temps d'exécution dépassé ({self.timeout}s)."
            return ToolExecutionResult(False, self.tool_id, logs=[message], stdout=timeout_error.stdout or "", stderr=timeout_error.stderr or "", error=message).to_dict()
        except OSError as execution_error:
            message = self._clean_error(execution_error, staging)
            return ToolExecutionResult(False, self.tool_id, logs=[message], error=message).to_dict()
        except ValueError as validation_error:
            message = self._clean_error(validation_error, staging)
            return ToolExecutionResult(False, self.tool_id, logs=[message], error=message).to_dict()

    @classmethod
    def _snapshot(cls, directory):
        """Inventorie uniquement une arborescence sûre, sans suivre de lien."""
        root = Path(directory)
        try:
            root_stat = os.lstat(root)
        except OSError as error:
            raise ValueError(f"Staging inaccessible : {error}") from error
        if stat.S_ISLNK(root_stat.st_mode) or not stat.S_ISDIR(root_stat.st_mode):
            raise ValueError("La racine du staging doit être un répertoire normal.")

        snapshot = {}
        pending = [root]
        while pending:
            current_directory = pending.pop()
            try:
                entries = list(os.scandir(current_directory))
            except OSError as error:
                raise ValueError(f"Staging illisible : {error}") from error
            for entry in entries:
                path = Path(entry.path)
                relative = os.path.relpath(path, root)
                try:
                    entry_stat = entry.stat(follow_symlinks=False)
                except OSError as error:
                    raise ValueError(f"Entrée de staging inaccessible : {relative}") from error

                if stat.S_ISLNK(entry_stat.st_mode):
                    raise ValueError(f"Lien symbolique interdit dans le staging : {relative}")
                if stat.S_ISDIR(entry_stat.st_mode):
                    pending.append(path)
                    continue
                if not stat.S_ISREG(entry_stat.st_mode):
                    raise ValueError(f"Fichier spécial interdit dans le staging : {relative}")
                if getattr(entry_stat, "st_nlink", 1) > 1:
                    raise ValueError(f"Lien physique interdit dans le staging : {relative}")
                if est_fichier_systeme_non_significatif(entry.name):
                    continue

                flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
                descriptor = None
                try:
                    descriptor = os.open(path, flags)
                    opened_stat = os.fstat(descriptor)
                    if not stat.S_ISREG(opened_stat.st_mode) or getattr(opened_stat, "st_nlink", 1) > 1:
                        raise ValueError(f"Entrée non régulière interdite dans le staging : {relative}")
                    if (opened_stat.st_dev, opened_stat.st_ino) != (entry_stat.st_dev, entry_stat.st_ino):
                        raise ValueError(f"Le staging a changé pendant son inventaire : {relative}")
                    digest = hashlib.sha256()
                    with os.fdopen(descriptor, "rb") as stream:
                        descriptor = None
                        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                            digest.update(chunk)
                        final_stat = os.fstat(stream.fileno())
                    if (
                        final_stat.st_size != opened_stat.st_size
                        or final_stat.st_mtime_ns != opened_stat.st_mtime_ns
                        or getattr(final_stat, "st_nlink", 1) > 1
                    ):
                        raise ValueError(f"Le staging a changé pendant son inventaire : {relative}")
                except OSError as error:
                    raise ValueError(f"Fichier de staging illisible : {relative}") from error
                finally:
                    if descriptor is not None:
                        os.close(descriptor)
                snapshot[relative] = digest.hexdigest()
        return snapshot
