import asyncio
import sys
import tempfile
import types
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source, run_source
from englishscript.app_builder import build_app_html
from englishscript.libraries import page, web


def run(source, **kwargs):
    out = []
    run_source(source, out=out.append, **kwargs)
    return out


class MapsAndSets(unittest.TestCase):
    def test_map_operations_and_try_rollback(self):
        source = """
Let the scores be an empty map from text to number.
Set the entry for "Alice" in the scores to 10.
Set the entry for "Bob" in the scores to 25.
Say the number of entries in the scores.
Say the entry for "Alice" in the scores or else 0.
Say the entry for "Cara" in the scores or else 99.
If "Bob" is in the scores:
    Say "has bob".
If "Cara" is not in the scores:
    Say "no cara".
Say the keys of the scores joined with ", ".
For each v in the values of the scores:
    Say v.
Try:
    Set the entry for "Alice" in the scores to 999.
    Remove the entry for "Bob" from the scores.
    Fail because "abort".
If that fails:
    Say "rolled back".
Say the entry for "Alice" in the scores or else 0.
Say the number of entries in the scores.
Remove the entry for "Alice" from the scores.
Say the number of entries in the scores.
"""
        self.assertEqual(
            run(source),
            ["2", "10", "99", "has bob", "no cara", "Alice, Bob", "10", "25", "rolled back", "10", "2", "1"],
        )

    def test_map_and_set_prune_removed_things(self):
        source = """
A tag has a label (text).
A board has a seen (set of tags) and a weights (map from tag to number).
There is a tag called Red whose label is "red".
There is a tag called Blue whose label is "blue".
There is a board called Main.
Add Red to Main's seen.
Add Blue to Main's seen.
Set the entry for Red in Main's weights to 5.
Set the entry for Blue in Main's weights to 7.
Remove Red.
Say the number of items in Main's seen.
Say the number of entries in Main's weights.
"""
        self.assertEqual(run(source), ["1", "1"])

    def test_set_operations_iteration_and_rollback(self):
        source = """
Let the tags be a set of "a", "b", and "a".
Add "c" to the tags.
Add "b" to the tags.
Say the number of items in the tags.
If "c" is in the tags:
    Say "has c".
For each tag in the tags:
    Say the tag.
Try:
    Remove "a" from the tags.
    Fail because "undo".
If that fails:
    Say "undone".
Say the number of items in the tags.
Remove "b" from the tags.
Say the number of items in the tags.
"""
        self.assertEqual(run(source), ["3", "has c", "a", "b", "c", "undone", "3", "2"])

    def test_map_key_and_value_type_checks(self):
        with self.assertRaises(EnglishError):
            compile_source('Let m be an empty map from text to number.\nSet the entry for 5 in m to 1.')
        with self.assertRaises(EnglishError):
            compile_source('Let m be an empty map from text to number.\nSet the entry for "a" in m to "bad".')
        with self.assertRaises(EnglishError):
            compile_source('Let m be an empty map from text to number.\nLet x (number) be the entry for "a" in m.')


class TryEitherWayAndTernary(unittest.TestCase):
    def test_try_either_way_without_catch_normal_and_error(self):
        source = """
Let log (list of text) be an empty list of text.
Try:
    Add "work" to log.
Either way:
    Add "cleanup" to log.
Say log joined with ", ".
"""
        self.assertEqual(run(source), ["work, cleanup"])

        failing = """
Try:
    Try:
        Fail because "boom".
    Either way:
        Say "cleaned".
If that fails:
    Say "caught: {the problem}".
"""
        self.assertEqual(run(failing), ["cleaned", "caught: boom"])

    def test_inline_conditional_short_circuits_and_refuses_unbracketed_nesting(self):
        source = """
Let n be 0.
Let label be "zero" if n is 0, otherwise "nonzero".
Say label.
Let safe be 0 if n is 0, otherwise 10 divided by n.
Say safe.
Let nested be ("a" if n is 0, otherwise "b") if n is at least 0, otherwise "c".
Say nested.
"""
        self.assertEqual(run(source), ["zero", "0", "a"])
        with self.assertRaises(EnglishError):
            compile_source('Let x be 1 if 1 is 1, otherwise 2 if 2 is 2, otherwise 3.')


