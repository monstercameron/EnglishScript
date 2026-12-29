import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from englishscript.__main__ import main
from englishscript._debug import Session
from englishscript._debug_record import record
from englishscript._why import NotAsked
from englishscript.compiler import compile_source

HEIST = Path(__file__).resolve().parents[1] / "examples" / "goblin_heist.english"

ROLLED_BACK = """A dragon has a temper (number).
A dragon is awake when its temper is at least 3.
There is a dragon called Smaug whose temper is 0.
Add 3 to Smaug's temper.
Try:
  Set Smaug's temper to 0.
  Fail because "no".
If that fails:
  Say "kept".
Set Smaug's temper to 1.
"""


def recorded(source):
    return record(compile_source(source, prove=False), seed=0)


def marks(recording, changes):
    return [(change.before, change.after, recording.sentences[change.sentence].line,
             [(label.kind, label.value, recording.sentences[label.sentence].line) for label in change.labels])
            for change in changes]


class AdjectivesThatChange(unittest.TestCase):
    def test_each_time_it_becomes_true_or_stops_is_recorded_with_its_sentence(self):
        recording = recorded(ROLLED_BACK)
        self.assertEqual([(flip.after, recording.sentences[flip.sentence].line, flip.cause) for flip in recording.flips],
                         [(True, 4, "sentence"), (False, 6, "sentence"), (True, 5, "put back"), (False, 10, "sentence")])

    def test_one_that_runs_a_verb_is_not_worked_out(self):
        recording = recorded('A dragon has a temper (number).\n'
                             'To work out the crossness (number) of a dragon (dragon):\n'
                             '  The answer is the dragon\'s temper.\n'
                             'A dragon is awake when the crossness of the dragon is at least 3.\n'
                             'There is a dragon called Smaug whose temper is 0.\nAdd 3 to Smaug\'s temper.\n')
        self.assertEqual(recording.flips, [])


