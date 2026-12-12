import unittest
import io
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript.__main__ import main
from englishscript import _closed_policy as closed_policy
from englishscript.compiler import Compiler, Effects, Expr, Param
from englishscript.prover import SAnswer, SConst, SCmp, SUnknown, SVar, Verifier


class ClosedPolicyTests(unittest.TestCase):
    def test_versioned_policy_uses_the_same_ordered_rules(self):
        program = compile_source('''EnglishScript 1.28.
An expense has an amount (USD).
Policy for the approval needed (yes or no) of an expense:
  If the expense's amount is more than $50, the answer is yes.
  Normally, the answer is no.
There is an expense called Travel whose amount is $50.
Say the approval needed of Travel.
Set Travel's amount to $51.
Say the approval needed of Travel.
''')
        out = []
        program.run(out=out.append)
        self.assertEqual(out, ["no", "yes"])

    def setUp(self):
        self.amount = Param("amount", "number", None)
        self.amount_sym = SVar("amount", "amount", "number")
        self.verifier = Verifier(Compiler())

    def rule(self, tier, line, condition=None, answer=None, run_condition=None, run_answer=None, reason=""):
        return closed_policy.PolicyRule(
            tier, line, cond_fn=run_condition, cond_sym=condition,
            answer_fn=run_answer, answer_sym=answer, reason=reason,
        )

    def policy(self, rules, effects=None):
        return closed_policy.ClosedPolicy("approval", "yes or no", (self.amount,), rules, 1, effects)

    def compile_policy_source(self, source):
        return compile_source(source)

    def test_exactly_one_unconditional_default_is_required(self):
        policy = self.policy([
            self.rule(closed_policy.CONDITION, 2, SCmp("<", self.amount_sym, SConst(10, "number")),
                      SConst(True, "yes or no"), run_condition=lambda _: False, run_answer=lambda _: True),
        ])
        with self.assertRaises(EnglishError) as err:
            closed_policy.validate_policy(policy, self.verifier)
        self.assertIn("exactly one", err.exception.message)
        self.assertEqual(err.exception.key, "policy")

    def test_same_tier_conflict_reports_a_solver_witness(self):
        policy = self.policy([
            self.rule(closed_policy.CONDITION, 5, SCmp("<", self.amount_sym, SConst(50, "number")),
                      SConst(False, "yes or no")),
            self.rule(closed_policy.CONDITION, 6, SCmp(">", self.amount_sym, SConst(0, "number")),
                      SConst(True, "yes or no")),
            self.rule(closed_policy.DEFAULT, 7, answer=SConst(True, "yes or no"),
                      run_answer=lambda _: True),
        ])
        with self.assertRaises(EnglishError) as err:
            closed_policy.validate_policy(policy, self.verifier)
        self.assertIn("Two rules in this policy disagree", err.exception.message)
        self.assertIn("amount", err.exception.message)
        self.assertIn("line 5", err.exception.message)
        self.assertIn("line 6", err.exception.message)

    def test_same_tier_disjoint_conditions_are_accepted(self):
        policy = self.policy([
            self.rule(closed_policy.CONDITION, 5, SCmp("<", self.amount_sym, SConst(0, "number")),
                      SConst(False, "yes or no")),
            self.rule(closed_policy.CONDITION, 6, SCmp(">=", self.amount_sym, SConst(0, "number")),
                      SConst(True, "yes or no")),
            self.rule(closed_policy.DEFAULT, 7, answer=SConst(True, "yes or no"),
                      run_answer=lambda _: True),
        ])
        self.assertIs(closed_policy.validate_policy(policy, self.verifier), policy)

    def test_same_answer_is_allowed_and_refusal_rules_need_no_disjointness(self):
        policy = self.policy([
            self.rule(closed_policy.REFUSAL, 3, SCmp("<", self.amount_sym, SConst(50, "number")),
                      run_condition=lambda _: False, reason="locked"),
            self.rule(closed_policy.REFUSAL, 4, SCmp("<", self.amount_sym, SConst(40, "number")),
                      run_condition=lambda _: False, reason="review"),
            self.rule(closed_policy.CONDITION, 5, SCmp(">", self.amount_sym, SConst(0, "number")),
                      SConst(True, "yes or no")),
            self.rule(closed_policy.CONDITION, 6, SCmp(">", self.amount_sym, SConst(10, "number")),
                      SConst(True, "yes or no")),
            self.rule(closed_policy.DEFAULT, 7, answer=SConst(False, "yes or no"),
                      run_answer=lambda _: False),
        ])
        self.assertIs(closed_policy.validate_policy(policy, self.verifier), policy)

    def test_symbolic_uncertainty_fails_closed(self):
        policy = self.policy([
            self.rule(closed_policy.CONDITION, 5, SUnknown("truth", "an opaque condition"),
                      SConst(False, "yes or no")),
            self.rule(closed_policy.CONDITION, 6, SCmp(">", self.amount_sym, SConst(0, "number")),
                      SConst(True, "yes or no")),
            self.rule(closed_policy.DEFAULT, 7, answer=SConst(False, "yes or no"),
                      run_answer=lambda _: False),
        ])
        with self.assertRaises(EnglishError) as err:
            closed_policy.validate_policy(policy, self.verifier)
        self.assertIn("I can't tell", err.exception.message)

    def test_fully_shadowed_if_is_refused_with_a_correction(self):
        source = '''An expense has an amount (USD).
Policy for the approval needed (yes or no) of an expense:
  However, if the expense's amount is more than $50, the answer is yes.
  If the expense's amount is more than $75, the answer is no.
  Normally, the answer is no.
'''
        with self.assertRaises(EnglishError) as err:
            self.compile_policy_source(source)
        self.assertIn("can never fire", err.exception.message)
        self.assertIn("higher-priority rules", err.exception.message)
        self.assertIn("Narrow this condition", err.exception.message)
        self.assertIn("line 3", err.exception.message)

    def test_fully_shadowed_override_is_refused_by_a_refusal_rule(self):
        source = '''An expense has an amount (USD).
Policy for the approval needed (yes or no) of an expense:
  Refuse when the expense's amount is more than $50.
  However, if the expense's amount is more than $75, the answer is yes.
  Normally, the answer is no.
'''
        with self.assertRaises(EnglishError) as err:
            self.compile_policy_source(source)
        self.assertIn("can never fire", err.exception.message)
        self.assertIn("higher-priority rules", err.exception.message)
        self.assertIn("line 3", err.exception.message)

    def test_partly_shadowed_if_still_has_a_reachable_case(self):
        source = '''An expense has an amount (USD).
Policy for the approval needed (yes or no) of an expense:
  Refuse when the expense's amount is more than $100.
  However, if the expense's amount is less than $80, the answer is no.
  If the expense's amount is more than $50, the answer is yes.
  Normally, the answer is no.
'''
        self.compile_policy_source(source)

    def test_runtime_tiers_default_and_recoverable_refusal(self):
        policy = self.policy([
            self.rule(closed_policy.REFUSAL, 2, run_condition=lambda values: values["blocked"],
                      reason="account is closed"),
            self.rule(closed_policy.OVERRIDE, 3, run_condition=lambda values: values["vip"],
                      run_answer=lambda _: "yes"),
            self.rule(closed_policy.CONDITION, 4, run_condition=lambda values: values["small"],
                      run_answer=lambda _: "no"),
            self.rule(closed_policy.DEFAULT, 5, run_answer=lambda _: "yes"),
        ])
        self.assertEqual(closed_policy.run_policy(policy, {"blocked": False, "vip": True, "small": True}), "yes")
        self.assertEqual(closed_policy.run_policy(policy, {"blocked": False, "vip": False, "small": True}), "no")
        self.assertEqual(closed_policy.run_policy(policy, {"blocked": False, "vip": False, "small": False}), "yes")
        with self.assertRaises(EnglishError) as err:
            closed_policy.run_policy(policy, {"blocked": True, "vip": True, "small": False})
        self.assertTrue(err.exception.recoverable)
        self.assertEqual(err.exception.key, "forbidden_policy")
        self.assertIn("account is closed", err.exception.message)

    def test_runtime_uncertainty_is_refused(self):
        policy = self.policy([
            self.rule(closed_policy.CONDITION, 2, run_condition=lambda _: None,
                      run_answer=lambda _: "yes"),
            self.rule(closed_policy.DEFAULT, 3, run_answer=lambda _: "no"),
        ])
        with self.assertRaises(EnglishError) as err:
            closed_policy.run_policy(policy, {})
        self.assertTrue(err.exception.recoverable)
        self.assertIn("must refuse", err.exception.message)

    def test_unless_preserves_undecided_conditions(self):
        class CompilerSurface:
            @staticmethod
            def propagate_privacy(*_):
                return None

        condition = Expr("truth", lambda _: None)
        negated = closed_policy._negate_condition(CompilerSurface(), condition)
        policy = self.policy([
            self.rule(closed_policy.CONDITION, 2, run_condition=negated.fn, run_answer=lambda _: "yes"),
            self.rule(closed_policy.DEFAULT, 3, run_answer=lambda _: "no"),
        ])
        with self.assertRaises(EnglishError) as err:
            closed_policy.run_policy(policy, {})
        self.assertTrue(err.exception.recoverable)
        self.assertIn("must refuse", err.exception.message)

    def test_policy_sentences_compile_and_run_through_worked_out_value(self):
        source = '''An expense has an amount (USD).
Policy for the approval needed (yes or no) of an expense:
  Refuse when the expense's amount is more than $100 because "The limit is $100.".
  However, if the expense's amount is more than $50, the answer is yes.
  If the expense's amount is less than $10, the answer is no.
  Normally, the answer is no.
There is an expense called Purchase whose amount is $75.
Let verdict be the approval needed of Purchase.
Say verdict.
'''
        output = []
        self.compile_policy_source(source).run(out=output.append)
        self.assertEqual(output, ["yes"])

    def test_policy_can_define_a_yes_or_no_predicate_without_a_type_clause(self):
        source = '''An expense has an amount (USD).
Policy for whether eligible of an expense:
  If the expense's amount is less than $10, the answer is yes.
  Normally, the answer is no.
There is an expense called Purchase whose amount is $5.
Let verdict be the eligible of Purchase.
Say verdict.
'''
        output = []
        self.compile_policy_source(source).run(out=output.append)
        self.assertEqual(output, ["yes"])

    def test_policy_priority_order_selects_each_expected_answer(self):
        source = '''An expense has an amount (USD) and a category (text).
Policy for the approval needed (yes or no) of an expense:
  Refuse when the expense's amount is more than $100.
  However, if the expense's category is "override", the answer is no.
  If the expense's amount is less than $10, the answer is yes.
  Normally, the answer is no.
There is an expense called Small whose amount is $5 and whose category is "ordinary".
There is an expense called Override whose amount is $5 and whose category is "override".
There is an expense called Default whose amount is $75 and whose category is "ordinary".
Let outputone be the approval needed of Small.
Let outputtwo be the approval needed of Override.
Let outputthree be the approval needed of Default.
Say outputone.
Say outputtwo.
Say outputthree.
'''
        output = []
        self.compile_policy_source(source).run(out=output.append)
        self.assertEqual(output, ["yes", "no", "no"])

    def test_policy_refusal_is_a_recoverable_runtime_problem(self):
        source = '''An expense has an amount (USD).
Policy for the approval needed (yes or no) of an expense:
  Refuse when the expense's amount is more than $100 because "The limit is $100.".
  Normally, the answer is no.
There is an expense called Purchase whose amount is $150.
Let verdict be the approval needed of Purchase.
Say verdict.
'''
        with self.assertRaises(EnglishError) as err:
            self.compile_policy_source(source).run()
        self.assertTrue(err.exception.recoverable)
        self.assertEqual(err.exception.key, "forbidden_policy")
        self.assertIn("The limit is $100.", err.exception.message)

    def test_policy_declaration_is_top_level_only(self):
        source = '''An expense has an amount (USD).
To decide, giving (yes or no):
  Policy for the approval needed (yes or no) of an expense:
    Normally, the answer is no.
'''
        with self.assertRaises(EnglishError):
            self.compile_policy_source(source)

    def test_describe_discovers_the_policy_as_a_worked_out_value(self):
        source = '''An expense has an amount (USD).
Policy for the approval needed (yes or no) of an expense:
  Normally, the answer is no.
'''
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "policy.english"
            path.write_text(source, encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                result = main([str(path), "--describe"])
        self.assertEqual(result, 0)
        self.assertIn("approval needed", output.getvalue())

    def test_policy_conflict_refusal_includes_an_input_witness(self):
        source = '''An expense has an amount (USD).
Policy for the approval needed (yes or no) of an expense:
  If the expense's amount is less than $50, the answer is no.
  If the expense's amount is more than $0, the answer is yes.
  Normally, the answer is no.
'''
        with self.assertRaises(EnglishError) as err:
            self.compile_policy_source(source)
        self.assertIn("Two rules in this policy disagree", err.exception.message)
        self.assertIn("amount", err.exception.message)

    def test_policy_cannot_depend_on_a_top_level_variable(self):
        source = '''An expense has an amount (USD).
Let limit be $100.
Policy for the approval needed (yes or no) of an expense:
  Refuse when the expense's amount is more than limit.
  Normally, the answer is no.
'''
        with self.assertRaises(EnglishError) as err:
            self.compile_policy_source(source)
        self.assertIn("only its stated roles", err.exception.message)

    def test_effectful_policy_is_refused_and_system3_delegates_to_workout(self):
        effects = Effects()
        effects.direct_effects["web"] = 3
        policy = self.policy([
            self.rule(closed_policy.DEFAULT, 5, run_answer=lambda _: True),
        ], effects=effects)
        with self.assertRaises(EnglishError) as err:
            closed_policy.validate_policy(policy, self.verifier)
        self.assertIn("closed and pure", err.exception.message)

        source = '''An expense has an amount (USD).
Policy for the approval needed (yes or no) of an expense:
  If the expense's amount is less than $10, the answer is yes.
  Normally, the answer is no.
'''
        program = self.compile_policy_source(source)
        workout = program.compiler.workouts["approval needed"]
        workout.post_sym = SCmp("==", SAnswer("yes or no"), SConst(True, "yes or no"))
        workout.post_line = 8
        proof_results = closed_policy.verify_with_system3(Verifier(program.compiler), workout)
        self.assertEqual([result.status for result in proof_results], ["fails"])
        self.assertEqual(proof_results[0].line, 8)
        self.assertIn("the answer is no", proof_results[0].message)


if __name__ == "__main__":
    unittest.main()
