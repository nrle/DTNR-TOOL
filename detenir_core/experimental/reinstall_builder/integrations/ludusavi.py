"""Enveloppe non destructive autour de la CLI Ludusavi."""
import json
import shutil
import subprocess
from dataclasses import dataclass
from typing import List, Optional


@dataclass
class LudusaviResult:
    available: bool
    returncode: Optional[int] = None
    stdout: str = ""
    stderr: str = ""
    data: object = None


def is_ludusavi_available(executable="ludusavi") -> bool:
    return shutil.which(executable) is not None


def _run_read_only(arguments: List[str], executable="ludusavi", timeout=15) -> LudusaviResult:
    if not is_ludusavi_available(executable):
        return LudusaviResult(False, stderr="Ludusavi n'est pas installé ou accessible.")
    try:
        completed = subprocess.run(
            [executable] + arguments,
            shell=False,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return LudusaviResult(True, stderr=str(error))
    data = None
    if completed.stdout.strip():
        try:
            data = json.loads(completed.stdout)
        except json.JSONDecodeError:
            pass
    return LudusaviResult(True, completed.returncode, completed.stdout, completed.stderr, data)


def find_ludusavi_games(executable="ludusavi", timeout=15) -> LudusaviResult:
    """Demande la liste connue ; n'effectue aucune sauvegarde."""
    return _run_read_only(["manifest", "show", "--api"], executable, timeout)


def preview_save_backup(game_name, executable="ludusavi", timeout=15) -> LudusaviResult:
    """Prévisualise une sauvegarde avec le mode preview de Ludusavi."""
    if not game_name or not game_name.strip():
        raise ValueError("Le nom du jeu est requis")
    return _run_read_only(["backup", "--preview", "--api", "--force", game_name], executable, timeout)
