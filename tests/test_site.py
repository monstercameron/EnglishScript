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
        hybrid = build_site.build_site_pages()
        self.assertEqual(read("index.html"), hybrid.files["index.html"].decode("utf-8"), REBUILD)
        css = read("style.css")
        self.assertEqual(css, hybrid.files["style.css"].decode("utf-8"), REBUILD)
        self.assertIn("--es-token-surface: #f5eedc;", css)
        self.assertIn("--es-token-accent: #8f1d14;", css)
        self.assertIn("--es-token-surface: #1b1611;", css)
        self.assertIn("3px double var(--es-token-ink)", css)
        page_html = read("index.html")
        self.assertIn("UnifrakturMaguntia", page_html)
        self.assertIn("IM+Fell+English", page_html)
        self.assertIn("EB+Garamond", page_html)
        self.assertIn('id="englishscript-page"', page_html)
        self.assertIn("es-hydrate.js", page_html)
        payload = json.loads(read("es-app.json"))
        for chapter in ("theme.english", "chrome.english", "treatise.english", "playground.english", "todo_page.english", "showcase.english", "reader.english"):
            self.assertIn(chapter, payload["chapters"])
        for doc in build_site.SITE_DOCS:
            self.assertIn(doc, payload["chapters"])
        for md in sorted((SITE / "content").glob("*.md")):
            self.assertIn(f"content/{md.name}", payload["chapters"])
        for report in hybrid.reports:
            with self.subTest(route=report.route):
                rendered = read(report.file_path)
                self.assertEqual(rendered, hybrid.files[report.file_path].decode("utf-8"), REBUILD)
                self.assertIn("<h1", rendered.lower())
                if report.mode == "static":
                    scripts = "\n".join(re.findall(r"<script[^>]*>.*?</script>", rendered, re.S))
                    self.assertNotIn("es-hydrate.js", scripts)
                    self.assertNotIn("pyodide", scripts.lower())
                    self.assertNotIn("es-runtime.zip", scripts)
                    self.assertNotIn('type="module"', scripts)

    def test_legacy_pages_redirect_to_hash_routes(self):
        hybrid = build_site.build_site_pages()
        index_html = read("index.html")
        for name, route, _, _ in build_site.SPA_REDIRECTS:
            with self.subTest(name):
                content = read(name)
                self.assertEqual(content, hybrid.files[name].decode("utf-8"), REBUILD)
                self.assertIn("<h1", content.lower())
                self.assertIn(f'"{route}"', index_html)

    def test_no_page_links_to_an_unprinted_document(self):
        for path in sorted(DOCS.glob("*.html")):
            with self.subTest(path.name):
                links = re.findall(r'href="([^"]+)"', path.read_text(encoding="utf-8"))
                self.assertEqual([link for link in links if ".md" in link and not link.startswith("https://")], [])

    def test_studio_standalone_app_is_current(self):
        self.assertEqual(read("studio.html"), build_site.studio_page(), REBUILD)

    def test_async_demo_standalone_app_is_current(self):
        self.assertEqual(read("async_demo.html"), build_site.async_demo_page(), REBUILD)

    def test_support_desk_standalone_app_is_current(self):
        self.assertEqual(read("support.html"), build_site.support_page(), REBUILD)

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

        page.press(world, "Sandbox Run Button")
        self.assertIn("Smaug is 771 and sits on $3,500.", page.element(world, "Sandbox Output").node.textContent)
        page.press(world, "Sandbox Explain Button")
        self.assertIn("Smaug", page.element(world, "Sandbox Output").node.textContent)
        self.assertGreater(len(page.element(world, "Treatise Top Prose").node.children), 15)
        self.assertGreater(len(page.element(world, "Treatise Bottom Prose").node.children), 15)

        page.press(world, "Theme Toggle")
        self.assertEqual(doc.theme, "dark")
        page.press(world, "Theme Toggle")
        self.assertEqual(doc.theme, "light")

        page.navigate(world, "/playground")
        self.assertFalse(page.element(world, "Playground View").node.hidden)
        self.assertIn("dragon", page.element(world, "Play Editor").node.value.lower())
        page.press(world, "Play Run Button")
        self.assertEqual(page.element(world, "Play Status").node.textContent, "ok")
        page.press(world, "Play Explain Button")
        self.assertEqual(page.element(world, "Play Status").node.textContent, "explained")

        page.STORE["playground-snippet"] = 'Say "From snippet".'
        page.navigate(world, "/playground")
        self.assertEqual(page.element(world, "Play Editor").node.value, 'Say "From snippet".')
        self.assertEqual(page.element(world, "Play Output").node.textContent, "From snippet")

        page.navigate(world, "/todo")
        self.assertFalse(page.element(world, "Todo View").node.hidden)
        self.assertGreater(len(page.element(world, "Todo Stage").parts["body"].children), 0)
        self.assertGreater(len(page.element(world, "Todo Notes Prose").node.children), 4)

        page.navigate(world, "/studio")
        self.assertFalse(page.element(world, "Studio View").node.hidden)
        self.assertGreater(len(page.element(world, "Studio Stage").parts["body"].children), 0)

        for route, heading in (
            ("/demos", "Demos & New Syntax"),
            ("/compare", "Beside JavaScript and Java"),
            ("/systems", "System 0, 1, 2 and 3"),
            ("/proofs", "Proofs"),
            ("/research", "Research & Thesis"),
            ("/proofs-spec", "Proofs Specification"),
            ("/how", "The Machinery"),
            ("/fizzbuzz", "FizzBuzz, Every Way"),
            ("/reference", "The Grammar"),
            ("/opposition", "The Opposition"),
            ("/vulkan", "The Vulkan Library"),
            ("/page", "The Page Library"),
            ("/web", "Unified Web Language"),
            ("/editors", "In an Editor"),
            ("/native", "Building an Executable"),
            ("/languages", "Other Languages"),
            ("/reader-study", "The Reader Study"),
            ("/concerns", "Risks and Open Questions"),
        ):
            with self.subTest(route):
                page.navigate(world, route)
                self.assertFalse(page.element(world, "Doc View").node.hidden)
                self.assertEqual(page.element(world, "Doc Heading").node.textContent, heading)
                self.assertGreater(len(page.element(world, "Doc Prose").node.children), 5)
                self.assertGreater(len(page.element(world, "Doc Contents Prose").node.children), 0)

    def test_no_content_loss_across_every_page(self):
        from englishscript.libraries import _web_style as web_style

        required = {
            "treatise_top.md": [
                "## The thesis", "### English with room to grow", "## Two ways this has failed before",
                "## Implicit is not the same as ambiguous", "## The rules that make English strict",
                "### A glossary comes first", "### Prepositions name a verb's roles", "## Try it",
            ],
            "treatise_bottom.md": [
                "## The evidence", "### SHA-256, from first principles", "### A triangle on a graphics card",
                "## What it costs", "## Where a language model belongs", "## Agents, and what a program means",
                "### What has been tried, and what has not", "## Read more",
            ],
            "systems.md": [
                "## Four systems", "## Multiple dimensions for different roles", "## From simple to complex",
                "### 1. Only System 0", "### 5. Small questions, combined in System 0",
                "### 7. A cascade: System 0, then 1, then 2, then a person",
                "### 10. A promise over what the judge says", "## Testing and proving a program that asks a model",
                "## Connecting a model", "## What to be careful of",
                "## Central Research Thesis", "## Closest Precedents", "Logical English", "Catala", "NASA FRETish",
                "### Historical Progression", "## Design Lessons from Lean 4 and Inform 7", "## Open Research Questions",
            ],
            "proofs.md": [
                "## How to read a proof refusal", "## 1. A promise on a worked-out value",
                "## 2. A guardrail over a Judge", "## 3. Verb contracts and the aliasing trap",
                "## 4. Hidden side effects and reactions", "## 5. Callers must prove preconditions",
                "## 6. Impossible preconditions and proved domain rules",
                "## 7. Loops and invariants", "## 8. All four systems together", "## Running the prover yourself",
            ],
            "compare.md": [
                "## One program, three times", "### EnglishScript", "### JavaScript", "### Java",
                "## Where they part company", "### Tenths", "## JavaScript and Java beside each other",
                "## What EnglishScript takes from each", "## Modern ergonomics: beside Go and TypeScript",
                "## What they can do that it cannot",
            ],
            "demos.md": [
                "## 1. Typed Maps and Sets", "## 2. Tagged Unions with Exhaustive Narrowing",
                "## 3. Dates, Ordering, Projection and Statistics",
                "## 4. Catchless Cleanup, Inline Conditionals and JSON",
                "## 5. Qualified Chapter Aliases",
                "## 6. Encapsulated Components and Declarative Keyed Lists",
                "## 7. Live Pyodide Async, Debouncing and Browser Fetch",
            ],
            "how.md": [
                "## The short answer", "## The layers", "## What happens when you press Run",
                "## What “compile” means here", "## What it costs", "## This site runs in EnglishScript itself",
            ],
            "fizzbuzz.md": [
                "## EnglishScript", "## FLOW-MATIC", "## COBOL", "## Inform 7",
                "## Attempto Controlled English", "## Gherkin", "## BAML", "## Jev", "## Pegasus",
            ],
            "todo_notes.md": [
                "## How the page is bound to the program", "## Why it is a book",
            ],
        }
        for filename, needles in required.items():
            text = (SITE / "content" / filename).read_text(encoding="utf-8")
            for needle in needles:
                self.assertIn(needle, text, f"{filename} missing: {needle}")
            ids = set()
            in_fence = False
            for line in text.splitlines():
                if line.strip().startswith("```"):
                    in_fence = not in_fence
                    continue
                if not in_fence:
                    m = re.match(r"^(#{1,4})\s+(.*)$", line.strip())
                    if m:
                        ids.add(web_style.slugify(m.group(2).strip()))
            for label, anchor in re.findall(r"\[([^\]]+)\]\(#([^)/][^)]*)\)", text):
                self.assertIn(anchor, ids, f"{filename} broken anchor #{anchor} ({label})")

    def test_every_live_proof_snippet_matches_its_verdict(self):
        from englishscript.libraries import sandbox

        text = (SITE / "content" / "proofs.md").read_text(encoding="utf-8")
        blocks = re.findall(
            r"### \*\*(Refused|Proved)\*\*[^\n]*\n.*?\n```englishscript-prove\n(.*?)\n```",
            text, re.S,
        )
        self.assertEqual(len(blocks), 19)
        for verdict, source in blocks:
            report = sandbox.value_proof_report(None, source)
            if verdict == "Refused":
                self.assertTrue(
                    "[fails]" in report or "[unknown]" in report or "Promises (" in report or "line " in report,
                    f"Expected refusal, got: {report}",
                )
            else:
                self.assertIn("[holds]", report, f"Expected proof to hold, got: {report}")
                self.assertNotIn("[fails]", report, f"Unexpected failure in passing demo: {report}")
                self.assertNotIn("[unknown]", report, f"Unexpected unknown in passing demo: {report}")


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