class TaggedUnions(unittest.TestCase):
    def test_tagged_union_construction_and_narrowing(self):
        source = """
A loadstate is one of:
    idle.
    loading.
    ready with a count (number) and a summary (text).
    failed with a reason (text).

To describe a current (loadstate):
    Depending on the current:
        For idle:
            Say "Idle".
        For loading:
            Say "Loading".
        For ready:
            Say "Ready ({the current's count}): {the current's summary}".
        For failed:
            Say "Failed: {the current's reason}".

Let s (loadstate) be ready whose count is 3 and whose summary is "All clear".
Describe s.
Set s to failed whose reason is "Timeout".
If s is failed:
    Say "If-narrowed: {s's reason}".
"""
        self.assertEqual(run(source), ["Ready (3): All clear", "If-narrowed: Timeout"])

    def test_tagged_union_refuses_unnarrowed_access_and_missing_payload(self):
        with self.assertRaises(EnglishError):
            compile_source(
                'A loadstate is one of:\n'
                '    idle.\n'
                '    ready with a count (number).\n'
                'Let s (loadstate) be idle.\n'
                'Say s\'s count.\n'
            )
        with self.assertRaises(EnglishError):
            compile_source(
                'A loadstate is one of:\n'
                '    idle.\n'
                '    ready with a count (number).\n'
                'Let s (loadstate) be ready.\n'
            )


class QualifiedChapterAliases(unittest.TestCase):
    def test_two_aliased_chapters_with_identical_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "alpha.english").write_text(
                "Let total be 10.\n"
                "To bump by an amount (number):\n"
                "    Add the amount to total.\n",
                encoding="utf-8",
            )
            (root / "beta.english").write_text(
                "Let total be 200.\n"
                "To bump by an amount (number):\n"
                "    Add the amount to total.\n",
                encoding="utf-8",
            )
            main_src = (
                "Use the alpha chapter as Alpha.\n"
                "Use the beta chapter as Beta.\n"
                "In Alpha, bump by 3.\n"
                "In Beta, bump by 30.\n"
                'Say "A={Alpha\'s total}, B={Beta\'s total}".\n'
            )
            out = []
            prog = compile_source(main_src, folder=root, name="main.english")
            prog.run(out=out.append)
            self.assertEqual(out, ["A=13, B=230"])


class DatesCollectionsMathJson(unittest.TestCase):
    def test_dates(self):
        source = """
Let d1 be the date "2026-03-01".
Let d2 be 10 days after d1.
Let d3 be 1 day before d1.
Say "{d1} | {d2} | {d3}".
Say "{the year of d1}-{the month of d1}-{the day of d1} ({the weekday of d1})".
Say the days from d1 to d2.
If d1 comes before d2:
    Say "before".
If d2 comes after d1:
    Say "after".
Let parsed be "2026-12-25" as a date.
Say parsed.
"""
        self.assertEqual(
            run(source),
            ["2026-03-01 | 2026-03-11 | 2026-02-28", "2,026-3-1 (Sunday)", "10", "before", "after", "2026-12-25"],
        )
        with self.assertRaises(EnglishError):
            compile_source('Let bad be the date "2026-02-30".')

    def test_collections_math_and_json(self):
        source = """
Let nums be a list of 9, 2, 5, 2, and 7.
Say the smallest of nums.
Say the largest of nums.
Say the average of nums.
Say the number of items in (the unique items of nums).
Say item 1 of (nums in order).
Say item 1 of (nums in reverse order).
Say 15 clamped between 0 and 10.
Say -3 clamped between 0 and 10.
Say 4 clamped between 0 and 10.
A card has a label (text) and a rank (number).
There is a card called C1 whose label is "One" and whose rank is 3.
There is a card called C2 whose label is "Two" and whose rank is 1.
Let deck be a list of C1 and C2.
Say (the label of each card in (deck in order of rank)) joined with ", ".
Let raw be a list of 1, 2, and 3.
Let payload be the json of raw.
Say payload.
Let back be payload from json as (list of numbers).
If back is not nothing:
    Say item 3 of back.
"""
        self.assertEqual(
            run(source),
            [
                "2",
                "9",
                "5",
                "4",
                "2",
                "9",
                "10",
                "0",
                "4",
                "Two, One",
                "[1, 2, 3]",
                "3",
            ],
        )
        with self.assertRaises(EnglishError):
            compile_source('A thingy has a label (text).\nLet x be "{}" from json as thingies.')


