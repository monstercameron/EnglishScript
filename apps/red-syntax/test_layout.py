import json
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from englishscript import compile_file
from englishscript._project_bundle import project_files
from englishscript.project import load_project
from tools import serve_preview


HERE = Path(__file__).resolve().parent
AUXILIARY = {"checks.english", "panel.english", "reader.english", "project.english"}


class LayoutTests(unittest.TestCase):
    def manifest(self):
        return json.loads((HERE / "chapters.json").read_text(encoding="utf-8"))

    def test_manifest_lists_exactly_the_published_chapters(self):
        chapters = self.manifest()
        self.assertIsInstance(chapters, list)
        self.assertEqual(len(chapters), len(set(chapters)))
        for name in chapters:
            self.assertNotIn("\\", name)
            self.assertEqual(Path(name).as_posix(), name)
            self.assertFalse(Path(name).is_absolute())
            self.assertNotIn("..", Path(name).parts)
        expected = {
            path.relative_to(HERE).as_posix()
            for path in HERE.rglob("*.english")
            if path.name not in AUXILIARY
        }
        self.assertEqual(set(chapters), expected)
        self.assertIn("main.english", chapters)
        nested = [name for name in chapters if "/" in name]
        self.assertTrue(nested)
        self.assertEqual(len({Path(name).name for name in nested}), len(nested))
        for name in nested:
            self.assertFalse((HERE / Path(name).name).exists(), name)

    def test_preview_serves_the_exact_local_sources(self):
        config = serve_preview.load_config(HERE / "preview.json")
        server = serve_preview.make_server(config, 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, timeout=5)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}{config['url']}"
        chapters = self.manifest()
        with urllib.request.urlopen(base + "resources.json", timeout=10) as response:
            resources = json.load(response)
        self.assertEqual(resources, project_files(load_project(HERE)))
        for name in ["chapters.json", *chapters, *resources, "panel.english", "reader.english", "bridge.py", "worker.js"]:
            with self.subTest(name=name), urllib.request.urlopen(base + name, timeout=10) as response:
                self.assertEqual(response.read(), (HERE / name).read_bytes())
        for name in chapters:
            if "/" in name:
                with self.subTest(old_flat_name=name), self.assertRaises(urllib.error.HTTPError) as caught:
                    urllib.request.urlopen(base + Path(name).name, timeout=10)
                self.assertEqual(caught.exception.code, 404)

    def test_panel_compiles_after_relocating_published_sources(self):
        original = compile_file(HERE / "panel.english")
        original_chapters = {unit.file for unit in original.compiler.chapters.values()}
        self.assertEqual(original_chapters, {*self.manifest(), "panel.english"})
        with tempfile.TemporaryDirectory(prefix="englishscript relocated ") as temporary:
            destination = Path(temporary) / "published app"
            destination.mkdir()
            project = load_project(HERE)
            self.assertEqual(set(project.resources), set(original.compiler.structured.resources))
            for name in original_chapters | set(project_files(project)):
                target = destination / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(HERE / name, target)
            relocated = compile_file(destination / "panel.english")
            relocated_chapters = {unit.file for unit in relocated.compiler.chapters.values()}
            self.assertEqual(relocated_chapters, original_chapters)
            for name in relocated_chapters:
                self.assertTrue((destination / name).is_file(), name)


if __name__ == "__main__":
    unittest.main()
