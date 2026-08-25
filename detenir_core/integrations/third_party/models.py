"""Modèles de données de l'intégration Arrrr."""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ToolStatus:
    tool_id: str
    label: str
    enabled: bool = False
    available: bool = False
    executable_path: Optional[str] = None
    version: Optional[str] = None
    error: Optional[str] = None
    status_code: str = "non_configure"
    file_state: str = "non_configure"
    runtime_state: str = "inconnu"
    runtime_name: Optional[str] = None

    def _status_label(self):
        if self.status_code == "non_configure":
            return "Non configuré"
        if self.status_code == "absent":
            return "Chemin configuré mais fichier absent"
        if self.status_code == "chemin_invalide":
            return "Chemin invalide"
        if self.status_code == "runtime_manquant":
            suffix = f" · {self.runtime_name} requis" if self.runtime_name else " · runtime requis"
            return f"Fichier trouvé{suffix}"
        if self.status_code == "incompatible":
            return "Fichier trouvé · incompatible"
        if self.status_code == "pret":
            return "Prêt"
        return "Fichier trouvé"

    def to_dict(self):
        return {
            "tool_id": self.tool_id,
            "label": self.label,
            "enabled": self.enabled,
            "available": self.available,
            "status": self._status_label(),
            "status_code": self.status_code,
            "file_state": self.file_state,
            "runtime_state": self.runtime_state,
            "runtime_name": self.runtime_name,
            "executable_path": self.executable_path,
            "version": self.version,
            "error": self.error,
        }


@dataclass
class ToolExecutionResult:
    success: bool
    tool_id: str
    exit_code: Optional[int] = None
    logs: list = field(default_factory=list)
    stdout: str = ""
    stderr: str = ""
    created_files: list = field(default_factory=list)
    modified_files: list = field(default_factory=list)
    deleted_files: list = field(default_factory=list)
    files_before: int = 0
    files_after: int = 0
    error: Optional[str] = None

    def to_dict(self):
        return {
            "success": self.success,
            "tool_id": self.tool_id,
            "exit_code": self.exit_code,
            "logs": list(self.logs),
            "stdout": self.stdout,
            "stderr": self.stderr,
            "created_files": list(self.created_files),
            "modified_files": list(self.modified_files),
            "deleted_files": list(self.deleted_files),
            "files_before": self.files_before,
            "files_after": self.files_after,
            "error": self.error,
        }
