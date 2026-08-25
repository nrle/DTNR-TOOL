"""Paquet de restauration expérimental, lisible et transactionnel."""
import json
import os
import re
import shutil
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from .analyzer import analyze_directory
from .manifest_builder import build_experimental_manifest, manifest_to_json
from .models import CompatibilityReport, Confidence, RestorePlan, SourceGame


FORMAT_VERSION = 1
PACKAGE_SUFFIX = ".detnr-experimental"


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


def _write_json(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _emit(callback, **event):
    if callback is not None:
        callback(event)


def _safe_relative(value, label="chemin"):
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} vide")
    normalized = value.replace("\\", "/")
    path = PurePosixPath(normalized)
    if (normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized)
            or not path.parts or any(part in ("", ".", "..") for part in path.parts)):
        raise ValueError(f"{label} non sûr : {value}")
    return path.as_posix()


def _is_within(path, parent):
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def _package_directory_name(game_name):
    if not isinstance(game_name, str) or not game_name.strip():
        raise ValueError("Le nom du jeu est requis")
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", game_name.strip()).rstrip(" .")
    if not clean or clean in (".", ".."):
        raise ValueError("Le nom du jeu ne permet pas de créer un paquet portable")
    return clean + PACKAGE_SUFFIX


def _append_journal(package_directory, operation, success, warnings=None, **details):
    reports = Path(package_directory) / "reports"
    reports.mkdir(exist_ok=True)
    entry = {
        "format_version": FORMAT_VERSION,
        "operation": operation,
        "success": bool(success),
        "timestamp_utc": _utc_now(),
        "warnings": warnings or [],
    }
    entry.update(details)
    with (reports / "journal.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")


def _load_manifest(package_directory):
    manifest_path = Path(package_directory) / "manifest.json"
    if not manifest_path.is_file():
        raise ValueError("manifest.json est absent")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"manifest.json est illisible : {error}") from error
    if not isinstance(manifest, dict):
        raise ValueError("Le manifeste doit être un objet JSON")
    return manifest


def _verify_payload(payload, manifest):
    missing, corrupted, warnings = [], [], []
    declared = {}
    files = manifest.get("files")
    if not isinstance(files, list):
        return {
            "valid": False, "checked_files": 0, "missing_files": [],
            "corrupted_files": [], "unexpected_files": [],
            "warnings": ["La liste files du manifeste est invalide"],
        }
    for item in files:
        if not isinstance(item, dict):
            warnings.append("Une entrée de fichier n'est pas un objet")
            continue
        try:
            relative = _safe_relative(item.get("relative_path"), "Chemin du manifeste")
        except ValueError as error:
            warnings.append(str(error))
            continue
        if relative in declared:
            warnings.append(f"Chemin déclaré plusieurs fois : {relative}")
            continue
        declared[relative] = item

    actual_analysis = analyze_directory(payload, calculate_hashes=True) if payload.is_dir() else None
    actual = {item.relative_path: item for item in actual_analysis.files} if actual_analysis else {}
    if actual_analysis:
        warnings.extend(actual_analysis.warnings)

    checked = 0
    for relative, item in declared.items():
        found = actual.get(relative)
        if found is None:
            missing.append(relative)
            continue
        checked += 1
        expected_size = item.get("size")
        expected_hash = item.get("sha256")
        reasons = []
        if not isinstance(expected_size, int) or expected_size < 0:
            reasons.append("taille déclarée invalide")
        elif found.size != expected_size:
            reasons.append(f"taille {found.size} au lieu de {expected_size}")
        if expected_hash is not None:
            if not isinstance(expected_hash, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected_hash):
                reasons.append("SHA-256 déclaré invalide")
            elif found.sha256 != expected_hash.lower():
                reasons.append("SHA-256 différent")
        if reasons:
            corrupted.append({"relative_path": relative, "reasons": reasons})

    unexpected = sorted(set(actual) - set(declared), key=str.casefold)
    executable = manifest.get("game", {}).get("main_executable") if isinstance(manifest.get("game"), dict) else None
    try:
        executable = _safe_relative(executable, "Exécutable principal")
        if executable not in declared or executable not in actual:
            warnings.append("L'exécutable principal déclaré est absent du payload")
    except ValueError as error:
        warnings.append(str(error))

    return {
        "valid": not missing and not corrupted and not warnings,
        "checked_files": checked,
        "missing_files": sorted(missing, key=str.casefold),
        "corrupted_files": corrupted,
        "unexpected_files": unexpected,
        "warnings": warnings,
    }


