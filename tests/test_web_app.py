from __future__ import annotations

import base64
import json
import re
import unittest
from pathlib import Path

from englishscript import EnglishError, build_app_html, compile_file, compile_source, lint, prove_source
from englishscript.libraries import page

ROOT = Path(__file__).resolve().parent.parent


def run_app(source):
    lines = []
    world = compile_source(source).run(out=lambda text="": lines.append(str(text)))
    return world, lines


class WebMarkupAndControls(unittest.TestCase):
    def setUp(self):
        page.STORE.clear()

    def test_landmarks_and_nested_inside_deduplicate_subkinds(self):
        world, _ = run_app('''
Use the page library.

Title the page "My App".
Describe the page as "A unified English web app.".

There is a header called Top.
Inside Top:
  There is a heading called Brand whose wording is "Demo" and whose level is 2.
  There is a badge called Pill whose wording is "Beta".

There is a sidebar called Rail.
Inside Rail:
  There is a navigation called Nav.
  Inside Nav:
    There is an outbound link called Docs whose wording is "Docs" and whose target is "https://example.com".

There is an article called Body.
Inside Body:
  There is a paragraph called Intro whose wording is "Hello world.".
  There is a divider called Line.

There is a footer called Foot.
Inside Foot:
  There is a note called Fine whose wording is "Copyright".
''')
        doc = page._state(world)["backend"].document
        self.assertEqual(doc.title, "My App")
        self.assertEqual(doc.description, "A unified English web app.")
        self.assertEqual(len(doc.root.children), 4)
        self.assertEqual([c.tag for c in doc.root.children], ["header", "aside", "article", "footer"])
        self.assertEqual(page.element(world, "Brand").node.tag, "h2")
        self.assertEqual(page.element(world, "Pill").node.tag, "span")
        self.assertEqual(page.element(world, "Intro").node.tag, "p")
        self.assertEqual(page.element(world, "Line").node.tag, "hr")
        link_node = page.element(world, "Docs").node
        self.assertEqual(link_node.attributes.get("target"), "_blank")
        self.assertEqual(link_node.attributes.get("rel"), "noopener noreferrer")

    def test_heading_level_changes_recreate_tag_and_preserve_text(self):
        world, _ = run_app('''
Use the page library.
There is a heading called Title whose wording is "Hello" and whose level is 1.
There is a button called Shrink whose label is "Shrink".
Whenever Shrink is pressed:
  Set Title's level to 3.
''')
        self.assertEqual(page.element(world, "Title").node.tag, "h1")
        page.press(world, "Shrink")
        self.assertEqual(page.element(world, "Title").node.tag, "h3")
        self.assertEqual(page.element(world, "Title").node.textContent, "Hello")

    def test_toggle_checkbox_slider_editor_field_format_and_keep_single_thing(self):
        world, _ = run_app('''
Use the page library.
There is a field called Mail whose hint is "Email" and whose format is email.
There is a field called Pass whose hint is "Password" and whose format is password.
There is an editor called Bio whose hint is "About" and whose line count is 6.
There is a toggle called Dark Switch whose label is "Dark mode".
There is a checkbox called Agree whose label is "I agree".
There is a slider called Volume whose label is "Volume" and whose minimum is 0 and whose maximum is 100 and whose step is 5 and whose level is 25.
There is a button called Save whose label is "Save".
There is a note called Status.

Keep Save disabled when Agree is not checked.
Keep Mail invalid when Mail's wording is "".

Whenever Dark Switch is changed:
  If Dark Switch is checked:
    Set Status's wording to "dark".
  Otherwise:
    Set Status's wording to "light".

Whenever Volume is changed:
  Set Status's wording to "vol {Volume's level}".
''')
        self.assertEqual(page.element(world, "Mail").node.attributes.get("type"), "email")
        self.assertEqual(page.element(world, "Pass").node.attributes.get("type"), "password")
        self.assertEqual(page.element(world, "Bio").node.attributes.get("rows"), "6")
        self.assertTrue(page.element(world, "Save").node.disabled)
        self.assertEqual(page.element(world, "Mail").node.attributes.get("aria-invalid"), "true")

        page.type_in(world, "Mail", "ada@example.com")
        self.assertNotIn("aria-invalid", page.element(world, "Mail").node.attributes)

        page.toggle(world, "Agree", True)
        self.assertFalse(page.element(world, "Save").node.disabled)

        page.toggle(world, "Dark Switch", True)
        self.assertEqual(page.element(world, "Status").node.textContent, "dark")

        page.slide(world, "Volume", 75)
        self.assertEqual(page.element(world, "Status").node.textContent, "vol 75")

    def test_dialog_expander_router_shortcuts_and_browser_actions(self):
        world, _ = run_app('''
Use the page library.
There is a router called Routes.
There is a keyboard called Keys whose keys are a list of "Mod+k" and "Escape".
There is a field called Search Box whose hint is "Search".
There is a dialog called Modal whose title is "Confirm".
There is an expander called Details whose summary is "Details".
There is a note called Log.

Whenever Routes is changed:
  Set Log's wording to "route:{Routes's path}".

Whenever Modal is dismissed:
  Set Log's wording to "dismissed".

Whenever Keys is pressed:
  If Keys's key is "Mod+k":
    Focus Search Box.
    Set Log's wording to "focused".
  Otherwise if Keys's key is "Escape":
    Close Modal.

Go to "/settings".
Open Modal.
Scroll to Details.
Copy "hello world" to the clipboard.
Download "a,b,c" as "export.csv".
Remember "v1" under "k1".
Forget "k1".
''')
        doc = page._state(world)["backend"].document
        self.assertEqual(doc.route, "/settings")
        self.assertTrue(page.element(world, "Modal").node.open)
        self.assertEqual(doc.clipboard, "hello world")
        self.assertEqual(doc.downloads, [("export.csv", "a,b,c")])
        self.assertIs(doc.scrolled_to, page.element(world, "Details").node)
        self.assertNotIn("k1", page.STORE)

        page.press_key(world, "Keys", "k", ctrl=True)
        self.assertIs(doc.activeElement, page.element(world, "Search Box").node)
        self.assertEqual(page.element(world, "Log").node.textContent, "focused")

        page.close_dialog(world, "Modal")
        self.assertEqual(page.element(world, "Log").node.textContent, "dismissed")
        self.assertFalse(page.element(world, "Modal").node.open)

        page.navigate(world, "/about")
        self.assertEqual(page.element(world, "Log").node.textContent, "route:/about")


