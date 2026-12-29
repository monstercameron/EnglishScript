import contextlib
import io
import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from englishscript import _debug, _examples, compile_file, compile_source, models
from englishscript._debug_record import record

DESK = Path(__file__).parent / "fixtures" / "reduce" / "desk.english"
TRIES = """Use structured English.
An account has a balance (number).
There is an account called Ada whose balance is 10.
Example "Failed try":
  Try:
    Add 5 to Ada's balance.
    Fail because "no".
  If that fails:
    Say "sorry".
  Suppose:
    Set Ada's balance to 99.
    Say "imagined".
  Expect Ada's balance to be 10.
"""
ASKS = """Let n be 0.
Ask the model "How many?" and let count (number) be the reply.
Set n to the count.
Say n.
"""


def session(program, example=None, **options):
    shown = options.pop("show_private", False)
    return _debug.Session(record(program, example, **options), show_private=shown, entry="main.english")


def changed(view):
    return [(item["what"], item["before"], item["after"], item["status"]) for item in view["changes"]]


class DebugTests(unittest.TestCase):
    def answers(self, *replies):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "answers.jsonl"
        path.write_text("".join(json.dumps({"kind": "ask", "question": "How many?", "state": None, "answer": reply}) + "\n"
                                for reply in replies))
        return str(path)

    def desk(self):
        return session(compile_file(DESK), "Duplicate charge")

    def test_a_verb_can_be_entered_and_stepped_over(self):
        desk = self.desk()
        desk.command("Stop when credit is used.")
        call = desk.command("Continue.")
        self.assertEqual(call["at"]["line"], 35)
        inside = desk.command("Step.")
        self.assertEqual(inside["at"]["sentence"], "Add the amount to the account's balance.")
        self.assertEqual([each["line"] for each in inside["within"]], [35])
        self.assertEqual(desk.command("Step out.")["at"]["line"], 36)
        desk.command("Start again.")
        desk.command("Continue.")
        self.assertEqual(desk.command("Step over.")["at"]["line"], 36)

    def test_stepping_out_returns_to_the_calling_chapter(self):
        chapters = {"tills.english": 'To ring:\n  Say "ring".\nTo serve:\n  Ring.\n  Say "served".\n'}
        program = compile_source("Use the tills chapter.\nServe.\nSay \"done\".\n", folder="/nowhere", name="main.english",
                                 read=lambda path: chapters.get(Path(path).name))
        debug = session(program)
        debug.command("Stop when ring is used.")
        self.assertEqual(debug.command("Continue.")["at"], {"file": "tills.english", "line": 4, "sentence": "Ring."})
        self.assertEqual(debug.command("Step.")["at"]["line"], 2)
        out = debug.command("Step out.")
        self.assertEqual((out["at"]["file"], out["at"]["line"]), ("tills.english", 5))
        self.assertEqual(debug.command("Step out.")["at"], {"file": "main.english", "line": 3, "sentence": 'Say "done".'})

    def test_a_change_names_its_sentence_and_the_reaction_changes_stay_apart(self):
        desk = self.desk()
        desk.command("Stop at line 36.")
        desk.command("Continue.")
        desk.command("Stop when Ada's balance changes.")
        view = desk.command("Continue.")
        self.assertEqual(view["at"]["line"], 21)
        self.assertEqual(changed(view), [("Ada's balance", "15", "20", "kept")])
        self.assertFalse(view["changes"][0]["reaction"])
        self.assertEqual([(item["reaction"], item["thing"]) for item in view["queued"]],
                         [("Whenever an account's balance changes", "Ada")])
        self.assertEqual(desk.command("Step into the next reaction.")["at"]["line"], 15)
        view = desk.command("Continue.")
        self.assertEqual((view["at"]["line"], view["changes"][-1]["reaction"]), (18, True))
        self.assertEqual(changed(view)[-1], ("Ada's balance", "20", "0", "kept"))
        failed = desk.command("Continue to the next failed expectation.")
        self.assertEqual(failed["failed"][0]["fact"], "In fact, Ada's balance is 0.")

    def test_a_failed_try_and_an_imagined_change_are_never_committed(self):
        debug = session(compile_source(TRIES), "Failed try")
        debug.command("Stop when Ada's balance changes.")
        debug.command("Continue.")
        self.assertEqual(changed(debug.command("Continue.")), [("Ada's balance", "10", "15", "tentative")])
        state = debug.command("Show the state.")
        self.assertEqual((state["state"]["Ada's balance"], state["tentative"]), ("10", {"Ada's balance": "15"}))
        self.assertEqual(changed(debug.command("Continue.")), [("Ada's balance", "15", "10", "put back")])
        self.assertEqual(changed(debug.command("Continue.")), [("Ada's balance", "10", "99", "imagined")])
        state = debug.command("Show the state.")
        self.assertEqual((state["state"]["Ada's balance"], state["imagined"]), ("10", {"Ada's balance": "99"}))
        debug.command("Continue.")
        end = debug.command("Continue.")
        self.assertEqual(end["reason"], "The run is over.")
        for step in debug.exported()["steps"]:
            for change in step["changes"]:
                if change["after"] == "99":
                    self.assertEqual(change["status"], "imagined")

    def test_going_back_over_a_model_retry_asks_nobody(self):
        path = self.answers("lots", "7")
        with mock.patch.object(models.Transcript, "_next", autospec=True, side_effect=models.Transcript._next) as asked:
            debug = session(compile_source(ASKS), replay=path)
            self.assertEqual(asked.call_count, 2)
            debug.command("Stop at line 3.")
            first = debug.command("Continue.")
            self.assertEqual([item["answer"] for item in first["answers"]], ["lots", "7"])
            self.assertIn("could not read", first["answers"][1]["asked_again_because"])
            back = debug.command("Back one sentence.")
            self.assertIn("Nothing is undone", back["reason"])
            self.assertEqual(debug.command("Step.")["answers"], first["answers"])
            self.assertEqual(asked.call_count, 2)

    def test_a_missing_answer_and_a_full_history_stop_the_recording(self):
        debug = session(compile_source(ASKS), replay=self.answers("lots"))
        end = debug.command("Continue.")
        self.assertIn("nothing for the question", end["reason"])
        self.assertEqual(end["at"]["line"], 2)
        debug = session(compile_source("Let n be 0.\nRepeat 50 times:\n  Add 1 to n.\nSay n.\n"), limit=10)
        end = debug.command("Continue.")
        self.assertIn("at most 10 sentences", end["reason"])
        self.assertEqual(len(debug.sentences), 10)

    def test_a_history_with_too_much_to_look_through_stops(self):
        with mock.patch("englishscript._debug_record.SCANS", 5):
            recording = record(compile_source("Let n be 0.\nRepeat 50 times:\n  Add 1 to n.\n"))
        self.assertEqual(recording.boundary.reason, "the history it keeps is full")
        self.assertLess(len(recording.sentences), 10)

    def test_an_effect_outside_the_program_ends_the_recording(self):
        program = compile_source('Let n be 1.\nTry:\n  Let prices be the lines of the file "prices.txt".\nIf that fails:\n'
                                 '  Set n to 2.\nSay n.\n')
        connect = lambda path: socket.create_connection(("127.0.0.1", 9))
        with mock.patch("englishscript.compiler.read_file", side_effect=connect), \
                mock.patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("127.0.0.1", 9))]):
            debug = session(program)
        end = debug.command("Continue.")
        self.assertIn("reaches something outside the program", end["reason"])
        self.assertEqual(end["at"]["line"], 3)
        self.assertEqual(debug.command("Step.")["reason"], end["reason"])

    def test_a_watch_only_reads(self):
        desk = self.desk()
        for text in ("Watch credit Ada by 5.", 'Watch the reply to Ask the model "x".', "Watch Ada's balance is more than East's load.",
                     "Stop when the weather changes."):
            with self.subTest(text), self.assertRaises(_debug.Refused):
                desk.command(text)
        self.assertEqual(desk.watches, [])
        desk.command("Watch Ada's balance is more than 12.")
        view = desk.command("Continue.")
        view = desk.command("Continue.")
        self.assertEqual(view["at"]["line"], 21)
        self.assertEqual(desk.shown_watches(), [{"watch": "Ada's balance is more than 12", "value": "yes"}])

    def test_private_values_stay_hidden(self):
        source = ('A patient has a private illness (text).\nA patient also has a bed (number).\n'
                  'There is a patient called Ann whose illness is "flu" and whose bed is 4.\n'
                  "Let kept be Ann's illness.\nSet Ann's illness to \"cold\".\nSay Ann's illness.\n")
        debug = session(compile_source(source))
        debug.command("Continue.")
        view = debug.command("Show the state.")
        self.assertEqual(view["state"], {"Ann's illness": "(private)", "Ann's bed": "4", "kept": "(private)"})
        debug.command("Watch Ann's illness.")
        self.assertEqual(debug.shown_watches()[0]["value"], "(private)")
        shown = session(compile_source(source), show_private=True)
        shown.command("Continue.")
        self.assertEqual(shown.command("Show the state.")["state"]["kept"], "flu")
        for each in (debug, shown):
            for step in each.exported()["steps"]:
                for change in step["changes"]:
                    if "bed" not in change["what"]:
                        self.assertNotIn(change["after"], ("flu", "cold"))
                self.assertNotIn("cold", step["said"])

    def test_being_watched_changes_nothing(self):
        cases = [(compile_file(DESK), "One charge"), (compile_file(DESK), "Duplicate charge"),
                 (compile_source(TRIES), "Failed try")]
        for program, example in cases:
            with self.subTest(example):
                steps = next(steps for key, steps in _examples.scenarios(program.compiler).items() if key[-1] == example)
                plain = type(program)([*program.steps, *steps], program.notes, program.compiler).test()
                expected = tuple((item.file, item.line, item.sentence, item.held, item.fact) for item in plain)
                self.assertEqual(record(program, example).results, expected)
        source = ("To descend from a height (number):\n  If the height is more than 0:\n    Descend from the height - 1.\n"
                  "Descend from 1500.\nFor example, 1 is 1.\n")
        program = compile_source(source)
        self.assertEqual(len(program.test()), 1)
        self.assertEqual(len(record(program).results), 1)

    def test_work_at_the_same_time_is_recorded_in_the_order_it_ran(self):
        program = compile_source('At the same time:\n  Say "a".\n  Say "b".\n')
        said = [text for sentence in record(program).sentences for _, text in sentence.said]
        self.assertEqual(said, ["a", "b"])

    def test_an_ordinary_run_captures_nothing(self):
        with mock.patch("englishscript._debug_record.Recorder.look", side_effect=AssertionError), \
                mock.patch("englishscript._debug_record.Recorder.carry_out", side_effect=AssertionError):
            compile_file(DESK).test_examples()
            compile_file(DESK).run(out=lambda text: None, trace=lambda *step: None)

    def test_the_command_line_answers_in_json(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = _debug.main([str(DESK), "--example", "Duplicate charge", "--json", "--command", "Step.",
                                  "--command", "Show the state.", "--command", "Dance."])
        lines = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(status, 1)
        self.assertEqual([line["kind"] for line in lines], ["englishscript.debug"] * 3)
        self.assertIn("refused", lines[2])


if __name__ == "__main__":
    unittest.main()
