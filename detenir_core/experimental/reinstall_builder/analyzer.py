"""Analyse non destructive d'un dossier de jeu existant."""
import hashlib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

from .models import InventoriedFile, VerificationStatus


@dataclass
class DirectoryAnalysis:
    files: List[InventoriedFile] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


@dataclass
class ExecutableCandidate:
    relative_path: str
    size: int
    score: int
    reasons: List[str] = field(default_factory=list)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def analyze_directory(source_path, calculate_hashes=False) -> DirectoryAnalysis:
    """Inventorie les fichiers ordinaires sans suivre les liens symboliques."""
    root = Path(source_path).expanduser()
    if not root.exists():
        raise FileNotFoundError(str(root))
    if not root.is_dir():
        raise NotADirectoryError(str(root))
    root = root.resolve()
    result = DirectoryAnalysis()

    def on_error(error):
        result.warnings.append(f"Dossier illisible ignoré: {error.filename}: {error}")

    for current, directory_names, file_names in os.walk(root, followlinks=False, onerror=on_error):
        current_path = Path(current)
        safe_directories = []
        for name in directory_names:
            candidate = current_path / name
            if candidate.is_symlink():
                result.warnings.append(f"Lien symbolique ignoré: {candidate.relative_to(root).as_posix()}")
            else:
                safe_directories.append(name)
        directory_names[:] = safe_directories

        for name in sorted(file_names):
            path = current_path / name
            relative = path.relative_to(root).as_posix()
            if path.is_symlink():
                result.warnings.append(f"Lien symbolique ignoré: {relative}")
                continue
            try:
                resolved = path.resolve(strict=True)
                if os.path.commonpath((str(root), str(resolved))) != str(root):
                    result.warnings.append(f"Chemin hors source ignoré: {relative}")
                    continue
                size = path.stat().st_size
                digest = _sha256(path) if calculate_hashes else None
            except (OSError, RuntimeError) as error:
                result.warnings.append(f"Fichier illisible ou disparu ignoré: {relative}: {error}")
                continue
            result.files.append(InventoriedFile(
                relative_path=relative,
                size=size,
                sha256=digest,
                verification_status=(VerificationStatus.VERIFIED if digest else VerificationStatus.UNVERIFIED),
            ))
    result.files.sort(key=lambda item: item.relative_path.casefold())
    return result


_PENALTIES = {
    "unins": -80, "uninstall": -100, "setup": -70, "install": -60,
    "crash": -55, "reporter": -45, "redist": -80, "launcher": -25,
}


def detect_executable_candidates(files, game_name="") -> List[ExecutableCandidate]:
    """Classe les .exe par heuristique, sans déclarer un gagnant certain."""
    normalized_game = re.sub(r"[^a-z0-9]", "", game_name.casefold())
    candidates = []
    for item in files:
        if not item.relative_path.casefold().endswith(".exe"):
            continue
        path = Path(item.relative_path)
        stem = path.stem.casefold()
        normalized_stem = re.sub(r"[^a-z0-9]", "", stem)
        score, reasons = 0, []
        if len(path.parts) == 1:
            score += 25
            reasons.append("placé à la racine")
        if normalized_game and (normalized_game in normalized_stem or normalized_stem in normalized_game):
            score += 40
            reasons.append("nom proche de celui du jeu")
        if "game" in stem:
            score += 15
            reasons.append("nom contenant game")
        if item.size >= 10 * 1024 * 1024:
            score += 20
            reasons.append("taille significative")
        elif item.size >= 1024 * 1024:
            score += 8
            reasons.append("taille non triviale")
        for marker, penalty in _PENALTIES.items():
            if marker in stem:
                score += penalty
                reasons.append(f"pénalité: nom contenant {marker}")
        candidates.append(ExecutableCandidate(item.relative_path, item.size, score, reasons))
    return sorted(candidates, key=lambda item: (-item.score, item.relative_path.casefold()))