def verify_restoration_package(package_directory, record_journal=True):
    """Vérifie la structure et l'intégrité d'un paquet sans lever sur son contenu."""
    package = Path(package_directory).expanduser().resolve()
    report = {
        "operation": "verify", "format_version": None, "valid": False,
        "checked_files": 0, "missing_files": [], "corrupted_files": [],
        "unexpected_files": [], "warnings": [],
    }
    try:
        manifest = _load_manifest(package)
        report["format_version"] = manifest.get("format_version")
        if manifest.get("format_version") != FORMAT_VERSION or manifest.get("experimental") is not True:
            report["warnings"].append("Version ou marqueur expérimental non pris en charge")
        payload = package / "payload"
        if not payload.is_dir():
            report["warnings"].append("Le dossier payload est absent")
        else:
            payload_report = _verify_payload(payload, manifest)
            for key in ("checked_files", "missing_files", "corrupted_files", "unexpected_files"):
                report[key] = payload_report[key]
            report["warnings"].extend(payload_report["warnings"])
        report["valid"] = not report["missing_files"] and not report["corrupted_files"] and not report["warnings"]
    except (OSError, ValueError) as error:
        report["warnings"].append(str(error))
    if record_journal and package.is_dir():
        try:
            _append_journal(package, "verify", report["valid"], report["warnings"])
        except OSError as error:
            report["warnings"].append(f"Journal non inscriptible : {error}")
            report["valid"] = False
    return report


def create_restoration_package(source_directory, output_directory, game_name,
                               executable_path, calculate_hashes=True,
                               overwrite=False, progress_callback=None):
    """Crée puis vérifie un paquet dans un dossier de staging."""
    source = Path(source_directory).expanduser()
    if not source.exists():
        raise FileNotFoundError(str(source))
    if not source.is_dir():
        raise NotADirectoryError(str(source))
    source = source.resolve()
    output = Path(output_directory).expanduser().resolve()
    package = output / _package_directory_name(game_name)
    if _is_within(package, source):
        raise ValueError("Le paquet ne peut pas être créé dans le dossier source")
    if package.exists() and not overwrite:
        raise FileExistsError(str(package))
    if package.is_symlink() or (package.exists() and not package.is_dir()):
        raise ValueError("Un paquet existant doit être un dossier ordinaire")
    output.mkdir(parents=True, exist_ok=True)

    executable = _safe_relative(executable_path, "Exécutable principal")
    analysis = analyze_directory(source, calculate_hashes=calculate_hashes)
    if not analysis.files:
        raise ValueError("Le dossier source ne contient aucun fichier exploitable")
    inventoried = {item.relative_path: item for item in analysis.files}
    if executable not in inventoried:
        raise ValueError("L'exécutable choisi est absent, hors source ou ignoré")

    total_bytes = sum(item.size for item in analysis.files)
    staging = Path(tempfile.mkdtemp(prefix=f".{package.name}.staging-", dir=output))
    backup = None
    try:
        payload = staging / "payload"
        reports = staging / "reports"
        payload.mkdir()
        reports.mkdir()
        processed = 0
        for index, item in enumerate(analysis.files, 1):
            relative = _safe_relative(item.relative_path)
            source_file = source.joinpath(*PurePosixPath(relative).parts)
            if source_file.is_symlink() or not source_file.is_file():
                raise RuntimeError(f"Fichier source devenu non sûr ou absent : {relative}")
            destination = payload.joinpath(*PurePosixPath(relative).parts)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_file, destination)
            processed += item.size
            _emit(progress_callback, phase="copying", current_file=index,
                  total_files=len(analysis.files), relative_path=relative,
                  bytes_processed=processed, total_bytes=total_bytes)

        game = SourceGame(
            installed_path=".", name=game_name, platform="unknown",
            main_executable=executable, source="existing_installation",
        )
        plan = RestorePlan(
            files_to_copy=[item.relative_path for item in analysis.files],
            main_executable=executable,
            warnings=["La restauration des fichiers ne garantit pas le fonctionnement du jeu."],
        )
        compatibility = CompatibilityReport(
            restorability_level=1,
            warnings=["Prototype limité aux jeux portables simples."],
            overall_confidence=Confidence.POSSIBLE,
        )
        manifest = build_experimental_manifest(
            game, analysis.files, compatibility, plan,
            source={"kind": "existing_installation"},
        )
        (staging / "manifest.json").write_text(manifest_to_json(manifest), encoding="utf-8")
        (staging / "README.txt").write_text(
            "Paquet de restauration Détenir EXPÉRIMENTAL.\n"
            "Il contient des fichiers et un manifeste lisibles sans Détenir.\n"
            "Il ne garantit pas la compatibilité et ne contourne aucune protection.\n",
            encoding="utf-8",
        )
        creation_report = {
            "operation": "create", "success": False, "format_version": FORMAT_VERSION,
            "created_at_utc": _utc_now(), "file_count": len(analysis.files),
            "total_bytes": total_bytes, "hashes_calculated": bool(calculate_hashes),
            "warnings": analysis.warnings,
        }
        _write_json(reports / "creation_report.json", creation_report)
        verification = verify_restoration_package(staging, record_journal=False)
        if not verification["valid"]:
            raise RuntimeError(f"Le paquet créé est invalide : {verification['warnings'] or verification['corrupted_files']}")
        creation_report["success"] = True
        creation_report["verification"] = verification
        _write_json(reports / "creation_report.json", creation_report)
        _append_journal(staging, "create", True, analysis.warnings,
                        file_count=len(analysis.files), total_bytes=total_bytes)

        if package.exists():
            backup = output / f".{package.name}.backup-{uuid.uuid4().hex}"
            os.replace(package, backup)
        try:
            os.replace(staging, package)
        except Exception:
            if backup is not None and backup.exists():
                os.replace(backup, package)
            raise
        if backup is not None:
            shutil.rmtree(backup, ignore_errors=True)
        _emit(progress_callback, phase="complete", current_file=len(analysis.files),
              total_files=len(analysis.files), relative_path=None,
              bytes_processed=total_bytes, total_bytes=total_bytes)
        return {"success": True, "package_directory": str(package),
                "creation_report": creation_report, "verification": verification}
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def _dangerous_destination(destination):
    destination = destination.resolve()
    home = Path.home().resolve()
    if destination == Path(destination.anchor) or destination == home:
        return True
    temporary_root = Path(tempfile.gettempdir()).resolve()
    if destination != temporary_root and _is_within(destination, temporary_root):
        return False
    system_roots = [
        Path(path).resolve()
        for path in ("/bin", "/etc", "/lib", "/sbin", "/System", "/Library", "/usr", "/var")
    ]
    return any(destination == root or _is_within(destination, root) for root in system_roots)


