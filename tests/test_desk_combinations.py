import asyncio
import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_file, compile_source
from englishscript.libraries import page


def run_output(source):
    out = []
    compile_source(source).run(out=out.append)
    return out


def panel_card_texts(world, panel_name):
    body = page.element(world, panel_name).parts["body"]
    return [
        node.children[1].textContent
        for node in body.children
        if "es-card" in node.className.split() and len(node.children) > 1
    ]


class DeskCombinationTests(unittest.TestCase):
    def test_consuming_role_after_another_role(self):
        source = '''
A ticket has a paid (number).
A ticket starts with a paid of 0.
A permit is a single-use record with:
  an amount (number).

To apply a ticket with a slip (consuming permit):
  Add the slip's amount to the ticket's paid.

There is a ticket called Case One.
Let P be a permit whose amount is 45.
Apply Case One with P.
Say Case One's paid.
'''
        self.assertEqual(run_output(source), ["45"])

    def test_single_use_record_from_structured_chapter(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "permits.english").write_text(
                '''Use structured English.

A permit is a single-use record with:
  an amount (number).
  a signer (text).
''',
                encoding="utf-8",
            )
            main_path = root / "main.english"
            main_path.write_text(
                '''Use structured English.
Use the permits chapter.

To spend a slip (consuming permit):
  Say "{the slip's signer} {the slip's amount}".

Let P be a permit whose amount is 12 and whose signer is "Tom".
Spend P.
''',
                encoding="utf-8",
            )
            out = []
            compile_file(str(main_path)).run(out=out.append)
            self.assertEqual(out, ["Tom 12"])

    def test_reading_and_storing_property_of_single_use_record(self):
        source = '''
A permit is a single-use record with:
  an amount (number).
  a signer (text).

To record a slip (consuming permit):
  Let the sum be the slip's amount.
  Let the who be the slip's signer.
  Say "{the who}: {the sum}".

Let P be a permit whose amount is 64 and whose signer is "Mara".
Record P.
'''
        self.assertEqual(run_output(source), ["Mara: 64"])

    def test_private_property_kind_allows_identity_nothing_adjective_and_public_order_loop(self):
        source = '''
A client has a title (text), a rank (number) and a private card (text).
A client can be active.

There is a client called Ada whose title is "Ada" and whose rank is 2 and whose card is "4000 0101".
There is a client called Bo whose title is "Bo" and whose rank is 1 and whose card is "4000 0202".
Now Ada is active.

To check a client:
  If the client's rank is 0:
    Fail because "zero rank".
  Say the client's title.

Let chosen (client, if any) be nothing.
If chosen is nothing:
  Set chosen to Ada.
If chosen is Ada:
  Say "same".
If chosen is not nothing and chosen is active:
  Say "active".
For each client in order of rank:
  Check the client.
'''
        self.assertEqual(run_output(source), ["same", "active", "Bo", "Ada"])

    def test_private_property_filtered_loop_to_failing_verb_is_refused(self):
        source = '''
A client has a title (text), a rank (number) and a private card (text).
There is a client called Ada whose title is "Ada" and whose rank is 2 and whose card is "4000 0101".

To check a client:
  If the client's rank is 0:
    Fail because "zero rank".

For each client whose card is "4000 0101":
  Check the client.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        self.assertIn("private", ctx.exception.message.lower())

    def test_private_property_ordered_loop_to_failing_verb_is_refused(self):
        source = '''
A client has a title (text), a rank (number) and a private card (text).
There is a client called Ada whose title is "Ada" and whose rank is 2 and whose card is "4000 0101".

To check a client:
  If the client's rank is 0:
    Fail because "zero rank".

