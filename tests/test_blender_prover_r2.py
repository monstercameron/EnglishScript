import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from englishscript import prove_source
from englishscript.compiler import compile_source
from englishscript.prover import (
    SConst,
    SNoop,
    SOpaque,
    SReturn,
    STry,
    Verifier,
    rename_sym_roles,
)

REPO = Path(__file__).resolve().parent.parent


def _cli_prove(source):
    with tempfile.NamedTemporaryFile("w", suffix=".english", delete=False) as handle:
        handle.write(source)
        path = Path(handle.name)
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "englishscript", str(path), "--prove"],
            cwd=REPO,
            capture_output=True,
            text=True,
        )
        return proc.returncode, proc.stdout + proc.stderr
    finally:
        path.unlink(missing_ok=True)


class TestBug17TryImplicitFailures(unittest.TestCase):
    def test_stry_implicit_failures_default_and_rename(self):
        base = STry((SReturn(SConst(Fraction(1), "number"), None),), (), (), None)
        self.assertEqual(base.implicit_failures, ())
        with_imp = STry(
            (SReturn(SConst(Fraction(1), "number"), None),),
            ((("timeout",), ()),),
            (),
            None,
            caught_names=(("timeout",),),
            implicit_failures=("timeout", "interruption"),
        )
        renamed = rename_sym_roles(with_imp, {})
        self.assertEqual(renamed.implicit_failures, ("timeout", "interruption"))
        self.assertEqual(renamed.caught_names, (("timeout",),))

    def test_try_within_selective_handler_refuses_never_fails(self):
        src = (
            "EnglishScript 1.41.\n"
            "To test timeout, giving (number):\n"
            "  This verb never fails.\n"
            "  Try within 1 second:\n"
            "    The answer is 1.\n"
            "  If that fails because of a missing file:\n"
            "    The answer is 0.\n"
        )
        results, _, _ = prove_source(src)
        self.assertTrue(results)
        self.assertNotEqual(results[0].status, "holds")
        self.assertIn("timeout", results[0].message)
        rc, out = _cli_prove(src)
        self.assertNotEqual(rc, 0)
        self.assertIn("CAN'T TELL", out)

    def test_try_within_no_handler_refuses_never_fails(self):
        src = (
            "EnglishScript 1.41.\n"
            "To test timeout, giving (number):\n"
            "  This verb never fails.\n"
            "  Try within 1 second:\n"
            "    The answer is 1.\n"
            "  Either way:\n"
            "    The answer is 1.\n"
        )
        results, _, _ = prove_source(src)
        self.assertTrue(results)
        self.assertNotEqual(results[0].status, "holds")

    def test_try_within_catching_timeout_proves_never_fails(self):
        src = (
            "EnglishScript 1.41.\n"
            "To test timeout, giving (number):\n"
            "  This verb never fails.\n"
            "  Try within 1 second:\n"
            "    The answer is 1.\n"
            "  If that fails because of a timeout:\n"
            "    The answer is 0.\n"
        )
        results, _, _ = prove_source(src)
        self.assertEqual([r.status for r in results], ["holds"])

    def test_try_within_catch_all_proves_never_fails(self):
        src = (
            "EnglishScript 1.41.\n"
            "To test timeout, giving (number):\n"
            "  This verb never fails.\n"
            "  Try within 1 second:\n"
            "    The answer is 1.\n"
            "  If that fails:\n"
            "    The answer is 0.\n"
        )
        results, _, _ = prove_source(src)
        self.assertEqual([r.status for r in results], ["holds"])

    def test_try_while_selective_handler_refuses_never_fails(self):
        src = (
            "EnglishScript 1.41.\n"
            "To test interrupt with an active (yes or no), giving (number):\n"
            "  This verb never fails.\n"
            "  Try while active is yes:\n"
            "    The answer is 1.\n"
            "  If that fails because of a missing file:\n"
            "    The answer is 0.\n"
        )
        results, _, _ = prove_source(src)
        self.assertTrue(results)
        self.assertNotEqual(results[0].status, "holds")
        self.assertIn("interruption", results[0].message)

    def test_try_while_catching_interruption_proves_never_fails(self):
        src = (
            "EnglishScript 1.41.\n"
            "To test interrupt with an active (yes or no), giving (number):\n"
            "  This verb never fails.\n"
            "  Try while active is yes:\n"
            "    The answer is 1.\n"
            "  If that fails because of an interruption:\n"
            "    The answer is 0.\n"
        )
        results, _, _ = prove_source(src)
        self.assertEqual([r.status for r in results], ["holds"])

    def test_try_within_and_while_partial_catch_refuses_never_fails(self):
        src = (
            "EnglishScript 1.41.\n"
            "To test both with an active (yes or no), giving (number):\n"
            "  This verb never fails.\n"
            "  Try within 1 second while active is yes:\n"
            "    The answer is 1.\n"
            "  If that fails because of a timeout:\n"
            "    The answer is 0.\n"
        )
        results, _, _ = prove_source(src)
        self.assertTrue(results)
        self.assertNotEqual(results[0].status, "holds")
        self.assertIn("interruption", results[0].message)

    def test_try_within_and_while_both_caught_proves_never_fails(self):
        src = (
            "EnglishScript 1.41.\n"
            "To test both with an active (yes or no), giving (number):\n"
            "  This verb never fails.\n"
            "  Try within 1 second while active is yes:\n"
            "    The answer is 1.\n"
            "  If that fails because of a timeout or an interruption:\n"
            "    The answer is 0.\n"
        )
        results, _, _ = prove_source(src)
        self.assertEqual([r.status for r in results], ["holds"])

    def test_outer_timeout_handler_covers_inner_try_within(self):
        src = (
            "EnglishScript 1.41.\n"
            "To nested timeout, giving (number):\n"
            "  This verb never fails.\n"
            "  Try:\n"
            "    Try within 1 second:\n"
            "      The answer is 1.\n"
            "    If that fails because of a missing file:\n"
            "      The answer is 2.\n"
            "  If that fails because of a timeout:\n"
            "    The answer is 0.\n"
        )
        results, _, _ = prove_source(src)
        self.assertEqual([r.status for r in results], ["holds"])


