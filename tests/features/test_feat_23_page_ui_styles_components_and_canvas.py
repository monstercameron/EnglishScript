import asyncio
import base64
import json
import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source
from englishscript.libraries import page
from tests.features._helpers import (
    assert_clean_lint,
    assert_error_is_clean,
    assert_no_banned_words,
    assert_refused,
    assert_runtime_error,
)


def open_page(source, kept=None):
    page.STORE.clear()
    page.STORE.update(kept or {})
    lines = []
    world = compile_source(source).run(out=lambda text="": lines.append(str(text)))
    return world, lines


class TestFeat23PageUiStylesComponentsAndCanvas(unittest.TestCase):
    def setUp(self):
        page.STORE.clear()

    def test_all_thirty_four_semantic_kinds_instantiate_cleanly(self):
        source = (
            "Use the page library.\n"
            'Title the page "All Widgets".\n'
            'Describe the page as "Full catalog".\n'
            "There is a router called Routes.\n"
            'There is a keyboard called Keys whose keys are a list of "Escape".\n'
            "There is a header called Top.\n"
            "Inside Top:\n"
            '    There is a heading called Brand whose wording is "Demo" and whose level is 1.\n'
            '    There is a badge called Tag whose wording is "v1".\n'
            "There is a navigation called Nav.\n"
            "Inside Nav:\n"
            '    There is a link called Docs whose wording is "Docs" and whose target is "https://example.com".\n'
            "There is a sidebar called Rail.\n"
            "Inside Rail:\n"
            '    There is a note called SideNote whose wording is "Side".\n'
            "There is an article called Main.\n"
            "Inside Main:\n"
            '    There is a paragraph called Intro whose wording is "Hello.".\n'
            '    There is a quote called Motto whose wording is "Read clearly.".\n'
            '    There is a prose called Body whose wording is "See **bold** text.".\n'
            "    There is a divider called Sep.\n"
            '    There is a card called TaskCard whose wording is "Ship".\n'
            "    There is a gauge called Meter whose level is 3 and whose limit is 10.\n"
            '    There is a picture called Photo whose source is "pic.png" and whose caption is "Sample".\n'
            "    There is a canvas called Art whose width is 4 and whose height is 4.\n"
            '    There is a code called Snippet whose wording is "Say 1.".\n'
            '    There is a table called Grid whose title is "Data".\n'
            "    Inside Grid:\n"
            "        There is a row called FirstRow.\n"
            "        Inside FirstRow:\n"
            '            There is a cell called FirstCell whose wording is "Val".\n'
            "    There is a panel called Controls.\n"
            "    Inside Controls:\n"
            '        There is a button called Go whose label is "Go".\n'
            '        There is a field called Input whose hint is "Name".\n'
            '        There is an editor called MemoBox whose hint is "Notes" and whose line count is 3.\n'
            '        There is a toggle called DarkMode whose label is "Dark".\n'
            '        There is a checkbox called Agree whose label is "Agree".\n'
            '        There is a slider called Vol whose label is "Vol" and whose minimum is 0 and whose maximum is 10 and whose step is 1 and whose level is 5.\n'
            '        There is a menu called Season whose hint is "Pick".\n'
            "        Inside Season:\n"
            '            There is an option called Spring whose wording is "Spring".\n'
            '    There is a dialog called Modal whose title is "Confirm".\n'
            '    There is an expander called Extra whose summary is "More".\n'
            "There is a footer called Foot.\n"
            "Inside Foot:\n"
            '    There is a note called Copy whose wording is "End".\n'
        )
        world, _ = open_page(source)
        doc = page._state(world)["backend"].document
        self.assertEqual(doc.title, "All Widgets")
        self.assertEqual(doc.description, "Full catalog")
        for name in (
            "Top", "Brand", "Tag", "Nav", "Docs", "Rail", "SideNote", "Main",
            "Intro", "Motto", "Body", "Sep", "TaskCard", "Meter", "Photo", "Art",
            "Snippet", "Grid", "FirstRow", "FirstCell", "Controls", "Go", "Input",
            "MemoBox", "DarkMode", "Agree", "Vol", "Season", "Spring", "Modal",
            "Extra", "Foot", "Copy",
        ):
            self.assertIsNotNone(page.element(world, name))
        assert_clean_lint(self, source)

    def test_inside_nesting_cascade_remove_rollback_and_dual_holder_refusal(self):
        source = (
            "Use the page library.\n"
            "There is a panel called Box.\n"
            "Inside Box:\n"
            "    There is a panel called Inner.\n"
            "    Inside Inner:\n"
            '        There is a note called Leaf whose wording is "deep".\n'
            "Try:\n"
            "    Remove Box and everything inside it.\n"
            '    Fail because "undo cascade".\n'
            "If that fails:\n"
            '    Say "rolled back".\n'
            'Say "{the number of notes}".\n'
            "Remove Box and everything inside it.\n"
            'Say "{the number of panels}:{the number of notes}".\n'
        )
        world, lines = open_page(source)
        self.assertEqual(lines[:3], ["rolled back", "1", "0:0"])
        self.assertEqual(len(world.things.get("note", ())), 0)

        conflict = (
            "Use the page library.\n"
            "There is a panel called A.\n"
            "There is a panel called B.\n"
            "Inside A:\n"
            '    There is a note called N whose wording is "x" and whose panel is B.\n'
        )
        assert_refused(self, conflict)

    def test_encapsulated_components_with_scoped_keep_whenever_and_cascade(self):
        source = (
            "Use the page library.\n"
            "A counter card is a kind of panel.\n"
            "A counter card has a label (text) and a tally (number).\n"
            "A counter card starts with a tally of 0.\n"
            "Inside each counter card:\n"
            "    There is a note called Display whose wording is its label.\n"
            '    There is a button called Increment whose label is "+1".\n'
            '    Keep Display\'s wording as "{its label}: {its tally}".\n'
            "    Whenever Increment is pressed:\n"
            "        Add 1 to its tally.\n"
            'There is a counter card called First whose label is "Alpha".\n'
            'There is a counter card called Second whose label is "Beta".\n'
            'There is a button called DropFirst whose label is "Drop".\n'
            "Whenever DropFirst is pressed:\n"
            "    Remove First and everything inside it.\n"
        )
        world, _ = open_page(source)
        doc = page._state(world)["backend"].document
        first_body = doc.root.children[0].children[1]
        second_body = doc.root.children[1].children[1]
        self.assertEqual(first_body.children[0].textContent, "Alpha: 0")
        self.assertEqual(second_body.children[0].textContent, "Beta: 0")
        first_body.children[1].fire("click")
        first_body.children[1].fire("click")
        second_body.children[1].fire("click")
        self.assertEqual(first_body.children[0].textContent, "Alpha: 2")
        self.assertEqual(second_body.children[0].textContent, "Beta: 1")
        page.press(world, "DropFirst")
        self.assertEqual(len(world.things.get("counter card", ())), 1)
        self.assertEqual(len(world.things.get("button", ())), 2)

    def test_declarative_keyed_list_reverse_order_preserves_state_and_removes(self):
        source = (
            "Use the page library.\n"
            "An item has a title (text) and a rank (number).\n"
            "An item row is a kind of panel.\n"
            "An item row has an item (item), a caption (text) and a clicks (number).\n"
            "An item row starts with a clicks of 0.\n"
            "Inside each item row:\n"
            '    There is a note called Caption whose wording is "".\n'
            '    There is a button called Tap whose label is "Tap".\n'
            '    Keep Caption\'s wording as "{its caption} ({its clicks})".\n'
            "    Whenever Tap is pressed:\n"
            "        Add 1 to its clicks.\n"
            "There is a panel called Board.\n"
            "Inside Board:\n"
            "    Keep an item row for each item in reverse order of rank:\n"
            "        item is the item.\n"
            "        caption is its title.\n"
            'There is an item called Low whose title is "Low" and whose rank is 1.\n'
            'There is an item called High whose title is "High" and whose rank is 10.\n'
            'There is a button called DropLow whose label is "Drop Low".\n'
            "Whenever DropLow is pressed:\n"
            "    Remove Low.\n"
        )
        world, _ = open_page(source)
        doc = page._state(world)["backend"].document
        board_body = doc.root.children[0].children[1]

        def texts():
            return [row.children[1].children[0].textContent for row in board_body.children]

        self.assertEqual(texts(), ["High (0)", "Low (0)"])
        board_body.children[0].children[1].children[1].fire("click")
        self.assertEqual(texts(), ["High (1)", "Low (0)"])

        def boost_low():
            world.named["low"].fields["rank"] = 20

        page._act(world, boost_low)
        self.assertEqual(texts(), ["Low (0)", "High (1)"])

        page.press(world, "DropLow")
        self.assertEqual(texts(), ["High (1)"])

    def test_declarative_and_imperative_styling_modes_layers_strip_clear_and_grid(self):
        source = (
            "Use the page library.\n"
            "A palette called Ink has:\n"
            '    Surface is "#ffffff".\n'
            '    Accent is "#2563eb".\n'
            "    In dark mode:\n"
            '        Surface is "#0b1220".\n'
            'A font called Display uses "Georgia", serif.\n'
            "Use the palette Ink.\n"
            "Use the font Display.\n"
            "A look called Primary has:\n"
            "    Background is accent.\n"
            "    Text color is white.\n"
            "    When hovered:\n"
            "        Opacity is 90%.\n"
            "    When chosen:\n"
            "        Background is surface.\n"
            "    In dark mode:\n"
            "        Text color is surface.\n"
            "    On a narrow screen:\n"
            "        Full width.\n"
            "A look called Highlight has:\n"
            "    Opacity is 75%.\n"
            "Use dark mode.\n"
            "There is a panel called GridBox.\n"
            "Arrange GridBox as a grid of 3 columns with a gap of 10 pixels.\n"
            "Inside GridBox:\n"
            '    There is a button called Go whose label is "Go".\n'
            "Dress Go as Primary.\n"
            "Layer Highlight onto Go.\n"
            "Style Go:\n"
            "    Opacity is 60%.\n"
            'There is a button called Reset whose label is "Reset".\n'
            "Whenever Reset is pressed:\n"
            "    Strip Highlight from Go.\n"
            "    Clear the look of Go.\n"
            "    Use light mode.\n"
            'There is a button called SysBtn whose label is "System".\n'
            "Whenever SysBtn is pressed:\n"
            "    Use system mode.\n"
        )
        world, _ = open_page(source)
        doc = page._state(world)["backend"].document
        css = page.generated_css(world)
        self.assertEqual(doc.theme, "dark")
        self.assertIn("--es-token-surface: #ffffff;", css)
        self.assertIn("--es-token-surface: #0b1220;", css)
        self.assertIn("Georgia, serif", css)
        self.assertIn(":hover", css)
        self.assertIn("@media (max-width: 760px)", css)
        go_node = page.element(world, "Go").node
        self.assertIn("look-primary", go_node.className)
        self.assertIn("layer-highlight", go_node.className)
        self.assertEqual(go_node.styles.get("opacity"), "0.6")
        grid_body = page.element(world, "GridBox").parts["body"]
        self.assertEqual(grid_body.styles.get("grid-template-columns"), "repeat(3, minmax(0, 1fr))")
        page.press(world, "Reset")
        self.assertEqual(doc.theme, "light")
        self.assertNotIn("layer-highlight", go_node.className)
        self.assertNotIn("look-primary", go_node.className)
        page.press(world, "SysBtn")
        self.assertEqual(doc.theme, "system")

    def test_compile_time_style_refusals_unsafe_url_and_keep_ownership(self):
        unknown_color = (
            "Use the page library.\n"
            "A look called Bad has:\n"
            "    Background is chartreuse mystery.\n"
        )
        assert_refused(self, unknown_color)

        unknown_font = (
            "Use the page library.\n"
            "Use the font MissingFont.\n"
        )
        assert_refused(self, unknown_font)

        unknown_look = (
            "Use the page library.\n"
            'There is a button called Go whose label is "Go".\n'
            "Dress Go as Nonexistent.\n"
        )
        assert_refused(self, unknown_look)

        dup_prop = (
            "Use the page library.\n"
            "A look called Dup has:\n"
            "    Opacity is 50%.\n"
            "    Opacity is 80%.\n"
        )
        assert_refused(self, dup_prop)

        keep_conflict = (
            "Use the page library.\n"
            "A look called Neat has:\n"
            "    Background is white.\n"
            'There is a button called Go whose label is "Go".\n'
            'Keep Go\'s look as "neat".\n'
            "Dress Go as Neat.\n"
        )
        assert_refused(self, keep_conflict, fragment="kept in step")

        world, _ = open_page(
            "Use the page library.\n"
            'There is a link called Evil whose wording is "Bad" and whose target is "javascript:alert(1)".\n'
            'There is a picture called BadPic whose source is "data:image/svg+xml,<svg onload=1>" and whose caption is "x".\n'
        )
        self.assertNotIn("href", page.element(world, "Evil").node.attributes)
        self.assertEqual(page.element(world, "BadPic").node.attributes.get("src", ""), "")

    def test_canvas_fill_paint_trace_shade_pen_row_named_and_legacy_shades(self):
        source = (
            "Use the page library.\n"
            "There is a canvas called Screen whose width is 10 and whose height is 8.\n"
            "Fill Screen from 0 by 0 with 10 over 8 as white.\n"
            "Paint Screen at 1 by 1 with light gray.\n"
            "Trace Screen from 2 by 2 to 5 at 2 with dark gray.\n"
            "Let verts be a list of 0, 0, 2, 0, 0 and 2.\n"
            "Shade Screen at 6 by 4 with verts as black.\n"
            "Move the pen to 1 by 5.\n"
            'Draw the row "0123" on Screen at 0 by 0.\n'
            "Move the pen to 0 by 0.\n"
            "Paint Screen at 0 by 0 with 2.\n"
            'Say "{the pixel of Screen at 0 by 0}".\n'
            'Say "{the pixel of Screen at 1 by 1}".\n'
            'Say "{the pixel of Screen at 4 by 2}".\n'
            'Say "{the pixel of Screen at 6 by 4}".\n'
            'Say "{the pixel of Screen at 4 by 5}".\n'
        )
        world, lines = open_page(source)
        self.assertEqual(lines[:5], ["2", "1", "2", "3", "3"])
        self.assertEqual(page.value_pixel(world, page.element(world, "Screen").thing, 1, 5), 0)
        self.assertEqual(page.value_pixel(world, page.element(world, "Screen").thing, 2, 5), 1)
        self.assertEqual(page.value_pixel(world, page.element(world, "Screen").thing, 3, 5), 2)

    def test_canvas_invalid_dimensions_and_out_of_bounds_errors(self):
        for w, h in ((0, 5), (5, 0), (1025, 4), (4, 1025), ("2.5", 4)):
            with self.subTest(w=w, h=h):
                src = (
                    "Use the page library.\n"
                    f"There is a canvas called Screen whose width is {w} and whose height is {h}.\n"
                )
                assert_runtime_error(self, src)

        world, _ = open_page(
            "Use the page library.\n"
            "There is a canvas called Screen whose width is 4 and whose height is 4.\n"
        )
        screen = page.element(world, "Screen").thing
        bad_ops = [
            lambda: page.verb_fill(world, screen, -1, 0, 2, 2, 1),
            lambda: page.verb_fill(world, screen, 3, 0, 2, 1, 1),
            lambda: page.verb_paint(world, screen, 4, 0, 1),
            lambda: page.verb_paint(world, screen, 0, 0, 9),
            lambda: page.verb_trace(world, screen, 0, 0, 4, 0, 1),
            lambda: page.verb_shade(world, screen, 0, 0, [0, 0, 5, 0, 0, 1], 2),
            lambda: page.verb_move_the_pen(world, Fraction(1, 2), 0),
        ]
        for idx, op in enumerate(bad_ops):
            with self.subTest(idx=idx):
                with self.assertRaises(EnglishError) as caught:
                    op()
                assert_error_is_clean(self, caught.exception, f"canvas error {idx}")
                self.assertTrue(caught.exception.recoverable)

    def test_remote_page_and_remote_canvas_patch_protocol(self):
        source = (
            "Use the page library.\n"
            'There is a canvas called Screen whose width is 3 and whose height is 2 and whose caption is "Demo".\n'
            'There is a button called Draw whose label is "Draw".\n'
            "Whenever Draw is pressed:\n"
            "    Paint Screen at 2 by 1 with black.\n"
        )
        sent = []
        world = asyncio.run(
            compile_source(source).run_async(
                out=lambda *_: None,
                on_world=lambda w: page.use_remote_page(w, sent.append),
            )
        )
        btn_id = page.element(world, "Draw").node.id
        page.remote_event(world, json.dumps({"event": "pressed", "id": btn_id}))
        last_ops = json.loads(sent[-1])
        frames = [op for op in last_ops if op[0] == "frame"]
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0][2], 3)
        self.assertEqual(frames[0][3], 2)
        self.assertEqual(base64.b64decode(frames[0][4]), bytes([0, 0, 0, 0, 0, 3]))

        rc_frames = []
        world2 = asyncio.run(
            compile_source(
                "Use the page library.\n"
                "There is a canvas called Screen whose width is 2 and whose height is 2.\n"
                "Fill Screen from 0 by 0 with 2 over 2 as dark gray.\n"
            ).run_async(
                out=lambda *_: None,
                on_world=lambda w: page.use_remote_canvas(w, lambda *f: rc_frames.append(f)),
            )
        )
        self.assertEqual(len(rc_frames), 1)
        self.assertEqual(rc_frames[0][-1], bytes([2, 2, 2, 2]))
        self.assertIsNotNone(world2)

    def test_remember_memory_and_momentary_adjectives(self):
        source = (
            "Use the page library.\n"
            'Let prev be the memory of "user" or else "guest".\n'
            'Say "prev:{prev}".\n'
            'Remember "ada" under "user".\n'
            'There is a button called Btn whose label is "Click".\n'
            'There is a field called Box whose wording is "".\n'
            'There is a card called Item whose wording is "Old".\n'
            'There is a keyboard called Keys whose keys are a list of "a".\n'
            'There is a note called Log whose wording is "".\n'
            "Whenever Btn becomes pressed:\n"
            '    Set Log\'s wording to "pressed".\n'
            "Whenever Box becomes changed:\n"
            '    Set Log\'s wording to "changed:{Box\'s wording}".\n'
            "Whenever Box becomes entered:\n"
            '    Set Log\'s wording to "entered:{Box\'s wording}".\n'
            "Whenever Item becomes reworded:\n"
            '    Set Log\'s wording to "reworded:{Item\'s wording}".\n'
            "Whenever Item becomes dismissed:\n"
            '    Set Log\'s wording to "dismissed".\n'
            "Whenever Keys is released:\n"
            '    Set Log\'s wording to "released:{Keys\'s key}".\n'
        )
        world, lines = open_page(source)
        self.assertEqual(lines[0], "prev:guest")
        self.assertEqual(page.STORE["user"], "ada")

        page.press(world, "Btn")
        self.assertEqual(page.element(world, "Log").node.textContent, "pressed")
        self.assertNotIn("pressed", page.element(world, "Btn").thing.marks)

        page.type_in(world, "Box", "hi")
        self.assertEqual(page.element(world, "Log").node.textContent, "changed:hi")
        self.assertNotIn("changed", page.element(world, "Box").thing.marks)

        page.type_in(world, "Box", "hi", enter=True)
        self.assertEqual(page.element(world, "Log").node.textContent, "entered:hi")
        self.assertNotIn("entered", page.element(world, "Box").thing.marks)

        page.reword(world, "Item", "New")
        self.assertEqual(page.element(world, "Log").node.textContent, "reworded:New")
        self.assertNotIn("reworded", page.element(world, "Item").thing.marks)

        page.dismiss(world, "Item")
        self.assertEqual(page.element(world, "Log").node.textContent, "dismissed")
        self.assertNotIn("dismissed", page.element(world, "Item").thing.marks)

        page.press_key(world, "Keys", "a")
        page.release_key(world, "Keys", "a")
        self.assertEqual(page.element(world, "Log").node.textContent, "released:a")
        self.assertNotIn("released", world.named["keys"].marks)

    def test_event_failure_rollback_leaves_dom_and_state_intact(self):
        source = (
            "Use the page library.\n"
            'There is a note called Status whose wording is "clean".\n'
            'There is a button called Crash whose label is "Crash".\n'
            "Whenever Crash becomes pressed:\n"
            '    Set Status\'s wording to "dirty".\n'
            '    Fail because "boom".\n'
        )
        world, lines = open_page(source)
        before = len(lines)
        page.press(world, "Crash")
        self.assertEqual(page.element(world, "Status").node.textContent, "clean")
        self.assertEqual(lines[before:], ["That could not be done: boom"])
        assert_no_banned_words(self, lines[-1], "event failure message")

    def test_debounced_cancellable_reaction_runs_only_final_value(self):
        source = (
            "Use the page library.\n"
            'There is a field called Query whose hint is "Search".\n'
            'There is a note called Out whose wording is "idle".\n'
            "Let count be 0.\n"
            "Whenever Query is changed, after 35 milliseconds of stillness, stopping any earlier run:\n"
            "    Wait for 15 milliseconds.\n"
            "    Add 1 to count.\n"
            '    Set Out\'s wording to "{Query\'s wording}#{count}".\n'
        )

        async def drive():
            world = await compile_source(source).run_async(out=lambda *_: None)
            q = world.named["query"]
            page.type_in(world, q, "x")
            await asyncio.sleep(0.01)
            page.type_in(world, q, "xy")
            await asyncio.sleep(0.01)
            page.type_in(world, q, "xyz")
            mid = world.named["out"].fields["wording"]
            await asyncio.sleep(0.16)
            end = world.named["out"].fields["wording"]
            return mid, end

        mid, end = asyncio.run(drive())
        self.assertEqual(mid, "idle")
        self.assertEqual(end, "xyz#1")

    def test_table_rows_words_vs_cells_mixing_refusal(self):
        good = (
            "Use the page library.\n"
            'There is a table called Roster whose title is "Crew".\n'
            "Inside Roster:\n"
            '    Let head be a new row whose words are a list of "Role", "Rank".\n'
            "    Now head is leading.\n"
            '    There is a new row whose words are a list of "Pilot", "1".\n'
        )
        world, _ = open_page(good)
        sk = page.sketch(world)
        self.assertIn("| Role | Rank |", sk)
        self.assertIn("| Pilot | 1 |", sk)

        mixed = (
            "Use the page library.\n"
            "There is a table called Roster.\n"
            "Inside Roster:\n"
            '    There is a row called Bad whose words are a list of "A".\n'
            "    Inside Bad:\n"
            '        There is a new cell whose wording is "B".\n'
        )
        assert_runtime_error(self, mixed)

    def test_controls_menu_slider_toggle_checkbox_and_keep_states(self):
        source = (
            "Use the page library.\n"
            'There is a field called Mail whose hint is "Email" and whose format is email.\n'
            'There is a checkbox called Agree whose label is "Agree".\n'
            'There is a toggle called Sound whose label is "Sound".\n'
            'There is a slider called Gain whose label is "Gain" and whose minimum is 0 and whose maximum is 100 and whose step is 10 and whose level is 20.\n'
            'There is a menu called Theme whose hint is "Theme".\n'
            "Inside Theme:\n"
            '    There is an option called Dawn whose wording is "Dawn".\n'
            '    There is an option called Dusk whose wording is "Dusk".\n'
            'There is a button called Submit whose label is "Submit".\n'
            "There is a note called Out.\n"
            "Keep Submit disabled when Agree is not checked.\n"
            'Keep Mail invalid when Mail\'s wording is "".\n'
            "Whenever Sound is changed:\n"
            '    Set Out\'s wording to "sound:{whether Sound is checked}".\n'
            "Whenever Gain is changed:\n"
            '    Set Out\'s wording to "gain:{Gain\'s level}".\n'
        )
        world, _ = open_page(source)
        self.assertTrue(page.element(world, "Submit").node.disabled)
        self.assertEqual(page.element(world, "Mail").node.attributes.get("aria-invalid"), "true")
        page.type_in(world, "Mail", "a@b.c")
        self.assertNotIn("aria-invalid", page.element(world, "Mail").node.attributes)
        page.toggle(world, "Agree", True)
        self.assertFalse(page.element(world, "Submit").node.disabled)
        page.toggle(world, "Sound", True)
        self.assertEqual(page.element(world, "Out").node.textContent, "sound:yes")
        page.slide(world, "Gain", 60)
        self.assertEqual(page.element(world, "Out").node.textContent, "gain:60")

    def test_dialog_expander_router_keyboard_and_browser_verbs(self):
        source = (
            "Use the page library.\n"
            "There is a router called Routes.\n"
            'There is a keyboard called Keys whose keys are a list of "Mod+k" and "Escape".\n'
            'There is a field called QueryBox whose hint is "Find".\n'
            'There is a dialog called Confirm whose title is "Sure?".\n'
            'There is an expander called DetailsBox whose summary is "More".\n'
            "There is a note called Trace.\n"
            "Whenever Routes is changed:\n"
            '    Set Trace\'s wording to "path:{Routes\'s path}".\n'
            "Whenever Keys is pressed:\n"
            '    If Keys\'s key is "Mod+k":\n'
            "        Focus QueryBox.\n"
            '        Set Trace\'s wording to "focused".\n'
            '    Otherwise if Keys\'s key is "Escape":\n'
            "        Close Confirm.\n"
            'Go to "/items".\n'
            "Open Confirm.\n"
            "Scroll to DetailsBox.\n"
            'Copy "copied text" to the clipboard.\n'
            'Download "k,v" as "out.csv".\n'
        )
        world, _ = open_page(source)
        doc = page._state(world)["backend"].document
        self.assertEqual(doc.route, "/items")
        self.assertTrue(page.element(world, "Confirm").node.open)
        self.assertEqual(doc.clipboard, "copied text")
        self.assertEqual(doc.downloads, [("out.csv", "k,v")])
        page.press_key(world, "Keys", "k", ctrl=True)
        self.assertEqual(page.element(world, "Trace").node.textContent, "focused")
        page.press_key(world, "Keys", "Escape")
        self.assertFalse(page.element(world, "Confirm").node.open)
        page.navigate(world, "/help")
        self.assertEqual(page.element(world, "Trace").node.textContent, "path:/help")

    def test_style_try_rollback_reverts_theme_look_layer_and_inline_styles(self):
        source = (
            "Use the page library.\n"
            "A palette called Base has:\n"
            '    Accent is "#2563eb".\n'
            "Use the palette Base.\n"
            "A look called BoldBtn has:\n"
            "    Background is accent.\n"
            'There is a button called Go whose label is "Go".\n'
            "Use light mode.\n"
            "Try:\n"
            "    Use dark mode.\n"
            "    Dress Go as BoldBtn.\n"
            "    Style Go:\n"
            "        Opacity is 30%.\n"
            '    Copy "never" to the clipboard.\n'
            '    Fail because "revert styles".\n'
            "If that fails:\n"
            '    Say "undone".\n'
        )
        world, lines = open_page(source)
        doc = page._state(world)["backend"].document
        self.assertEqual(lines[0], "undone")
        self.assertEqual(doc.theme, "light")
        self.assertEqual(doc.clipboard, "")
        self.assertNotIn("look-boldbtn", page.element(world, "Go").node.className)
        self.assertNotIn("opacity", page.element(world, "Go").node.styles)

    def test_canvas_draw_row_transparency_clipping_bad_char_and_pointer_coords(self):
        source = (
            "Use the page library.\n"
            "There is a canvas called Art whose width is 6 and whose height is 4.\n"
            'There is a note called Coords whose wording is "none".\n'
            "Fill Art from 0 by 0 with 6 over 4 as black.\n"
            'Draw the row "0 .1" on Art at 0 by 0.\n'
            'Draw the row "000" on Art at 10 by 0.\n'
            "Whenever Art is pressed:\n"
            '    Set Coords\'s wording to "{Art\'s pointer x},{Art\'s pointer y}".\n'
        )
        world, _ = open_page(source)
        art = page.element(world, "Art").thing
        self.assertEqual(
            [page.value_pixel(world, art, x, 0) for x in range(4)],
            [0, 3, 3, 1],
        )
        page.element(world, "Art").node.fire("click", clientX=4, clientY=2)
        self.assertEqual(page.element(world, "Coords").node.textContent, "4,2")
        with self.assertRaises(EnglishError) as caught:
            page.verb_draw_the_row(world, "?", art, 0, 0)
        assert_error_is_clean(self, caught.exception, "bad row char")


if __name__ == "__main__":
    unittest.main()
