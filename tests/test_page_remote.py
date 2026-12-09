"""The page library in a worker: patches out to a host, events back in."""
import asyncio
import base64
import json
import unittest

from englishscript import compile_source
from englishscript.libraries import page


def open_remote(source, memory=None):
    sent, lines = [], []
    world = asyncio.run(compile_source(source).run_async(
        out=lambda text="": lines.append(str(text)),
        on_world=lambda world: page.use_remote_page(world, sent.append, memory)))
    return world, sent, lines


def patches(sent):
    return [patch for text in sent for patch in json.loads(text)]


def event(world, kind, name, value=None, part=None):
    binding = page.element(world, name)
    node = binding.node if part is None else binding.parts[part]
    message = {"event": kind, "id": node.id}
    if value is not None:
        message["value"] = value
    page.remote_event(world, json.dumps(message))
    return node.id


COUNTER = '''
Use the page library.
There is a panel called Strip.
There is a note called Tally whose wording is "0" and whose panel is Strip.
There is a button called Clicker whose label is "One more" and whose panel is Strip.
Let the count be 0.
Whenever Clicker becomes pressed:
  Add 1 to the count.
  Set Tally's wording to "{the count}".
'''


class Patches(unittest.TestCase):
    def test_the_first_sync_builds_the_page_with_the_browser_s_classes(self):
        world, sent, _ = open_remote(COUNTER)
        self.assertEqual(len(sent), 1)
        made = {patch[1]: patch[2] for patch in patches(sent) if patch[0] == "make"}
        classes = {patch[1]: patch[3] for patch in patches(sent) if patch[:1] == ["set"] and patch[2] == "className"}
        names = {patch[1]: patch[3] for patch in patches(sent) if patch[0] == "attr" and patch[2] == "data-name"}
        tally = page.element(world, "Tally").node.id
        strip = page.element(world, "Strip")
        self.assertEqual((made[tally], classes[tally], names[tally]), ("p", "es-note", "Tally"))
        self.assertEqual(classes[strip.parts["body"].id], "es-panel-body")
        self.assertIn(["put", strip.parts["body"].id, tally, None], patches(sent))
        self.assertIn(["put", 0, strip.node.id, None], patches(sent))

    def test_a_press_is_answered_and_only_what_changed_is_sent(self):
        world, sent, _ = open_remote(COUNTER)
        event(world, "pressed", "Clicker")
        tally = page.element(world, "Tally").node.id
        self.assertEqual(json.loads(sent[-1]), [["set", tally, "textContent", "1"]])
        self.assertNotIn("pressed", page.element(world, "Clicker").thing.marks)
        page.sync(world)
        self.assertEqual(len(sent), 2)

    def test_an_event_for_an_element_that_is_gone_is_ignored(self):
        world, sent, _ = open_remote(COUNTER)
        page.remote_event(world, json.dumps({"event": "pressed", "id": 999}))
        tally = page.element(world, "Tally").node.id
        page.remote_event(world, json.dumps({"event": "pressed", "id": tally}))
        self.assertEqual(page.element(world, "Tally").thing.fields["wording"], "0")
        self.assertEqual(len(sent), 1)
        with self.assertRaises(ValueError):
            page.remote_event(world, json.dumps({"event": "hovered", "id": tally}))

    def test_a_removed_thing_leaves(self):
        world, sent, _ = open_remote('''
Use the page library.
There is a card called Chore whose wording is "Sweep".
Whenever a card becomes dismissed:
  Remove the card.
''')
        chore = page.element(world, "Chore").node.id
        event(world, "dismissed", "Chore", part="cross")
        self.assertEqual(json.loads(sent[-1]), [["leave", chore], ["unattr", 0, "role"]])

    def test_a_quiet_note_loses_its_role_and_a_spoken_one_gets_it_back(self):
        world, sent, _ = open_remote('''
Use the page library.
There is a quiet note called Goal whose wording is "Reach the gym".
There is a button called Speak whose label is "Speak".
Whenever Speak becomes pressed:
  Now Goal is not quiet.
''')
        goal = page.element(world, "Goal").node.id
        self.assertNotIn(["attr", goal, "role", "status"], patches(sent))
        event(world, "pressed", "Speak")
        self.assertEqual(json.loads(sent[-1]), [["attr", goal, "role", "status"]])

    def test_a_code_is_sent_as_lines_of_runs_and_only_when_it_changes(self):
        world, sent, _ = open_remote('''
Use the page library.
There is a code called Listing whose wording is "Say 1.".
Set Listing's keywords to a list of "say".
There is a button called Turn whose label is "Turn".
Whenever Turn becomes pressed:
  Set Listing's wording to "Say ""2"".".
  Set Listing's first line to 2.
''')
        listing = page.element(world, "Listing")
        body = listing.parts["body"].id
        made = {patch[1]: patch[2] for patch in patches(sent) if patch[0] == "make"}
        self.assertEqual((made[listing.node.id], made[body]), ("pre", "code"))
        self.assertIn(["attr", listing.node.id, "tabindex", "0"], patches(sent))
        self.assertIn(["code", body, 1, [[["keyword", "Say"], ["text", " "], ["number", "1"], ["text", "."]]]], patches(sent))
        event(world, "pressed", "Turn")
        self.assertEqual(json.loads(sent[-1]), [["code", body, 2, [[["keyword", "Say"], ["text", " "], ["string", '"2"'], ["text", "."]]]]])
        page.sync(world)
        self.assertEqual(len(sent), 2)

    def test_one_backend_per_world(self):
        world, _, _ = open_remote(COUNTER)
        with self.assertRaises(RuntimeError):
            page.use_remote_canvas(world, lambda *frame: None)
        with self.assertRaises(RuntimeError):
            page.use_remote_page(world, lambda text: None)
        other = compile_source(COUNTER).run(out=lambda text="": None)
        with self.assertRaises(RuntimeError):
            page.remote_event(other, json.dumps({"event": "pressed", "id": 1}))


