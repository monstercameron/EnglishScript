"""What sets a reaction off counts as read: a waiting "Try" does not run it again for a change others made first."""
import unittest

from englishscript import compile_source
from englishscript.native.c_program import emit_c_program
from englishscript.native.ir import UnsupportedSemanticsError

TWICE = ('This "Try" could clash over "Gauge": something else made the same change while the "Try" waited, and '
         "what the reaction did here can't be taken out again.")
HEAD = ("A dial has a reading (number).\nA dial can be lit.\nThere is a dial called Gauge whose reading is 1.\n"
        "Let glows be 0.\n")
LIGHT = "Now Gauge is lit."


def run(source):
    out = []
    compile_source(source).run(out=out.append, simulated=True)
    return out


def block(lines, indent):
    return "".join(" " * indent + line + "\n" for line in lines.splitlines())


def meanwhile(effect, held=LIGHT, other=LIGHT, wait=True, watched="Whenever a dial becomes lit:", head=HEAD):
    return run(head + watched + "\n" + block(effect, 2) + "Meanwhile:\n  Wait for 0.5 seconds.\n" + block(other, 2)
               + "Try:\n" + block(held, 2) + ("  Wait for 1 second.\n" if wait else "")
               + "If that fails:\n  Say the problem.\nWait for 3 seconds.\nSay glows.\n")


class MadeByBoth(unittest.TestCase):
    def test_the_reaction_counts_once_as_without_the_wait(self):
        for effect, glows in (("Add 1 to glows.", "1"), ("Set glows to glows + 1.", "1"), ("Set glows to 7.", "7")):
            with self.subTest(effect=effect):
                self.assertEqual(meanwhile(effect), [glows])
                self.assertEqual(meanwhile(effect, wait=False), [glows])

    def test_what_the_block_adds_itself_is_kept(self):
        self.assertEqual(meanwhile("Add 1 to glows.", held=LIGHT + "\nAdd 100 to glows."), ["101"])

    def test_the_same_value_set_by_both_counts_once(self):
        watched = "Whenever a dial's reading changes:"
        self.assertEqual(meanwhile("Add 1 to glows.", "Set Gauge's reading to 7.", "Set Gauge's reading to 7.",
                                   watched=watched), ["1"])

    def test_a_value_that_really_changes_again_runs_it_again(self):
        watched = "Whenever a dial's reading changes:"
        self.assertEqual(meanwhile("Add 1 to glows.", "Add 5 to Gauge's reading.", "Add 5 to Gauge's reading.",
                                   watched=watched), ["2"])
        self.assertEqual(meanwhile("Add 1 to glows.", other=LIGHT + "\nNow Gauge is not lit."), ["2"])

    def test_two_waiting_blocks(self):
        other = "Try:\n  " + LIGHT + "\n  Wait for 1 second.\nIf that fails:\n  Say the problem."
        self.assertEqual(meanwhile("Add 1 to glows.", other=other), ["1"])

    def test_what_it_said_stays_said(self):
        self.assertEqual(meanwhile('Say "glow".\nAdd 1 to glows.'), ["glow", "glow", "1"])

    def test_what_cannot_be_taken_out_again_is_refused(self):
        head = HEAD + "Let marks be an empty list of text.\n"
        out = meanwhile('Add "x" to marks.\nAdd 1 to glows.', head=head)
        self.assertEqual(out, [TWICE, "1"])


LIT = "Whenever a dial becomes lit:\n  Add 1 to glows.\n"
CHANGED = "Whenever a dial's reading changes:\n  Add 1 to glows.\n"
BESIDE = "Meanwhile:\n  Wait for 0.5 seconds.\n  {}\n"
WAITING = "Try:\n  {}\n  Wait for 1 second.\nIf that fails:\n  Say the problem.\n"
AFTER = "Wait for 3 seconds.\nSay glows.\n"
KINDLE = "To kindle:\n" + block(WAITING.format(LIGHT), 2)


class TheBuiltProgram(unittest.TestCase):
    def build(self, body):
        emit_c_program(compile_source(HEAD + body), "program.english")

    def test_what_it_would_run_twice_is_not_built(self):
        cases = {
            "both set the mark": LIT + BESIDE.format(LIGHT) + WAITING.format(LIGHT) + AFTER,
            "one adds and one sets": CHANGED + BESIDE.format("Set Gauge's reading to 6.")
                + WAITING.format("Add 5 to Gauge's reading.") + AFTER,
            "one verb in two strands": LIT + KINDLE + "Meanwhile:\n  Wait for 0.5 seconds.\n  Kindle.\nKindle.\n" + AFTER,
            "a race": LIT + BESIDE.format(LIGHT) + "To kindle:\n  " + LIGHT + "\n  Wait for 2 seconds.\nTo idle:\n"
                "  Wait for 9 seconds.\nWhichever succeeds first:\n  Kindle.\n  Idle.\n" + AFTER,
        }
        for name, body in cases.items():
            with self.subTest(name):
                with self.assertRaisesRegex(UnsupportedSemanticsError, "may set off meanwhile on line"):
                    self.build(body)

    def test_what_cannot_run_twice_is_built(self):
        cases = {
            "nothing else lights it": LIT + BESIDE.format('Say "tick".') + WAITING.format(LIGHT) + AFTER,
            "both only add": CHANGED + BESIDE.format("Add 5 to Gauge's reading.")
                + WAITING.format("Add 5 to Gauge's reading.") + AFTER,
            "lit before anything runs beside": LIT + LIGHT + "\nNow Gauge is not lit.\n" + BESIDE.format('Say "tick".')
                + WAITING.format(LIGHT) + AFTER,
            "a reaction that only sets": "Whenever a dial becomes lit:\n  Set glows to 7.\n" + BESIDE.format(LIGHT)
                + WAITING.format(LIGHT) + AFTER,
            "one verb called once": LIT + KINDLE + BESIDE.format('Say "tick".') + "Kindle.\n" + AFTER,
            "lit again only after the block": LIT + BESIDE.format('Say "tick".') + WAITING.format(LIGHT)
                + "At the same time:\n  " + LIGHT + "\n  Wait for 1 second.\n" + AFTER,
        }
        for name, body in cases.items():
            with self.subTest(name):
                self.build(body)


class ReportedAfterAFailedBlock(unittest.TestCase):
    def test_what_was_reversed_is_not_left_in_the_report(self):
        head = 'Let total be 0.\nDo as a step called "count":\n  Add 1 to total.\n'
        report = ('Try:\n  Let listed be the reversed changes of the step called "count".\n  Say "listed".\nIf that fails:\n'
                  "  Say the problem.\nSay total.\n")
        for wait in ("", "  Wait for 1 second.\n"):
            with self.subTest(wait=wait):
                held = ('Try:\n  Undo "count".\n' + wait + '  Fail because "no".\nIf that fails:\n'
                        "  Say the problem.\n")
                self.assertEqual(run("Meanwhile:\n  Let idle be 0.\n" + head + held + report),
                                 ["no", 'The step called "count" has not been undone yet.', "1"])


if __name__ == "__main__":
    unittest.main()