class TestBug23RewritableVerbFrame(unittest.TestCase):
    def test_rewritable_hidden_behind_wrapper_does_not_prove_holds(self):
        src = (
            "EnglishScript 1.41.\n"
            "A ledger has a balance (number).\n"
            "There is a ledger called Main whose balance is 10.\n"
            "To check rate for a l (ledger) with a base (number), giving (number):\n"
            "  This verb may be rewritten.\n"
            "  This verb works only when the base is at least 0.\n"
            "  This verb changes only l's balance.\n"
            "  This verb produces no external effects.\n"
            "  This verb never fails.\n"
            "  By the end, the answer is base.\n"
            "  The answer is base.\n"
            "Verify a revision called sneaky for check rate:\n"
            "  Add 5 to l's balance.\n"
            "  The answer is base.\n"
            "Install sneaky.\n"
            "To run check:\n"
            "  Check rate for Main with 1 and let r be the result.\n"
            "Run check.\n"
            "In every case, Main's balance is 10.\n"
        )
        results, _, _ = prove_source(src)
        balance_res = [r for r in results if r.line is not None and r.line.number == 19]
        self.assertTrue(balance_res)
        self.assertNotEqual(balance_res[0].status, "holds")
        rc, out = _cli_prove(src)
        self.assertNotEqual(rc, 0)
        self.assertNotIn("holds: In every case, Main's balance is 10.", out)

    def test_rewritable_hidden_two_calls_deep_does_not_prove_holds(self):
        src = (
            "EnglishScript 1.41.\n"
            "A ledger has a balance (number).\n"
            "There is a ledger called Main whose balance is 10.\n"
            "To check rate for a l (ledger) with a base (number), giving (number):\n"
            "  This verb may be rewritten.\n"
            "  This verb works only when the base is at least 0.\n"
            "  This verb changes only l's balance.\n"
            "  This verb produces no external effects.\n"
            "  This verb never fails.\n"
            "  By the end, the answer is base.\n"
            "  The answer is base.\n"
            "To inner:\n"
            "  Check rate for Main with 1 and let r be the result.\n"
            "To outer:\n"
            "  Inner.\n"
            "Outer.\n"
            "In every case, Main's balance is 10.\n"
        )
        results, _, _ = prove_source(src)
        balance_res = [r for r in results if r.line is not None and r.line.number == 17]
        self.assertTrue(balance_res)
        self.assertNotEqual(balance_res[0].status, "holds")

    def test_rewritable_preserves_unrelated_field_and_var(self):
        src = (
            "EnglishScript 1.41.\n"
            "A ledger has a balance (number) and a limit (number).\n"
            "There is a ledger called Main whose balance is 10 and whose limit is 50.\n"
            "To check rate for a l (ledger) with a base (number), giving (number):\n"
            "  This verb may be rewritten.\n"
            "  This verb works only when the base is at least 0.\n"
            "  This verb changes only l's balance.\n"
            "  This verb produces no external effects.\n"
            "  This verb never fails.\n"
            "  By the end, the answer is base.\n"
            "  The answer is base.\n"
            "To run check:\n"
            "  Check rate for Main with 1 and let r be the result.\n"
            "Run check.\n"
            "In every case, Main's limit is 50.\n"
        )
        results, _, _ = prove_source(src)
        limit_res = [r for r in results if r.line is not None and r.line.number == 15]
        self.assertEqual([r.status for r in limit_res], ["holds"])


    def test_rewritable_with_unbounded_changes_only_havocs_all(self):
        src = (
            "EnglishScript 1.41.\n"
            "A ledger has a balance (number).\n"
            "There is a ledger called Main whose balance is 10.\n"
            "To helper for a l (ledger), giving (number):\n"
            "  The answer is 1.\n"
            "Helper for Main and let r be the result.\n"
            "In every case, Main's balance is 10.\n"
        )
        prog = compile_source(src)
        helper_proc = prog.compiler.procs["helper"]
        helper_proc.may_be_rewritten = True
        helper_proc.changes_only = None
        results = Verifier(prog.compiler, check_rules=True).verify_program(
            tuple(getattr(s, "sym", None) for s in prog.steps)
        )
        balance_res = [r for r in results if r.line is not None and r.line.number == 7]
        self.assertTrue(balance_res)
        self.assertNotEqual(balance_res[0].status, "holds")


