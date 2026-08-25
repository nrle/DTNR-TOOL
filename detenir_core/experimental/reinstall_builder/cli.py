"""CLI explicitement expérimentale du prototype de restauration."""
import argparse
import json
import subprocess
import sys
from pathlib import Path, PurePosixPath

from .analyzer import analyze_directory, detect_executable_candidates
from .package import (
    _load_manifest,
    _safe_relative,
    create_restoration_package,
    restore_package,
    verify_restoration_package,
)


def _print(data, as_json=False):
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True))
    elif isinstance(data, dict):
        for key, value in data.items():
            print(f"{key}: {value}")
    else:
        print(data)


def _progress(event):
    if event.get("phase") == "complete":
        print("Opération terminée.", file=sys.stderr)
    else:
        print(
            f"[{event['phase']}] {event['current_file']}/{event['total_files']} "
            f"{event.get('relative_path') or ''}",
            file=sys.stderr,
        )


def _analyze(args):
    analysis = analyze_directory(args.source, calculate_hashes=args.hashes)
    candidates = detect_executable_candidates(analysis.files, Path(args.source).name)
    result = {
        "file_count": len(analysis.files),
        "total_bytes": sum(item.size for item in analysis.files),
        "warnings": analysis.warnings,
        "executable_candidates": [candidate.__dict__ for candidate in candidates],
    }
    _print(result, args.json)
    return 0


def _create(args):
    result = create_restoration_package(
        args.source, args.output, args.name, args.executable,
        calculate_hashes=not args.no_hashes, overwrite=args.overwrite,
        progress_callback=None if args.json else _progress,
    )
    _print(result, args.json)
    return 0


def _verify(args):
    report = verify_restoration_package(args.package)
    _print(report, args.json)
    return 0 if report["valid"] else 2


def _restore(args):
    report = restore_package(
        args.package, args.destination, overwrite=args.overwrite,
        verify_before=not args.no_verify_before,
        verify_after=not args.no_verify_after,
        progress_callback=None if args.json else _progress,
    )
    _print(report, args.json)
    return 0


def _launch_check(args):
    restored = Path(args.restored_directory).expanduser().resolve()
    manifest = _load_manifest(args.package)
    relative = _safe_relative(
        manifest.get("game", {}).get("main_executable"), "Exécutable principal"
    )
    executable = restored.joinpath(*PurePosixPath(relative).parts)
    resolved_executable = executable.resolve()
    try:
        resolved_executable.relative_to(restored)
    except ValueError as error:
        raise ValueError("L'exécutable restauré sort du dossier du jeu") from error
    if not resolved_executable.is_file() or executable.is_symlink():
        raise FileNotFoundError(f"Exécutable restauré absent : {relative}")
    command = [str(resolved_executable)]
    result = {
        "command": command, "working_directory": str(restored),
        "dry_run": bool(args.dry_run),
        "warning": "Un démarrage ne prouve pas la compatibilité complète du jeu.",
    }
    _print(result, args.json)
    if args.dry_run:
        return 0
    if not args.yes:
        if not sys.stdin.isatty():
            raise RuntimeError("Confirmation interactive impossible ; utiliser --yes explicitement")
        answer = input("Lancer cet exécutable maintenant ? [y/N] ").strip().casefold()
        if answer not in ("y", "yes", "o", "oui"):
            print("Lancement annulé.", file=sys.stderr)
            return 3
    subprocess.Popen(command, cwd=restored, shell=False)
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        prog="python -m detenir_core.experimental.reinstall_builder.cli",
        description="Prototype expérimental de restauration de jeux portables.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    analyze = subparsers.add_parser("analyze", help="Analyser un dossier source")
    analyze.add_argument("source")
    analyze.add_argument("--hashes", action="store_true")
    analyze.add_argument("--json", action="store_true")
    analyze.set_defaults(handler=_analyze)

    create = subparsers.add_parser("create", help="Créer un paquet expérimental")
    create.add_argument("source")
    create.add_argument("output")
    create.add_argument("--name", required=True)
    create.add_argument("--executable", required=True)
    create.add_argument("--no-hashes", action="store_true")
    create.add_argument("--overwrite", action="store_true")
    create.add_argument("--json", action="store_true")
    create.set_defaults(handler=_create)

    verify = subparsers.add_parser("verify", help="Vérifier un paquet")
    verify.add_argument("package")
    verify.add_argument("--json", action="store_true")
    verify.set_defaults(handler=_verify)

    restore = subparsers.add_parser("restore", help="Restaurer un paquet")
    restore.add_argument("package")
    restore.add_argument("destination")
    restore.add_argument("--overwrite", action="store_true")
    restore.add_argument("--no-verify-before", action="store_true")
    restore.add_argument("--no-verify-after", action="store_true")
    restore.add_argument("--json", action="store_true")
    restore.set_defaults(handler=_restore)

    launch = subparsers.add_parser("launch-check", help="Test manuel facultatif de lancement")
    launch.add_argument("package")
    launch.add_argument("restored_directory")
    launch.add_argument("--dry-run", action="store_true")
    launch.add_argument("--yes", action="store_true", help="Confirmation explicite non interactive")
    launch.add_argument("--json", action="store_true")
    launch.set_defaults(handler=_launch_check)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except Exception as error:
        if getattr(args, "json", False):
            print(json.dumps({"success": False, "error": str(error)}, ensure_ascii=False))
        else:
            print(f"Erreur : {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
