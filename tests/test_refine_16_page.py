import json
import unittest

from englishscript import EnglishError, compile_source
from englishscript.libraries import page


class Change16PageFeatures(unittest.TestCase):
    def test_starting_values_for_page_elements(self):
        world = compile_source('''Use the page library.
There is a heading called Title.
There is a note called Notice.
There is a field called Entry whose hint is "Type here".
There is a gauge called Progress.
There is a code called Listing.
''').run(lambda *_: None)
        self.assertEqual(world.named["title"].fields["wording"], "")
        self.assertEqual(world.named["notice"].fields["wording"], "")
        self.assertEqual(world.named["entry"].fields["wording"], "")
        self.assertEqual(world.named["progress"].fields["level"], 0)
        self.assertEqual(world.named["progress"].fields["limit"], 1)
        self.assertEqual(world.named["listing"].fields["wording"], "")

    def test_filter_subkind_of_button_and_counter_subkind_of_panel(self):
        output = []
        world = compile_source('''Use the page library.
A view is one of whole, pending or settled.
A filter is a kind of button.
A filter has a view (view).
Let the shown view be whole.
There is a panel called Sieve whose look is "Tool bar".
Inside Sieve:
  There is a filter called Everything whose label is "All" and whose view is whole.
  There is a filter called Waiting whose label is "Still to do" and whose view is pending.
Whenever a filter is pressed:
  Set the shown view to the filter's view.
  Say "view: {the shown view}".
Keep each filter chosen when its view is the shown view.

A counter is a kind of panel.
A counter has a count (number).
A counter starts with a count of 0.
There is a counter called Apples whose title is "Apples".
Inside Apples:
  There is a button called Raiser whose label is "One more".
Whenever a button is pressed:
  If the button's panel is a counter:
    Let the counter be the button's panel.
    Add 1 to the counter's count.
    Say "count: {the counter's count}".
''').run(output.append)
        output.clear()
        self.assertEqual(page.element(world, "Sieve").node.className, "es-panel look-tool-bar")
        self.assertIn("chosen", world.named["everything"].marks)
        page.press(world, "Waiting")
        self.assertIn("chosen", world.named["waiting"].marks)
        self.assertNotIn("chosen", world.named["everything"].marks)
        page.press(world, "Raiser")
        self.assertEqual(output, ["view: pending", "count: 1"])

    def test_rows_of_words_and_refusing_mixed_cells(self):
        world = compile_source('''Use the page library.
There is a table called Roster whose title is "Feasts".
Inside Roster:
  Let the head be a new row whose words are a list of "Feast", "Date".
  Now the head is leading.
  There is a new row whose words are a list of "New Year", "Jan 1".
''').run(lambda *_: None)
        self.assertEqual(len(world.things.get("cell", ())), 0)
        text = page.sketch(world)
        self.assertIn("| Feast | Date |", text)
        self.assertIn("| New Year | Jan 1 |", text)

        with self.assertRaises(EnglishError):
            compile_source('''Use the page library.
There is a table called Roster.
Inside Roster:
  There is a row called Bad whose words are a list of "A".
  Inside Bad:
    There is a new cell whose wording is "B".
''').run(lambda *_: None)

    def test_keyboard_press_release_typing_modifiers_and_blur(self):
        output = []
        world = compile_source('''Use the page library.
There is a keyboard called Keys whose keys are a list of "ArrowUp", "Escape" and "z" and whose typing keys are a list of "Escape".
Whenever Keys is pressed:
  Say "down:{Keys's key}:{Keys's held}".
Whenever Keys is released:
  Say "up:{Keys's key}:{Keys's held}".
''').run(output.append)
        output.clear()
        page.press_key(world, "Keys", "ArrowUp")
        page.press_key(world, "Keys", "ArrowUp", repeat=True)
        page.press_key(world, "Keys", "ArrowUp", ctrl=True)
        page.press_key(world, "Keys", "z", typing=True)
        page.press_key(world, "Keys", "Escape", typing=True)
        page.release_key(world, "Keys", "ArrowUp")
        self.assertEqual(world.named["keys"].fields["held"], "Escape")
        page.blur_keys(world)
        self.assertEqual(world.named["keys"].fields["held"], "")
        self.assertEqual(output, ["down:ArrowUp:ArrowUp", "down:Escape:Escape", "up:ArrowUp:Escape"])

    def test_remote_page_handles_look_words_and_keyboard(self):
        patches = []
        output = []
        world = compile_source('''Use the page library.
There is a panel called Bar whose look is "Tool bar".
Inside Bar:
  There is a button called Go whose label is "Go" and whose look is "Primary".
There is a keyboard called Keys whose keys are a list of "z".
Whenever Go is pressed:
  Say "clicked".
Whenever Keys is pressed:
  Say "key:{Keys's key}".
''').run(output.append)
        del world
        patches.clear()
        output.clear()
        program = compile_source('''Use the page library.
There is a panel called Bar whose look is "Tool bar".
Inside Bar:
  There is a button called Go whose label is "Go" and whose look is "Primary".
There is a keyboard called Keys whose keys are a list of "z".
Whenever Go is pressed:
  Say "clicked".
Whenever Keys is pressed:
  Say "key:{Keys's key}".
''')
        import asyncio

        async def go():
            def attach(w):
                page.use_remote_page(w, patches.append)
            return await program.run_async(out=output.append, on_world=attach)

        w = asyncio.run(go())
        all_ops = [op for chunk in patches for op in json.loads(chunk)]
        self.assertTrue(any(op[0] == "keys" and op[2] == ["z"] for op in all_ops))
        btn_id = page.element(w, "Go").node.id
        kb_serial = w.named["keys"].serial
        page.remote_event(w, json.dumps({"event": "pressed", "id": btn_id}))
        page.remote_event(w, json.dumps({"event": "keydown", "id": kb_serial, "value": "z"}))
        self.assertEqual(output, ["clicked", "key:z"])


if __name__ == "__main__":
    unittest.main()