class WebStylingAndCascade(unittest.TestCase):
    def test_palettes_fonts_looks_layers_and_imperative_style_and_arrange(self):
        world, _ = run_app('''
Use the page library.

A palette called Crisp has:
  Surface is "#fafafa".
  Ink is "#111111".
  Accent is "#2563eb".
  In dark mode:
    Surface is "#0f172a".
    Ink is "#f8fafc".

A font called Sans uses "Inter", sans serif.
Use the palette Crisp.
Use the font Sans.

A look called Highlight has:
  Background is accent.
  Text color is white.

A look called Base Button has:
  Background is surface.
  Text color is ink.
  Padding is 8 pixels vertically and 14 pixels horizontally.
  Rounded corners are 6 pixels.
  When hovered:
    Background is accent darkened by 10%.
  On a narrow screen:
    Full width.

Dress each button as Base Button.

There is a panel called Box.
There is a button called Go whose label is "Go" and whose panel is Box.
Dress Go as Base Button.
Layer Highlight onto Go.

Let the col count be 2.
Let the strength be 80%.
Arrange Box as a grid of the col count columns with a gap of 12 pixels.
Style Go:
  Opacity is the strength.
  Background is "#123456".
''')
        css = page.generated_css(world)
        self.assertIn("@layer es-base, es-kind, es-look, es-layer;", css)
        self.assertIn("--es-token-surface: #fafafa;", css)
        self.assertIn(':root[data-theme="dark"]', css)
        self.assertIn("--es-token-surface: #0f172a;", css)
        self.assertIn("--es-font-sans: Inter, sans-serif;", css)
        self.assertIn("@layer es-kind", css)
        self.assertIn("@layer es-look", css)
        self.assertIn("@layer es-layer", css)
        self.assertIn("color-mix(in srgb, var(--es-token-accent), #000000 10%)", css)
        self.assertIn("@media (max-width: 760px)", css)

        go_node = page.element(world, "Go").node
        self.assertIn("look-base-button", go_node.className)
        self.assertIn("layer-highlight", go_node.className)
        self.assertEqual(go_node.styles.get("opacity"), "0.8")
        self.assertEqual(go_node.styles.get("background-color"), "#123456")

        box_body = page.element(world, "Box").parts["body"]
        self.assertEqual(box_body.styles.get("display"), "grid")
        self.assertEqual(box_body.styles.get("grid-template-columns"), "repeat(2, minmax(0, 1fr))")
        self.assertEqual(box_body.styles.get("gap"), "12px")

    def test_try_rollback_reverts_style_theme_layer_and_queued_copy(self):
        world, _ = run_app('''
Use the page library.
A palette called P has:
  Accent is "#2563eb".
Use the palette P.
A look called Hot has:
  Background is accent.
There is a button called Go whose label is "Go".

Use light mode.
Try:
  Use dark mode.
  Dress Go as Hot.
  Style Go:
    Opacity is 50%.
  Copy "should not leak" to the clipboard.
  Fail because "undo everything".
If that fails:
  Say "rolled back".
''')
        doc = page._state(world)["backend"].document
        self.assertEqual(doc.theme, "light")
        self.assertEqual(doc.clipboard, "")
        self.assertNotIn("look-hot", page.element(world, "Go").node.className)
        self.assertNotIn("opacity", page.element(world, "Go").node.styles)

    def test_compile_time_checks_and_css_injection_rejection(self):
        with self.assertRaises(EnglishError):
            compile_source('''
Use the page library.
A look called Bad has:
  Background is unknown color.
''')
        with self.assertRaises(EnglishError):
            compile_source('''
Use the page library.
A look called Dup has:
  Opacity is 50%.
  Opacity is 80%.
''')
        with self.assertRaises(EnglishError):
            compile_source('''
Use the page library.
A font called BadFont uses "Arial; } body { display: none".
''')
        world, _ = run_app('''
Use the page library.
There is a button called Go whose label is "Go".
Let the attack be "red; background-image: url(evil)".
Try:
  Style Go:
    Background is the attack.
If that fails:
  Set Go's label to "Blocked".
''')
        self.assertEqual(page.element(world, "Go").node.textContent, "Blocked")
        self.assertNotIn("background-color", page.element(world, "Go").node.styles)