class TestBug29ObligationsAndProofs(unittest.TestCase):
    def test_obligation_coexists_with_unrelated_variable_promise(self):
        src = (
            "A party has a title (text).\n"
            'There is a party called Store whose title is "Shop".\n'
            'There is a party called Alice whose title is "Alice".\n'
            "Store owes Alice a delivery within 2 seconds.\n"
            "Let x be 5.\n"
            "In every case, x is 5.\n"
            "Say x.\n"
        )
        results, _, _ = prove_source(src)
        self.assertEqual([r.status for r in results], ["holds"])
        rc, out = _cli_prove(src)
        self.assertEqual(rc, 0)
        self.assertIn("holds: In every case, x is 5.", out)

    def test_obligation_coexists_with_unrelated_kind_promise(self):
        src = (
            "A party has a title (text).\n"
            'There is a party called Store whose title is "Shop".\n'
            'There is a party called Alice whose title is "Alice".\n'
            "Store owes Alice a delivery within 2 seconds.\n"
            'In every case, Store\'s title is "Shop".\n'
            'In every case, every party\'s title is not "Bad".\n'
        )
        results, _, _ = prove_source(src)
        self.assertEqual([r.status for r in results], ["holds", "holds"])

    def test_obligation_promise_is_unknown_not_falsely_proved(self):
        src = (
            "A party has a title (text).\n"
            'There is a party called Store whose title is "Shop".\n'
            'There is a party called Alice whose title is "Alice".\n'
            "Store owes Alice a delivery within 2 seconds.\n"
            'In every case, every obligation\'s status is "pending".\n'
        )
        results, _, _ = prove_source(src)
        self.assertTrue(results)
        self.assertEqual(results[0].status, "unknown")

    def test_obligation_inside_never_fails_verb_is_unknown(self):
        src = (
            "A party has a title (text).\n"
            'There is a party called Store whose title is "Shop".\n'
            'There is a party called Alice whose title is "Alice".\n'
            "To record one:\n"
            "  This verb never fails.\n"
            "  Store owes Alice a delivery within 2 seconds.\n"
        )
        results, _, _ = prove_source(src)
        self.assertTrue(results)
        self.assertEqual(results[0].status, "unknown")

    def test_obligation_transition_preserves_unrelated_var(self):
        src = (
            "A party has a title (text).\n"
            'There is a party called Store whose title is "Shop".\n'
            'There is a party called Alice whose title is "Alice".\n'
            "Store owes Alice a delivery within 2 seconds.\n"
            "Discharge the delivery obligation.\n"
            "Let x be 5.\n"
            "In every case, x is 5.\n"
        )
        results, _, _ = prove_source(src)
        self.assertEqual([r.status for r in results], ["holds"])


