import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

from tools import serve_preview


class PreviewServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        overlay = self.root / "overlay"
        base = self.root / "base"
        overlay.mkdir()
        base.mkdir()
        (overlay / "decision.txt").write_text("overlay", encoding="utf-8")
        (base / "decision.txt").write_text("base", encoding="utf-8")
        (base / "index.html").write_text("preview", encoding="utf-8")
        (base / "private.txt").write_text("private", encoding="utf-8")
        config_path = self.root / "preview.json"
        config_path.write_text(json.dumps({
            "port": 0,
            "url": "/preview/",
            "mappings": [
                {"prefix": "/preview/", "root": "overlay", "allow": ["decision.txt"]},
                {"prefix": "/preview/", "root": "base", "index": "index.html",
                 "allow": ["index.html", "decision.txt"]},
            ],
            "archives": [{"path": "/package.zip", "builder": "build_zip"}],
        }), encoding="utf-8")
        self.config = serve_preview.load_config(config_path)
        self.server = serve_preview.make_server(self.config, 0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.temp.cleanup()

    def get(self, path):
        with urllib.request.urlopen(self.base_url + path, timeout=10) as response:
            return response.status, response.headers, response.read()

    def test_priority_overlay_and_configured_index(self):
        self.assertEqual(self.get("/preview/decision.txt")[2], b"overlay")
        self.assertEqual(self.get("/preview/")[2], b"preview")

    def test_archive_uses_configured_build_zip_route(self):
        with patch.object(serve_preview, "build_zip", return_value=b"zip bytes") as builder:
            _, headers, body = self.get("/package.zip?fresh=1")
        builder.assert_called_once_with()
        self.assertEqual(body, b"zip bytes")
        self.assertEqual(headers.get_content_type(), "application/zip")

    def test_allowlist_and_traversal_are_blocked(self):
        for path in ("/preview/private.txt", "/preview/../private.txt",
                     "/preview/%2e%2e/private.txt", "/other/decision.txt"):
            with self.subTest(path=path), self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(self.base_url + path, timeout=10)
            self.assertEqual(caught.exception.code, 404)

    def test_config_rejects_traversal_names(self):
        bad_path = self.root / "bad.json"
        bad_path.write_text(json.dumps({"mappings": [{
            "prefix": "/x/", "root": ".", "allow": ["../secret"],
        }]}), encoding="utf-8")
        with self.assertRaises(ValueError):
            serve_preview.load_config(bad_path)

    def test_allow_from_adds_only_explicit_relative_paths(self):
        config = self.root / "with_list.json"
        config.write_text(json.dumps({"mappings": [{
            "prefix": "/x/", "root": "base", "allow": ["index.html"], "allow_from": "files.json"
        }]}), encoding="utf-8")
        names = self.root / "base" / "files.json"
        names.write_text('["orders/invoices.txt"]', encoding="utf-8")
        mapping = serve_preview.load_config(config)["mappings"][0]
        self.assertEqual(mapping["allow"], {"index.html", "orders/invoices.txt"})
        for invalid in (["../private.txt"], ["/private.txt"], "private.txt"):
            names.write_text(json.dumps(invalid), encoding="utf-8")
            with self.assertRaises(ValueError):
                serve_preview.load_config(config)


if __name__ == "__main__":
    unittest.main()
