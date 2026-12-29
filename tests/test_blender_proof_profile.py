"""The proof profile says where the work of a proof goes, and a work limit never turns into a proof."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript import _proof_profile, prove_source
from englishscript._proof_profile import profiling, render, report
from tests.test_blender_fast_proofs import EDITS, Project, verdicts

ROOT = Path(__file__).resolve().parent.parent
SEPARATE = '''To sort a first (number) with a second (number) from a third (number):
  Let the sum be 0.
  If the first is more than 1:
    Add 1 to the sum.
  If the second is more than 1:
    Add 1 to the sum.
  If the third is more than 1:
    Add 1 to the sum.
  In every case, the sum is at most 3.

Sort 1 with 2 from 3.
'''
STRAIGHT = '''To walk a first (number):
  Let the sum be the first.
  Add 1 to the sum.
  Subtract 1 from the sum.
  In every case, the sum is the first.

Walk 4.
'''
JOINED = '''To rate a price (number):
  Let the rate be 0.
  If the price is at most 10:
    Set the rate to 1.
  Otherwise if the price is at most 20:
    Set the rate to 2.
  Otherwise:
    Set the rate to 3.
  In every case, the rate is at least 1.

Rate 5.
'''
SPLIT = '''To rate a price (number):
  Let the rate be 0.
  If the price is at most 10:
    Set the rate to 1.
  If the price is more than 10 and the price is at most 20:
    Set the rate to 2.
  If the price is more than 20:
    Set the rate to 3.
  In every case, the rate is at least 1.

Rate 5.
'''


def profiled(source, limit=None, folder=None, name="here.english"):
    with profiling(limit) as profile:
        results, rules, compiler = prove_source(source, folder=folder, name=name)
    return report(profile, results, compiler.unsettled_rules, name), results


def counted(told):
    return {key: value for key, value in told.items() if key != "timing"}


class ProfileTests(unittest.TestCase):
    def test_independent_branches_are_named_as_the_source_of_growth(self):
        told, _ = profiled(SEPARATE)
        growing = [one["at"]["line"] for one in told["sentences"] if one["growth"]]
        self.assertEqual(sorted(growing), [3, 5, 7])
        self.assertIn("from 4 to 8 states, comes from line 7", render(told))

    def test_sentences_in_a_row_grow_nothing(self):
        told, _ = profiled(STRAIGHT)
        self.assertEqual(told["totals"]["growth"], 0)
        self.assertEqual(told["totals"]["most_states"], 1)
        self.assertNotIn("largest increase", render(told))

    def test_two_ways_to_write_one_decision_can_be_compared(self):
        (joined, one), (split, other) = profiled(JOINED), profiled(SPLIT)
        self.assertEqual([each.status for each in one], ["holds"])
        self.assertEqual([each.status for each in other], ["holds"])
        self.assertLess(joined["totals"]["units"], split["totals"]["units"])

    def test_the_profile_changes_no_verdict(self):
        with tempfile.TemporaryDirectory() as folder:
            project = Project(folder)
            for name in EDITS:
                with self.subTest(name):
                    project.edit(name)
                    plain = project.verdicts()
                    with profiling():
                        self.assertEqual(verdicts(project.main, project.folder, str(project.folder / "main.english")), plain)

    def test_the_parts_and_the_sentences_add_up(self):
        with tempfile.TemporaryDirectory() as folder:
            project = Project(folder)
            told, _ = profiled(project.main, folder=folder, name="main.english")
        self.assertEqual(told["totals"]["units"], sum(part["units"] for part in told["parts"]))
        self.assertEqual(told["totals"]["units"], sum(one["units"] for one in told["sentences"]))
        self.assertEqual(told["totals"]["solver_checks"], sum(part["solver_checks"] for part in told["parts"]))
        names = {(part["part"], part["of"]) for part in told["parts"]}
        self.assertLessEqual({("top level", None), ("verb", "store"), ("verb", "fill"), ("value", "ceiling"),
                              ("reactions", None), ("elsewhere", None)}, names)
        files = {one["at"]["file"] for one in told["sentences"] if one["of"] == "ceiling"}
        self.assertEqual(files, {"limits.english"})
        for one in told["sentences"]:
            self.assertGreaterEqual(one["units_with_what_is_inside"], one["units"])

    def test_what_is_inside_a_sentence_is_counted_once(self):
        told, _ = profiled(SEPARATE)
        found = {one["at"]["line"]: one for one in told["sentences"] if one["of"] == "sort"}
        self.assertEqual(found[3]["units"], 1)
        self.assertEqual(found[3]["units_with_what_is_inside"], 1 + found[4]["units"])


class LimitTests(unittest.TestCase):
    def test_a_small_limit_says_where_it_stopped_and_what_is_left(self):
        source = SEPARATE + "\n" + STRAIGHT
        told, results = profiled(source, limit=9)
        self.assertEqual(told["stopped"]["at"]["line"], 7)
        self.assertEqual(told["stopped"]["of"], "sort")
        self.assertEqual({part["of"]: part["state"] for part in told["parts"] if part["of"]},
                         {"sort": "stopped", "walk": "not started"})
        self.assertEqual([one.status for one in results], ["unknown", "unknown"])
        self.assertEqual(len(told["not_settled"]), 2)
        self.assertLessEqual(told["totals"]["units"], 9)
        self.assertIn("The work limit of 9 was reached at line 7", render(told))

    def test_no_limit_makes_a_promise_hold_that_a_full_proof_refuses(self):
        broken = SEPARATE.replace("at most 3", "at most 2")
        for limit in range(1, 40):
            _, results = profiled(broken, limit)
            self.assertNotIn("holds", [one.status for one in results], limit)

    def test_every_limit_leaves_rules_unsettled_or_proves_them(self):
        source = ("A box has a size (number).\nA box's size is never less than 0.\n\n"
                  "To fill a box:\n  Set the box's size to 4.\n  Set the box's size to 0 - 1.\n\n"
                  "There is a box called Crate whose size is 1.\nFill Crate.\n")
        for limit in range(1, 12):
            with profiling(limit):
                _, rules, compiler = prove_source(source)
            self.assertEqual(rules, [], limit)


class CommandTests(unittest.TestCase):
    def run_command(self, source, *options, seed="0"):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "here.english")
            path.write_text(source, encoding="utf-8")
            done = subprocess.run([sys.executable, "-m", "englishscript", str(path), "--prove", *options], cwd=ROOT,
                                  capture_output=True, text=True, env={**os.environ, "PYTHONHASHSEED": seed})
            return done.returncode, done.stdout.replace(folder, ""), done.stderr.replace(folder, "")

    def test_the_usual_answer_and_status_stay_the_same(self):
        for source in (SEPARATE, SEPARATE.replace("at most 3", "at most 2")):
            code, plain, _ = self.run_command(source)
            again, said, _ = self.run_command(source, "--proof-profile")
            self.assertEqual(again, code)
            self.assertTrue(said.startswith(plain))
            self.assertIn("Work: ", said)

    def test_an_unfinished_proof_never_passes(self):
        rules_only = ("A box has a size (number).\nA box's size is never less than 0.\n\n"
                      "There is a box called Crate whose size is 1.\nSet Crate's size to 2.\n")
        self.assertEqual(self.run_command(rules_only)[0], 0)
        code, said, _ = self.run_command(rules_only, "--proof-profile", "--proof-work-limit", "1")
        self.assertEqual(code, 1)
        self.assertNotIn("Proved rule", said)

    def test_the_counts_of_two_runs_are_the_same(self):
        told = [json.loads(self.run_command(SEPARATE + "\n" + STRAIGHT, "--proof-profile", "--json", seed=seed)[1])
                for seed in ("1", "2")]
        self.assertEqual(told[0]["version"], _proof_profile.VERSION)
        self.assertEqual({key: value for key, value in counted(told[0]).items() if key != "program"},
                         {key: value for key, value in counted(told[1]).items() if key != "program"})

    def test_options_that_do_not_go_together_are_refused(self):
        for options in (("--proof-work-limit", "5"), ("--proof-profile", "--proof-work-limit", "0"),
                        ("--proof-profile", "--explain-cache")):
            self.assertEqual(self.run_command(STRAIGHT, *options)[0], 2, options)


if __name__ == "__main__":
    unittest.main()
