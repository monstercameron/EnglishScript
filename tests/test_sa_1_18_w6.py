import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from englishscript._hybrid import safe_chapter_paths, safe_payload_name
from englishscript.web_targets import build_hybrid_site


class HybridSiteTests(unittest.TestCase):
    def test_reading_page_is_prerendered_without_runtime_files(self):
        source = (
            "EnglishScript 1.18.\n"
            "Use the page library.\n"
            'Title the page "Policy Guide".\n'
            'There is a heading called Title whose wording is "Policy Guide".\n'
            'There is a paragraph called Body whose wording is "Read the policy before proceeding.".\n'
        )

        artifact = build_hybrid_site(source, name="guide.english")

        page = artifact.files["index.html"].decode("utf-8")
        self.assertEqual(artifact.routes, ("/",))
        self.assertIn('<main id="englishscript-page">', page)
        self.assertIn("Policy Guide", page)
        self.assertIn("Read the policy before proceeding.", page)
        self.assertNotIn("es-hydrate.js", page)
        self.assertNotIn("pyodide", page.lower())
        self.assertNotIn("es-runtime.zip", artifact.files)
        self.assertNotIn("es-app.json", artifact.files)
        self.assertNotIn("es-hydrate.js", artifact.files)
        self.assertIn("style.css", artifact.files)

    def test_visible_button_gets_lazy_runtime_and_preserves_prerendered_page(self):
        source = (
            "EnglishScript 1.18.\n"
            "Use the page library.\n"
            "Let count be 0.\n"
            'There is a heading called Title whose wording is "Ready".\n'
            'There is a button called Run whose label is "Run live".\n'
            "Whenever Run becomes pressed:\n"
            '  Set Title\'s wording to "Finished".\n'
        )

        with patch("englishscript.web_targets.app_builder.build_runtime_zip", return_value=b"zip"):
            artifact = build_hybrid_site(source, name="demo.english", pyodide_url="https://cdn.example/pyodide")

        page = artifact.files["index.html"].decode("utf-8")
        payload = json.loads(artifact.files["es-app.json"])
        hydrator = artifact.files["es-hydrate.js"].decode("utf-8")
        self.assertIn("Ready", page)
        self.assertIn("Run live", page)
        self.assertIn("es-hydrate.js", page)
        self.assertIn("es-runtime.zip", artifact.files)
        self.assertEqual(payload["main"], source)
        self.assertEqual(payload["name"], "demo.english")
        self.assertIn('const PYODIDE_BASE = "https://cdn.example/pyodide/";', hydrator)
        self.assertIn("import(PYODIDE_BASE + 'pyodide.mjs')", hydrator)
        self.assertIn("fetch(rootPrefix + 'es-runtime.zip')", hydrator)
        self.assertIn("fetch(rootPrefix + 'es-app.json')", hydrator)
        self.assertIn("let booting", hydrator)
        self.assertIn("catch (error) { booting = void 0; discardClicks(); showFailure(error); throw error; }", hydrator)
        self.assertIn("const preview = page && page.cloneNode(true);", hydrator)
        self.assertIn("page.after(preview);", hydrator)
        self.assertIn("page.innerHTML = savedHTML", hydrator)
        self.assertIn("window.__esPendingClicks", hydrator)
        self.assertIn("matches[item.index].click()", hydrator)
        self.assertIn("showFailure(error)", hydrator)
        self.assertIn("const mainName = String(payload.name", hydrator)
        self.assertIn("FS.writeFile('/work/' + mainName, payload.main)", hydrator)
        self.assertIn("path.startsWith('/')", hydrator)
        self.assertIn("parts.some(part => !part || part === '.' || part === '..'", hydrator)
        self.assertIn("capturedClicks.splice(0)", hydrator)
        self.assertIn("es-hydration-preview", hydrator)
        self.assertIn("item.setAttribute('tabindex', '-1')", hydrator)
        self.assertNotIn("preview.inert", hydrator)

    def test_explicit_routes_warn_and_static_page_stays_lazy(self):
        source = (
            "EnglishScript 1.18.\n"
            "Use the page library.\n"
            'There is a heading called Title whose wording is "No interaction".\n'
        )

        artifact = build_hybrid_site(source, interactive_routes=["/missing"])

        self.assertEqual(artifact.warnings, ('Interactive route "/missing" does not match any route in this program.',))
        self.assertNotIn("es-runtime.zip", artifact.files)
        self.assertNotIn("es-app.json", artifact.files)

    def test_payload_never_contains_the_absolute_main_file_path(self):
        source = (
            "EnglishScript 1.18.\n"
            "Use the page library.\n"
            'There is a heading called Title whose wording is "Interactive".\n'
        )
        absolute_name = r"C:\Users\example\project\main.english"

        with patch("englishscript.web_targets.app_builder.build_runtime_zip", return_value=b"zip"):
            artifact = build_hybrid_site(source, name=absolute_name, interactive_routes=["/"])

        payload = json.loads(artifact.files["es-app.json"])
        self.assertEqual(payload["name"], "main.english")
        self.assertNotIn("C:\\Users", artifact.files["es-app.json"].decode("utf-8"))

    def test_hydration_and_live_snippet_scripts_use_route_relative_module(self):
        from englishscript.web_targets import _hybrid_lazy_snippet_script, _hybrid_route_boot_script

        route_script = _hybrid_route_boot_script("../../", "/playground")
        snippet_script = _hybrid_lazy_snippet_script("../../", "/research")

        self.assertIn('import("../../es-hydrate.js")', route_script)
        self.assertIn('m.hydrate("../../", "/playground")', route_script)
        self.assertIn(".es-snippet-btn", snippet_script)
        self.assertIn('import("../../es-hydrate.js")', snippet_script)
        self.assertIn('m.hydrate("../../","/research")', snippet_script)
        self.assertIn("pending=void 0", snippet_script)
        self.assertIn("clickedIndex", snippet_script)
        self.assertIn("window.__esPendingClicks", snippet_script)
        self.assertIn("role','alert'", route_script)

    def test_browser_payload_paths_are_relative_and_stay_inside_the_work_folder(self):
        self.assertEqual(safe_payload_name(r"C:\Users\example\project\main.english"), "main.english")
        self.assertEqual(safe_payload_name("chapters/main.english"), "main.english")
        self.assertEqual(safe_chapter_paths({r"people\team.english": "source"}), {"people/team.english": "source"})
        self.assertEqual(safe_chapter_paths({"chapters/main.english": "source"}), {"chapters/main.english": "source"})
        for path in ("", "/outside.english", "C:/outside.english", "../outside.english", "chapters/../outside.english", "chapters//team.english", "chapters/./team.english", "chapters/\x00team.english"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                safe_chapter_paths({path: "source"})
        with self.assertRaises(ValueError):
            safe_chapter_paths({"people/team.english": "one", r"people\team.english": "two"})

    def test_inline_route_values_escape_script_terminators(self):
        from englishscript._hybrid import route_boot_script

        script = route_boot_script("./", '/x</script><script>alert("route")</script>')

        self.assertNotIn('</script><script>alert("route")', script)
        self.assertIn("\\u003c/script>", script)
        self.assertIn("setAttribute('role','alert')", script)

    @unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
    def test_generated_hydration_scripts_pass_node_syntax_checks(self):
        from englishscript._hybrid import hydrator_js, lazy_snippet_script, route_boot_script

        generated = {
            "route.js": route_boot_script("../../", "/playground")[8:-9],
            "snippet.js": lazy_snippet_script("../../", "/research")[8:-9],
            "hydrator.mjs": hydrator_js("https://cdn.example/pyodide"),
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            for name, source in generated.items():
                path = Path(temp_dir) / name
                path.write_text(source, encoding="utf-8")
                checked = subprocess.run(
                    [shutil.which("node"), "--check", str(path)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(checked.returncode, 0, checked.stderr)

        bootstrap = generated["route.js"]
        self.assertLess(bootstrap.index("addEventListener('click',capture,true)"), bootstrap.index("import(\"../../es-hydrate.js\")"))


if __name__ == "__main__":
    unittest.main()
