"""The table of SYNTAX 8.8: what each way of putting back does to each kind of effect."""
import os
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.lexer import EnglishError

HEAD = ("A dial has a reading (number).\nThere is a dial called Gauge whose reading is 1.\nLet count be 0.\n"
        "An allowance called Cash has a limit of $50.\n"
        "To buy a total (money):\n  This verb spends the total.\n  Add 0 to count.\n")
VISIT = "A visit event is called visited with guest (text).\nThe visit history is complete.\n"
BUY = "Within an allowance of $45 from Cash:\n  Buy $40."
CHANGE = "Add 5 to Gauge's reading.\nThere is a new dial whose reading is 9.\nAdd 1 to count.\n" + BUY
SHOW = "Say Gauge's reading.\nSay the number of dials.\nSay count.\nSay Cash's remaining allowance.\n"
KEPT, BACK = ["6", "2", "1", "$10"], ["1", "1", "0", "$50"]
OUTSIDE = 'Say "said".\nAdd "x" to the file "log.txt".'


def indent(text):
    return "".join(f"  {line}\n" for line in text.splitlines())


def tried(change):
    return "Try:\n" + indent(change + '\nFail because "no".') + "If that fails:\n  Say the problem.\n"


WAYS = {
    "try": tried,
    "waiting try": lambda change: "Meanwhile:\n  Let idle be 0.\n" + tried(change + "\nWait 1 second."),
    "attempts": lambda change: "Try up to 2 times:\n" + indent(change + '\nFail because "no".')
    + "If that fails:\n  Say the problem.\n",
    "together": lambda change: "Try:\n  Together as one change:\n" + indent(indent(change + '\nFail because "no".'))
    + "If that fails:\n  Say the problem.\n",
    "suppose": lambda change: "Suppose:\n" + indent(change),
    "undo": lambda change: 'Do as a step called "s":\n' + indent(change) + 'Undo the step called "s".\n',
    "restore": lambda change: f"Let saved be a snapshot of the world.\n{change}\nRestore the world to saved.\n",
    "lost race": lambda change: "Whichever finishes first:\n  Disturb.\n  Wait 1 second.\nWait 9 seconds.\n",
}


def run(way, change, show="", head=HEAD):
    if way == "lost race":
        head += "To disturb:\n" + indent(change + "\nWait 5 seconds.")
    out = []
    before = os.getcwd()
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        try:
            compile_source(head + WAYS[way](change) + show).run(out=out.append, simulated=True)
            written = Path("log.txt").read_text() if os.path.exists("log.txt") else ""
        finally:
            os.chdir(before)
    return [line for line in out if line != "no"], written


class WhatIsPutBack(unittest.TestCase):
    def test_what_is_in_the_program_is_put_back_every_way(self):
        for way in WAYS:
            with self.subTest(way=way):
                self.assertEqual(run(way, CHANGE, SHOW)[0], BACK)

    def test_a_charge_stays_when_the_verb_did_something_outside(self):
        head = HEAD.replace("Add 0 to count.", 'Say "bought".')
        for way, left in (("try", "$10"), ("waiting try", "$10"), ("restore", "$10"), ("lost race", "$10"),
                          ("suppose", "$50")):
            with self.subTest(way=way):
                self.assertEqual(run(way, BUY, "Say Cash's remaining allowance.\n", head)[0], ["bought", left])

    def test_events_are_dropped_or_the_way_back_is_refused(self):
        change = ('Record a visit with identity "v", event time "2026-01-02T10:00:00Z", sequence 2, '
                  'guest "Alex".')
        count = 'Say how many visit occurrences match guest "Alex".\n'
        for way in WAYS:
            with self.subTest(way=way):
                if way in ("undo", "restore"):
                    with self.assertRaises(EnglishError) as refused:
                        run(way, change, count, HEAD + VISIT)
                    self.assertNotIn("(private)", str(refused.exception))
                else:
                    self.assertEqual(run(way, change, count, HEAD + VISIT)[0], ["0"])

    def test_what_has_left_the_program_stays_or_is_refused(self):
        for way in ("try", "waiting try", "restore", "lost race"):
            with self.subTest(way=way):
                self.assertEqual(run(way, OUTSIDE), (["said"], "x"))
        self.assertEqual(run("attempts", OUTSIDE), (["said", "said"], "xx"))
        self.assertEqual(run("suppose", 'Say "said".'), (["said"], ""))
        for way, change in (("together", 'Say "said".'), ("undo", 'Say "said".'),
                            ("together", 'Add "x" to the file "log.txt".'), ("undo", 'Add "x" to the file "log.txt".'),
                            ("suppose", 'Add "x" to the file "log.txt".')):
            with self.subTest(way=way, change=change), self.assertRaises(EnglishError):
                run(way, change)


if __name__ == "__main__":
    unittest.main()
