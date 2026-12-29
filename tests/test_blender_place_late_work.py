"""Work that a request to a served place sets off and doesn't wait for (finding 899)."""

import contextlib
import io
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from englishscript import compile_source
from englishscript.lexer import EnglishError
from tests.test_blender_place_chapters import MAIN, Parts, built, put

PROGRAM = """A tally has a count (number).
A tally can be hot.
A tally can be warm.
A tally lives on the server.
There is a tally called Main whose count is 0.
{before}
To heat:
  On the server:
    Now Main is hot.
    Now Main is not hot.
To look, giving (number):
  Let the seen be 0.
  On the server:
    Set the seen to Main's count.
  The answer is the seen.
To go:
  On the customer device:
    Try:
      Heat.
      Look and let the first look be the result.
      Say "{{the first look}}".
      Heat.
      Look and let the second look be the result.
      Say "{{the second look}}".
    If that fails because of a network outage:
      Say "lost".
Go.
"""

ASKS = """  Try:
    Ask the model "hi" and let r (text) be the reply.
  If that fails:
    Add 1 to Main's count."""

BANK = """A till has a sum (number).
A till lives on the bank.
There is a till called Box whose sum is 0.
"""


class LateWork(unittest.TestCase):
    def serve(self, before):
        """What a run says, Main's count, and how much work the server left undone."""
        source, said = PROGRAM.format(before=before), []
        with TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            put(built({MAIN: source}).files, folder)
            own = Path(folder, "customer_device")
            places = ("server", "bank") if "bank" in before else ("server",)
            parts = Parts(folder, places)
            compile_source((own / MAIN).read_text(), folder=own).run(said.append, places=parts, simulated=True)
            world = parts.states["server"].world
        main = next(thing for things in world.things.values() for thing in things if thing.name == "Main")
        return said, int(main.fields["count"]), len(world.strands.strands)

    def refused(self, before):
        source = PROGRAM.format(before=before)
        compile_source(source)
        with self.assertRaises(EnglishError) as caught:
            built({MAIN: source})
        return caught.exception

    def test_a_reaction_that_asks_ends_before_the_place_answers(self):
        self.assertEqual(self.serve("Whenever Main becomes hot:\n" + ASKS), (["1", "2"], 2, 0))

    def test_so_does_one_that_a_reaction_sets_off(self):
        before = "Whenever Main becomes hot:\n  Now Main is warm.\n  Now Main is not warm.\n"
        self.assertEqual(self.serve(before + "Whenever Main becomes warm:\n" + ASKS), (["1", "2"], 2, 0))

    def test_so_does_one_that_asks_another_place(self):
        before = BANK + """Whenever Main becomes hot:
  Try:
    On the bank:
      Add 1 to Box's sum.
    Add 1 to Main's count.
  If that fails because of a network outage:
    Say "lost"."""
        self.assertEqual(self.serve(before), (["1", "2"], 2, 0))

    def test_so_does_one_that_stops_an_earlier_run(self):
        before = "Whenever Main becomes hot, stopping any earlier run:\n  Add 1 to Main's count."
        self.assertEqual(self.serve(before), (["1", "2"], 2, 0))

    def test_one_that_fails_puts_back_only_what_it_changed(self):
        before = """Whenever Main becomes hot:
  Add 1 to Main's count.
  Ask the model "hi" and let r (text) be the reply."""
        self.assertEqual(self.serve(before), (["0", "0"], 0, 0))

    def test_one_that_ends_the_program_refuses_the_request(self):
        before = """Whenever Main becomes hot, stopping any earlier run:
  Add 1 to Main's count.
  End the program."""
        with self.assertRaisesRegex(ValueError, "can't leave a request to a served place"):
            self.serve(before)

    def test_a_reaction_that_waits_for_a_time_is_refused(self):
        error = self.refused("Whenever Main becomes hot, stopping any earlier run:\n  Wait for 1 second.\n"
                             "  Add 1 to Main's count.")
        self.assertIn("carries nothing out between requests", error.message)
        self.assertIn('Take "Wait for 1 second." out of the reaction', error.hint)

    def test_so_is_one_whose_verb_waits(self):
        error = self.refused("To rest:\n  Doze.\nTo doze:\n  Wait until Main is warm.\n"
                             "Whenever Main becomes hot:\n  Rest.")
        self.assertIn("line 9", error.message)

    def test_so_is_one_that_repeats_every_second(self):
        error = self.refused("Whenever Main becomes hot, stopping any earlier run:\n"
                             "  Every 1 second until Main's count is more than 5:\n    Add 1 to Main's count.")
        self.assertIn('Take "Every 1 second', error.hint)


if __name__ == "__main__":
    unittest.main()