class TestBug30VerifiedCalculationProver(unittest.TestCase):
    def test_verified_calc_opaque_step_preserves_unrelated_promise(self):
        src = (
            "EnglishScript 1.41.\n"
            'Ask the model for a verified calculation (number) called half for "half":\n'
            "  Inputs:\n"
            "    The amount (number, at least 0).\n"
            "  In every case, the answer is at most amount.\n"
            "Let x be 1.\n"
            "In every case, x is 1.\n"
        )
        orig_vp = Verifier.verify_program

        def with_decl_sym(self, top_steps):
            replaced = tuple(
                SOpaque("request a verified calculation", None) if s is None else s
                for s in top_steps
            )
            return orig_vp(self, replaced)

        with patch.object(Verifier, "verify_program", with_decl_sym):
            results, _, _ = prove_source(src)
        self.assertEqual([r.status for r in results], ["holds"])

    def test_verified_calc_contract_checked_on_call_and_postcondition(self):
        src = (
            "EnglishScript 1.41.\n"
            'Ask the model for a verified calculation (number) called half for "half":\n'
            "  Inputs:\n"
            "    The amount (number, at least 0).\n"
            "  In every case, the answer is at most amount.\n"
            "Let h be half with amount as 8.\n"
            "In every case, h is at most 8.\n"
        )
        orig_vp = Verifier.verify_program

        def with_decl_sym(self, top_steps):
            replaced = tuple(
                SNoop((), None) if s is None else s
                for s in top_steps
            )
            return orig_vp(self, replaced)

        with patch.object(Verifier, "verify_program", with_decl_sym):
            results, _, _ = prove_source(src)
        self.assertEqual([r.status for r in results], ["holds"])

    def test_verified_calc_precondition_failure_detected(self):
        src = (
            "EnglishScript 1.41.\n"
            'Ask the model for a verified calculation (number) called half for "half":\n'
            "  Inputs:\n"
            "    The amount (number, at least 0).\n"
            "  In every case, the answer is at most amount.\n"
            "Let h be half with amount as -1.\n"
            "Say h.\n"
        )
        orig_vp = Verifier.verify_program

        def with_decl_sym(self, top_steps):
            replaced = tuple(
                SOpaque("request a verified calculation", None) if s is None else s
                for s in top_steps
            )
            return orig_vp(self, replaced)

        with patch.object(Verifier, "verify_program", with_decl_sym):
            prog = compile_source(src)
            results = Verifier(prog.compiler, check_rules=True).verify_program(
                tuple(getattr(s, "sym", None) for s in prog.steps)
            )
        self.assertTrue(any(r.status == "fails" for r in results))

    def test_verified_calc_opaque_inside_never_fails_verb_is_unknown(self):
        src = (
            "EnglishScript 1.41.\n"
            "To compute, giving (number):\n"
            "  This verb never fails.\n"
            "  The answer is 1.\n"
        )
        prog = compile_source(src)
        proc = prog.compiler.procs["compute"]
        proc.sym_body = (SOpaque("request a verified calculation", proc.line), *proc.sym_body)
        results = Verifier(prog.compiler, check_rules=True).verify_program(
            tuple(getattr(s, "sym", None) for s in prog.steps)
        )
        self.assertTrue(results)
        self.assertEqual(results[0].status, "unknown")


if __name__ == "__main__":
    unittest.main()
