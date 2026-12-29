import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from englishscript.__main__ import main
from englishscript._debug import Session
from englishscript._debug_record import record
from englishscript.compiler import compile_source

HEIST = Path(__file__).resolve().parents[1] / "examples" / "goblin_heist.english"

OVERLAPPING = """A goblin has a loot (number).
There is a goblin called Grub whose loot is 0.
There is a goblin called Nib whose loot is 0.
Meanwhile:
  Try:
    Add 6 to Grub's loot.
    Wait for 2 seconds.
    Fail because "watched".
  If that fails:
    Say "gave up".
Meanwhile:
  Wait for 1 second.
  Say "Nib sees {Grub's loot}".
  Add 1 to Nib's loot.
Whichever succeeds first:
  Try:
    Add 100 to Nib's loot.
    Wait for 5 seconds.
  If that fails:
    Say "slow".
  Try:
    Add 7 to Grub's loot.
    Wait for 4 seconds.
  If that fails:
    Say "quick".
Say "{Grub's loot} {Nib's loot}".
"""


def recorded(source):
    return record(compile_source(source, prove=False), seed=0)


def values(recording):
    names = {serial: str(name) for serial, (name, _) in recording.things.items()}
    found = {}
    for change in recording.changes:
        if change.key[0] == "field":
            found.setdefault(f"{names[change.key[1]]}'s {change.key[2]}", []).append(change)
    return found


def lines(recording, index):
    found = []
    while index is not None:
        found.append(recording.sentences[index].line)
        index = recording.sentences[index].parent
    return found


class TheHeistRecorded(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.recording = recorded(HEIST.read_text(encoding="utf-8"))

    def test_each_sentence_keeps_its_own_callers_across_strands(self):
        ruby = [change for change in self.recording.changes
                if change.key[0] == "variable" and change.key[1] == "ruby"][1:]
        self.assertEqual([str(change.after) for change in ruby], ["in Pock's pocket"])
        self.assertEqual(lines(self.recording, ruby[0].sentence), [40, 44, 42])

    def test_the_branches_that_lose_are_named_with_where_they_waited(self):
        self.assertEqual([(stopped.branch[2], self.recording.sentences[stopped.waiting].line, stopped.by[2])
                          for stopped in self.recording.stopped],
                         [("Sneak up as Nib.", 39, "Sneak up as Pock."), ("Sneak up as Grub.", 39, "Sneak up as Pock.")])

    def test_attempts_that_fail_and_an_undone_step_are_kept_in_order(self):
        loot = [(int(change.after), change.cause, self.recording.sentences[change.sentence].line)
                for change in values(self.recording)["Grub's loot"]]
        self.assertEqual(loot, [(0, "sentence", 12), (6, "sentence", 58), (0, "put back", 56), (6, "sentence", 58),
                                (0, "put back", 56), (6, "sentence", 58), (15, "sentence", 19), (6, "sentence", 69)])


class ChangesThatWaitToBeReal(unittest.TestCase):
    def test_the_record_ends_where_the_run_ends(self):
        recording = recorded(OVERLAPPING)
        found = values(recording)
        self.assertEqual((int(found["Grub's loot"][-1].after), int(found["Nib's loot"][-1].after)), (7, 1))
        session = Session(recording)
        session.seq = 10 ** 9
        state = session.state()
        self.assertEqual((state["state"]["Grub's loot"], state["state"]["Nib's loot"], state["tentative"]),
                         ("7", "1", {}))

    def test_a_change_is_tentative_until_its_branch_wins(self):
        recording = recorded(OVERLAPPING)
        session = Session(recording)
        session.seq = next(change.at for change in values(recording)["Grub's loot"] if int(change.after) == 7)
        state = session.state()
        self.assertEqual((state["state"]["Grub's loot"], state["tentative"]["Grub's loot"]), ("0", "7"))


class TheCommandLine(unittest.TestCase):
    def said(self, *args, source):
        with TemporaryDirectory() as folder:
            path = Path(folder, "nap.english")
            path.write_text(source, encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                status = main([part.replace("FILE", str(path)).replace("FOLDER", folder) for part in args])
            return status, out.getvalue(), err.getvalue()

    def test_a_program_that_waits_can_be_recorded(self):
        status, out, err = self.said("record-run", "FILE", "FOLDER/run.json", source=OVERLAPPING)
        self.assertEqual((status, err), (0, ""))

    def test_strands_are_traced_side_by_side(self):
        trace = self.said("FILE", "--trace", source=HEIST.read_text(encoding="utf-8"))[2].splitlines()
        sneaks = [line for line in trace if "Sneak up as" in line]
        self.assertEqual([len(line) - len(line.lstrip()) for line in sneaks], [2, 2, 2])


if __name__ == "__main__":
    unittest.main()
