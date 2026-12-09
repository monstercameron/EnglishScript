import base64
import json
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
SITE = ROOT / "site"
sys.path.insert(0, str(ROOT / "tools"))
import build_site

REBUILD = "run: python tools/build_site.py"


def read(name):
    return (DOCS / name).read_text(encoding="utf-8")


class WhatTheSiteServes(unittest.TestCase):
    def test_the_red_worker_loads_every_imported_chapter(self):
        paths = json.loads(read("red/chapters.json"))
        self.assertEqual(paths, build_site.red_chapters(), REBUILD)
        for name in paths:
            self.assertTrue((DOCS / "red" / name).is_file(), name)

    def test_the_site_spa_is_current_and_has_book_design_tokens(self):
        page_html = read("index.html")
        self.assertEqual(page_html, build_site.spa_page(), REBUILD)
        self.assertIn("UnifrakturMaguntia", page_html)
        self.assertIn("IM+Fell+English", page_html)
        self.assertIn("EB+Garamond", page_html)
        self.assertIn("--es-token-surface: #f5eedc;", page_html)
        self.assertIn("--es-token-accent: #8f1d14;", page_html)
        self.assertIn("--es-token-surface: #1b1611;", page_html)
        self.assertIn("3px double var(--es-token-ink)", page_html)
        self.assertIn('id="englishscript-page"', page_html)
        self.assertIn('id="es-payload"', page_html)
        self.assertIn('id="es-runtime"', page_html)
        payload_match = re.search(r'<script id="es-payload" type="application/octet-stream">([^<]+)</script>', page_html)
        self.assertIsNotNone(payload_match)
        payload = json.loads(base64.b64decode(payload_match.group(1)).decode("utf-8"))
        for chapter in ("theme.english", "chrome.english", "treatise.english", "playground.english", "todo_page.english", "compare.english", "showcase.english", "reader.english"):
            self.assertIn(chapter, payload["chapters"])
        for doc in build_site.SITE_DOCS:
            self.assertIn(doc, payload["chapters"])

    def test_legacy_pages_redirect_to_hash_routes(self):
        for name, route, title, desc in build_site.SPA_REDIRECTS:
            with self.subTest(name):
                content = read(name)
                self.assertEqual(content, build_site.redirect_page(name, route, title, desc), REBUILD)
                self.assertIn(f'./#{route}', content)

    def test_studio_standalone_app_is_current(self):
        self.assertEqual(read("studio.html"), build_site.studio_page(), REBUILD)

    def test_what_the_pages_fetch_is_current(self):
        for name in build_site.COPIES:
            with self.subTest(name):
                self.assertEqual((DOCS / "play" / name).read_text(encoding="utf-8"), build_site.copy_text(name), REBUILD)
        self.assertEqual((DOCS / "play" / "shelf.json").read_text(encoding="utf-8"), build_site.shelf_text(), REBUILD)

    def test_the_shelf_holds_every_chapter_a_bundled_example_uses(self):
        shelf = json.loads((DOCS / "play" / "shelf.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(shelf), [
            "almanac/calendar.english", "almanac/feasts.english", "almanac/numerals.english",
            "tasks/cards.english", "tasks/keeping.english", "tasks/layout.english", "tasks/showing.english"])
        examples = json.loads((DOCS / "play" / "examples.json").read_text(encoding="utf-8"))
        for example in examples:
            for chapter, book in re.findall(r"^Use the ([a-z ]+) chapter of the ([a-z ]+) book\.", example["source"], re.M):
                self.assertIn(f"{book.replace(' ', '_')}/{chapter.replace(' ', '_')}.english", shelf, example["id"])
            self.assertNotRegex(example["source"], r"(?m)^Use the [a-z ]+ chapter\.", example["id"])

    def test_every_bundled_example_is_a_program_in_the_repository(self):
        examples = json.loads((DOCS / "play" / "examples.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(examples), 20)
        for example in examples:
            with self.subTest(example["id"]):
                source = (ROOT / "examples" / f"{example['id']}.english").read_text(encoding="utf-8")
                self.assertEqual(example["source"], source.replace("\r\n", "\n"), REBUILD)


class EnglishScriptSpaBehavior(unittest.TestCase):
    def test_site_chapters_lint_clean_and_every_hash_route_works(self):
        from englishscript import compile_file, lint
        from englishscript.libraries import page

        entry = SITE / "main.english"
        problems = lint(entry.read_text(encoding="utf-8"), folder=SITE, name=entry.name)
        self.assertEqual([p.render() for p in problems], [])

        world = compile_file(entry).run(out=lambda *_: None)
        doc = page._state(world)["backend"].document
        self.assertEqual(doc.title, "EnglishScript: English, strict enough to compile")
        shell_children = page.element(world, "Root Shell").parts["body"].children
        self.assertEqual(shell_children[0].tag, "nav")
        self.assertEqual(shell_children[-1].tag, "footer")
        self.assertFalse(page.element(world, "Treatise View").node.hidden)

        page.press(world, "Run Dragon Button")
        self.assertIn("Smaug is 771 and sits on $3,500.", page.element(world, "Dragon Out").node.textContent)
        page.press(world, "Run Ambig Button")
        self.assertEqual(page.element(world, "Ambig Status").node.textContent, "refused")

        page.press(world, "Theme Toggle")
        self.assertEqual(doc.theme, "dark")
        page.press(world, "Theme Toggle")
        self.assertEqual(doc.theme, "light")

        page.navigate(world, "/playground")
        self.assertFalse(page.element(world, "Playground View").node.hidden)
        self.assertIn("dragon", page.element(world, "Play Editor").node.value.lower())
        page.press(world, "Play Run Button")
        self.assertEqual(page.element(world, "Play Status").node.textContent, "ok")

        page.navigate(world, "/todo")
        self.assertFalse(page.element(world, "Todo View").node.hidden)
        self.assertGreater(len(page.element(world, "Todo Stage").parts["body"].children), 0)

        page.navigate(world, "/compare")
        self.assertFalse(page.element(world, "Compare View").node.hidden)
        page.press(world, "Cmp Run One")
        self.assertEqual(page.element(world, "Cmp Out One").node.textContent, "0.1 + 0.2 is 0.3.")
        page.press(world, "Cmp Run Two")
        self.assertEqual(page.element(world, "Cmp Status Two").node.textContent, "refused")
        page.press(world, "Cmp Run Three")
        self.assertEqual(page.element(world, "Cmp Out Three").node.textContent, "Ada has $900 and Bo has $340.")

        page.navigate(world, "/systems")
        self.assertFalse(page.element(world, "Systems View").node.hidden)
        page.press(world, "Sys Run Button")
        self.assertIn("Order One now totals $95.", page.element(world, "Sys Out").node.textContent)

        page.navigate(world, "/proofs")
        self.assertFalse(page.element(world, "Proofs View").node.hidden)
        page.press(world, "Proof Run One")
        self.assertIn("[holds]", page.element(world, "Proof Out One").node.textContent)
        page.press(world, "Proof Run Two")
        self.assertIn("[fails]", page.element(world, "Proof Out Two").node.textContent)
        self.assertIn("-$1", page.element(world, "Proof Out Two").node.textContent)

        page.navigate(world, "/fizzbuzz")
        self.assertFalse(page.element(world, "Fizz View").node.hidden)
        page.press(world, "Fizz Run Button")
        self.assertIn("FizzBuzz", page.element(world, "Fizz Out").node.textContent)

        page.navigate(world, "/studio")
        self.assertFalse(page.element(world, "Studio View").node.hidden)
        self.assertGreater(len(page.element(world, "Studio Stage").parts["body"].children), 0)

        for route, heading in (
            ("/reference", "The Grammar"),
            ("/opposition", "The Opposition"),
            ("/vulkan", "The Vulkan Library"),
            ("/page", "The Page Library"),
            ("/web", "Unified Web Language"),
            ("/editors", "In an Editor"),
            ("/concerns", "Risks and Open Questions"),
        ):
            with self.subTest(route):
                page.navigate(world, route)
                self.assertFalse(page.element(world, "Doc View").node.hidden)
                self.assertEqual(page.element(world, "Doc Heading").node.textContent, heading)
                self.assertGreater(len(page.element(world, "Doc Prose").node.children), 2)


class FizzBuzzEveryWay(unittest.TestCase):
    def test_every_sample_says_what_it_is_and_how_far_it_was_checked(self):
        import rivals

        found = rivals.rivals()
        self.assertGreaterEqual(len(found), 2)
        ids = [rival["id"] for rival in found]
        self.assertEqual(len(ids), len(set(ids)), "two samples have one id")
        families = {key for key, _ in rivals.FAMILIES}
        for rival in found:
            with self.subTest(rival["id"]):
                self.assertIn(rival["family"], families)
                self.assertIn(rival["checked"], rivals.CHECKS)
                self.assertTrue(rival["code"].strip())
                self.assertTrue(rival["note"].strip())
                self.assertIsInstance(rival["year"], int)
                for url in rival.get("sources", []):
                    self.assertRegex(url, r"^https?://")
                if rival["checked"] == "run":
                    self.assertTrue(rival["runs"])
                    expected = ["FizzBuzz" if n % 15 == 0 else "Fizz" if n % 3 == 0 else "Buzz" if n % 5 == 0 else str(n)
                                for n in range(1, 101)]
                    self.assertEqual(rival["output_head"], expected[:len(rival["output_head"])])
                    self.assertEqual(rival["output_tail"], expected[len(expected) - len(rival["output_tail"]):])
                if rival["checked"] == "not a program":
                    self.assertFalse(rival["runs"])


class TheCompilerBundle(unittest.TestCase):
    def setUp(self):
        with zipfile.ZipFile(DOCS / "play" / "englishscript.zip") as archive:
            self.bundled = {name: archive.read(name) for name in archive.namelist()}

    def test_every_pinned_pyodide_runs_the_python_the_bytecode_is_for(self):
        for name in ("play/engine.js", "red/worker.js", "boulder/worker.js"):
            self.assertEqual(re.findall(r"pyodide/v([\d.]+)/full/", read(name)), ["0.26.4"], name)
        self.assertEqual(build_site.PYODIDE_CACHE_TAG, "cpython-312")

    def test_every_module_has_its_bytecode_beside_it(self):
        sources = [name for name in self.bundled if name.endswith(".py")]
        self.assertIn("englishscript/compiler.py", sources)
        for name in sources:
            folder, module = name.rsplit("/", 1)
            self.assertIn(f"{folder}/__pycache__/{module[:-3]}.cpython-312.pyc", self.bundled, name)

    @unittest.skipUnless(sys.implementation.cache_tag == build_site.PYODIDE_CACHE_TAG, "bytecode is for Pyodide's Python")
    def test_the_package_runs_from_its_bytecode_alone(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, data in self.bundled.items():
                path = Path(folder) / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"raise ImportError('compiled from source')\n" if name.endswith(".py") else data)
            ran = subprocess.run(
                [sys.executable, "-I", "-B", "-c",
                 "import sys; sys.path.insert(0, sys.argv[1]); import englishscript; "
                 "englishscript.compile_source('Say \"hello\".').run()", folder],
                capture_output=True, text=True)
        self.assertEqual((ran.stderr, ran.stdout), ("", "hello\n"))


class TheStyleSheet(unittest.TestCase):
    css = read("assets/english.css")

    def test_whatever_moves_can_be_stilled(self):
        self.assertIn("@media (prefers-reduced-motion: reduce)", self.css)
        still = self.css[self.css.rindex("@media (prefers-reduced-motion: reduce)"):]
        self.assertIn("animation-duration: 0.01ms !important", still)
        self.assertIn("transition-duration: 0.01ms !important", still)

    def test_the_page_library_s_elements_are_dressed(self):
        from englishscript.libraries import page

        made = set(re.findall(r'element\("\w+", "(es-[\w-]+)"', (ROOT / "englishscript" / "libraries" / "page.py").read_text(encoding="utf-8")))
        self.assertGreaterEqual(len(made), 12)
        for name in made:
            self.assertIn("." + name, self.css, f"the page library makes {name}, which has no style")
        self.assertEqual(page.MOUNT, "englishscript-page")
        self.assertIn(f'id="{page.MOUNT}"', read("index.html"))


if __name__ == "__main__":
    unittest.main()
