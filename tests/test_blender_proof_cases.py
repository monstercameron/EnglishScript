import contextlib
import copy
import io
import json
import os
import tempfile
import unittest

from englishscript import _cases
from englishscript.__main__ import main
from englishscript.compiler import compile_source, prove_source

DEPOT = '''Let the reserve be $0.
A crate has a load (number).

To debit an amount (USD):
  By the end, the reserve is at least $0.
  Subtract the amount from the reserve.

To lighten a crate:
  By the end, the crate's load is at least 1.
  Subtract 1 from the crate's load.
'''
MOVE = '''A mood is one of calm or angry.
A crate has a load (number), a label (text) and a mood (mood).
To move a count (number) from a giver (crate) to a taker (crate):
  By the end, the taker's load is the taker's load as it was + the count.
  Subtract the count from the giver's load.
  Add the count to the taker's load.
'''
SHARE = '''To work out the share (USD) of a pool (USD):
  By the end, the answer is at least $1.
  The answer is the pool / 3.
'''
CHECK = '''To check a note (text):
  This verb never fails.
  If the note is "x":
    Fail because "bad".
'''
SPAM = '''Judge "Spam?" about "msg" and let the spam (percent) be the chance.
Let the score be 1.
If the spam is at least 80%:
  Set the score to 0.
In every case, the score is 1.
'''
SIFT = '''Let the score be 1.
To sift a note (text):
  By the end, the score is 1.
  Judge "Spam?" about the note and let the spam (percent) be the chance.
  If the spam is at least 80%:
    Set the score to 0.
'''


def cases(source):
    results, _, compiler = prove_source(source)
    data = _cases.collect(source, results, compiler)
    return json.loads(json.dumps(data))


def statuses(source, data):
    return [one["status"] for one in _cases.recheck(source, data)["results"]]


OWN = '''Let the reserve be $0.
A crate has a load (number).
There is a crate called Blue whose load is 2.
To debit an amount (USD):
  Subtract the amount from the reserve.
Add $5 to the reserve.
Debit $6.
Say "debited".
In every case, the reserve is at least $0.
Set the reserve to $9.
Set Blue's load to 7.
'''


