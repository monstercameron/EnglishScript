import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript._hybrid import hydrator_js, route_boot_script


@unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
class HybridRelocationTests(unittest.TestCase):
    def _run_hydrator(self, root: Path, location: str, fetch_body: str, pyodide_url: str):
        pyodide = root / "pyodide"
        pyodide.mkdir(exist_ok=True)
        (pyodide / "pyodide.mjs").write_text("export async function loadPyodide() {}\n", encoding="utf-8")
        module = root / "es-hydrate.mjs"
        module.write_text(hydrator_js(pyodide_url), encoding="utf-8")
        harness = root / "check.mjs"
        harness.write_text(
            "import { pathToFileURL } from 'node:url';\n"
            "const calls = [];\n"
            f"globalThis.location = new URL({json.dumps(location)});\n"
            "globalThis.window = {};\n"
            "globalThis.history = { replaceState() {} };\n"
            "globalThis.document = { baseURI: location.href, addEventListener() {}, removeEventListener() {}, getElementById() { return null; }, createElement() { return { style: {}, setAttribute() {} }; }, body: { appendChild() {} } };\n"
            f"globalThis.fetch = async value => {{ const url = new URL(String(value), document.baseURI).href; calls.push(url); {fetch_body} }};\n"
            f"const {{ hydrate }} = await import(pathToFileURL({json.dumps(str(module))}));\n"
            "try { await hydrate('../../', '/guide/setup'); console.log('result:success'); } catch (error) { console.log('result:error:' + error.message); }\n"
            "console.log('calls:' + JSON.stringify(calls));\n",
            encoding="utf-8",
        )
        checked = subprocess.run([shutil.which("node"), str(harness)], capture_output=True, text=True, check=False)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        lines = checked.stdout.strip().splitlines()
        return lines[-2], json.loads(lines[-1].removeprefix("calls:"))

    def test_nested_route_boot_keeps_relocatable_assets_on_the_same_origin(self):
        boot = route_boot_script("../../", "/guide/setup")
        hydrator = hydrator_js("https://cdn.example/pyodide")

        self.assertIn('import("../../es-hydrate.js")', boot)
        self.assertIn('m.hydrate("../../", "/guide/setup")', boot)
        self.assertIn("new URL(rootPrefix || './', page)", hydrator)
        self.assertIn("fallback.origin === location.origin", hydrator)
        self.assertIn("const [zipRes, appRes] = await Promise.all", hydrator)
        self.assertIn("fetch(rootPrefix + 'es-runtime.zip')", hydrator)
        self.assertIn("fetch(rootPrefix + 'es-app.json')", hydrator)

    def test_published_subpath_loads_both_files_from_the_relocated_root(self):
        with tempfile.TemporaryDirectory() as temp:
            result, calls = self._run_hydrator(
                Path(temp),
                "https://example.test/published/guide/setup/",
                "return { ok: url.startsWith('https://example.test/published/') };",
                "https://cdn.example/pyodide/",
            )

        self.assertIn("https://example.test/published/es-runtime.zip", calls)
        self.assertIn("https://example.test/published/es-app.json", calls)
        self.assertTrue(all(url.startswith("https://example.test/") for url in calls))

    def test_fallback_retries_runtime_and_app_as_a_same_origin_pair(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            result, calls = self._run_hydrator(
                root,
                (root / "published" / "guide" / "setup").as_uri() + "/",
                "return { ok: !url.includes('/published/') };",
                "https://cdn.example/pyodide/",
            )

        self.assertTrue(any("/published/es-runtime.zip" in url for url in calls))
        self.assertTrue(any("/published/es-app.json" in url for url in calls))
        self.assertTrue(any(url.endswith("/es-runtime.zip") and "/published/" not in url for url in calls))
        self.assertTrue(any(url.endswith("/es-app.json") and "/published/" not in url for url in calls))
        self.assertTrue(all(url.startswith("file:") for url in calls))

    def test_incomplete_pairs_do_not_mix_files_from_primary_and_fallback_roots(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            result, calls = self._run_hydrator(
                root,
                (root / "published" / "guide" / "setup").as_uri() + "/",
                "return { ok: url.includes('/published/') ? url.endsWith('es-runtime.zip') : url.endsWith('es-app.json') };",
                (root / "pyodide").as_uri() + "/",
            )

        self.assertEqual(result, "result:error:The live page files could not be loaded.")
        self.assertEqual(len(calls), 4)
        self.assertEqual(sum(url.endswith("es-runtime.zip") for url in calls), 2)
        self.assertEqual(sum(url.endswith("es-app.json") for url in calls), 2)


if __name__ == "__main__":
    unittest.main()