class AsyncReactionsAndBrowserFetch(unittest.TestCase):
    def test_debounced_stopping_reaction_and_milliseconds(self):
        source = """
Use the page library.

There is a field called Query whose hint is "Filter".
There is a note called Status whose wording is "idle".
Let runs be 0.

Whenever Query is changed, after 40 milliseconds of stillness, stopping any earlier run:
    Wait for 20 milliseconds.
    Add 1 to runs.
    Set Status's wording to "done {Query's wording} (#{runs})".
"""

        async def scenario():
            prog = compile_source(source)
            world = await prog.run_async(out=lambda *_: None)
            q = world.named["query"]
            page.type_in(world, q, "a")
            await asyncio.sleep(0.01)
            page.type_in(world, q, "ab")
            await asyncio.sleep(0.01)
            page.type_in(world, q, "abc")
            mid = world.named["status"].fields["wording"]
            await asyncio.sleep(0.18)
            final = world.named["status"].fields["wording"]
            return mid, final

        mid, final = asyncio.run(scenario())
        self.assertEqual(mid, "idle")
        self.assertEqual(final, "done abc (#1)")

    def test_browser_fetch_handler_contract(self):
        class FakeResponse:
            def __init__(self, status, body, headers=None):
                self.status = status
                self._body = body
                self.headers = headers or {"content-type": "application/json"}

            async def bytes(self):
                return self._body.encode("utf-8")

        calls = []

        async def fake_pyfetch(url, **kwargs):
            calls.append((url, kwargs))
            if "missing" in url:
                return FakeResponse(404, "not found")
            if "error" in url:
                return FakeResponse(500, "boom")
            return FakeResponse(200, '{"ok": true}')

        fake_http = types.ModuleType("pyodide.http")
        fake_http.pyfetch = fake_pyfetch
        fake_pkg = types.ModuleType("pyodide")
        fake_pkg.http = fake_http
        old_pkg = sys.modules.get("pyodide")
        old_http = sys.modules.get("pyodide.http")
        sys.modules["pyodide"] = fake_pkg
        sys.modules["pyodide.http"] = fake_http
        try:
            handler = web.make_browser_handler(allow_hosts={"api.example.com"})
            status, ctype, body = asyncio.run(handler("GET", "https://api.example.com/items", None, {}, 5.0))
            self.assertEqual(status, 200)
            self.assertIn("json", ctype)
            self.assertEqual(body, b'{"ok": true}')
            with self.assertRaises(EnglishError) as missing_err:
                asyncio.run(handler("GET", "https://api.example.com/missing", None, {}, 5.0))
            self.assertEqual(missing_err.exception.problem, "missing page")
            with self.assertRaises(EnglishError) as blocked_err:
                asyncio.run(handler("GET", "https://evil.example.org/data", None, {}, 5.0))
            self.assertEqual(blocked_err.exception.problem, "web problem")
        finally:
            if old_pkg is None:
                sys.modules.pop("pyodide", None)
            else:
                sys.modules["pyodide"] = old_pkg
            if old_http is None:
                sys.modules.pop("pyodide.http", None)
            else:
                sys.modules["pyodide.http"] = old_http

    def test_build_app_html_wires_run_async_and_browser_fetch(self):
        src = (
            'Use the page library.\n'
            'There is a note called Clock whose wording is "0".\n'
            'Let ticks be 0.\n'
            'Meanwhile:\n'
            '    Every 1 second until ticks is 5:\n'
            '        Add 1 to ticks.\n'
            '        Set Clock\'s wording to "{ticks}".\n'
        )
        html = build_app_html(src)
        self.assertIn("run_async", html)
        self.assertIn("make_browser_handler", html)


