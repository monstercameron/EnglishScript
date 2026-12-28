import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest

from englishscript import EnglishError
from englishscript.__main__ import main
from englishscript._compare_runs import compare, format_comparison
from englishscript._run_record import read_run, record
from englishscript.compiler import compile_source
from englishscript.models import Transcript

FIXTURES = Path(__file__).parent / "fixtures" / "runs"
CASES = ("notice", "authorization", "failure", "order")
COUNT = '''Let the count be 0.
Repeat 3 times:
  Add 1 to the count.
'''
SECRET = '''A guest has a label (text) and a private pin (number).
There is a guest called Ada whose label is "front" and whose pin is 4821.
Let the code be Ada's pin.

To enrol a guest with a mark (number):
  Set the guest's pin to the mark.

Enrol Ada with 7345.
Set Ada's label to "back".
Say "Ada has {the code}.".
Say "Welcome.".
'''


def run(source, name="shop.english", **options):
    return record(source, ".", name, **options)


def fixture(case, side):
    return (FIXTURES / case / f"{side}.english").read_text(encoding="utf-8")


def runs(case):
    return [run(fixture(case, side), f"{side}.english") for side in ("old", "new")]


def edited(text, before, after):
    assert text.count(before) == 1, before
    return text.replace(before, after)


class Recording(unittest.TestCase):
    def events(self, source):
        return [event for event in run(source)["events"] if event["what"] != "change" or event["before"] is not None]

    def test_a_change_belongs_to_the_sentence_that_made_it_and_not_to_the_answer_it_used(self):
        found = self.events('''Let the count be 0.
To work out the fee (number) of a size (number):
  If the size is more than 3:
    The answer is 7.
  The answer is the size.
To tally a size (number), giving (number):
  Add 1 to the count.
  The answer is the count.
Set the count to the fee of 5.
Let the other be 0.
Tally 3 and set the other to the result.
''')
        self.assertEqual([(event["subject"], event["after"], event["at"]["line"]) for event in found],
                         [("the count", "7", 9), ("the count", "8", 7), ("the other", "8", 11)])

    def test_a_sentence_after_a_reaction_is_not_part_of_it(self):
        found = self.events('''A door has a tint (text).
A door can be open.
There is a door called Front whose tint is "red".
Let the count be 0.
Whenever a door becomes open:
  Add 1 to the count.
If the count is 0:
  Now Front is open.
  Add 10 to the count.
''')
        inside, after = found
        self.assertEqual((inside["reaction"]["line"], inside["reaction"]["cause"], inside["set_off_by"]["line"]),
                         (5, "Front became open", 8))
        self.assertEqual((after["at"]["line"], after["reaction"], [place["line"] for place in after["calls"]]), (9, None, [7]))

    def test_what_a_failed_try_takes_back_is_marked(self):
        found = runs("notice")[1]["events"]
        staged = [event for event in found if event.get("subject") == "Freight is staged"]
        self.assertEqual([(event["after"], event["put_back"]) for event in staged], [("yes", False), (None, True)])

    def test_a_program_that_reaches_outside_is_not_run(self):
        with self.assertRaises(EnglishError) as caught:
            run('Let the news be the lines of the file "news.txt".\n')
        self.assertIn("another run might not do the same", caught.exception.message)

    def test_recorded_answers_are_used_and_the_questions_kept(self):
        source = 'Ask the model "Who are you?" and let the title (text) be the reply.\nSay "{the title}.".\n'
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder, "answers.jsonl"))
            compile_source(source).run(out=lambda _: None, model=Transcript(path, (lambda *_: "Ada", None)).model)
            found = run(source, answers=path)
        self.assertEqual([(event["what"], event["text"]) for event in found["events"] if event["what"] != "change"],
                         [("asked", "Who are you?"), ("said", "Ada.")])
        self.assertEqual(len(found["answers"]), 64)
        self.assertEqual(run(source)["ended"], "stopped")


