"""Serve a config-described, allowlisted localhost preview."""

import argparse
import json
import mimetypes
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.build_site import build_zip


def _relative_name(value):
    if not isinstance(value, str) or not value or "\\" in value:
        raise ValueError("Configured file names must be relative URL paths")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise ValueError("Configured file names must not contain traversal segments")
    return value


def load_config(path):
    """Load a preview config, resolving each mapping root beside that config."""
    config_path = Path(path).resolve()
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Preview configuration must be an object")
    mappings = raw.get("mappings")
    if not isinstance(mappings, list) or not mappings:
        raise ValueError("Preview configuration needs at least one mapping")
    cooked = []
    for mapping in mappings:
        if not isinstance(mapping, dict):
            raise ValueError("Each mapping must be an object")
        prefix = mapping.get("prefix")
        if not isinstance(prefix, str) or not prefix.startswith("/") or not prefix.endswith("/"):
            raise ValueError("Mapping prefixes must start and end with a slash")
        root = (config_path.parent / mapping.get("root", "")).resolve()
        allow = mapping.get("allow")
        if not isinstance(allow, list):
            raise ValueError("Each mapping needs an allow list")
        files = [_relative_name(name) for name in allow]
        if "allow_from" in mapping:
            manifest = (root / _relative_name(mapping["allow_from"])).resolve()
            if not manifest.is_relative_to(root):
                raise ValueError("The file list must be inside the mapping root")
            names = json.loads(manifest.read_text(encoding="utf-8"))
            if not isinstance(names, list):
                raise ValueError("Expected a JSON array of file names")
            files.extend(_relative_name(name) for name in names)
        generated = {}
        if "project_files" in mapping:
            from englishscript._project_bundle import project_files
            from englishscript.project import load_project
            project = load_project(root)
            if any(path.is_dir() for path in project.resources.values()):
                raise ValueError("Preview resources must be named files.")
            extra = project_files(project)
            name = _relative_name(mapping["project_files"])
            if name in files or name in extra:
                raise ValueError("The generated project list would hide a file.")
            files.extend(extra)
            generated[name] = json.dumps(extra).encode()
        index = mapping.get("index")
        if index is not None:
            index = _relative_name(index)
            if index not in files:
                raise ValueError("A mapping index must also appear in its allow list")
        cooked.append({"prefix": prefix, "root": root, "allow": frozenset(files), "index": index,
                       "generated": generated})
    archives = raw.get("archives", [])
    if not isinstance(archives, list):
        raise ValueError("Archives must be a list")
    cooked_archives = {}
    for archive in archives:
        if not isinstance(archive, dict):
            raise ValueError("Each archive route must be an object")
        route = archive.get("path")
        if not isinstance(route, str) or not route.startswith("/") or "?" in route or "#" in route:
            raise ValueError("Archive routes must be absolute URL paths")
        if archive.get("builder") != "build_zip":
            raise ValueError("Unsupported archive builder")
        cooked_archives[route] = "build_zip"
    return {"mappings": cooked, "archives": cooked_archives,
            "port": raw.get("port", 8768), "url": raw.get("url", "/")}


def _resolve_resource(config, url_path):
    builder = config["archives"].get(url_path)
    if builder == "build_zip":
        return build_zip(), "application/zip", True
    for mapping in config["mappings"]:
        prefix = mapping["prefix"]
        if not url_path.startswith(prefix):
            continue
        name = url_path[len(prefix):]
        if not name and mapping["index"]:
            name = mapping["index"]
        if name in mapping.get("generated", {}):
            return mapping["generated"][name], "application/json", False
        if name not in mapping["allow"]:
            continue
        root = mapping["root"]
        target = (root / Path(*PurePosixPath(name).parts)).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            continue
        return target.read_bytes(), mimetypes.guess_type(name)[0] or "application/octet-stream", False
    return None


class PreviewHandler(BaseHTTPRequestHandler):
    server_version = "ConfigPreview/1"

    def _send(self, include_body=True):
        url_path = urlsplit(self.path).path
        try:
            item = _resolve_resource(self.server.preview_config, url_path)
        except Exception:
            self.send_error(503, "Preview resource unavailable")
            return
        if item is None:
            self.send_error(404)
            return
        body, content_type, is_archive = item
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store" if is_archive else "no-cache")
        self.end_headers()
        if include_body:
            self.wfile.write(body)

    def do_GET(self):
        self._send()

    def do_HEAD(self):
        self._send(include_body=False)

    def log_message(self, format, *args):
        pass


def make_server(config, port=None):
    server = ThreadingHTTPServer(("127.0.0.1", config["port"] if port is None else port), PreviewHandler)
    server.preview_config = config
    return server


def main():
    parser = argparse.ArgumentParser(description="Serve a safe, config-described localhost preview.")
    parser.add_argument("config", help="path to a preview JSON configuration")
    parser.add_argument("--port", type=int, help="override the configured port (0 selects an ephemeral port)")
    args = parser.parse_args()
    config = load_config(args.config)
    server = make_server(config, args.port)
    print(f"Preview: http://127.0.0.1:{server.server_port}{config['url']}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
