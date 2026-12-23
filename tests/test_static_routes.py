import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript.app_builder import build_hybrid_app_site


MULTI_ROUTE_SOURCE = '''Use the page library.

A palette called Paper has:
  Surface is "#f5eedc".
  Ink is "#2a2118".
  In dark mode:
    Surface is "#1b1611".
    Ink is "#ecdfc4".

Use the palette Paper.
Title the page "Example Handbook".
Describe the page as "A handbook with static reading pages and one interactive tool.".

Let night mode be no.
There is a router called Nav Router.

There is a navigation called Top Bar.
Inside Top Bar:
  There is a link called Home Link whose wording is "Home" and whose target is "#/".
  There is a link called Guide Link whose wording is "Guide" and whose target is "#/guide".
  There is a link called Calc Link whose wording is "Tool" and whose target is "#/tool".
  There is a button called Night Switch whose label is "Night".

There is a panel called Home View.
Inside Home View:
  There is a heading called Home Title whose wording is "Welcome" and whose level is 1.
  There is a paragraph called Home Body whose wording is "Read this handbook without scripts.".

There is a hidden panel called Guide View.
Inside Guide View:
  There is a heading called Guide Title whose wording is "The Guide" and whose level is 1.
  There is a paragraph called Guide Body whose wording is "Static prose with an ordinary link.".

There is a hidden panel called Tool View.
Inside Tool View:
  There is a heading called Tool Title whose wording is "Interactive Tool" and whose level is 1.
  There is a button called Action Button whose label is "Run".
  There is a note called Action Result whose wording is "idle".

To show route for a path (text):
  Now Home View is hidden.
  Now Guide View is hidden.
  Now Tool View is hidden.
  Depending on the path:
    For "/guide":
      Now Guide View is not hidden.
      Title the page "The Guide — Handbook".
    For "/tool":
      Now Tool View is not hidden.
      Title the page "Tool — Handbook".
    Otherwise:
      Now Home View is not hidden.
      Title the page "Example Handbook".

Whenever Nav Router is changed:
  Show route for Nav Router's path.

Whenever Night Switch is pressed:
  If night mode is no:
    Set night mode to yes.
    Use dark mode.
    Set Night Switch's label to "Day".
  Otherwise:
    Set night mode to no.
    Use light mode.
    Set Night Switch's label to "Night".

Whenever Action Button is pressed:
  Set Action Result's wording to "done".

Show route for the current route.
'''