class ComponentsAndKeyedLists(unittest.TestCase):
    def test_component_isolation_keyed_list_reorder_and_cascade_cleanup(self):
        source = """
Use the page library.

A task has a title (text) and a priority (number).
A task can be done.
A task is open when it is not done.

A taskrow is a kind of panel.
A taskrow has a task (task), a caption (text), and a count (number).
A taskrow starts with a count of 0.

Inside each taskrow:
    There is a note called Display whose wording is its caption.
    There is a panel called Controls.
    Inside Controls:
        There is a button called Ping whose label is "Ping (0)".
        There is a button called Drop whose label is "Drop".
    Keep Display's wording as "{its caption} [{its count}]".
    Keep Ping's label as "Ping ({its count})".
    Whenever Ping is pressed:
        Add 1 to its count.
    Whenever Drop is pressed:
        Remove its task.

There is a panel called Board.
Inside Board:
    Keep a taskrow for each open task in order of priority:
        task is the task.
        caption is its title.

There is a task called Beta whose title is "Beta" and whose priority is 2.
There is a task called Alpha whose title is "Alpha" and whose priority is 1.
"""
        prog = compile_source(source)
        world = prog.run(out=lambda *_: None)
        doc = page._state(world)["backend"].document
        board_body = doc.root.children[0].children[1]

        def row_labels():
            return [r.children[1].children[0].textContent for r in board_body.children]

        self.assertEqual(row_labels(), ["Alpha [0]", "Beta [0]"])

        alpha_row_body = board_body.children[0].children[1]
        alpha_row_body.children[1].children[1].children[0].fire("click")
        self.assertEqual(row_labels(), ["Alpha [1]", "Beta [0]"])

        alpha = world.named["alpha"]

        def update_alpha():
            alpha.fields["title"] = "Alpha Updated"
            alpha.fields["priority"] = 5

        page._act(world, update_alpha)
        self.assertEqual(row_labels(), ["Beta [0]", "Alpha Updated [1]"])

        alpha_row_body_2 = board_body.children[1].children[1]
        alpha_row_body_2.children[1].children[1].children[1].fire("click")
        self.assertEqual(row_labels(), ["Beta [0]"])
        self.assertEqual([t.name for t in world.things.get("task", ())], ["Beta"])
        self.assertEqual(len(world.things.get("taskrow", ())), 1)
        self.assertEqual(len(world.keepers), 3)
        self.assertEqual(len(world.reactions), 2)

    def test_keep_list_with_value_list_and_try_rollback(self):
        source = """
Use the page library.

Let tags be a list of "go", "js".
There is a panel called Shelf.
Inside Shelf:
    Keep a note for each tag in tags:
        wording is the tag.
Try:
    Add "rust" to tags.
    Fail because "revert".
If that fails:
    Say "reverted".
"""
        out = []
        prog = compile_source(source)
        world = prog.run(out=out.append)
        doc = page._state(world)["backend"].document
        shelf_body = doc.root.children[0].children[1]
        self.assertEqual([n.textContent for n in shelf_body.children], ["go", "js"])
        self.assertEqual(out[0], "reverted")

    def test_pointer_coordinates_on_canvas(self):
        source = """
Use the page library.

There is a canvas called Art whose width is 20 and whose height is 10.
There is a note called Out whose wording is "none".
Whenever Art is pressed:
    Set Out's wording to "{Art's pointer x},{Art's pointer y}".
"""
        prog = compile_source(source)
        world = prog.run(out=lambda *_: None)
        art = world.named["art"]
        node = page._state(world)["bound"][art.serial].node
        node.fire("click", clientX=12, clientY=7)
        self.assertEqual(world.named["out"].fields["wording"], "12,7")


