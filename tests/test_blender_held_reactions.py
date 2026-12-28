"""What sets a reaction off counts as read: a waiting "Try" does not run it again for a change others made first."""
import unittest

from englishscript import compile_source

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
    return run(head + watched + "\n" + block(effect, 2) + "Meanwhile:\n  Wait 0.5 seconds.\n" + block(other, 2)
               + "Try:\n" + block(held, 2) + ("  Wait 1 second.\n" if wait else "")
               + "If that fails:\n  Say the problem.\nWait 3 seconds.\nSay glows.\n")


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
        other = "Try:\n  " + LIGHT + "\n  Wait 1 second.\nIf that fails:\n  Say the problem."
        self.assertEqual(meanwhile("Add 1 to glows.", other=other), ["1"])

    def test_what_it_said_stays_said(self):
        self.assertEqual(meanwhile('Say "glow".\nAdd 1 to glows.'), ["glow", "glow", "1"])

    def test_what_cannot_be_taken_out_again_is_refused(self):
        head = HEAD + "Let marks be an empty list of text.\n"
        out = meanwhile('Add "x" to marks.\nAdd 1 to glows.', head=head)
        self.assertEqual(out, [TWICE, "1"])


class ReportedAfterAFailedBlock(unittest.TestCase):
    def test_what_was_reversed_is_not_left_in_the_report(self):
        head = 'Let total be 0.\nDo as a step called "count":\n  Add 1 to total.\n'
        report = ('Try:\n  Let listed be the reversed changes of the step called "count".\n  Say "listed".\nIf that fails:\n'
                  "  Say the problem.\nSay total.\n")
        for wait in ("", "  Wait 1 second.\n"):
            with self.subTest(wait=wait):
                held = ('Try:\n  Undo the step called "count".\n' + wait + '  Fail because "no".\nIf that fails:\n'
                        "  Say the problem.\n")
                self.assertEqual(run("Meanwhile:\n  Let idle be 0.\n" + head + held + report),
                                 ["no", 'The step called "count" has not been undone yet.', "1"])


if __name__ == "__main__":
    unittest.main()