class StaticRoutesTests(unittest.TestCase):
    def test_routes_are_classified_mechanically_with_reasons_and_custom_theme_toggle(self):
        build = build_hybrid_app_site(MULTI_ROUTE_SOURCE, name="handbook.english", runtime_zip=b"zip")
        by_route = {r.route: r for r in build.reports}
        self.assertEqual(set(by_route), {"/", "/guide", "/tool"})

        self.assertEqual(by_route["/"].mode, "static")
        self.assertIn("theme toggle", by_route["/"].reason)
        self.assertEqual(by_route["/guide"].mode, "static")
        self.assertEqual(by_route["/tool"].mode, "live")
        self.assertIn("Action Button", by_route["/tool"].reason)

        home_html = build.files["index.html"].decode("utf-8")
        guide_html = build.files["guide.html"].decode("utf-8")
        tool_html = build.files["tool.html"].decode("utf-8")

        self.assertIn("Read this handbook without scripts.", home_html)
        self.assertIn("Static prose with an ordinary link.", guide_html)
        self.assertIn("Interactive Tool", tool_html)
        self.assertNotIn("es-hydrate.js", home_html)
        self.assertNotIn("pyodide", home_html.lower())
        self.assertNotIn("es-hydrate.js", guide_html)
        self.assertNotIn("pyodide", guide_html.lower())
        self.assertIn("es-hydrate.js", tool_html)
        self.assertIn('href="guide.html"', home_html)
        self.assertIn('href="tool.html"', home_html)
        self.assertIn('href="index.html"', guide_html)
        self.assertIn('data-es-theme-toggle="true"', guide_html)
        self.assertIn('data-theme-light-label="Night"', guide_html)
        self.assertIn('data-theme-dark-label="Day"', guide_html)
        self.assertIn('"/guide": "guide.html"', home_html)
        self.assertIn('"/tool": "tool.html"', home_html)
        self.assertNotIn("Action Button", guide_html)

    def test_button_that_mutates_other_elements_is_not_classified_as_theme_only(self):
        source = '''Use the page library.
A palette called Paper has:
  Surface is "#fff".
  Ink is "#111".
  In dark mode:
    Surface is "#111".
    Ink is "#fff".
Use the palette Paper.
Let night mode be no.
There is a note called Status whose wording is "light".
There is a button called Switch whose label is "Toggle".
Whenever Switch is pressed:
  If night mode is no:
    Set night mode to yes.
    Use dark mode.
    Set Status's wording to "dark".
  Otherwise:
    Set night mode to no.
    Use light mode.
    Set Status's wording to "light".
'''
        build = build_hybrid_app_site(source, name="mixed.english", runtime_zip=b"zip")
        self.assertEqual(build.reports[0].mode, "live")
        self.assertIn("Switch", build.reports[0].reason)

    def test_a_page_that_answers_to_keys_or_a_pressed_panel_is_live(self):
        page = '''Use the page library.
There is a heading called Top whose wording is "Hello".
'''
        keyboard = page + '''There is a keyboard called Keys.
Whenever Keys is pressed:
  Set Top's wording to "Pressed".
'''
        panel = page + '''There is a panel called Box.
Whenever Box is pressed:
  Set Top's wording to "Pressed".
'''
        for source, mode in ((page, "static"), (keyboard, "live"), (panel, "live")):
            with self.subTest(source=source):
                build = build_hybrid_app_site(source, runtime_zip=b"runtime")
                self.assertEqual(build.reports[0].mode, mode)

    def test_pure_static_site_emits_no_runtime_assets_and_is_repeatable(self):
        source = '''Use the page library.
Title the page "Only Reading".
Describe the page as "No interactive widgets.".
There is a heading called H whose wording is "Only Reading" and whose level is 1.
There is a paragraph called P whose wording is "Instant HTML.".
'''
        first = build_hybrid_app_site(source, name="only.english", runtime_zip=b"zip")
        second = build_hybrid_app_site(source, name="only.english", runtime_zip=b"zip")
        self.assertEqual(first.files, second.files)
        self.assertEqual(first.reports, second.reports)
        self.assertEqual(first.reports[0].mode, "static")
        self.assertNotIn("es-runtime.zip", first.files)
        self.assertNotIn("es-app.json", first.files)
        self.assertNotIn("es-hydrate.js", first.files)
        self.assertIn("style.css", first.files)

    def test_reserved_filename_uses_nested_index_with_relative_links(self):
        build = build_hybrid_app_site(
            MULTI_ROUTE_SOURCE,
            name="handbook.english",
            runtime_zip=b"zip",
            reserved_files=("guide.html",),
        )
        by_route = {r.route: r for r in build.reports}
        self.assertEqual(by_route["/guide"].file_path, "guide/index.html")
        nested = build.files["guide/index.html"].decode("utf-8")
        self.assertIn('href="../style.css"', nested)
        self.assertIn('href="../index.html"', nested)
        self.assertIn('href="../tool.html"', nested)
        home = build.files["index.html"].decode("utf-8")
        self.assertIn('href="guide/"', home)

    @unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
    def test_inline_theme_and_redirect_scripts_pass_node_syntax_check(self):
        build = build_hybrid_app_site(MULTI_ROUTE_SOURCE, name="handbook.english", runtime_zip=b"zip")
        scripts = re.findall(r"<script>(.*?)</script>", build.files["index.html"].decode("utf-8"), re.S)
        self.assertGreaterEqual(len(scripts), 3)
        with tempfile.TemporaryDirectory() as folder:
            for idx, body in enumerate(scripts):
                path = Path(folder) / f"s{idx}.js"
                path.write_text(body, encoding="utf-8")
                res = subprocess.run([shutil.which("node"), "--check", str(path)], capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, res.stderr)

    def test_published_site_mechanical_classification_and_repeatability(self):
        root = Path(__file__).resolve().parent.parent
        import sys
        sys.path.insert(0, str(root / "tools"))
        import build_site

        first = build_site.build_site_pages(runtime_zip=b"zip")
        second = build_site.build_site_pages(runtime_zip=b"zip")
        self.assertEqual(first.files, second.files)
        self.assertEqual(first.reports, second.reports)

        by_route = {r.route: r for r in first.reports}
        self.assertEqual(len(by_route), 22)
        static_routes = {r.route for r in first.reports if r.mode == "static"}
        lazy_routes = {r.route for r in first.reports if r.mode == "lazy-live"}
        live_routes = {r.route for r in first.reports if r.mode == "live"}

        self.assertTrue({"/reference", "/research", "/opposition", "/how", "/vulkan", "/page", "/web", "/editors", "/concerns", "/proofs-spec", "/native", "/languages", "/reader-study"} <= static_routes)
        self.assertTrue({"/compare", "/systems", "/fizzbuzz", "/demos", "/proofs"} <= lazy_routes)
        self.assertTrue({"/", "/playground", "/todo", "/studio"} <= live_routes)

        for route in static_routes:
            page_html = first.files[by_route[route].file_path].decode("utf-8")
            scripts = "\n".join(re.findall(r"<script[^>]*>.*?</script>", page_html, re.S))
            self.assertNotIn("es-hydrate.js", scripts)
            self.assertNotIn("pyodide", scripts.lower())
            self.assertNotIn("es-runtime.zip", scripts)
            self.assertNotIn('type="module"', scripts)
            self.assertIn("<h1", page_html.lower())
            self.assertIn('name="description"', page_html)
            self.assertIn('href="reference.html"', page_html)

        for route in lazy_routes:
            page_html = first.files[by_route[route].file_path].decode("utf-8")
            scripts = "\n".join(re.findall(r"<script[^>]*>.*?</script>", page_html, re.S))
            self.assertIn(".es-snippet-btn", scripts)
            self.assertNotIn("pyodide", scripts.lower())
            self.assertNotIn("es-runtime.zip", scripts)
            self.assertIn("<h1", page_html.lower())

        for route in live_routes:
            page_html = first.files[by_route[route].file_path].decode("utf-8")
            scripts = "\n".join(re.findall(r"<script[^>]*>.*?</script>", page_html, re.S))
            self.assertIn("es-hydrate.js", scripts)
            self.assertIn("<h1", page_html.lower())
            self.assertNotIn("Starting WebAssembly runtime", page_html)

        payload = json.loads(first.files["es-app.json"].decode("utf-8"))
        self.assertEqual(payload["name"], "main.english")
        self.assertIn("es-runtime.zip", first.files)
        self.assertIn("es-hydrate.js", first.files)
        self.assertIn("style.css", first.files)


if __name__ == "__main__":
    unittest.main()