class Comparing(unittest.TestCase):
    maxDiff = None

    def test_the_same_run_twice_and_a_comment(self):
        source = fixture("notice", "new")
        report = compare(run(source), run("# Nothing new.\n\n" + source))
        self.assertEqual((report["verdict"], report["evidence"], report["groups"], report["at_the_end"]),
                         ("no difference seen", "observed", [], []))
        text = format_comparison(report)
        self.assertIn("Observed in one run of each version, not proved: 15 sentences and 14 events", text)
        self.assertIn("Both had seed 0 and no recorded answers. Other inputs weren't tried.", text)

    def test_a_notice_before_an_undo_shows_although_the_end_is_the_same(self):
        report = compare(*runs("notice"))
        first = report["groups"][0]["first"]
        self.assertEqual((report["verdict"], report["at_the_end"]), ("different", []))
        self.assertEqual((first["old"], first["new"]["text"], first["lasts"]),
                         (None, "Launch notice for Freight.", "can't be taken back"))
        self.assertEqual((first["new"]["at"]["line"], first["new"]["reaction"]["line"], first["new"]["set_off_by"]["line"]), (14, 13, 17))

    def test_a_named_step_that_is_undone(self):
        source = '''A shipment has a stage (text).
There is a shipment called Freight whose stage is "on hold".
To announce a shipment:
  Say "Notice.".
To compensate for announcing a shipment:
  Say "Sorry.".
Do as a step called "launch":
  Set Freight's stage to "launched".
Undo the step called "launch".
'''
        report = compare(run(source), run(edited(source, 'to "launched".\n', 'to "launched".\n  Announce Freight.\n')))
        self.assertEqual([group["first"]["new"]["text"] for group in report["groups"]], ["Notice.", "Sorry."])
        self.assertEqual(report["at_the_end"], [])
        undone = [event for event in run(source)["events"] if event["put_back"]]
        self.assertEqual([(event["subject"], event["after"]) for event in undone], [("Freight's stage", "on hold")])

    def test_repeats_are_counted_and_every_case_kept(self):
        report = compare(run(COUNT), run(edited(COUNT, "Repeat 3", "Repeat 12")))
        group, = report["groups"]
        self.assertEqual((group["count"], [case["new"] for case in group["cases"]]), (9, list(range(5, 14))))
        self.assertEqual(report["at_the_end"], [{"kind": "", "subject": "the count", "old": "3", "new": "12"}])
        self.assertIn("only in the new run, 9 times", format_comparison(report))
        self.assertIn("new events 5, 6, 7, 8, 9, 10 and 3 more", format_comparison(report))

    def test_an_extra_event_like_others_is_called_ambiguous(self):
        source = 'Say "Hello.".\nSay "Bye.".\n'
        report = compare(run(source), run(edited(source, 'Say "Bye.".', 'Say "Hello.".\nSay "Bye.".')))
        self.assertEqual(report["groups"][0]["first"]["alike"], 1)
        self.assertIn("so which one is extra can't be told", format_comparison(report))

    def test_a_missing_place_is_said_and_not_guessed(self):
        old, new = runs("notice")
        for event in new["events"]:
            event.update(at=None, reaction=None, set_off_by=None, calls=[])
        text = format_comparison(compare(old, new))
        self.assertIn("The recording doesn't show the sentence.", text)
        self.assertNotIn("in a reaction", text)
        self.assertNotIn("never carried out", text)


