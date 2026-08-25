"""Générateur textuel minimal de script Inno Setup."""
import re
from pathlib import PurePosixPath


def _escape(value, literal=False):
    """Échappe une valeur Inno et refuse toute injection de nouvelle ligne."""
    value = str(value)
    if any(character in value for character in ("\r", "\n", "\0")):
        raise ValueError("Les valeurs Inno Setup ne peuvent pas contenir de caractère de contrôle")
    value = value.replace('"', '""')
    return value.replace("{", "{{") if literal else value


def _relative_windows_path(value, label):
    """Normalise un chemin de payload sans accepter racine, lecteur ou remontée."""
    raw = str(value).replace("\\", "/")
    path = PurePosixPath(raw)
    if (not raw or raw.startswith("/") or re.match(r"^[A-Za-z]:", raw)
            or any(part in ("", ".", "..") for part in path.parts)):
        raise ValueError(f"{label} doit être un chemin relatif portable")
    return "\\".join(path.parts)


def generate_inno_setup_script(game_name, restore_plan, payload_directory="payload",
                               game_version=None, create_shortcut=True):
    if not isinstance(game_name, str) or not game_name.strip():
        raise ValueError("Le nom du jeu est requis")
    escaped_name = _escape(game_name, literal=True)
    escaped_version = _escape(game_version or "0.0-experimental", literal=True)
    executable = restore_plan.main_executable
    if not executable:
        raise ValueError("Un exécutable principal validé est requis")
    exe_windows = _relative_windows_path(executable, "L'exécutable principal")
    payload_windows = _relative_windows_path(payload_directory, "Le dossier payload")
    destination = restore_plan.proposed_destination or "{autopf}\\" + escaped_name
    destination = _escape(destination)
    lines = [
        "; PROTOTYPE EXPÉRIMENTAL généré par Détenir — à examiner avant compilation.",
        "; Ce script ne garantit ni la restaurabilité ni la compatibilité du jeu.",
        "[Setup]",
        f'AppName={escaped_name}',
        f'AppVersion={escaped_version}',
        f'DefaultDirName={destination}',
        f'DefaultGroupName={escaped_name}',
        "Uninstallable=yes",
        "OutputBaseFilename=setup-experimental",
        "",
        "[Files]",
        f'Source: "{_escape(payload_windows)}\\*"; DestDir: "{{app}}"; Flags: ignoreversion recursesubdirs createallsubdirs',
    ]
    if create_shortcut:
        lines.extend([
            "",
            "[Icons]",
            f'Name: "{{autodesktop}}\\{escaped_name}"; Filename: "{{app}}\\{_escape(exe_windows)}"',
        ])
    lines.extend([
        "",
        "[Run]",
        f'Filename: "{{app}}\\{_escape(exe_windows)}"; Description: "Lancer {escaped_name}"; Flags: nowait postinstall skipifsilent',
        "",
    ])
    return "\n".join(lines)