class StepsAndAttemptsInTheHeist(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.recording = recorded(HEIST.read_text(encoding="utf-8"))

    def test_each_change_says_which_attempt_and_which_step_made_it(self):
        loot = [change for change in self.recording.changes
                if change.key[0] == "field" and change.key[2] == "loot" and change.cause == "sentence"
                and str(self.recording.things[change.key[1]][0]) == "Grub" and change.before != change.after
                and isinstance(change.before, int | type(change.after))]
        self.assertEqual(marks(self.recording, loot), [
            (0, 6, 58, [("attempt", 1, 56)]), (0, 6, 58, [("attempt", 2, 56)]), (0, 6, 58, [("attempt", 3, 56)]),
            (6, 15, 19, [("step", "the grab", 66)]), (15, 6, 69, [])])

    def test_each_failed_attempt_keeps_why_it_failed(self):
        self.assertEqual([(label.value, error.message, place[1])
                          for label, (error, place) in self.recording.failures.items()],
                         [(1, "Smaug is watching", 60), (2, "Smaug is watching", 60)])


AWAKE = """A dragon is awake when its temper is at least 3 (line 4).
Smaug became awake once, when its temper went from 2 to 3.
Smaug's temper started at 0 (line 9). Line 20, "Add 1 to Smaug's temper.", raised it 3 times, in "Repeat 3 times, pinch 1 for Pock" (line 51):
  0 to 1, 1 to 2, 2 to 3.
That set off line 15, "Whenever Smaug becomes awake, add 1 to the scares.": the scares went from 0 to 1.
Smaug stopped being awake at line 55, "Set Smaug's temper to 0.".
"""

LOOT = """Grub's loot is 6. It was 15 from line 67 until line 69.
  0 to 6: line 58, "Add 6 to Grub's loot.", on attempt 3 of line 56.
    Attempts 1 and 2 were put back: "Smaug is watching" (line 60).
  6 to 15: line 19, "Add the coins to the goblin's loot.", in the step called "the grab" (line 66).
  15 to 6: line 69, "Undo "the grab".". It also put Smaug's hoard back from 2 to 11 and Smaug's temper back from 1 to 0.
"""

RUBY = """The ruby is "in Pock's pocket". It was never "in Grub's pocket".
Line 40 would have set it in "Sneak up as Grub." (line 45), which was stopped while waiting at line 39:
"Sneak up as Pock." (line 44) succeeded first (line 42, "Whichever succeeds first:").
"""

PRIVATE_PROGRAM = """An account has a balance (number) and a private pin (number).
An account is rich when its balance is at least 100.
An account is weak when its pin is less than 1000.
An account is doomed when it is weak and its balance is at least 0.
There is an account called Ada whose balance is 0 and whose pin is 42.
Let the secret be Ada's pin.
If Ada is weak, add 1 to Ada's pin.
Add 100 to Ada's balance.
"""


def command(*arguments):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            status = main(list(arguments))
        except SystemExit as stopped:
            status = stopped.code
    return status, out.getvalue(), err.getvalue()


def session(source, show_private=False):
    program = compile_source(source, prove=False)
    program.compiler.show_private = show_private
    return Session(record(program, seed=0), show_private=show_private)


def refused(asking, question):
    try:
        asking.command(question)
    except NotAsked as error:
        return str(error)
    raise AssertionError(f"{question} was answered")


class TheOwnersQuestionsAboutTheHeist(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.heist = session(HEIST.read_text(encoding="utf-8"))

    def answer(self, question):
        return "\n".join(self.heist.command(question)["answer"]) + "\n"

    def test_why_did_the_dragon_wake(self):
        self.assertEqual(self.answer("Why did Smaug become awake?"), AWAKE)

    def test_why_does_the_goblin_not_have_15(self):
        self.assertEqual(self.answer("Why is Grub's loot not 15?"), LOOT)

    def test_why_did_a_stopped_branch_not_get_the_ruby(self):
        self.assertEqual(self.answer('Why is the ruby not "in Grub\'s pocket"?'), RUBY)

    def test_a_premise_that_is_false_is_said_first(self):
        self.assertTrue(self.answer("Why is Grub's loot 15?").startswith(
            "Grub's loot is not 15. It is 6. It was 15 from line 67 until line 69.\n"))
        self.assertTrue(self.answer("Why is Grub's loot 99?").startswith(
            "Grub's loot is not 99. It is 6. It was never 99.\n"))
        self.assertTrue(self.answer("Why is Smaug awake?").startswith("Smaug is not awake.\n"))

    def test_the_answer_is_about_the_run_up_to_where_you_are(self):
        stepping = session(HEIST.read_text(encoding="utf-8"))
        for said in ("Stop at line 69.", "Continue.", "Back."):
            stepping.command(said)
        self.assertEqual(stepping.command("Why is Grub's loot 15?")["answer"][0], "Grub's loot is 15.")

    def test_a_question_worded_another_way_is_answered_with_one_that_works(self):
        for asked, works in (("Why did Smaug wake up?", "Why did Smaug become awake?"),
                             ("Why doesn't Grub have 15 coins?", "Why is Grub's loot not 15?"),
                             ("Why does Grub have 6 coins?", "Why is Grub's loot 6?"),
                             ("Why isn't Grub's loot 15?", "Why is Grub's loot not 15?"),
                             ("Why is Grub's loot 15 coins?", "Why is Grub's loot 15?"),
                             ("Why is Grub's coins not 15?", "Why is Grub's loot not 15?"),
                             ("Why did Smaug become angry?", "Why did Smaug become awake?")):
            with self.subTest(asked):
                self.assertIn(f'Write "{works}"', refused(self.heist, asked))
                self.heist.command(works)


class TheOneOffCommand(unittest.TestCase):
    def test_it_prints_only_the_answer(self):
        status, out, _ = command(str(HEIST), "--ask", "Why did Smaug become awake?")
        self.assertEqual((status, out), (0, AWAKE))

    def test_it_answers_and_refuses_in_json(self):
        status, out, _ = command(str(HEIST), "--ask", "Why is Grub's loot not 15?", "--json")
        found = json.loads(out)
        self.assertEqual((status, found["kind"], "\n".join(found["answer"]) + "\n"), (0, "englishscript.why", LOOT))
        self.assertEqual([(each["before"], each["after"], each.get("attempt"), each.get("step"))
                          for each in found["changes"] if each["what"] == "Grub's loot"],
                         [("0", "6", 3, None), ("6", "15", None, "the grab"), ("15", "6", None, None)])
        status, out, _ = command(str(HEIST), "--ask", "Why did Smaug wake up?", "--json")
        found = json.loads(out)
        self.assertEqual((status, found["kind"], found["try"]), (1, "englishscript.why", ["Why did Smaug become awake?"]))

    def test_it_takes_only_a_why_question(self):
        status, _, err = command(str(HEIST), "--ask", "What may a goblin do?")
        self.assertEqual(status, 2)
        self.assertIn('starts "Why"', err)
        status, _, err = command(str(HEIST), "--ask", "Why is Smaug awake?", "--test")
        self.assertEqual(status, 2)
        self.assertIn("--ask doesn't go with --test", err)


class PrivateData(unittest.TestCase):
    def test_a_question_that_depends_on_it_is_refused_whatever_happened(self):
        asking = session(PRIVATE_PROGRAM)
        said = {refused(asking, question) for question in (
            "Why is Ada's pin 43?", "Why is Ada's pin 7?", "Why is Ada's pin not 43?", "Why is Ada weak?",
            "Why did Ada become weak?", "Why is Ada doomed?", "Why is the secret 42?")}
        self.assertEqual(len(said), 1)
        self.assertNotIn("42", said.pop())

    def test_suggestions_and_answers_leave_it_out(self):
        asking = session(PRIVATE_PROGRAM)
        said = refused(asking, "Why did Ada wake up?")
        self.assertNotIn("weak", said)
        self.assertNotIn("pin", said)
        answer = "\n".join(asking.command("Why did Ada become rich?")["answer"])
        self.assertIn("Ada became rich once, when its balance went from 0 to 100.", answer)
        self.assertNotIn("42", answer)
        self.assertNotIn("pin", answer)

    def test_it_is_answered_when_asked_to_show_it(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "bank.english"
            path.write_text(PRIVATE_PROGRAM, encoding="utf-8")
            status, out, _ = command(str(path), "--ask", "Why is Ada's pin 43?", "--show-private")
        self.assertEqual((status, out.split("\n")[0]), (0, "Ada's pin is 43."))
