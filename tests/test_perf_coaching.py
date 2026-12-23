from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from englishscript import compile_source
from englishscript.native.ir import lower_program
from englishscript.native.report import render_performance_report


REPO_ROOT = Path(__file__).resolve().parents[1]


def run_cli_report(source, *, filename="sample.english", native_args=None):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / filename
        path.write_text(source, encoding="utf-8")
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO_ROOT)
        if native_args is None:
            cmd = [sys.executable, "-m", "englishscript", str(path), "--report-perf"]
        else:
            rendered_args = [
                str(Path(folder) / arg[len("@TMP/"):]) if arg.startswith("@TMP/") else arg
                for arg in native_args
            ]
            cmd = [sys.executable, "-m", "englishscript", "native", str(path), *rendered_args, "--report-perf"]
        completed = subprocess.run(cmd, capture_output=True, text=True, env=env, check=False)
        return completed.returncode, completed.stdout, completed.stderr


def run_program(source):
    out = []
    compile_source(source).run(out=out.append, simulated=True)
    return out


class ReactiveSerializationCoachingTests(unittest.TestCase):
    def test_per_row_reaction_suggests_settled_and_applying_removes_warning(self):
        before = """An order has a price (money).
Let grand total be $0.
Whenever an order's price changes:
  Set grand total to the total price of orders.
There is an order called Alpha whose price is $10.
There is an order called Beta whose price is $20.
For each order:
  Add $10 to the order's price.
Say grand total.
"""
        after = before.replace(
            "Whenever an order's price changes:",
            "Whenever everything has settled:",
        )
        self.assertEqual(run_program(before), ["$50"])
        self.assertEqual(run_program(after), ["$50"])

        rc_before, out_before, err_before = run_cli_report(before)
        self.assertEqual(rc_before, 0, err_before)
        self.assertIn("Line 7: For each order:", out_before)
        self.assertIn('"Whenever an order\'s price changes" (line 3) runs again after each item', out_before)
        self.assertIn('Try this: Change "Whenever an order\'s price changes" (line 3) to "Whenever everything has settled:"', out_before)

        rc_after, out_after, err_after = run_cli_report(after)
        self.assertEqual(rc_after, 0, err_after)
        self.assertIn("Line 7: For each order:", out_after)
        self.assertNotIn("runs again after each item", out_after)
        self.assertNotIn("Try this: Change", out_after)

    def test_non_equivalent_per_row_reactions_do_not_suggest_settled(self):
        incremental = """An order has a price (money).
Let updates be 0.
Whenever an order's price changes:
  Add 1 to updates.
There is an order called Alpha whose price is $10.
For each order:
  Add $10 to the order's price.
"""
        per_row_subject = """An order has a price (money) and a tax (money).
Whenever an order's price changes:
  Set the order's tax to 10% of the order's price.
There is an order called Alpha whose price is $10 and whose tax is $0.
For each order:
  Add $10 to the order's price.
"""
        per_row_io = """An order has a price (money).
Whenever an order's price changes:
  Say "updated".
There is an order called Alpha whose price is $10.
For each order:
  Add $10 to the order's price.
"""
        loop_reads_reaction_write = """An order has a price (money).
Let grand total be $0.
Whenever an order's price changes:
  Set grand total to the total price of orders.
There is an order called Alpha whose price is $10.
For each order:
  Add $10 to the order's price.
  Say grand total.
"""
        for name, source in (
            ("incremental", incremental),
            ("per_row_subject", per_row_subject),
            ("per_row_io", per_row_io),
            ("loop_reads_reaction_write", loop_reads_reaction_write),
        ):
            with self.subTest(name):
                rc, out, err = run_cli_report(source)
                self.assertEqual(rc, 0, err)
                self.assertIn('"Whenever an order\'s price changes"', out)
                self.assertIn("runs again after each item", out)
                self.assertIn("has to stay as it is, because", out)
                self.assertNotIn("Try this: Change", out)

    def test_keep_is_named_and_reported_accurately_at_turn_end(self):
        source = """An order has a price (money) and a tax (money).
Keep each order's tax as 10% of its price.
There is an order called Alpha whose price is $10 and whose tax is $0.
For each order:
  Add $10 to the order's price.
"""
        rc, out, err = run_cli_report(source)
        self.assertEqual(rc, 0, err)
        self.assertIn('"Keep each order\'s tax as 10% of its price." (line 2)', out)
        self.assertIn("worked out once, after the loop", out)
        self.assertNotIn("Try this: Change", out)


class ParallelAliasingCoachingTests(unittest.TestCase):
    def test_list_at_the_same_time_reports_uniqueness_fallback_and_kind_group_removes_it(self):
        before = """A box has a count (number).
There is a box called Alpha whose count is 0.
There is a box called Beta whose count is 0.
Let selection be a list of Alpha and Beta.
For each box in selection at the same time:
  Add 1 to the box's count.
Say Alpha's count.
"""
        after = """A box has a count (number).
There is a box called Alpha whose count is 0.
There is a box called Beta whose count is 0.
For each box in all boxes at the same time:
  Add 1 to the box's count.
Say Alpha's count.
"""
        self.assertEqual(run_program(before), ["1"])
        self.assertEqual(run_program(after), ["1"])

        rc_before, out_before, err_before = run_cli_report(before)
        self.assertEqual(rc_before, 0, err_before)
        self.assertIn("Line 5: For each box in selection at the same time:", out_before)
        self.assertIn("first checks the list for repeats", out_before)
        self.assertIn("goes in order if a box is in it twice", out_before)
        self.assertIn('"For each box at the same time:"', out_before)

        rc_after, out_after, err_after = run_cli_report(after)
        self.assertEqual(rc_after, 0, err_after)
        self.assertIn("Line 4: For each box in all boxes at the same time:", out_after)
        self.assertNotIn("Try this:", out_after)
        self.assertNotIn("goes in order if a box is in it twice", out_after)

    def test_bounded_concurrency_set_and_scalar_parallel_safety(self):
        source = """A box has a count (number).
There is a box called Alpha whose count is 0.
Let selected (set of boxes) be an empty set of boxes.
Add Alpha to selected.
For each box in selected, at most 2 at a time:
  Add 1 to the box's count.
Let numbers be a list of 1, 2 and 3.
For each item in numbers at the same time:
  Let doubled be item * 2.
"""
        rc, out, err = run_cli_report(source)
        self.assertEqual(rc, 0, err)
        self.assertIn("up to 2 at a time", out)
        self.assertNotIn("repeats", out)