class FlagshipStudioAndSingleHtmlPackager(unittest.TestCase):
    def setUp(self):
        page.STORE.clear()

    def test_web_studio_compiles_proves_lints_and_runs_interactive_flows(self):
        studio_path = ROOT / "examples" / "web_studio.english"
        source = studio_path.read_text(encoding="utf-8")
        self.assertEqual([p.render() for p in lint(source, folder=studio_path.parent)], [])
        results, _, _ = prove_source(source, folder=studio_path.parent)
        self.assertTrue(all(r.status == "holds" for r in results if r.rule_text is None))

        world = compile_file(studio_path).run(out=lambda *_: None)
        doc = page._state(world)["backend"].document
        self.assertEqual(doc.title, "EnglishScript Studio — One Language Web App")
        self.assertEqual(doc.route, "/tasks")
        self.assertEqual(page.element(world, "Open Stat").node.textContent, "3")
        self.assertEqual(page.element(world, "Spend Stat").node.textContent, "$420")

        page.toggle(world, "Dark Switch", True)
        self.assertEqual(doc.theme, "dark")

        page.press(world, "Budget Tab")
        self.assertEqual(doc.route, "/budget")
        page.type_in(world, "Cost Title", "Domain renewal")
        page.slide(world, "Cost Dial", 400)
        page.press(world, "Approve Button")
        self.assertEqual(page.element(world, "Spend Stat").node.textContent, "$820")
        self.assertIn("layer-alert-highlight", page.element(world, "Spend Tile").node.className)

        page.press(world, "Reset Budget Button")
        self.assertTrue(page.element(world, "Confirm Reset").node.open)
        page.press(world, "Do Clear")
        self.assertFalse(page.element(world, "Confirm Reset").node.open)
        self.assertEqual(page.element(world, "Spend Stat").node.textContent, "$0")
        self.assertNotIn("layer-alert-highlight", page.element(world, "Spend Tile").node.className)

        page.press(world, "Settings Tab")
        page.slide(world, "Column Dial", 2)
        self.assertEqual(
            page.element(world, "Metrics").parts["body"].styles.get("grid-template-columns"),
            "repeat(2, minmax(0, 1fr))",
        )

    def test_single_html_packager_embeds_css_runtime_and_escapes_script_tags(self):
        source = '''
Use the page library.
Title the page "Escape </script> Test".
A palette called P has:
  Surface is "#ffffff".
Use the palette P.
There is a note called Msg whose wording is "</script><script>alert(1)</script>".
'''
        rendered = build_app_html(source, pyodide_url="./pyodide/")
        self.assertIn("<!doctype html>", rendered)
        self.assertIn('<style id="es-app-style">', rendered)
        self.assertIn("--es-token-surface: #ffffff;", rendered)
        self.assertIn('const PYODIDE_BASE = "./pyodide/";', rendered)
        self.assertNotIn("<script>alert(1)</script>", rendered)
        payload_match = re.search(r'<script id="es-payload" type="application/octet-stream">([^<]+)</script>', rendered)
        self.assertIsNotNone(payload_match)
        payload = json.loads(base64.b64decode(payload_match.group(1)).decode("utf-8"))
        self.assertIn("</script><script>alert(1)</script>", payload["main"])

    def test_pyodide_url_script_breakout_is_escaped(self):
        rendered = build_app_html(
            'Use the page library.\nThere is a note called N whose wording is "ok".\n',
            pyodide_url='https://example.com/</script><script>alert(1)</script>/',
        )
        self.assertNotIn('</script><script>alert(1)</script>', rendered)
        self.assertIn('\\u003c/script>\\u003cscript>alert(1)\\u003c/script>', rendered)