class Limits(unittest.TestCase):
    def test_a_run_cut_short_is_incomplete_and_its_missing_end_is_no_difference(self):
        long = edited(COUNT, "Repeat 3", "Repeat 40")
        short, whole = run(long, limit=10), run(long)
        self.assertFalse(short["complete"])
        for old, new in ((short, whole), (whole, short), (short, short)):
            report = compare(old, new)
            self.assertEqual((report["verdict"], report["groups"], report["at_the_end"]), ("incomplete", [], None))
            self.assertIn("Only the first 10 sentences were recorded: ", format_comparison(report))

    def test_a_difference_before_the_cut_is_still_shown(self):
        long = edited(COUNT, "Repeat 3", "Repeat 40")
        report = compare(run(long, limit=10), run('Say "Hello.".\n' + long))
        self.assertEqual((report["verdict"], report["groups"][0]["first"]["new"]["text"]), ("incomplete", "Hello."))

    def test_runs_that_were_given_different_things_are_incomplete(self):
        report = compare(run(COUNT), run(COUNT, seed=4))
        self.assertEqual(report["verdict"], "incomplete")
        self.assertIn("different seeds for chance: 0 and 4", format_comparison(report))
        other = copy.deepcopy(run(COUNT))
        other["answers"] = "0" * 64
        self.assertEqual(compare(run(COUNT), other)["verdict"], "incomplete")

    def test_private_values_stay_out_of_the_record_and_the_report(self):
        old, new = run(SECRET), run(edited(SECRET, "with 7345", "with 9917"))
        report = compare(old, new)
        for shown in (json.dumps(old), json.dumps(new), json.dumps(report), format_comparison(report, True)):
            for value in ("4821", "4,821", "7345", "7,345", "9917", "9,917"):
                self.assertNotIn(value, shown)
        self.assertIn("Welcome.", json.dumps(old))
        self.assertEqual(report["verdict"], "no difference seen")
        self.assertIn("aren't shown, and a difference in one can't be seen here", format_comparison(report))


class Commands(unittest.TestCase):
    maxDiff = None

    def run_it(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            status = main(list(args))
        return status, out.getvalue()

    def test_each_kind_of_difference(self):
        for case in CASES:
            with self.subTest(case), tempfile.TemporaryDirectory() as folder:
                paths = [str(Path(folder, f"{side}.json")) for side in ("old", "new")]
                for side, path in zip(("old", "new"), paths):
                    status, text = self.run_it("record-run", str(FIXTURES / case / f"{side}.english"), path)
                    self.assertEqual(status, 0, text)
                status, text = self.run_it("compare-runs", *paths, "--explain")
                self.assertEqual(status, 1)
                self.assertEqual(text, (FIXTURES / case / "report.txt").read_text(encoding="utf-8"))
                again, data = self.run_it("compare-runs", *paths, "--json")
                self.assertEqual((again, format_comparison(json.loads(data), True) + "\n"), (1, text))
                self.assertEqual(self.run_it("compare-runs", *paths, "--json")[1], data)
                self.assertEqual(self.run_it("compare-runs", paths[0], paths[0])[0], 0)

    def test_other_files_are_refused_and_never_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            program, notes, run_file = (Path(folder, name) for name in ("count.english", "notes.json", "run.json"))
            program.write_text(COUNT, encoding="utf-8")
            notes.write_text('{"mine": 1}', encoding="utf-8")
            status, text = self.run_it("record-run", str(program), str(notes))
            self.assertEqual((status, notes.read_text(encoding="utf-8")), (1, '{"mine": 1}'))
            self.assertEqual(self.run_it("record-run", str(program), str(run_file), "--limit", "3")[0], 0)
            self.assertEqual(self.run_it("compare-runs", str(run_file), str(run_file))[0], 3)
            status, text = self.run_it("compare-runs", str(run_file), str(notes))
            self.assertEqual(status, 1)
            self.assertIn("isn't a recorded run", text)
            good = json.loads(run_file.read_text(encoding="utf-8"))
            for damage in ({"format": 9}, {"events": [{}]}, {"events": [{"event": 1, "what": "said", "calls": [3], "text": ""}]},
                           {"final": [1]}, {"ran": [{}]}, {"complete": None}):
                notes.write_text(json.dumps({**good, **damage}), encoding="utf-8")
                with self.subTest(damage), self.assertRaises(EnglishError):
                    read_run(notes)


if __name__ == "__main__":
    unittest.main()
