"""A state file keeps which thing a property refers to, and the state page never names a private one."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from englishscript import compile_source
from englishscript._location_build import PlaceServerState, StateFileError, build_places

try:
    from test_blender_sent_values import Direct
except ImportError:
    from tests.test_blender_sent_values import Direct

DESK = '''A clerk has a rank (number).
A clerk lives on the server.
A senior clerk is a kind of clerk.
A book has a count (number), a keeper (clerk, if any), some helpers (list of clerks), a crew (set of clerks) and a tally (map from clerk to number).
A book lives on the server.
{more}There is a clerk called Ann whose rank is 1.
There is a senior clerk called Bo whose rank is 2.
There is a book called Log whose count is 0 and whose keeper is Ann.

To note a size (number):
  Let the outcome (text) be "sent".
  On the tablet:
    Try:
      On the server:
        Add the size to Log's count.
        {step}
    If that fails because of a network outage:
      Set the outcome to "lost".
  Say the outcome.

Note 3.
'''
EVERY_GROUP = '''Set Log's keeper to Bo.
        Add Ann to Log's helpers.
        Add Bo to Log's crew.
        Set the entry for Bo in Log's tally to the size.'''


class StateReferences(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.state = self.folder / "state.json"

    def serve(self, step=EVERY_GROUP, more="", without=None, state=True):
        source = DESK.format(step=step, more=more)
        if without:
            source = source.replace(without, "")
        for name, data in build_places(source).files.items():
            path = self.folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return PlaceServerState(self.folder, "server", state_path=self.state if state else None)

    def note(self, server):
        out = []
        compile_source((self.folder / "tablet" / "program.english").read_text(encoding="utf-8")).run(
            out.append, places=Direct(server))
        return out

    def test_every_group_of_things_comes_back_as_the_things_themselves(self):
        self.assertEqual(self.note(self.serve()), ["sent"])
        named = self.serve().world.named
        log, ann, bo = named["log"].fields, named["ann"], named["bo"]
        self.assertIs(log["keeper"], bo)
        self.assertIs(log["helpers"][0], ann)
        self.assertIs(list(log["crew"])[0], bo)
        self.assertEqual([(key is bo, value) for key, value in log["tally"].pairs], [(True, 3)])

    def test_nothing_comes_back_as_nothing(self):
        self.assertEqual(self.note(self.serve("Set Log's keeper to nothing.")), ["sent"])
        self.assertIsNone(self.serve().world.named["log"].fields["keeper"])

    def test_a_thing_the_program_no_longer_makes_is_named(self):
        self.note(self.serve("Set Log's keeper to Bo."))
        before = self.state.read_bytes()
        with self.assertRaisesRegex(StateFileError, "refers to a senior clerk called Bo, which the program no longer"):
            self.serve("Add 0 to Log's count.", without="There is a senior clerk called Bo whose rank is 2.\n")
        self.assertEqual(self.state.read_bytes(), before)

    def test_a_damaged_reference_is_a_damaged_file(self):
        self.note(self.serve())
        saved = json.loads(self.state.read_text(encoding="utf-8"))
        for wrong in ("Bo", {"name": "Bo"}, 3):
            with self.subTest(wrong):
                saved["things"]["book"][0]["fields"]["keeper"] = wrong
                self.state.write_text(json.dumps(saved), encoding="utf-8")
                with self.assertRaisesRegex(StateFileError, "damaged"):
                    self.serve()

    def test_the_state_page_names_the_thing(self):
        server = self.serve(state=False)
        self.note(server)
        shown = json.loads(json.dumps(server.public_state()))["things"]["book"][0]["fields"]
        self.assertEqual(shown["keeper"], {"kind": "senior clerk", "name": "Bo"})

    def test_the_state_page_never_names_a_private_thing(self):
        more = ("A safe key has a code (number).\nA safe key lives on the server.\nA safe key may never leave the server.\n"
                "A drawer has a guard (safe key, if any).\nA drawer lives on the server.\n"
                "There is a safe key called Skeleton whose code is 4321.\nThere is a drawer called Deep.\n")
        server = self.serve("Set Deep's guard to Skeleton.", more, state=False)
        self.assertEqual(self.note(server), ["sent"])
        self.assertEqual(server.world.named["deep"].fields["guard"].name, "Skeleton")
        shown = server.public_state()["things"]
        self.assertIn("book", shown)
        self.assertNotIn("Skeleton", json.dumps(shown))


if __name__ == "__main__":
    unittest.main()