class Typing(unittest.TestCase):
    SOURCE = '''
Use the page library.
There is a field called Entry whose wording is "".
There is a note called Echo whose wording is "".
There is a card called Chore whose wording is "Sweep".
Whenever Entry becomes changed:
  If Entry's wording is "bad":
    Fail because "that word is not allowed".
  Set Echo's wording to Entry's wording.
Whenever Entry becomes entered:
  Set Echo's wording to "sent {Entry's wording}".
Whenever Chore becomes ticked:
  Fail because "not yet".
'''

    def test_typing_changes_the_thing_and_is_not_echoed(self):
        world, sent, _ = open_remote(self.SOURCE)
        entry = event(world, "typed", "Entry", "hello")
        echo = page.element(world, "Echo").node.id
        self.assertEqual(page.element(world, "Entry").thing.fields["wording"], "hello")
        self.assertEqual(json.loads(sent[-1]), [["set", echo, "textContent", "hello"]])
        self.assertNotIn(["set", entry, "value", "hello"], patches(sent))
        event(world, "entered", "Entry", "hello")
        self.assertEqual(json.loads(sent[-1]), [["set", echo, "textContent", "sent hello"]])

    def test_a_failing_answer_is_undone_and_the_page_put_back(self):
        world, sent, lines = open_remote(self.SOURCE)
        entry = event(world, "typed", "Entry", "bad")
        self.assertEqual(page.element(world, "Entry").thing.fields["wording"], "")
        self.assertEqual(json.loads(sent[-1]), [["set", entry, "value", ""]])
        self.assertEqual(lines[-1], "That could not be done: that word is not allowed")
        box = event(world, "ticked", "Chore", True, part="box")
        self.assertNotIn("ticked", page.element(world, "Chore").thing.marks)
        self.assertEqual(json.loads(sent[-1]), [["set", box, "checked", False]])

    def test_a_card_reworded_where_it_stands(self):
        world, sent, _ = open_remote(self.SOURCE)
        words = event(world, "reworded", "Chore", "  Sweep   the hall ", part="words")
        self.assertEqual(page.element(world, "Chore").thing.fields["wording"], "Sweep the hall")
        self.assertIn(["set", words, "textContent", "Sweep the hall"], json.loads(sent[-1]))

    def test_an_option_is_picked(self):
        world, _, _ = open_remote('''
Use the page library.
There is a menu called Season whose hint is "Which season?".
There is an option called Spring whose wording is "Spring" and whose menu is Season.
There is an option called Autumn whose wording is "Autumn" and whose menu is Season.
''')
        autumn = page.element(world, "Autumn").thing
        event(world, "picked", "Season", str(autumn.serial))
        self.assertIn("picked", autumn.marks)