For each client in order of card:
  Check the client.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        self.assertIn("private", ctx.exception.message.lower())

    def test_according_to_named_things_and_disagree_about_whether(self):
        source = '''
A courier has a title (text).
A client has a title (text).
A purchase has a title (text).
A purchase can be delivered.

There is a courier called Swift Post whose title is "Swift Post".
There is a client called Bo whose title is "Bo".
There is a purchase called Side Table whose title is "Side Table".

According to Swift Post, Side Table is delivered.
According to Bo, Side Table is not delivered.
If Bo and Swift Post disagree about whether Side Table is delivered:
  Say "disagree".
'''
        self.assertEqual(run_output(source), ["disagree"])

    def test_panel_kind_permanent_lifecycle_property_and_caption(self):
        source = '''
Use the page library.

A stage is one of ready or done.
A stage begins as ready.
A stage may move from ready to done.

A lane is a kind of panel.
A lane has a permanent stage (stage) and a caption (text).
Inside each lane:
  There is a note called Title Line.
  Keep Title Line's wording as "{its caption} ({its stage})".

There is a lane called Ready Lane whose stage is ready and whose caption is "Ready".
'''
        world = compile_source(source).run(out=lambda *_: None)
        self.assertEqual(page.element(world, "Ready Lane's Title Line").node.textContent, "Ready (ready)")

    def test_keep_card_in_order_of_optional_property_missing_last(self):
        source = '''
Use the page library.

An item has a title (text) and a due (number, if any).
There is an item called First whose title is "First".
There is an item called Second whose title is "Second" and whose due is 30.
There is an item called Third whose title is "Third" and whose due is 10.

There is a panel called Box.
Inside Box:
  Keep a card for each item in order of due:
    wording is the item's title.
'''
        world = compile_source(source).run(out=lambda *_: None)
        self.assertEqual(panel_card_texts(world, "Box"), ["Third", "Second", "First"])

    def test_keep_card_in_order_of_two_properties(self):
        source = '''
Use the page library.

An item has a title (text), a group (number) and a rank (number, if any).
There is an item called First whose title is "First" and whose group is 2.
There is an item called Second whose title is "Second" and whose group is 1 and whose rank is 10.
There is an item called Third whose title is "Third" and whose group is 1 and whose rank is 5.
There is an item called Fourth whose title is "Fourth" and whose group is 2 and whose rank is 5.

There is a panel called Box.
Inside Box:
  Keep a card for each item in order of group ascending then rank ascending:
    wording is the item's title.
'''
        world = compile_source(source).run(out=lambda *_: None)
        self.assertEqual(panel_card_texts(world, "Box"), ["Third", "Second", "Fourth", "First"])

    def test_failed_step_inside_waiting_try_in_page_reaction_leaves_name_free(self):
        source = '''
Use the page library.

Let the count be 0.
Let the k be 1.
Let the ready flag be 0.

To maybe bump:
  Add 1 to the count.
  If the ready flag is 0:
    Fail because "not ready".

To check later:
  Ask the model "Say ok." and let the ans (text) be the reply.

There is a button called Go whose label is "Go".
There is a button called Back whose label is "Back".
There is a note called Out.
There is a toggle called Ticker whose label is "Tick".

Whenever Ticker becomes checked:
  Meanwhile:
    Every 10 seconds until Ticker is not checked:
      Set Out's wording to Out's wording.

Whenever Go is pressed:
  Try:
    Do as a step called "a{k}":
      Maybe bump.
    If the ready flag is 2:
      Check later.
    Set Out's wording to "ok {count}".
  If that fails:
    Set Out's wording to "failed {count}".

Whenever Back is pressed:
  Undo the step called "a{k}".
  Set Out's wording to "undone {count}".

Now Ticker is checked.
'''
        program = compile_source(source)

        async def scenario():
            world = await program.run_async(out=lambda *_: None)
            try:
                page.press(world, "Go")
                for _ in range(100):
                    if page.element(world, "Out").node.textContent == "failed 0":
                        break
                    await asyncio.sleep(0.01)
                first = page.element(world, "Out").node.textContent
                world.globals.vars["ready flag"] = 1
                page.press(world, "Go")
                for _ in range(100):
                    if page.element(world, "Out").node.textContent == "ok 1":
                        break
                    await asyncio.sleep(0.01)
                second = page.element(world, "Out").node.textContent
                page.press(world, "Back")
                for _ in range(100):
                    if page.element(world, "Out").node.textContent == "undone 0":
                        break
                    await asyncio.sleep(0.01)
                third = page.element(world, "Out").node.textContent
                return first, second, third
            finally:
                page.toggle(world, "Ticker", False)
                if world.strands is not None:
                    world.strands.close()

        self.assertEqual(asyncio.run(scenario()), ("failed 0", "ok 1", "undone 0"))


if __name__ == "__main__":
    unittest.main()