class OwnSentences(unittest.TestCase):
    def export(self, source):
        program = compile_source(source, prove=False)
        case = next(one for one in cases(source)["cases"] if one["owner"] is None)
        self.assertEqual(case["status"], "reproduced")
        return _cases.example_text(program.compiler, case, program)

    def refused(self, source):
        with self.assertRaises(_cases.Unsupported) as caught:
            self.export(source)
        return str(caught.exception)

    def test_the_start_state_and_the_sentences_before_the_promise_become_an_example(self):
        self.assertEqual(self.export(OWN), '''Example "In every case, the reserve is at least $0":
  Set the reserve to $0.
  Set Blue's load to 2.
  Add $5 to the reserve.
  Debit $6.
  For example, the reserve is at least $0.
''')

    def test_the_example_fails_until_the_verb_is_mended(self):
        both = OWN + self.export(OWN)
        self.assertTrue(compile_source(both, prove=False).test_report(0).failed)
        mended = both.replace("  Subtract the amount", "  If the amount is at most the reserve:\n    Subtract the amount")
        self.assertFalse(compile_source(mended, prove=False).test_report(0).failed)

    def test_the_command_prints_it(self):
        with tempfile.TemporaryDirectory() as folder:
            path, kept = os.path.join(folder, "own.english"), os.path.join(folder, "cases.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(OWN)
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                main([path, "--prove", "--write-cases", kept])
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(main([path, "--recheck-cases", kept, "--as-examples"]), 0)
        self.assertIn(self.export(OWN), out.getvalue())

    def test_what_an_example_cant_repeat_gives_its_reason(self):
        self.assertIn("no verb is called", self.refused(OWN.replace("Debit $6.", "Subtract $6 from the reserve.")))
        self.assertIn("makes, removes or marks", self.refused(
            OWN.replace("  Subtract the amount from the reserve.",
                        "  There is a new crate whose load is 1.\n  Subtract the amount from the reserve.")))
        self.assertIn("inside another", self.refused(
            OWN.replace("In every case,", "If the reserve is less than $1:\n  In every case,")))

    def test_a_private_value_is_not_written(self):
        secret = OWN.replace("a load (number)", "a private load (number)")
        self.assertIn("private", self.refused(secret))


class ProofCases(unittest.TestCase):
    def test_two_failures_are_kept_in_order_with_their_exact_inputs(self):
        data = cases(DEPOT)
        self.assertEqual([case["obligation"]["line"] for case in data["cases"]], [5, 9])
        first = data["cases"][0]
        self.assertEqual(first["status"], "reproduced")
        self.assertEqual(first["inputs"], {"amount": {"type": "money", "value": "1"}})
        self.assertEqual(first["facts"], [{"name": "reserve", "type": "money", "value": "0"}])
        self.assertIn("-$1", first["observed"].replace("−", "-"))
        self.assertEqual(data, cases(DEPOT))
        self.assertEqual(statuses(DEPOT, data), ["still fails", "still fails"])

    def test_corrected_code_passes_the_same_cases(self):
        data = cases(DEPOT)
        fixed = DEPOT.replace("  Subtract the amount from the reserve.",
                              "  If the amount is at most the reserve:\n    Subtract the amount from the reserve.")
        self.assertEqual(statuses(fixed, data), ["holds", "still fails"])
        self.assertTrue(all(one["source_changed"] for one in _cases.recheck(fixed, data)["results"]))

    def test_a_removed_promise_or_changed_role_is_unmatched(self):
        data = cases(DEPOT)
        for changed in (DEPOT.replace("  By the end, the reserve is at least $0.\n", ""),
                        DEPOT.replace("at least $0", "at least -$5"),
                        DEPOT.replace("debit an amount (USD)", "debit an amount (number)")
                             .replace("Subtract the amount from the reserve", "Subtract $1 * the amount from the reserve"),
                        DEPOT.replace("To debit an amount (USD)", "To withdraw an amount (USD)")):
            with self.subTest(changed=changed):
                self.assertEqual(statuses(changed, data)[0], "unmatched")

    def test_one_thing_in_two_roles_and_an_earlier_value(self):
        data = cases(MOVE)
        case = data["cases"][0]
        self.assertEqual(case["inputs"]["taker"], {"type": "crate", "same_as": "giver"})
        self.assertIn("giver's label", case["assumed"])
        self.assertEqual(case["status"], "reproduced")
        guarded = MOVE.replace("  Subtract the count", "  If the giver is the taker:\n    Stop.\n  Subtract the count")
        self.assertIn(statuses(guarded, data)[0], ("holds", "still fails"))

    def test_exact_fractions_are_kept(self):
        data = cases(SHARE)
        data["cases"][0]["inputs"]["pool"]["value"] = "8999999999/3000000000"
        self.assertEqual(statuses(SHARE, data), ["still fails"])
        data["cases"][0]["inputs"]["pool"]["value"] = "9000000001/3000000000"
        self.assertEqual(statuses(SHARE, data), ["holds"])

    def test_other_currencies_and_missing_values_are_kept(self):
        source = '''A tab has a total (EUR) and a limit (number, if any).
To waive a fee (EUR) on a tab:
  By the end, the tab's total is at least €0.
  Subtract the fee from the tab's total.
'''
        data = cases(source)
        case = data["cases"][0]
        self.assertEqual(case["status"], "reproduced")
        self.assertIsNone(case["inputs"]["tab"]["fields"]["limit"]["value"])
        self.assertEqual(case["inputs"]["fee"]["type"], "EUR")

    def test_a_verb_that_never_fails(self):
        data = cases(CHECK)
        self.assertEqual([case["status"] for case in data["cases"]], ["reproduced"])
        self.assertEqual(statuses(CHECK.replace('Fail because "bad".', "Stop."), data), ["holds"])

    def test_an_undecided_promise_has_no_invented_case(self):
        data = cases('To tag a note (text):\n  By the end, the note contains "ok".\n  Say the note.\n')
        case = data["cases"][0]
        if case["status"] != "inconclusive":
            self.skipTest("the prover decides this promise now")
        self.assertEqual((case["inputs"], case["facts"], case["shown"]), ({}, [], {}))

    def test_a_timeout_result_has_no_invented_case(self):
        results, _, compiler = prove_source(DEPOT)
        results[0].status, results[0].message = "unknown", "The prover ran out of time."
        case = _cases.collect(DEPOT, results, compiler)["cases"][0]
        self.assertEqual((case["status"], case["reason"]), ("inconclusive", "The prover ran out of time."))
        self.assertEqual((case["inputs"], case["facts"], case["shown"], case["observed"]), ({}, [], {}, None))

    def test_a_case_with_no_setup_is_symbolic_only(self):
        source = "A crate has a load (number) and some tags (list of text).\n" + DEPOT.split("\n\n", 2)[2]
        results, _, compiler = prove_source(source)
        results[0].witness = None
        case = _cases.collect(source, results, compiler)["cases"][0]
        self.assertEqual(case["status"], "symbolic only")
        self.assertTrue(case["reason"])
        self.assertEqual(statuses(source, _cases.collect(source, results, compiler)), ["skipped"])

    def test_recorded_judge_answers_replay_offline(self):
        for source in (SPAM, SIFT):
            with self.subTest(source=source):
                data = cases(source)
                self.assertEqual(data["cases"][0]["status"], "reproduced")
                self.assertTrue(data["cases"][0]["transcript"])
                self.assertEqual(statuses(source, data), ["still fails"])
                self.assertEqual(statuses(source.replace("Set the score to 0", "Set the score to 1"), data), ["holds"])

    def test_a_program_that_reaches_outside_is_skipped_with_a_reason(self):
        data = cases(DEPOT)
        outside = DEPOT + 'Write "x" to the file "out.txt".\n'
        found = _cases.recheck(outside, data)["results"]
        self.assertEqual([one["status"] for one in found], ["skipped", "skipped"])
        self.assertIn("files", found[0]["detail"])

    def test_code_that_no_longer_ends_is_inconclusive(self):
        data = cases(DEPOT)
        stuck = DEPOT.replace("  Subtract the amount from the reserve.",
                              "  While the reserve is at least $0:\n    Add $1 to the reserve.")
        self.assertEqual(statuses(stuck, data)[0], "inconclusive")

    def test_private_values_stay_out(self):
        source = '''A vault has a balance (USD) and a private code (text).
To drain a vault by an amount (USD):
  By the end, the vault's balance is at least $0.
  Subtract the amount from the vault's balance.
'''
        data = cases(source)
        case = data["cases"][0]
        self.assertEqual(case["status"], "private")
        self.assertEqual((case["inputs"], case["shown"], case["message"], case["transcript"]), ({}, {}, "", []))
        self.assertEqual(statuses(source, data), ["skipped"])

    def test_the_example_runs_as_an_ordinary_test(self):
        for source in (DEPOT, MOVE, CHECK, SIFT, SHARE):
            with self.subTest(source=source):
                compiler = compile_source(source, prove=False).compiler
                kept = "".join(_cases.example_text(compiler, case) + "\n" for case in cases(source)["cases"])
                self.assertIn('Example "', kept)
                self.assertTrue(compile_source(source + "\n" + kept, prove=False).test_report(0).failed)

    def test_damaged_files_and_other_versions_are_refused(self):
        good = cases(DEPOT)
        broken = [[], {}, {**good, "version": 2}, {**good, "version": True}, {**good, "format": "x"},
                  {**good, "cases": None}, {**good, "cases": [1]}]
        for change in (lambda c: c.pop("inputs"), lambda c: c.update(status="fixed"), lambda c: c["owner"].pop("roles"),
                       lambda c: c["inputs"]["amount"].update(value="one"), lambda c: c.pop("reason"),
                       lambda c: c["inputs"].clear() or c["inputs"].update(other={"type": "number", "value": "1"}),
                       lambda c: c["obligation"].update(shape="x")):
            data = copy.deepcopy(good)
            change(data["cases"][0])
            broken.append(data)
        for data in broken:
            with self.subTest(data=data), self.assertRaises(_cases.BadCases):
                _cases.recheck(DEPOT, data)


class ProofCaseCommands(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_write_recheck_and_export(self):
        with tempfile.TemporaryDirectory() as folder:
            program, kept = os.path.join(folder, "depot.english"), os.path.join(folder, "failures.json")

            def save(text):
                with open(program, "w", encoding="utf-8") as handle:
                    handle.write(text)
            save(DEPOT)
            plain = self.run_cli(program, "--prove")
            code, out, _ = self.run_cli(program, "--prove", "--write-cases", kept)
            self.assertEqual((code, plain[0]), (1, 1))
            self.assertIn("2 reproduced", out)
            self.assertEqual([line for line in out.splitlines() if not line.startswith("(Wrote")], plain[1].splitlines())
            self.assertEqual(self.run_cli(program, "--recheck-cases", kept)[0], 1)
            code, out, _ = self.run_cli(program, "--recheck-cases", kept, "--as-examples")
            self.assertEqual((code, out.count("Example ")), (0, 2))
            code, out, _ = self.run_cli(program, "--recheck-cases", kept, "--json")
            self.assertEqual((code, len(json.loads(out)["results"])), (1, 2))
            fixed = DEPOT.replace("Subtract the amount from", "Add the amount to").replace("Subtract 1 from", "Add 1 to")
            save(fixed)
            self.assertEqual(self.run_cli(program, "--recheck-cases", kept)[0], 0)
            save(fixed.replace("  By the end, the reserve is at least $0.\n", ""))
            self.assertEqual(self.run_cli(program, "--recheck-cases", kept)[0], 3)
            with open(kept, "w", encoding="utf-8") as handle:
                handle.write("{")
            code, _, err = self.run_cli(program, "--recheck-cases", kept)
            self.assertEqual(code, 1)
            self.assertIn("isn't JSON", err)


if __name__ == "__main__":
    unittest.main()