class LoopBoundsCoachingTests(unittest.TestCase):
    def test_refinement_bound_removes_runtime_check_in_loop(self):
        before = """A score is a number that is at least 0 and at most 100.
To adjust with a bonus (number):
  Let latest (score) be 0.
  Repeat 5 times:
    Set latest to the bonus.
"""
        after = before.replace("a bonus (number)", "a bonus (score)")

        rc_before, out_before, err_before = run_cli_report(before)
        self.assertEqual(rc_before, 0, err_before)
        self.assertIn("Line 4: Repeat 5 times:", out_before)
        self.assertIn("It checks ", out_before)
        self.assertIn("at least 0 and at most 100", out_before)
        self.assertIn('Declare "bonus" as (score)', out_before)

        rc_after, out_after, err_after = run_cli_report(after)
        self.assertEqual(rc_after, 0, err_after)
        self.assertNotIn("It checks ", out_after)
        self.assertNotIn('Declare "bonus"', out_after)

    def test_nonzero_bound_verifies_division_check_in_loop(self):
        before = """To scale by a divisor (number):
  Let last be 0.
  Repeat 5 times:
    Each time round, the divisor is the divisor.
    Set last to 100 / the divisor.
"""
        after = """To scale by a divisor (number):
  This verb works only when the divisor is at least 1.
  Let last be 0.
  Repeat 5 times:
    Each time round, the divisor is at least 1.
    Set last to 100 / the divisor.
"""
        rc_before, out_before, err_before = run_cli_report(before)
        self.assertEqual(rc_before, 0, err_before)
        self.assertIn('It divides by "divisor", which can be zero.', out_before)
        self.assertIn('This verb works only when the divisor is at least 1.', out_before)

        rc_after, out_after, err_after = run_cli_report(after)
        self.assertEqual(rc_after, 0, err_after)
        self.assertIn('It divides by "divisor", which is proved never to be zero.', out_after)
        self.assertNotIn("which can be zero", out_after)

    def test_kind_rule_bound_verifies_division_check_on_field(self):
        before = """A box has a count (number).
To inspect a box:
  Let last be 0.
  Repeat 5 times:
    Each time round, the box's count is the box's count.
    Set last to 100 / the box's count.
"""
        after = """A box has a count (number).
A box's count is always at least 1.
To inspect a box:
  Let last be 0.
  Repeat 5 times:
    Each time round, the box's count is at least 1.
    Set last to 100 / the box's count.
"""
        rc_before, out_before, err_before = run_cli_report(before)
        self.assertEqual(rc_before, 0, err_before)
        self.assertIn("be zero.", out_before)
        self.assertIn("A box's count is always at least 1.", out_before)

        rc_after, out_after, err_after = run_cli_report(after)
        self.assertEqual(rc_after, 0, err_after)
        self.assertIn("which is proved never to be zero", out_after)
        self.assertNotIn("which can be zero", out_after)


class LoopSummaryAndNativeHonestyTests(unittest.TestCase):
    def test_native_parallel_sum_vs_scalar_loop_summary(self):
        source = """Let total be 0.
Repeat 100 times:
  Add 1 to total.
Say total.
"""
        rc_par, out_par, err_par = run_cli_report(
            source, native_args=["--backend", "c11", "--workers", "4", "--emit-source", "@TMP/par.c"],
        )
        self.assertEqual(rc_par, 0, err_par)
        self.assertIn("Line 2: Repeat 100 times:", out_par)
        self.assertIn("shares the work between 4 workers", out_par)

        rc_seq, out_seq, err_seq = run_cli_report(
            source, native_args=["--backend", "c11", "--workers", "0", "--emit-source", "@TMP/seq.c"],
        )
        self.assertEqual(rc_seq, 0, err_seq)
        self.assertIn("Line 2: Repeat 100 times:", out_seq)
        self.assertIn("compiled to machine code that goes round once at a time", out_seq)
        self.assertNotIn("speedup", out_seq.lower().replace("no speedup", ""))

    def test_summary_covers_multiple_loop_forms_without_invented_metrics(self):
        source = """Let count be 0.
While count is less than 3:
  Add 1 to count.
Repeat 2 times:
  Add 1 to count.
Say count.
"""
        rc, out, err = run_cli_report(source)
        self.assertEqual(rc, 0, err)
        self.assertIn("Line 2: While count is less than 3:", out)
        self.assertIn("goes round one time after another", out)
        self.assertIn("Line 4: Repeat 2 times:", out)
        self.assertIn("no timings", out)
        self.assertIn("doesn't cover how lists are laid out in memory", out)

    def test_direct_report_without_program_stays_compatible(self):
        program = compile_source("Let total be 0.\nRepeat 5 times:\n  Add 1 to total.\nSay total.\n")
        rendered = render_performance_report(lower_program(program), backend="c11", optimize="O0", compiled=False)
        self.assertIn("What the program contains", rendered)
        self.assertIn("What this report cannot establish", rendered)


if __name__ == "__main__":
    unittest.main()