class Round2CriticRegressions(unittest.TestCase):
    def test_p0_1_union_narrowing_invalidated_on_reassignment(self):
        with self.assertRaises(EnglishError):
            compile_source(
                "A state is one of:\n"
                "    idle.\n"
                "    ready with a count (number).\n"
                "Let s (state) be ready whose count is 1.\n"
                "If s is ready:\n"
                "    Set s to idle.\n"
                "    Say s's count.\n"
            )

    def test_p0_2_all_optional_payload_variant_is_tagged_value(self):
        source = """
A resp is one of:
    empty.
    ok with a note (text, if any).
Let r (resp) be ok.
If r is ok:
    Say r's note or else "none".
"""
        self.assertEqual(run(source), ["none"])

    def test_p0_3_tagged_union_in_one_of_as_number_and_refuse_next_choice(self):
        source = """
A state is one of:
    idle.
    ready with a count (number).
    failed with a reason (text).
Let s (state) be ready whose count is 4.
If s is one of ready or failed:
    Say "matched".
Say (s as a number) + 10.
"""
        self.assertEqual(run(source), ["matched", "12"])
        with self.assertRaises(EnglishError):
            compile_source(
                "A state is one of:\n"
                "    idle.\n"
                "    ready with a count (number).\n"
                "Let s (state) be idle.\n"
                "Say the next choice after s.\n"
            )

    def test_p0_4_and_p1_14_aliased_workouts_things_kinds_and_mixed_imports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "alpha.english").write_text(
                "A box has a size (number).\n"
                "There is a box called Crate whose size is 42.\n"
                "To work out the double (number) of a value (number):\n"
                "    The answer is the value * 2.\n",
                encoding="utf-8",
            )
            (root / "beta.english").write_text(
                "A box has a size (number).\n"
                "There is a box called Crate whose size is 99.\n",
                encoding="utf-8",
            )
            (root / "shared.english").write_text("Let total be 7.\n", encoding="utf-8")
            (root / "helper.english").write_text("Use the shared chapter.\n", encoding="utf-8")
            main_src = (
                "Use the alpha chapter as Alpha.\n"
                "Use the beta chapter as Beta.\n"
                "Use the helper chapter.\n"
                "Use the shared chapter as Shared.\n"
                "Let total be 100.\n"
                "Let x be 5.\n"
                "Let b (Beta's box) be Beta's Crate.\n"
                'Say "{Alpha\'s Crate\'s size} | {b\'s size} | {Alpha\'s double of x} | {total} | {Shared\'s total}".\n'
            )
            out = []
            prog = compile_source(main_src, folder=root, name="main.english")
            prog.run(out=out.append)
            self.assertEqual(out, ["42 | 99 | 10 | 100 | 7"])

    def test_p0_5_and_6_keep_list_inside_component_and_order_by_name(self):
        source = """
Use the page library.

A tag has a label (text).
A cardbox is a kind of panel.
A cardbox has a tags (list of text).

Inside each cardbox:
    There is a panel called Chips.
    Inside Chips:
        Keep a badge for each chip in its tags:
            wording is chip.

There is a cardbox called Box whose tags is a list of "go" and "js".

There is a panel called Roster.
Inside Roster:
    Keep a note for each tag in order of name:
        wording is tag's label.
There is a tag called Zebra whose label is "Z".
There is a tag called Apple whose label is "A".
"""
        prog = compile_source(source)
        world = prog.run(out=lambda *_: None)
        doc = page._state(world)["backend"].document
        chips_body = doc.root.children[0].children[1].children[0].children[1]
        self.assertEqual([n.textContent for n in chips_body.children], ["go", "js"])
        roster_body = doc.root.children[1].children[1]
        self.assertEqual([n.textContent for n in roster_body.children], ["A", "Z"])

    def test_p0_7_and_p2_15_sets_and_lists_of_choices_and_dates(self):
        source = """
A mood is one of calm or wild.
Let m be calm.
Let ms be a set of m and wild.
Say the number of items in ms.
Let d1 be the date "2026-01-01".
Let d2 be the date "2026-01-02".
Let ds be a list of d1 and d2.
Say the number of items in ds.
"""
        self.assertEqual(run(source), ["2", "2"])
        with self.assertRaises(EnglishError):
            compile_source(
                "A bag is one of:\n"
                "    empty.\n"
                "    full with a items (list of numbers).\n"
                "Let b be an empty set of bags.\n"
            )

    def test_p0_8_table_row_press_fires_once(self):
        source = """
Use the page library.

There is a table called Grid.
Inside Grid:
    There is a row called RowOne whose words are a list of "A".
Let clicks be 0.
Whenever RowOne is pressed:
    Add 1 to clicks.
"""
        prog = compile_source(source)
        world = prog.run(out=lambda *_: None)
        row = world.named["rowone"]
        node = page._state(world)["bound"][row.serial].node
        node.fire("click")
        self.assertEqual(world.globals.get("clicks"), 1)

    def test_p0_9_clamp_dates_and_json_nan_and_cycles(self):
        with self.assertRaises(EnglishError) as err:
            run('Let d be the date "2026-03-01".\nSay d clamped between the date "2026-05-01" and the date "2026-01-01".')
        self.assertIn("2026-05-01", str(err.exception))
        self.assertEqual(run('Let n be "NaN" from json as a number.\nSay n or else 0.'), ["0"])
        self.assertEqual(run('Let inf be "Infinity" from json as a number.\nSay inf or else 0.'), ["0"])
        with self.assertRaises(EnglishError) as cyc:
            run(
                "A node has a next (node, if any).\n"
                "There is a node called Alpha.\n"
                "Set Alpha's next to Alpha.\n"
                "Say the json of Alpha.\n"
            )
        self.assertIn("points back to itself", str(cyc.exception))

    def test_p1_10_and_11_async_errors_surfaced_debounce_preserves_running_and_multi_trigger_stop(self):
        err_src = """
Use the page library.
There is a button called Boom whose label is "Boom".
Whenever Boom is pressed, stopping any earlier run:
    Wait for 10 milliseconds.
    Fail because "kaboom".
"""

        async def run_err():
            out = []
            prog = compile_source(err_src)
            world = await prog.run_async(out=out.append)
            btn = world.named["boom"]
            page._state(world)["bound"][btn.serial].node.fire("click")
            await asyncio.sleep(0.08)
            return out, list(page._state(world)["problems"])

        out, problems = asyncio.run(run_err())
        self.assertTrue(any("kaboom" in p for p in problems))
        self.assertTrue(any("kaboom" in line for line in out))

        still_src = """
Use the page library.
There is a field called Q whose hint is "Q".
Let finished be 0.
Whenever Q is changed, after 20 milliseconds of stillness:
    Wait for 40 milliseconds.
    Add 1 to finished.
"""

        async def run_still():
            prog = compile_source(still_src)
            world = await prog.run_async(out=lambda *_: None)
            q = world.named["q"]
            page.type_in(world, q, "a")
            await asyncio.sleep(0.035)
            page.type_in(world, q, "ab")
            await asyncio.sleep(0.14)
            return world.globals.get("finished")

        self.assertEqual(asyncio.run(run_still()), 2)

        multi_src = """
Use the page library.
There is a button called First whose label is "First".
There is a button called Second whose label is "Second".
Let done be 0.
Whenever First is pressed or Second is pressed, stopping any earlier run:
    Wait for 40 milliseconds.
    Add 1 to done.
"""

        async def run_multi():
            prog = compile_source(multi_src)
            world = await prog.run_async(out=lambda *_: None)
            page._state(world)["bound"][world.named["first"].serial].node.fire("click")
            await asyncio.sleep(0.01)
            page._state(world)["bound"][world.named["second"].serial].node.fire("click")
            await asyncio.sleep(0.12)
            return world.globals.get("done")

        self.assertEqual(asyncio.run(run_multi()), 1)

    def test_p1_13_keep_list_cleanup_on_holder_remove_and_fires_whenever(self):
        source = """
Use the page library.
A task has a title (text).
A rowitem is a kind of note.
A rowitem is urgent when its wording is "FIRE".
Let fired be 0.
Whenever a rowitem becomes urgent:
    Add 1 to fired.

There is a panel called Board.
Inside Board:
    Keep a rowitem for each task:
        wording is its title.

There is a task called T1 whose title is "ok".
Set T1's title to "FIRE".
Remove Board and everything inside it.
"""
        prog = compile_source(source)
        world = prog.run(out=lambda *_: None)
        self.assertEqual(world.globals.get("fired"), 1)
        self.assertEqual(len(world.keepers), 0)
        self.assertEqual(len(world.kept_lists), 0)
        self.assertEqual(len(world.kept_owners), 0)

    def test_p2_16_18_19_fmt_subkind_map_keys_and_set_ordering(self):
        source = """
A pet has a tag (text).
A dog is a kind of pet.
There is a dog called Rex whose tag is "R".
Let m be an empty map from pet to number.
Set the entry for Rex in m to 3.
Say the entry for Rex in m or else 0.
Let tags be a set of "z", "a", and "m".
Say (tags in order) joined with ",".
A box is one of:
    empty.
    pack with a flag (yes or no) and a amount (number).
Let b (box) be pack whose flag is yes and whose amount is 1500.
Say b.
"""
        self.assertEqual(run(source), ["3", "a,m,z", "pack (flag is yes, amount is 1,500)"])

    def test_round3_json_number_map_key_roundtrip_and_mixed_aliased_thing_slot(self):
        source = """
Let m be an empty map from number to text.
Set the entry for 1000 in m to "grand".
Let jm be the json of m.
Say jm.
Let m2 be jm from json as (map from number to text).
If m2 is not nothing:
    Say the entry for 1000 in m2 or else "missing".
"""
        self.assertEqual(run(source), ['{"1000": "grand"}', "grand"])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "shared.english").write_text(
                "A box has a size (number).\n"
                "There is a box called Crate whose size is 7.\n",
                encoding="utf-8",
            )
            (root / "helper.english").write_text("Use the shared chapter.\n", encoding="utf-8")
            main_src = (
                "Use the helper chapter.\n"
                "Use the shared chapter as S.\n"
                "A bin has a color (text).\n"
                'There is a bin called Crate whose color is "red".\n'
                'Say "{S\'s Crate\'s size} | {Crate\'s color}".\n'
            )
            out = []
            prog = compile_source(main_src, folder=root, name="main.english")
            prog.run(out=out.append)
            self.assertEqual(out, ["7 | red"])


if __name__ == "__main__":
    unittest.main()
