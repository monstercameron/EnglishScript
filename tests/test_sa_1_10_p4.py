import unittest

import englishscript
from englishscript import EnglishError, prove_source, run_source
from englishscript.linter import lint


def _ver_tuple(v):
    return tuple(int(p) for p in v.split(".")[:3])


def _run(src, **kw):
    out = []
    run_source(src, out=out.append, **kw)
    return out


class TestP4DeclarativeConstraintSolving(unittest.TestCase):
    def test_version_at_least_1_10(self):
        self.assertGreaterEqual(_ver_tuple(englishscript.__version__), (1, 10, 0))
        self.assertGreaterEqual(_ver_tuple(englishscript.SYNTAX_VERSION), (1, 10, 0))

    def test_canonical_integer_maximize_and_lint(self):
        src = "\n".join([
            "EnglishScript 1.10.",
            "Find a quantity (whole number between 1 and 10) where:",
            "  The quantity is at least 3.",
            "  The quantity * 2 is at most 14.",
            "Maximize the quantity.",
            "If none exists:",
            '  Fail because "No valid quantity.".',
            "Say quantity.",
        ])
        self.assertEqual(_run(src), ["7"])
        self.assertEqual(lint(src), [])

    def test_continuous_rational_money_percent_time(self):
        src = "\n".join([
            "EnglishScript 1.10.",
            "Find a budget (USD between $0 and $100) and a split (percent between 0% and 100%) where:",
            "  The budget is at most $75.",
            "  The split is at most 50%.",
            "Maximize the budget.",
            "If none exists:",
            '  Fail because "none".',
            "Say budget.",
            "Find a wait (time between 0 minutes and 60 minutes) where:",
            "  The wait is at least 15 minutes.",
            "  The wait is at most 45 minutes.",
            "Minimize the wait.",
            "If none exists:",
            '  Fail because "none".',
            "Say wait.",
        ])
        out = _run(src)
        self.assertEqual(out[0], "$75")
        self.assertEqual(out[1], "900 seconds")

    def test_multi_var_prefer_lexicographic_and_all_different(self):
        src = "\n".join([
            "EnglishScript 1.10.",
            "Find an x (whole number between 1 and 5) and a y (whole number between 1 and 5) where:",
            "  x + y is 6.",
            "  x and y are all different.",
            "Prefer:",
            "  The largest x.",
            "  The smallest y.",
            "If none exists:",
            '  Fail because "none".',
            "Say x.",
            "Say y.",
        ])
        self.assertEqual(_run(src), ["5", "1"])

    def test_bounded_refinement_and_choice_set(self):
        src = "\n".join([
            "EnglishScript 1.10.",
            "A tier is one of bronze, silver or gold.",
            "A quantity is a whole number between 1 and 10.",
            "Find a q (quantity) and a chosen (tier) where:",
            "  q is at least 4.",
            "  q is at most 8.",
            "  chosen is not bronze.",
            "Maximize q.",
            "If none exists:",
            '  Fail because "none".',
            "Say q.",
            "Say chosen.",
        ])
        self.assertEqual(_run(src), ["8", "silver"])

    def test_finite_map_assignment_with_foreach_and_all_different(self):
        src = "\n".join([
            "EnglishScript 1.10.",
            "A task has a title (text).",
            "A worker is one of Alice, Bob or Carol.",
            'There is a task called Alpha whose title is "Alpha".',
            'There is a task called Beta whose title is "Beta".',
            "Find an assignment (map from all tasks to worker) where:",
            "  All values of assignment are different.",
            "  For each t in all tasks:",
            "    The entry for t in assignment is not Carol.",
            "If none exists:",
            '  Fail because "no schedule".',
            "Say the entry for Alpha in assignment.",
            "Say the entry for Beta in assignment.",
        ])
        self.assertEqual(_run(src), ["Alice", "Bob"])

    def test_finite_subset_with_discrete_objective(self):
        src = "\n".join([
            "EnglishScript 1.10.",
            "A task has a cost (number).",
            "There is a task called Alpha whose cost is 3.",
            "There is a task called Beta whose cost is 4.",
            "There is a task called Gamma whose cost is 6.",
            "Find a chosen (set of tasks) where:",
            "  The total cost of chosen is at most 8.",
            "Maximize the number of items in chosen.",
            "If none exists:",
            '  Fail because "none".',
            "Say the number of items in chosen.",
        ])
        self.assertEqual(_run(src), ["2"])

    def test_single_var_infeasible_without_if_none_exists_gives_nothing(self):
        src = "\n".join([
            "EnglishScript 1.10.",
            "Find a quantity (whole number between 1 and 5) where:",
            "  The quantity is at least 9.",
            "If quantity is nothing:",
            '  Say "none found".',
        ])
        self.assertEqual(_run(src), ["none found"])

    def test_multi_var_without_if_none_exists_refused(self):
        src = "\n".join([
            "EnglishScript 1.10.",
            "Let goal be 6.",
            "Find an x (whole number between 1 and 5) and a y (whole number between 1 and 5) where:",
            "  x + y is goal.",
            "Say x.",
        ])
        with self.assertRaises(EnglishError) as ctx:
            _run(src)
        self.assertIn("If none exists", ctx.exception.message)

    def test_within_steps_search_limit_recoverable(self):
        src = "\n".join([
            "EnglishScript 1.10.",
            "Try:",
            "  Find a v1 (whole number between 1 and 10), a v2 (whole number between 1 and 10), a v3 (whole number between 1 and 10) and a v4 (whole number between 1 and 10) within 1 step where:",
            "    v1 + v2 + v3 + v4 is 20.",
            "    v1, v2, v3 and v4 are all different.",
            "    v1 * 2 + v2 * 3 + v3 * 5 + v4 * 7 is 97.",
            "  If none exists:",
            '    Say "impossible".',
            "If that fails because of a search limit:",
            '  Say "hit limit".',
        ])
        self.assertEqual(_run(src), ["hit limit"])

    def test_refuses_side_effects_and_ai_inside_where(self):
        bad_direct = "\n".join([
            "EnglishScript 1.10.",
            "Let total be 0.",
            "Find an x (whole number between 1 and 5) where:",
            "  Set total to 1.",
            "  x is at least 1.",
            "Say x.",
        ])
        with self.assertRaises(EnglishError) as ctx:
            _run(bad_direct)
        self.assertIn("Only pure System 0 rules", ctx.exception.message)

        bad_workout = "\n".join([
            "EnglishScript 1.10.",
            "To work out the dated score (number) of a n (number):",
            "  Let d be today.",
            "  If d is today:",
            "    The answer is n + 1.",
            "  The answer is n.",
            "Find an x (whole number between 1 and 5) where:",
            "  The dated score of x is at least 1.",
            "Say x.",
        ])
        with self.assertRaises(EnglishError) as ctx2:
            _run(bad_workout)
        self.assertIn("Only pure System 0 rules", ctx2.exception.message)

    def test_refuses_nonlinear_multiplication_division_and_power(self):
        for rule in [
            "  x * y is at least 4.",
            "  10 / x is at least 2.",
            "  x raised to the power of 2 is at least 4.",
        ]:
            src = "\n".join([
                "EnglishScript 1.10.",
                "Find an x (whole number between 1 and 5) and a y (whole number between 1 and 5) where:",
                rule,
                "If none exists:",
                '  Fail because "none".',
                "Say x.",
            ])
            with self.assertRaises(EnglishError):
                _run(src)

    def test_refuses_unbounded_domain(self):
        for bad_type in ["number", "text"]:
            src = "\n".join([
                "EnglishScript 1.10.",
                f"Find an x ({bad_type}) where:",
                "  x is x.",
                "Say x.",
            ])
            with self.assertRaises(EnglishError) as ctx:
                _run(src)
            self.assertIn("finite range", ctx.exception.message)

    def test_refuses_strict_inequality_on_continuous_objective(self):
        src = "\n".join([
            "EnglishScript 1.10.",
            "Find an x (number between 0 and 10) where:",
            "  x is less than 5.",
            "Maximize x.",
            "If none exists:",
            '  Fail because "none".',
            "Say x.",
        ])
        with self.assertRaises(EnglishError) as ctx:
            _run(src)
        self.assertIn("continuous range", ctx.exception.message)

    def test_refuses_stray_clauses(self):
        for line in [
            "If none exists:\n  Say 1.",
            "Maximize 5.",
            "Minimize 5.",
            "Prefer:\n  The largest 5.",
        ]:
            src = "EnglishScript 1.10.\n" + line + "\n"
            with self.assertRaises(EnglishError):
                _run(src)

    def test_spark_privacy_propagation_on_result_and_feasibility_channel(self):
        src_val = "\n".join([
            "EnglishScript 1.10.",
            "A person has a private secret limit (number).",
            "A log has a pub (number).",
            "There is a person called Alice whose secret limit is 7.",
            "There is a log called L whose pub is 0.",
            "Find a quantity (whole number between 1 and 10) where:",
            "  The quantity is at most Alice's secret limit.",
            "Maximize the quantity.",
            "If quantity is not nothing:",
            "  Set L's pub to quantity.",
        ])
        with self.assertRaises(EnglishError) as ctx:
            _run(src_val)
        self.assertIn("private", ctx.exception.message.lower())
        self.assertNotIn("is not a type", ctx.exception.message.lower())

        src_none = "\n".join([
            "EnglishScript 1.10.",
            "A person has a private secret limit (number).",
            "A log has a pub (number).",
            "There is a person called Alice whose secret limit is 0.",
            "There is a log called L whose pub is 0.",
            "Find a quantity (whole number between 1 and 10) where:",
            "  The quantity is at most Alice's secret limit.",
            "If none exists:",
            "  Set L's pub to 1.",
        ])
        with self.assertRaises(EnglishError) as ctx2:
            _run(src_none)
        self.assertIn("private", ctx2.exception.message.lower())
        self.assertNotIn("is not a type", ctx2.exception.message.lower())

        src_exit = "\n".join([
            "EnglishScript 1.10.",
            "A person has a private secret limit (number).",
            "A log has a pub (number).",
            "There is a person called Alice whose secret limit is 5.",
            "There is a log called L whose pub is 0.",
            "Find a quantity (whole number between 1 and 10) where:",
            "  The quantity is at most Alice's secret limit.",
            "If none exists:",
            '  Fail because "none".',
            "Set L's pub to 1.",
        ])
        with self.assertRaises(EnglishError) as ctx3:
            _run(src_exit)
        self.assertIn("private", ctx3.exception.message.lower())
        self.assertNotIn("is not a type", ctx3.exception.message.lower())

        src_try_bound = "\n".join([
            "EnglishScript 1.10.",
            "A person has a private secret limit (number).",
            "A log has a pub (number).",
            "There is a person called Alice whose secret limit is 10.",
            "There is a log called L whose pub is 0.",
            "Let secret be Alice's secret limit.",
            "Try:",
            "  Find a v1 (whole number between 1 and secret), a v2 (whole number between 1 and 10), a v3 (whole number between 1 and 10) and a v4 (whole number between 1 and 10) within 1 step where:",
            "    v1 + v2 + v3 + v4 is 20.",
            "    v1, v2, v3 and v4 are all different.",
            "    v1 * 2 + v2 * 3 + v3 * 5 + v4 * 7 is 97.",
            "  If none exists:",
            "    Let dummy be 1.",
            "If that fails because of a search limit:",
            "  Set L's pub to 1.",
        ])
        with self.assertRaises(EnglishError) as ctx4:
            _run(src_try_bound)
        self.assertIn("private", ctx4.exception.message.lower())

    def test_e5_integrity_propagation_from_opinion_in_where(self):
        src = "\n".join([
            "EnglishScript 1.10.",
            "A report has a verified cap (verified evidence of number, if any).",
            "There is a report called R whose verified cap is nothing.",
            'Ask the model "Pick a cap" and let guess (number) be the reply.',
            "Find a quantity (whole number between 1 and 10) where:",
            "  The quantity is at most guess.",
            "If none exists:",
            '  Fail because "none".',
            "Establish R's verified cap using quantity.",
        ])
        with self.assertRaises(EnglishError) as ctx:
            _run(src)
        self.assertIn("opinion", ctx.exception.message.lower())

        src_try_op = "\n".join([
            "EnglishScript 1.10.",
            "A report has a verified cap (verified evidence of number, if any).",
            "There is a report called R whose verified cap is nothing.",
            'Ask the model "Pick a cap" and let guess (number) be the reply.',
            "Try:",
            "  Find a v1 (whole number between 1 and guess), a v2 (whole number between 1 and 10), a v3 (whole number between 1 and 10) and a v4 (whole number between 1 and 10) within 1 step where:",
            "    v1 + v2 + v3 + v4 is 20.",
            "    v1, v2, v3 and v4 are all different.",
            "    v1 * 2 + v2 * 3 + v3 * 5 + v4 * 7 is 97.",
            "  If none exists:",
            "    Let dummy be 1.",
            "If that fails because of a search limit:",
            "  Establish R's verified cap using 1.",
        ])
        with self.assertRaises(EnglishError) as ctx2:
            _run(src_try_op)
        self.assertIn("opinion", ctx2.exception.message.lower())

    def test_round1_regressions_finite_list_cond_alldiff_neq_strict(self):
        src_list = "\n".join([
            "EnglishScript 1.10.",
            "Let limits be a list of 3 and 5.",
            "Find an x (whole number between 1 and 10) where:",
            "  For each lim in limits:",
            "    x is at least lim.",
            "Minimize x.",
            "If none exists:",
            '  Fail because "none".',
            "Say x.",
        ])
        self.assertEqual(_run(src_list), ["5"])

        src_cond = "\n".join([
            "EnglishScript 1.10.",
            "Find an x (whole number between 1 and 5) where:",
            "  (x if x is at least 3, otherwise 1) is at least 2.",
            "Minimize x.",
            "If none exists:",
            '  Fail because "none".',
            "Say x.",
        ])
        self.assertEqual(_run(src_cond), ["3"])

        src_rat_ad = "\n".join([
            "EnglishScript 1.10.",
            "Find an x (number between 0 and 10) and a y (number between 0 and 10) where:",
            "  x is 5.",
            "  y is 5.",
            "  x and y are all different.",
            "If none exists:",
            '  Say "infeasible".',
            "Say x.",
        ])
        self.assertEqual(_run(src_rat_ad), ["infeasible", "nothing"])

        src_large_ad = "\n".join([
            "EnglishScript 1.10.",
            "Find a z (whole number between 1 and 300), an x (whole number between 1 and 1000) and a y (whole number between 1 and 1000) where:",
            "  x is z + 500.",
            "  y is z + 500.",
            "  x and y are all different.",
            "If none exists:",
            '  Say "infeasible".',
            "Say x.",
        ])
        self.assertEqual(_run(src_large_ad), ["infeasible", "nothing"])

        src_dup_ad = "\n".join([
            "EnglishScript 1.10.",
            "Find an x (whole number between 1 and 5) where:",
            "  x and x are all different.",
            "If none exists:",
            '  Say "infeasible".',
        ])
        self.assertEqual(_run(src_dup_ad), ["infeasible"])

        src_rat_neq = "\n".join([
            "EnglishScript 1.10.",
            "Find an x (number between 0 and 10) where:",
            "  x is not 5.",
            "If none exists:",
            '  Fail because "infeasible".',
            "Say x.",
        ])
        out_neq = _run(src_rat_neq)
        self.assertEqual(len(out_neq), 1)
        self.assertNotEqual(out_neq[0], "5")

        src_mix_strict = "\n".join([
            "EnglishScript 1.10.",
            "Find an n (whole number between 1 and 5) and a r (number between 0 and 10) where:",
            "  n is at least 1.",
            "  r is greater than n.",
            "  r is less than 2.",
            "If none exists:",
            '  Fail because "infeasible".',
            "Say n.",
        ])
        self.assertEqual(_run(src_mix_strict), ["1"])

        src_wide = "\n".join([
            "EnglishScript 1.10.",
            "A wide is a whole number that is greater than 0.5 and less than 500.5.",
            "Find a w (wide) where:",
            "  w is 1.",
            "If none exists:",
            '  Fail because "infeasible".',
            "Say w.",
        ])
        self.assertEqual(_run(src_wide), ["1"])

        src_prefer_the = "\n".join([
            "EnglishScript 1.10.",
            "A task has a cost (number).",
            "There is a task called Alpha whose cost is 3.",
            "There is a task called Beta whose cost is 4.",
            "Find a chosen (set of tasks) where:",
            "  The total cost of chosen is at most 8.",
            "Prefer:",
            "  The largest number of items in chosen.",
            "  The smallest total cost of chosen.",
            "If none exists:",
            '  Fail because "none".',
            "Say the number of items in chosen.",
        ])
        self.assertEqual(_run(src_prefer_the), ["2"])

    def test_round1_regressions_refusals_contract_nonlinear_strict_refinement(self):
        src_contract = "\n".join([
            "EnglishScript 1.10.",
            "A scorer must know how to:",
            "  Work out the score (number) of a n (number).",
            "Live is a scorer:",
            "  To work out the score (number) of a n (number):",
            "    Let d be today.",
            "    If d is today:",
            "      The answer is n + 1.",
            "    The answer is n.",
            "Let prov (scorer) be Live.",
            "Find an x (whole number between 1 and 5) where:",
            "  prov's score of x is at least 3.",
            "Say x.",
        ])
        with self.assertRaises(EnglishError) as ctx1:
            _run(src_contract)
        self.assertIn("Only pure System 0 rules", ctx1.exception.message)

        src_abs_nl = "\n".join([
            "EnglishScript 1.10.",
            "Find an x (whole number between 1 and 5) and a y (whole number between 1 and 5) where:",
            "  The absolute value of (x * y) is 12.",
            "If none exists:",
            '  Fail because "none".',
            "Say x.",
        ])
        with self.assertRaises(EnglishError):
            _run(src_abs_nl)

        src_workout_nl = "\n".join([
            "EnglishScript 1.10.",
            "To work out the prod (number) of a first (number) by a second (number):",
            "  The answer is first * second.",
            "Find an x (whole number between 1 and 5) and a y (whole number between 1 and 5) where:",
            "  The prod of x by y is 12.",
            "If none exists:",
            '  Fail because "none".',
            "Say x.",
        ])
        with self.assertRaises(EnglishError):
            _run(src_workout_nl)

        src_strict_ref = "\n".join([
            "EnglishScript 1.10.",
            "A rate is a number that is greater than 0 and less than 1.",
            "Find a r (rate) where:",
            "  r is at least 0.1.",
            "Maximize r.",
            "If none exists:",
            '  Fail because "none".',
            "Say r.",
        ])
        with self.assertRaises(EnglishError) as ctx2:
            _run(src_strict_ref)
        self.assertIn("continuous range", ctx2.exception.message)

        src_rat_in = "\n".join([
            "EnglishScript 1.10.",
            "Let targets be a list of 5 and 7.",
            "Find a r (number between 0 and 10) where:",
            "  r is in targets.",
            "If none exists:",
            '  Fail because "none".',
            "Say r.",
        ])
        with self.assertRaises(EnglishError) as ctx3:
            _run(src_rat_in)
        self.assertIn("linear rules", ctx3.exception.message)

        src_const_workout_rat = "\n".join([
            "EnglishScript 1.10.",
            "To work out the cap (number) for a n (number):",
            "  The answer is n * 3.",
            "Find a r (number between 0 and 10) where:",
            "  r is at most the cap for 2.",
            "Maximize r.",
            "If none exists:",
            '  Fail because "none".',
            "Say r.",
        ])
        self.assertEqual(_run(src_const_workout_rat), ["6"])

    def test_system3_proves_find_postconditions(self):
        src = "\n".join([
            "EnglishScript 1.10.",
            "Find a quantity (whole number between 1 and 10) where:",
            "  The quantity is at least 3.",
            "  The quantity * 2 is at most 14.",
            "Maximize the quantity.",
            "If none exists:",
            '  Fail because "No valid quantity.".',
            "In every case, quantity is at least 3 and quantity * 2 is at most 14.",
        ])
        results, _, _ = prove_source(src)
        self.assertTrue(results)
        self.assertTrue(all(r.status == "holds" for r in results), [(r.status, r.message) for r in results])

    def test_system3_refutes_false_claim_after_find(self):
        src = "\n".join([
            "EnglishScript 1.10.",
            "Find a quantity (whole number between 1 and 10) where:",
            "  The quantity is at least 3.",
            "  The quantity * 2 is at most 14.",
            "If none exists:",
            '  Fail because "No valid quantity.".',
            "In every case, quantity is at least 6.",
        ])
        results, _, _ = prove_source(src)
        self.assertTrue(any(r.status == "fails" for r in results), [(r.status, r.message) for r in results])

    def test_round2_regressions_solver_refinements_foreach_named_prover(self):
        src_mix_box = "\n".join([
            "EnglishScript 1.10.",
            "Find an n (whole number between 1 and 5) and a r (number between 0 and 10) where:",
            "  r is greater than 2.",
            "  r is less than n.",
            "If none exists:",
            '  Fail because "infeasible".',
            "Say n.",
        ])
        self.assertEqual(_run(src_mix_box), ["3"])

        src_rat_ad_opt = "\n".join([
            "EnglishScript 1.10.",
            "Find an x (number between 0 and 10) and a y (number between 0 and 10) where:",
            "  x is at most 5.",
            "  y is at least 5.",
            "  x and y are all different.",
            "Maximize x.",
            "If none exists:",
            '  Fail because "none".',
            "Say x.",
        ])
        with self.assertRaises(EnglishError) as ctx_ad:
            _run(src_rat_ad_opt)
        self.assertIn("all different", ctx_ad.exception.message.lower())

        src_div = "\n".join([
            "EnglishScript 1.10.",
            "A big even is a whole number that is between 0 and 500 and divisible by 2.",
            "Find a n (big even) where:",
            "  n is 3.",
            "If none exists:",
            '  Say "infeasible".',
        ])
        self.assertEqual(_run(src_div), ["infeasible"])

        src_cont_div = "\n".join([
            "EnglishScript 1.10.",
            "A step is a number that is between 0 and 10 and divisible by 2.",
            "Find an x (step) where:",
            "  x is 3.",
            "Say x.",
        ])
        with self.assertRaises(EnglishError):
            _run(src_cont_div)

        src_loop_promise = "\n".join([
            "EnglishScript 1.10.",
            "Let i be 0.",
            "While i is less than 2:",
            "  Find a q (whole number between 1 and 5) where:",
            "    q is at least 10.",
            "  If none exists:",
            "    In every case, i is 99.",
            "  Set i to i + 1.",
        ])
        results, _, _ = prove_source(src_loop_promise)
        self.assertTrue(any(r.status in ("fails", "unknown") for r in results), [(r.status, r.message) for r in results])

        src_date = "\n".join([
            "EnglishScript 1.10.",
            'A summer day is a date between the date "2026-06-01" and the date "2026-06-05".',
            "Find a d (summer day) where:",
            '  d is the date "2026-06-03".',
            "If none exists:",
            '  Fail because "none".',
            "Say d.",
        ])
        self.assertEqual(_run(src_date), ["2026-06-03"])

        src_dyn_for = "\n".join([
            "EnglishScript 1.10.",
            "A task has a cost (number).",
            "There is a task called Alpha whose cost is 3.",
            "There is a task called Beta whose cost is 6.",
            "Find a chosen (set of tasks) where:",
            "  For each t in chosen:",
            "    t's cost is at most 5.",
            "Maximize the number of items in chosen.",
            "If none exists:",
            '  Fail because "none".',
            "Say the number of items in chosen.",
        ])
        self.assertEqual(_run(src_dyn_for), ["1"])

        src_named_rat = "\n".join([
            "EnglishScript 1.10.",
            "A task has a cost (number).",
            "There is a task called Alpha whose cost is 4.",
            "To work out the double cost (number) of a t (task):",
            "  The answer is t's cost * 2.",
            "Find a r (number between 0 and 10) where:",
            "  r is at most the double cost of Alpha.",
            "Maximize r.",
            "If none exists:",
            '  Fail because "none".',
            "Say r.",
        ])
        self.assertEqual(_run(src_named_rat), ["8"])

    def test_round2_regressions_workout_nl_oracle_and_depends_only(self):
        for body in [
            "To work out the sq (number) of an x (number):\n  The answer is x * x.",
            "To work out the sq (number) of a n (number):\n  Let t be n.\n  The answer is t * t.",
            "To work out the sq (number) of a n (number):\n  The answer is n raised to the power of 2.",
        ]:
            src = "\n".join([
                "EnglishScript 1.10.",
                body,
                "Find an x (whole number between 1 and 5) where:",
                "  The sq of x is 9.",
                "Say x.",
            ])
            with self.assertRaises(EnglishError):
                _run(src)

        src_oracle = "\n".join([
            "EnglishScript 1.10.",
            "A person has a private secret limit (number).",
            "There is a person called Alice whose secret limit is 10.",
            "To work out the check (number) of a guess (number):",
            "  Find a v1 (whole number between 1 and Alice's secret limit), a v2 (whole number between 1 and 10), a v3 (whole number between 1 and 10) and a v4 (whole number between 1 and 10) within 1 step where:",
            "    v1 + v2 + v3 + v4 is 20.",
            "    v1, v2, v3 and v4 are all different.",
            "    v1 * 2 + v2 * 3 + v3 * 5 + v4 * 7 is 97.",
            "  If none exists:",
            "    Let dummy be 1.",
            "  The answer is 1.",
            'Ask the model "Test" and let r (text) be the reply, allowing up to 1 call to:',
            "  Work out the check.",
        ])
        with self.assertRaises(EnglishError) as ctx_o:
            _run(src_oracle)
        self.assertIn("private", ctx_o.exception.message.lower())

        src_dep = "\n".join([
            "EnglishScript 1.10.",
            "A person has a secret (number) and a public score (number).",
            "There is a person called Alice whose secret is 7 and whose public score is 0.",
            "To update a p (person) with a base (number):",
            "  p's public score depends only on base.",
            "  Find a q (whole number between 1 and 10) where:",
            "    q is at most p's secret.",
            "  Maximize q.",
            "  If none exists:",
            '    Fail because "none".',
            "  Set p's public score to q.",
        ])
        with self.assertRaises(EnglishError) as ctx_d:
            _run(src_dep)
        self.assertIn("depends only on", ctx_d.exception.message.lower())

        src_dep_none = "\n".join([
            "EnglishScript 1.10.",
            "A person has a secret (number) and a public score (number).",
            "There is a person called Alice whose secret is 7 and whose public score is 0.",
            "To update a p (person) with a base (number):",
            "  p's public score depends only on base.",
            "  Find a q (whole number between 1 and 10) where:",
            "    q is at most p's secret.",
            "    q is at least 8.",
            "  If none exists:",
            "    Set p's public score to 1.",
        ])
        with self.assertRaises(EnglishError) as ctx_dn:
            _run(src_dep_none)
        self.assertIn("depends only on", ctx_dn.exception.message.lower())

        src_map_div = "\n".join([
            "EnglishScript 1.10.",
            "A big even is a whole number that is between 0 and 500 and divisible by 2.",
            "A task has a cost (number).",
            "There is a task called Alpha whose cost is 1.",
            "Find a m (map from all tasks to big evens) where:",
            "  The entry for Alpha in m is 3.",
            "If none exists:",
            '  Say "infeasible".',
            "Say m.",
        ])
        self.assertEqual(_run(src_map_div), ["infeasible", "nothing"])

        src_for_div = "\n".join([
            "EnglishScript 1.10.",
            "A big even is a whole number that is between 0 and 500 and divisible by 2.",
            "Find an x (whole number between 1 and 5) where:",
            "  For each n in big evens:",
            "    n is not 3.",
            "If none exists:",
            '  Fail because "infeasible".',
            "Say x.",
        ])
        self.assertEqual(_run(src_for_div), ["1"])


if __name__ == "__main__":
    unittest.main()