def restore_package(package_directory, destination_directory, overwrite=False,
                    verify_before=True, verify_after=True, progress_callback=None):
    """Restaure vers un staging et ne publie la destination qu'après validation."""
    package = Path(package_directory).expanduser().resolve()
    destination = Path(destination_directory).expanduser().resolve()
    if _dangerous_destination(destination):
        raise ValueError("Destination système ou personnelle sensible refusée")
    if _is_within(destination, package):
        raise ValueError("La destination ne peut pas se trouver dans le paquet")
    if destination.exists() and not overwrite:
        raise FileExistsError(str(destination))
    if destination.is_symlink() or (destination.exists() and not destination.is_dir()):
        raise ValueError("Une destination existante doit être un dossier ordinaire")
    if verify_before:
        before = verify_restoration_package(package)
        if not before["valid"]:
            raise ValueError("Le paquet est invalide et ne peut pas être restauré")
    else:
        before = None
    manifest = _load_manifest(package)
    payload = package / "payload"
    if not payload.is_dir():
        raise ValueError("Le dossier payload est absent")
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{destination.name}.restoring-", dir=destination.parent))
    backup = None
    files = manifest.get("files", [])
    total_bytes = sum(item.get("size", 0) for item in files if isinstance(item, dict) and isinstance(item.get("size"), int))
    processed = 0
    try:
        for index, item in enumerate(files, 1):
            relative = _safe_relative(item.get("relative_path"), "Chemin du manifeste")
            source_file = payload.joinpath(*PurePosixPath(relative).parts)
            if source_file.is_symlink() or not source_file.is_file():
                raise RuntimeError(f"Fichier du paquet absent ou non sûr : {relative}")
            target = staging.joinpath(*PurePosixPath(relative).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_file, target)
            processed += item.get("size", 0)
            _emit(progress_callback, phase="restoring", current_file=index,
                  total_files=len(files), relative_path=relative,
                  bytes_processed=processed, total_bytes=total_bytes)
        after = _verify_payload(staging, manifest) if verify_after else None
        if after is not None and not after["valid"]:
            raise RuntimeError("La vérification des fichiers restaurés a échoué")
        if destination.exists():
            backup = destination.parent / f".{destination.name}.backup-{uuid.uuid4().hex}"
            os.replace(destination, backup)
        try:
            os.replace(staging, destination)
        except Exception:
            if backup is not None and backup.exists():
                os.replace(backup, destination)
            raise
        if backup is not None:
            shutil.rmtree(backup, ignore_errors=True)
        report = {
            "operation": "restore", "success": True, "format_version": FORMAT_VERSION,
            "restored_at_utc": _utc_now(), "restored_files": len(files),
            "total_bytes": total_bytes, "verification_before": before,
            "verification_after": after, "warnings": [
                "L'intégrité des fichiers ne garantit pas la compatibilité du jeu."
            ],
        }
        try:
            _append_journal(package, "restore", True, report["warnings"],
                            destination_name=destination.name, restored_files=len(files))
        except OSError as error:
            report["warnings"].append(f"Journal non inscriptible : {error}")
        _emit(progress_callback, phase="complete", current_file=len(files),
              total_files=len(files), relative_path=None,
              bytes_processed=total_bytes, total_bytes=total_bytes)
        return report
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
