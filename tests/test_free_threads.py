from __future__ import annotations

import random
import unittest
from fractions import Fraction
from unittest.mock import patch

from englishscript import EnglishError, compile_source
from englishscript import _free_threads as free_threads
from englishscript._thread_status import runtime_thread_status
from englishscript.runtime import ESMap, ESSet, RealValue, Thing


def run_program(source, *, threads=None, seed=0):
    out = []
    err = []
    free_threads.reset_last_dispatch()
    program = compile_source(source, prove=False)
    world = program.run(
        out=out.append,
        err=err.append,
        testing=True,
        simulated=True,
        seed=seed,
        threads=threads,
    )
    return out, err, world


def number_list_source(count):
    if count == 1:
        return "a list of 1"
    nums = [str(i) for i in range(1, count + 1)]
    return "a list of " + ", ".join(nums[:-1]) + " and " + nums[-1]


class FreeThreadedExecutionTests(unittest.TestCase):
    def test_heavy_numeric_loop_matches_between_1_and_16_threads(self):
        source = (
            f"Let samples be {number_list_source(32)}.\n"
            "Let factor be 7.\n"
            "For each n at pos in samples at the same time:\n"
            "  Let acc be n / 5.\n"
            "  Repeat 120 times:\n"
            "    Set acc to acc * factor / 9 + 3 / 7.\n"
            "    If acc is more than 50:\n"
            "      Set acc to acc / 13.\n"
            '  Say "{pos}:{acc}".\n'
        )
        out1, err1, _ = run_program(source, threads=1)
        used1 = free_threads.last_dispatch_used_threads()
        out16, err16, _ = run_program(source, threads=16)
        used16 = free_threads.last_dispatch_used_threads()
        self.assertEqual(out1, out16)
        self.assertEqual(err1, [])
        self.assertEqual(err16, [])
        self.assertFalse(used1)
        if free_threads.is_free_threaded_active():
            self.assertTrue(used16)
        else:
            self.assertFalse(used16)

    def test_thing_world_sharding_fields_marks_and_rules_match_1_and_16_threads(self):
        boxes = "\n".join(
            f'There is a box called B{i} whose seed is {i} and whose score is 0.'
            for i in range(1, 25)
        )
        source = (
            "A box has a seed (number) and a score (number).\n"
            "A box can be high.\n"
            "A box's score is never less than 0.\n"
            "A shop has a bonus (number).\n"
            "There is a shop called Main whose bonus is 11.\n"
            f"{boxes}\n"
            "For each box at the same time:\n"
            "  Let acc be the box's seed + Main's bonus.\n"
            "  Repeat 120 times:\n"
            "    Set acc to acc * 7 + 3.\n"
            "    If acc is more than 10000:\n"
            "      Set acc to acc - 9973.\n"
            "  Set the box's score to acc.\n"
            "  If acc is more than 5000:\n"
            "    Now the box is high.\n"
            '  Say "{the box}:{the box\'s score}".\n'
        )
        out1, _, w1 = run_program(source, threads=1)
        out16, _, w16 = run_program(source, threads=16)
        self.assertEqual(out1, out16)
        self.assertEqual(len(out16), 24)
        for i in range(1, 25):
            b1 = w1.named[f"b{i}"]
            b16 = w16.named[f"b{i}"]
            self.assertEqual(b1.fields, b16.fields)
            self.assertEqual(b1.marks, b16.marks)
            self.assertIs(type(b16.fields["score"]), Fraction)

    def test_helper_verb_and_workout_match_1_and_16_threads(self):
        source = (
            "To work out the mixed (number) of a seed (number):\n"
            "  Let v be the seed * 5 + 3.\n"
            "  Repeat 100 times:\n"
            "    Set v to v * 3 + 1.\n"
            "    If v is more than 5000:\n"
            "      Set v to v - 4999.\n"
            "  The answer is v.\n"
            "A box has a seed (number) and a score (number).\n"
            "To update a box:\n"
            "  Let m be the mixed of the box's seed.\n"
            "  Set the box's score to m.\n"
            + "\n".join(f"There is a box called B{i} whose seed is {i} and whose score is 0." for i in range(1, 21))
            + "\n"
            "For each box at the same time:\n"
            "  Update the box.\n"
            '  Say "{the box}:{the box\'s score}".\n'
        )
        out1, _, w1 = run_program(source, threads=1)
        out16, _, w16 = run_program(source, threads=16)
        self.assertEqual(out1, out16)
        for i in range(1, 21):
            self.assertEqual(w1.named[f"b{i}"].fields, w16.named[f"b{i}"].fields)

    def test_random_numbers_are_identical_with_1_and_16_threads(self):
        source = (
            "Use the random library.\n"
            "Seed randomness with 42.\n"
            f"Let samples be {number_list_source(24)}.\n"
            "For each n in samples at the same time:\n"
            "  Let acc be 0.\n"
            "  Repeat 80 times:\n"
            "    Draw a whole number from 1 to 1000 and let r be the result.\n"
            "    Set acc to acc + r.\n"
            "  Draw a chance and let p be the result.\n"
            '  Say "{n}:{acc}:{p}".\n'
            "Draw a whole number from 1 to 100000 and let after be the result.\n"
            'Say "after:{after}".\n'
        )
        out1, _, w1 = run_program(source, threads=1, seed=42)
        out16, _, w16 = run_program(source, threads=16, seed=42)
        self.assertEqual(out1, out16)
        self.assertEqual(w1.rng_state, w16.rng_state)
        self.assertGreater(len(set(out16[:-1])), 1)

    def test_seed_randomness_inside_parallel_loop_stays_refused(self):
        source = (
            "Use the random library.\n"
            "Let samples be a list of 1 and 2.\n"
            "For each n in samples at the same time:\n"
            "  Seed randomness with n.\n"
        )
        with self.assertRaises(EnglishError):
            compile_source(source, prove=False)

    def test_failure_is_chosen_by_lowest_item_and_higher_items_do_not_leak(self):
        boxes = "\n".join(
            f"There is a box called B{i} whose seed is {i} and whose score is 0."
            for i in range(1, 25)
        )
        source = (
            "A box has a seed (number) and a score (number).\n"
            f"{boxes}\n"
            "For each box at pos in boxes at the same time:\n"
            "  Let acc be the box's seed.\n"
            "  Repeat 100 times:\n"
            "    Set acc to acc + 1.\n"
            '  Say "before:{pos}".\n'
            "  If pos is 5 or pos is 12 or pos is 19:\n"
            "    Let bad be 1 / 0.\n"
            "  Set the box's score to acc.\n"
            '  Say "done:{pos}".\n'
        )
        out1, out16 = [], []
        err_msg1 = err_msg16 = None
        w1 = w16 = None
        p = compile_source(source, prove=False)
        try:
            w1 = p.run(out=out1.append, testing=True, simulated=True, threads=1)
        except EnglishError as exc:
            err_msg1 = str(exc)
        try:
            w16 = p.run(out=out16.append, testing=True, simulated=True, threads=16)
        except EnglishError as exc:
            err_msg16 = str(exc)
        self.assertIsNotNone(err_msg1)
        self.assertEqual(err_msg1, err_msg16)
        self.assertEqual(out1, out16)
        self.assertIn("before:5", out16)
        self.assertNotIn("done:5", out16)
        self.assertNotIn("before:6", out16)
        self.assertIsNone(w1)
        self.assertIsNone(w16)

    def test_rule_failure_picks_lowest_item_and_try_rolls_back(self):
        boxes = "\n".join(
            f"There is a box called B{i} whose cap is 10."
            for i in range(1, 21)
        )
        source = (
            "A box has a cap (number).\n"
            "A box's cap is never less than 0.\n"
            f"{boxes}\n"
            "Try:\n"
            "  For each box at pos in boxes at the same time:\n"
            "    Let v be pos.\n"
            "    Repeat 100 times:\n"
            "      Set v to v + 1.\n"
            "    If pos is 4 or pos is 11:\n"
            "      Set the box's cap to -pos.\n"
            "    Otherwise:\n"
            "      Set the box's cap to v.\n"
            "If that fails:\n"
            '  Say "caught:{the problem}".\n'
            'Say "{B1\'s cap}:{B4\'s cap}:{B11\'s cap}".\n'
        )
        out1, _, _ = run_program(source, threads=1)
        out16, _, _ = run_program(source, threads=16)
        self.assertEqual(out1, out16)
        self.assertEqual(out16[-1], "10:10:10")
        self.assertIn("break a rule", out16[0])

        direct_source = (
            "A box has a cap (number).\n"
            "A box's cap is never less than 0.\n"
            f"{boxes}\n"
            "For each box at pos in boxes at the same time:\n"
            "  Let v be pos.\n"
            "  Repeat 100 times:\n"
            "    Set v to v + 1.\n"
            "  If pos is 4 or pos is 11:\n"
            "    Set the box's cap to -pos.\n"
            "  Otherwise:\n"
            "    Set the box's cap to v.\n"
        )
        p = compile_source(direct_source, prove=False)
        with self.assertRaises(EnglishError) as ctx1:
            p.run(out=lambda _: None, testing=True, simulated=True, threads=1)
        with self.assertRaises(EnglishError) as ctx16:
            p.run(out=lambda _: None, testing=True, simulated=True, threads=16)
        self.assertEqual(ctx1.exception.hint, ctx16.exception.hint)
        self.assertIn("B4", ctx16.exception.hint)

    def test_duplicate_thing_list_runs_in_order_even_above_threshold(self):
        source = (
            "A box has a count (number).\n"
            "There is a box called B whose count is 0.\n"
            "Let selection be a list of B, B, B, B, B, B, B, B, B, B, B and B.\n"
            "For each box at pos in selection at the same time:\n"
            "  Let acc be 0.\n"
            "  Repeat 200 times:\n"
            "    Set acc to acc + 1.\n"
            "  Set the box's count to the box's count * 2 + pos.\n"
            'Say "{B\'s count}".\n'
        )
        out1, _, _ = run_program(source, threads=1)
        out16, _, _ = run_program(source, threads=16)
        self.assertEqual(out1, out16)
        expected = 0
        for pos in range(1, 13):
            expected = expected * 2 + pos
        self.assertEqual(out16, [f"{expected:,}"])

    def test_small_loop_does_not_dispatch_to_threads(self):
        source = (
            "Let samples be a list of 1, 2, 3 and 4.\n"
            "For each n in samples at the same time:\n"
            "  Let doubled be n * 2.\n"
            '  Say "{doubled}".\n'
        )
        out, err, _ = run_program(source, threads=16)
        self.assertEqual(out, ["2", "4", "6", "8"])
        self.assertEqual(err, [])
        self.assertFalse(free_threads.last_dispatch_used_threads())

    def test_gil_reenabled_emits_clear_warning_once_and_runs_serially(self):
        source = (
            f"Let samples be {number_list_source(16)}.\n"
            "For each n in samples at the same time:\n"
            "  Let acc be n.\n"
            "  Repeat 100 times:\n"
            "    Set acc to acc + 1.\n"
            '  Say "{acc}".\n'
            "For each n in samples at the same time:\n"
            "  Let acc be n.\n"
            "  Repeat 100 times:\n"
            "    Set acc to acc + 2.\n"
            '  Say "{acc}".\n'
        )
        reenabled = runtime_thread_status(gil_query=lambda: True, free_threaded_build=True)
        with patch("englishscript._free_threads.runtime_thread_status", return_value=reenabled):
            out, err, _ = run_program(source, threads=8)
            self.assertFalse(free_threads.last_dispatch_used_threads())
        self.assertEqual(len(out), 32)
        self.assertEqual(len(err), 1)
        self.assertIn("lock", err[0].lower())
        self.assertIn("library", err[0].lower())

    def test_ordinary_gil_python_emits_no_warning_and_dispatches_no_threads(self):
        source = (
            f"Let samples be {number_list_source(16)}.\n"
            "For each n in samples at the same time:\n"
            "  Let acc be n.\n"
            "  Repeat 100 times:\n"
            "    Set acc to acc + 1.\n"
            '  Say "{acc}".\n'
        )
        legacy = runtime_thread_status(gil_query=lambda: True, free_threaded_build=False)
        with patch("englishscript._free_threads.runtime_thread_status", return_value=legacy):
            out, err, _ = run_program(source, threads=8)
            self.assertFalse(free_threads.last_dispatch_used_threads())
        self.assertEqual(len(out), 16)
        self.assertEqual(err, [])

    def test_concurrency_limit_and_reactions_fallback_stay_exact(self):
        source_with_reaction = (
            "An alarm has a level (number).\n"
            "An alarm can be active.\n"
            "Whenever an alarm becomes active:\n"
            '  Say "alarm".\n'
            "A box has a score (number).\n"
            + "\n".join(f"There is a box called B{i} whose score is 0." for i in range(1, 13))
            + "\n"
            "For each box at pos in boxes, at most 2 at a time:\n"
            "  Let acc be pos.\n"
            "  Repeat 100 times:\n"
            "    Set acc to acc + 1.\n"
            "  Set the box's score to acc.\n"
            '  Say "{the box}:{the box\'s score}".\n'
        )
        out1, _, w1 = run_program(source_with_reaction, threads=1)
        out16, _, w16 = run_program(source_with_reaction, threads=16)
        self.assertEqual(out1, out16)
        self.assertFalse(free_threads.last_dispatch_used_threads())
        for i in range(1, 13):
            self.assertEqual(w1.named[f"b{i}"].fields, w16.named[f"b{i}"].fields)

        source_bounded = (
            f"Let samples be {number_list_source(16)}.\n"
            "For each n in samples, at most 2 at a time:\n"
            "  Let acc be n.\n"
            "  Repeat 120 times:\n"
            "    Set acc to acc * 3 + 1.\n"
            "    If acc is more than 1000:\n"
            "      Set acc to acc - 997.\n"
            '  Say "{n}:{acc}".\n'
        )
        b1, _, _ = run_program(source_bounded, threads=1)
        b16, _, _ = run_program(source_bounded, threads=16)
        self.assertEqual(b1, b16)
        if free_threads.is_free_threaded_active():
            self.assertTrue(free_threads.last_dispatch_used_threads())

    def test_random_pick_and_shuffle_match_1_and_16_threads(self):
        source = (
            "Use the random library.\n"
            "Seed randomness with 99.\n"
            f"Let samples be {number_list_source(20)}.\n"
            "For each n in samples at the same time:\n"
            "  Let deck be a list of 1, 2, 3, 4 and 5.\n"
            "  Repeat 60 times:\n"
            "    Shuffle deck.\n"
            "  Pick from deck and let chosen be the result.\n"
            '  Say "{n}:{chosen}".\n'
        )
        out1, _, w1 = run_program(source, threads=1, seed=99)
        out16, _, w16 = run_program(source, threads=16, seed=99)
        self.assertEqual(out1, out16)
        self.assertEqual(w1.rng_state, w16.rng_state)

    def test_outer_add_and_subtract_numbers_money_percent_merge_exactly(self):
        source = (
            "A cell has a value (number) and a result (number).\n"
            "A cell can be done.\n"
            "Repeat 80 times:\n"
            "  There is a new cell whose value is 7 and whose result is 0.\n"
            "Let the sum be 0.\n"
            "Let total cash be $100.\n"
            "Let total rate be 10%.\n"
            "For each cell at pos in cells at the same time:\n"
            "  Let x be the cell's value + pos.\n"
            "  Repeat 120 times:\n"
            "    Set x to the remainder of (x * 1,103,515,245 + 12,345) divided by 2,147,483,648.\n"
            "  Set the cell's result to x / 3.\n"
            "  Now the cell is done.\n"
            "  Add x to the sum.\n"
            "  If pos is more than 40:\n"
            "    Add $2.50 to total cash.\n"
            "    Add 1% to total rate.\n"
            "  Otherwise:\n"
            "    Subtract $1.25 from total cash.\n"
            "    Subtract 2% from total rate.\n"
            "Say the sum.\n"
            "Say total cash.\n"
            "Say total rate.\n"
            "Say the number of done cells.\n"
        )
        out1, _, w1 = run_program(source, threads=1)
        for nt in (2, 7, 16):
            out_n, _, w_n = run_program(source, threads=nt)
            self.assertEqual(out1, out_n)
            self.assertEqual(w1.globals.vars["sum"], w_n.globals.vars["sum"])
            self.assertEqual(w1.globals.vars["total cash"], w_n.globals.vars["total cash"])
            self.assertEqual(w1.globals.vars["total rate"], w_n.globals.vars["total rate"])
            self.assertIs(type(w_n.globals.vars["sum"]), Fraction)
            if free_threads.is_free_threaded_active():
                self.assertTrue(free_threads.last_dispatch_used_threads())
        self.assertEqual(out1[-1], "80")

    def test_outer_thing_property_add_approx_add_and_inner_try_fall_back_serially(self):
        outer_thing_src = (
            "A cell has a seed (number).\n"
            "A shop has a ledger (number).\n"
            "There is a shop called Main whose ledger is 5.\n"
            "Repeat 16 times:\n"
            "  There is a new cell whose seed is 3.\n"
            "For each cell at the same time:\n"
            "  Let x be the cell's seed.\n"
            "  Repeat 120 times:\n"
            "    Set x to x + 1.\n"
            "  Add x to Main's ledger.\n"
            'Say "{Main\'s ledger}".\n'
        )
        o1, _, _ = run_program(outer_thing_src, threads=1)
        o16, _, _ = run_program(outer_thing_src, threads=16)
        self.assertEqual(o1, o16)
        self.assertFalse(free_threads.last_dispatch_used_threads())

        approx_src = (
            f"Let samples be {number_list_source(16)}.\n"
            "Let approx sum be the square root of 2.\n"
            "For each n in samples at the same time:\n"
            "  Let x be n.\n"
            "  Repeat 120 times:\n"
            "    Set x to x + 1.\n"
            "  Add the square root of 3 to approx sum.\n"
            'Say "{approx sum}".\n'
        )
        a1, _, _ = run_program(approx_src, threads=1)
        a16, _, _ = run_program(approx_src, threads=16)
        self.assertEqual(a1, a16)
        self.assertFalse(free_threads.last_dispatch_used_threads())

        inner_try_src = (
            f"Let samples be {number_list_source(16)}.\n"
            "For each n in samples at the same time:\n"
            "  Let x be n.\n"
            "  Repeat 120 times:\n"
            "    Set x to x + 1.\n"
            "  Try:\n"
            "    Let bad be 1 / 0.\n"
            "  If that fails:\n"
            '    Say "ok:{n}".\n'
        )
        t1, _, _ = run_program(inner_try_src, threads=1)
        t16, _, _ = run_program(inner_try_src, threads=16)
        self.assertEqual(t1, t16)
        self.assertFalse(free_threads.last_dispatch_used_threads())

    def test_outer_list_set_and_overwrite_conflicts_stay_refused(self):
        cases = [
            (
                "Let bag be a list of 1.\n"
                "Let samples be a list of 2 and 3.\n"
                "For each n in samples at the same time:\n"
                "  Add n to bag.\n"
            ),
            (
                "Let seen be a set of 1.\n"
                "Let samples be a list of 2 and 3.\n"
                "For each n in samples at the same time:\n"
                "  Add n to seen.\n"
            ),
            (
                "Let last be 0.\n"
                "Let samples be a list of 2 and 3.\n"
                "For each n in samples at the same time:\n"
                "  Set last to n.\n"
            ),
            (
                "A note has a code (number).\n"
                "Let samples be a list of 2 and 3.\n"
                "For each n in samples at the same time:\n"
                "  There is a new note whose code is n.\n"
            ),
        ]
        for source in cases:
            with self.assertRaises(EnglishError):
                compile_source(source, prove=False)

    def test_seeded_random_loop_bodies_match_across_1_2_7_and_16_threads(self):
        def norm(value):
            if value is None or isinstance(value, (bool, int, float, str)):
                return (type(value).__name__, value)
            if isinstance(value, Fraction):
                return ("Fraction", type(value) is Fraction, value.numerator, value.denominator)
            if isinstance(value, RealValue):
                return ("RealValue", repr(value.value))
            if isinstance(value, Thing):
                return ("Thing", value.kind, value.name, value.serial)
            if isinstance(value, (tuple, list)):
                return (type(value).__name__, tuple(norm(x) for x in value))
            if isinstance(value, ESSet):
                return ("ESSet", tuple(norm(x) for x in value.items))
            if isinstance(value, ESMap):
                return ("ESMap", tuple((norm(k), norm(v)) for k, v in value.pairs))
            return (type(value).__name__, repr(value))

        def snap(world):
            if world is None:
                return None
            return (
                tuple((k, norm(v)) for k, v in sorted(world.globals.vars.items())),
                tuple(
                    (
                        t.kind,
                        t.name,
                        t.serial,
                        t.removed,
                        tuple((fk, norm(fv)) for fk, fv in sorted(t.fields.items())),
                        tuple(sorted(t.marks)),
                    )
                    for kind in sorted(world.things)
                    for t in world.things[kind]
                ),
                world.rng_state,
            )

        def build(seed):
            rng = random.Random(seed)
            lines = [
                "A cell has a seed (number), a score (number), a fee (money), a bonus (percent) and a tag (text).",
                "A cell can be done.",
                "A cell can be flagged.",
            ]
            with_rule = rng.random() < 0.5
            if with_rule:
                lines.append("A cell's score is never less than 0.")
            lines.extend([
                "A shop has a ledger (number).",
                "There is a shop called Main whose ledger is 15.",
                "To work out the mixed (number) of a raw (number):",
                "  Let v be the raw * 3 + 1.",
                "  Repeat 25 times:",
                "    Set v to the remainder of (v * 7 + 5) divided by 503.",
                "  The answer is v.",
                "Let verb total be 0.",
                "To process a cell:",
                "  Let t be the cell's seed + 2.",
                "  Repeat 20 times:",
                "    Set t to t + 3.",
                "  Add t to the cell's score.",
                "  Add t to verb total.",
            ])
            for i in range(1, 13):
                lines.append(
                    f'There is a cell called C{i} whose seed is {rng.randint(1, 20)}, '
                    f'whose score is 10, whose fee is ${i}, whose bonus is {i}% and whose tag is "c{i}".'
                )
            lines.extend([
                f"Let threshold be {rng.randint(5, 15)}.",
                f"Let active flag be {'yes' if rng.random() < 0.5 else 'no'}.",
                "Let total num be 20.",
                "Let total cash be $50.",
                "Let total pct be 5%.",
            ])
            wrap_try = rng.random() < 0.5
            indent = "  " if wrap_try else ""
            if wrap_try:
                lines.append("Try:")
            lines.append(indent + "For each cell at pos in cells at the same time:")
            bi = indent + "  "
            lines.extend([
                bi + "Let acc be the cell's seed + 1.",
                bi + "Repeat 80 times:",
                bi + "  Set acc to the remainder of (acc * 17 + 13) divided by 997.",
            ])
            if rng.random() < 0.6:
                lines.append(bi + "Set acc to acc + the mixed of the cell's seed.")
            if rng.random() < 0.6:
                lines.append(bi + "Process the cell.")
            if rng.random() < 0.5:
                lines.append(bi + "If active flag is yes:")
                lines.append(bi + "  Now the cell is done.")
                lines.append(bi + "  Add acc to total num.")
                lines.append(bi + "Otherwise:")
                lines.append(bi + "  Now the cell is flagged.")
                lines.append(bi + "  Subtract acc from total num.")
            else:
                lines.append(bi + "Now the cell is done.")
                lines.append(bi + "Add acc to total num.")
            if rng.random() < 0.5:
                lines.append(bi + "Add the cell's fee to total cash.")
            else:
                lines.append(bi + "Subtract $1.50 from total cash.")
            if rng.random() < 0.5:
                lines.append(bi + "Add the cell's bonus to total pct.")
            else:
                lines.append(bi + "Subtract 2% from total pct.")
            if rng.random() < 0.2:
                lines.append(bi + "Add 1 to Main's ledger.")
            if rng.random() < 0.15:
                lines.extend([
                    bi + "Try:",
                    bi + "  Let bad be 1 / 0.",
                    bi + "If that fails:",
                    bi + '  Say "inner".',
                ])
            if with_rule and rng.random() < 0.3:
                lines.append(bi + "If pos is 4 or pos is 10:")
                lines.append(bi + "  Set the cell's score to -3.")
            if rng.random() < 0.25:
                lines.append(bi + "If pos is 5 or pos is 11:")
                lines.append(bi + "  Let bad be 1 / 0.")
            lines.append(bi + 'Say "{pos}:{the cell}:{acc}".')
            if wrap_try:
                lines.append("If that fails:")
                lines.append('  Say "caught:{the problem}".')
            lines.extend([
                'Say "num:{total num}|cash:{total cash}|pct:{total pct}|done:{the number of done cells}".',
            ])
            return "\n".join(lines) + "\n"

        def execute(source, threads):
            prog = compile_source(source, prove=False)
            out = []
            try:
                world = prog.run(out=out.append, testing=True, simulated=True, seed=7, threads=threads)
                return out, None, None, snap(world)
            except EnglishError as exc:
                return out, str(exc), exc.hint, None

        for seed in range(24):
            src = build(seed)
            base = execute(src, 1)
            for nt in (2, 7, 16):
                self.assertEqual(base, execute(src, nt), f"Mismatch for seed={seed} threads={nt}")

    def test_nested_parallel_loops_do_not_deadlock(self):
        source = (
            f"Let outer be {number_list_source(8)}.\n"
            "Let inner be a list of 1, 2, 3 and 4.\n"
            "For each x in outer at the same time:\n"
            "  Let acc be x.\n"
            "  Repeat 120 times:\n"
            "    Set acc to acc + 1.\n"
            "  For each y in inner at the same time:\n"
            "    Let total be acc + y.\n"
            '    Say "{x}:{y}:{total}".\n'
        )
        out1, _, _ = run_program(source, threads=1)
        out16, _, _ = run_program(source, threads=16)
        self.assertEqual(out1, out16)
        self.assertEqual(len(out16), 32)


if __name__ == "__main__":
    unittest.main()