class Memory(unittest.TestCase):
    SOURCE = '''
Use the page library.
There is a button called Saver whose label is "Save".
Say the memory of "visits" or else "never".
Whenever Saver becomes pressed:
  Remember "twice" under "visits".
  Fail because "the save is kept all the same".
'''

    def test_what_was_remembered_is_read_and_a_remembering_is_sent(self):
        memory = {"visits": "once"}
        world, sent, lines = open_remote(self.SOURCE, memory)
        self.assertEqual(lines[0], "once")
        event(world, "pressed", "Saver")
        self.assertEqual(memory, {"visits": "twice"})
        self.assertEqual(json.loads(sent[-1]), [["keep", "visits", "twice"]])
        self.assertEqual(page.value_memory(world, "visits"), "twice")

    def test_without_a_memory_nothing_was_remembered(self):
        _, _, lines = open_remote(self.SOURCE)
        self.assertEqual(lines[0], "never")


class Frames(unittest.TestCase):
    CANVAS = '''
Use the page library.
There is a canvas called Screen whose width is 4 and whose height is 3 and whose caption is "A dot".
Fill Screen from 1 by 1 with 2 over 2 as 2.
'''
    SOURCE = CANVAS + '''
There is a button called Brush whose label is "Paint".
Whenever Brush becomes pressed:
  Paint Screen at 0 by 0 with 3.
'''

    def frames(self, sent):
        return [(patch[2], patch[3], base64.b64decode(patch[4])) for patch in patches(sent) if patch[0] == "frame"]

    def test_frames_are_the_bytes_the_remote_canvas_gets(self):
        world, sent, _ = open_remote(self.SOURCE)
        program = compile_source(self.CANVAS)
        canvas = []
        other = asyncio.run(program.run_async(out=lambda text="": None, on_world=lambda world: page.use_remote_canvas(
            world, lambda serial, name, width, height, pixels: canvas.append((width, height, pixels)))))
        event(world, "pressed", "Brush")
        page.verb_paint(other, page.element(other, "Screen").thing, 0, 0, 3)
        page.sync(other)
        self.assertEqual(self.frames(sent), canvas)
        self.assertEqual(len(canvas), 2)

    def test_a_canvas_is_an_image_named_by_its_caption(self):
        world, sent, _ = open_remote(self.SOURCE)
        screen = page.element(world, "Screen").node.id
        self.assertIn(["attr", screen, "role", "img"], patches(sent))
        self.assertIn(["attr", screen, "aria-label", "A dot"], patches(sent))


class DuringAQuestion(unittest.IsolatedAsyncioTestCase):
    async def test_an_event_while_the_model_is_asked_is_answered_and_sent(self):
        sent, worlds = [], []
        reply = asyncio.get_running_loop().create_future()
        asked = asyncio.Event()

        async def model(question, state, shape, complaint):
            page.sync(worlds[0])
            asked.set()
            return await reply

        def on_world(world):
            worlds.append(world)
            page.use_remote_page(world, sent.append)

        task = asyncio.create_task(compile_source(COUNTER + '''
Ask the model "Ready?" and let the verdict (text) be the reply.
Set Tally's wording to the verdict.
''').run_async(out=lambda text="": None, model=model, on_world=on_world))
        await asyncio.wait_for(asked.wait(), 30)
        world = worlds[0]
        event(world, "pressed", "Clicker")
        tally = page.element(world, "Tally").node.id
        self.assertEqual(json.loads(sent[-1]), [["set", tally, "textContent", "1"]])
        reply.set_result("Yes")
        await asyncio.wait_for(task, 30)
        self.assertEqual(json.loads(sent[-1]), [["set", tally, "textContent", "Yes"]])


if __name__ == "__main__":
    unittest.main()