class Round2FixesBookCraftAndSandbox(unittest.TestCase):
    def setUp(self):
        page.STORE.clear()

    def test_remember_and_forget_are_read_your_writes_consistent(self):
        world, lines = run_app('''
Use the page library.
Remember "hello" under "k".
Forget "k".
Let the found be the memory of "k" or else "gone".
Say the found.
''')
        self.assertEqual(lines[0], "gone")
        self.assertNotIn("k", page.STORE)

    def test_dress_and_clear_look_refused_when_look_is_kept(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source('''
Use the page library.
A look called Primary has:
  Background is white.
There is a button called Go whose label is "Go".
Keep Go's look as "primary".
Dress Go as Primary.
''')
        self.assertIn("kept in step", str(caught.exception))

        with self.assertRaises(EnglishError) as caught2:
            compile_source('''
Use the page library.
There is a button called Go whose label is "Go".
Keep Go's look as "primary".
Clear the look of Go.
''')
        self.assertIn("kept in step", str(caught2.exception))

    def test_async_strand_syncs_live_page_after_wait(self):
        import asyncio

        source = '''
Use the page library.
There is a note called Status whose wording is "before".
Meanwhile:
  Wait for 0.01 seconds.
  Set Status's wording to "after".
'''
        program = compile_source(source)

        async def scenario():
            world = await program.run_async(out=lambda *_: None)
            self.assertEqual(page.element(world, "Status").node.textContent, "before")
            await asyncio.sleep(0.06)
            return world

        world = asyncio.run(scenario())
        self.assertEqual(page.element(world, "Status").node.textContent, "after")

    def test_inline_dressed_as_book_craft_css_prose_quote_fonts_and_anchors(self):
        world, _ = run_app('''
Use the page library.
Load fonts from "https://fonts.googleapis.com/css2?family=EB+Garamond&display=swap".

A palette called Vellum has:
  Surface is "#f5eedc".
  Ink is "#2a2118".
  Accent is "#8f1d14".
  Rule is "#cbbd9c".
Use the palette Vellum.

A look called Book Page has:
  Vellum grain.
  Top border is double in ink.
  Bottom border is dotted in rule.
  Shadow is crisp of 6 pixels in rule.
  Fluid text size from 18 to 26 pixels.
  Oldstyle numbers.
  Balanced text.
  Sticky 16 pixels from the top.

A look called Opening Paragraph has:
  Drop cap in accent.
  Small caps.

Let the sample prose be these lines:
  "See **bold**, *italic*, `code`, and [docs](#/reference)."
  ""
  "- First item"
  "- Second item"
  ""
  "> Quoted line."

There is an article called Sheet whose anchor is "top-sheet", dressed as Book Page.
Inside Sheet:
  There is a heading called Title whose wording is "EnglishScript" and whose level is 1 and whose anchor is "sec-intro".
  There is a paragraph called First whose wording is "Once upon a time.", dressed as Opening Paragraph.
  There is a quote called Epigraph whose wording is "Read it aloud.".
  There is a prose called Body whose wording is the sample prose.

Scroll to anchor "sec-intro".
Scroll to the top.
''')
        css = page.generated_css(world)
        self.assertIn("3px double var(--es-token-ink)", css)
        self.assertIn("1px dotted var(--es-token-rule)", css)
        self.assertIn("6px 6px 0 var(--es-token-rule)", css)
        self.assertIn("clamp(18px", css)
        self.assertIn("::first-letter", css)
        self.assertIn("oldstyle-nums", css)
        self.assertIn("position: sticky; top: 16px; align-self: flex-start", css)
        self.assertIn("look-book-page", page.element(world, "Sheet").node.className)
        self.assertIn("look-opening-paragraph", page.element(world, "First").node.className)
        self.assertEqual(page.element(world, "Title").node.attributes.get("id"), "sec-intro")
        self.assertEqual(page.element(world, "Epigraph").node.tag, "blockquote")
        prose_node = page.element(world, "Body").node
        self.assertEqual([c.tag for c in prose_node.children], ["p", "ul", "blockquote"])
        doc = page._state(world)["backend"].document
        self.assertEqual(doc.font_urls, ["https://fonts.googleapis.com/css2?family=EB+Garamond&display=swap"])
        self.assertEqual(doc.scrolled_anchor, "sec-intro")
        self.assertTrue(doc.scrolled_top)

        html_out = build_app_html('''
Use the page library.
Load fonts from "https://fonts.googleapis.com/css2?family=EB+Garamond&display=swap".
There is a note called N whose wording is "ok".
''')
        self.assertIn('href="https://fonts.googleapis.com/css2?family=EB+Garamond&amp;display=swap"', html_out)

    def test_prover_handles_styled_verbs_and_linter_suppresses_look_flood(self):
        source = '''
Use the page library.
A palette called P has:
  Accent is "#8f1d14".
Use the palette P.
A look called Alert has:
  Background is accent.
An account has a balance (money).
An account's balance is never less than $0.
There is a note called Status.

To deposit an amount (money) into an account:
  By the end, the account's balance is at least $0.
  If the amount is more than $0:
    Add the amount to the account's balance.
    Dress Status as Alert.
'''
        results, _, _ = prove_source(source)
        self.assertTrue(any(r.status == "holds" for r in results))
        self.assertFalse(any(r.status in ("broken", "cant_tell") for r in results))

        bad_look = '''
Use the page library.
A look called Broken Look has:
  Color is white.
There is a button called Go whose label is "Go".
Dress Go as Broken Look.
'''
        problems = lint(bad_look)
        errors = [p for p in problems if p.kind == "error"]
        self.assertEqual(len(errors), 1)
        self.assertIn("Text color is", errors[0].message)

    def test_sandbox_library_and_live_panel_mount(self):
        world, lines = run_app('''
Use the page and sandbox libraries.
There is a panel called Stage.
Let the snippet be "Say ""hello from sandbox"".".
Say the run status of the snippet.
Say the run output of the snippet.
Say the lint report of the snippet.
Let the mini be these lines:
  "Use the page library."
  "There is a note called Child whose wording is ""mounted ok""."
Mount the mini into Stage.
''')
        self.assertEqual(lines[0], "ok")
        self.assertEqual(lines[1], "hello from sandbox")
        self.assertIn("Nothing to mend", lines[2])
        stage_body = page.element(world, "Stage").parts["body"]
        self.assertEqual(len(stage_body.children), 1)
        self.assertEqual(stage_body.children[0].textContent, "mounted ok")

    def test_round3_p0_and_p1_fixes(self):
        self.assertEqual(page._safe("data:image/\nsvg+xml,<svg/>", pictures=True), "")
        self.assertTrue(page._safe("data:image/png;base64,AAAA", pictures=True))

        world, _ = run_app('''
Use the page and sandbox libraries.
Load fonts from "https://fonts.googleapis.com/css2?family=EB+Garamond:ital,wght@0,400;0,500;1,400&family=IM+Fell+English+SC&display=swap".
A look called Label has:
  Small caps.
  Fluid text size from 18 to 36 pixels.

There is a router called Routes.
There is a panel called Box, dressed as Label, whose title is "Kept".
There is a link called Nav Home whose wording is "Home" and whose target is "#/".
There is a link called Nav Docs whose wording is "Docs" and whose target is "#/docs".
There is a panel called Stage.
There is a note called Err.

Go to "/docs".

Try:
  Mount "This is not valid EnglishScript" into Stage.
If that fails:
  Set Err's wording to "caught".

Let the child app be these lines:
  "Use the page library."
  "Title the page ""Child Should Not Clobber""."
  "There is a note called Inner whose wording is ""hi""."
Title the page "Host Title".
Mount the child app into Stage.
''')
        doc = page._state(world)["backend"].document
        self.assertEqual(doc.title, "Host Title")
        self.assertEqual(len(doc.font_urls), 1)
        self.assertEqual(page.element(world, "Box").parts["title"].textContent, "Kept")
        self.assertEqual(page.element(world, "Err").node.textContent, "caught")
        self.assertEqual(page.element(world, "Nav Docs").node.attributes.get("aria-current"), "page")
        self.assertNotIn("aria-current", page.element(world, "Nav Home").node.attributes)
        css = page.generated_css(world)
        self.assertIn("font-variant-caps: small-caps", css)
        self.assertIn("clamp(18px, 10.2857px + 2.1429vw, 36px)", css)

        timed_html = build_app_html('''
Use the page library.
Title the page "Timed App".
There is a note called Clock whose wording is "0".
Meanwhile:
  While Clock's wording is "0":
    Wait for 1 second.
''')
        self.assertIn("<title>Timed App</title>", timed_html)
        self.assertIn("await _es_program.run_async", timed_html)

    def test_runtime_zip_imports_cleanly_in_isolation(self):
        import io
        import subprocess
        import sys
        import tempfile
        import zipfile
        from englishscript.app_builder import build_runtime_zip

        raw = build_runtime_zip()
        with tempfile.TemporaryDirectory() as tmp:
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                zf.extractall(tmp)
            ran = subprocess.run(
                [sys.executable, "-I", "-c",
                 "import sys; sys.path.insert(0, sys.argv[1]); import englishscript; "
                 "englishscript.compile_source('Use the page and sandbox libraries.\\nSay \"ok\".').run()",
                 tmp],
                capture_output=True, text=True,
            )
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertIn("ok", ran.stdout)


if __name__ == "__main__":
    unittest.main()
