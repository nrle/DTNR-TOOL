"""Interface HTTP locale et autonome du prototype expérimental."""
import argparse
import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath

from .analyzer import analyze_directory, detect_executable_candidates
from .package import (
    _load_manifest,
    _safe_relative,
    create_restoration_package,
    restore_package,
    verify_restoration_package,
)


HTML_PATH = Path(__file__).with_name("web") / "index.html"
MAX_REQUEST_BYTES = 1024 * 1024


def _json_safe(value):
    if hasattr(value, "__dict__"):
        return {key: _json_safe(item) for key, item in value.__dict__.items()}
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


def execute_action(action, data):
    """Exécute une action explicitement exposée par l'interface expérimentale."""
    if not isinstance(data, dict):
        raise ValueError("Le corps de la requête doit être un objet JSON")
    if action == "analyze":
        analysis = analyze_directory(
            data.get("source_directory", ""),
            calculate_hashes=bool(data.get("calculate_hashes", False)),
        )
        candidates = detect_executable_candidates(
            analysis.files, data.get("game_name") or Path(data.get("source_directory", "")).name,
        )
        return {
            "file_count": len(analysis.files),
            "total_bytes": sum(item.size for item in analysis.files),
            "warnings": analysis.warnings,
            "executable_candidates": _json_safe(candidates),
        }
    if action == "create":
        return create_restoration_package(
            data.get("source_directory", ""), data.get("output_directory", ""),
            data.get("game_name", ""), data.get("executable_path", ""),
            calculate_hashes=bool(data.get("calculate_hashes", True)),
            overwrite=bool(data.get("overwrite", False)),
        )
    if action == "verify":
        return verify_restoration_package(data.get("package_directory", ""))
    if action == "restore":
        return restore_package(
            data.get("package_directory", ""), data.get("destination_directory", ""),
            overwrite=bool(data.get("overwrite", False)),
            verify_before=True, verify_after=True,
        )
    if action == "launch-check":
        package = Path(data.get("package_directory", "")).expanduser().resolve()
        restored = Path(data.get("restored_directory", "")).expanduser().resolve()
        manifest = _load_manifest(package)
        relative = _safe_relative(
            manifest.get("game", {}).get("main_executable"), "Exécutable principal"
        )
        executable = restored.joinpath(*PurePosixPath(relative).parts)
        resolved = executable.resolve()
        try:
            resolved.relative_to(restored)
        except ValueError as error:
            raise ValueError("L'exécutable sort du dossier restauré") from error
        if executable.is_symlink() or not resolved.is_file():
            raise FileNotFoundError(f"Exécutable restauré absent : {relative}")
        return {
            "dry_run": True,
            "command": [str(resolved)],
            "working_directory": str(restored),
            "warning": "Aucun programme n'a été lancé. Un lancement ne prouve pas la compatibilité complète.",
        }
    raise ValueError(f"Action inconnue : {action}")


def make_handler(session_token):
    class ExperimentalHandler(BaseHTTPRequestHandler):
        server_version = "DetenirExperimental/1"

        def _send_json(self, status, data):
            body = json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path not in ("/", "/index.html"):
                self.send_error(404)
                return
            template = HTML_PATH.read_text(encoding="utf-8")
            body = template.replace("__DETENIR_SESSION_TOKEN__", session_token).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if not self.path.startswith("/api/"):
                self.send_error(404)
                return
            if self.headers.get("X-Detenir-Token") != session_token:
                self._send_json(403, {"success": False, "error": "Jeton de session invalide"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0 or length > MAX_REQUEST_BYTES:
                    raise ValueError("Taille de requête invalide")
                data = json.loads(self.rfile.read(length).decode("utf-8"))
                action = self.path[len("/api/"):]
                result = execute_action(action, data)
                self._send_json(200, {"success": True, "result": _json_safe(result)})
            except Exception as error:
                self._send_json(400, {"success": False, "error": str(error)})

        def log_message(self, format, *args):
            return

    return ExperimentalHandler


def serve(host="127.0.0.1", port=8765):
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("L'interface expérimentale doit rester liée à la machine locale")
    token = secrets.token_urlsafe(32)
    server = ThreadingHTTPServer((host, port), make_handler(token))
    address, actual_port = server.server_address[:2]
    print(f"Interface expérimentale : http://{address}:{actual_port}/")
    print("Arrêt : Ctrl+C")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Interface HTML locale du prototype expérimental")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    serve(args.host, args.port)


if __name__ == "__main__":
    main()
