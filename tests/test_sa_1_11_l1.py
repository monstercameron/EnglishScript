import contextlib
import io
import os
import shutil
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import englishscript
from englishscript import EnglishError, compile_source, prove_source
from englishscript.__main__ import main as cli_main
from englishscript.app_builder import EXCLUDED_MODULES
from englishscript.describe import build_certificate
from englishscript.lean_backend import check_with_lean, emit_lean_module, emit_lean_source


def _ver_tuple(v):
    return tuple(int(p) for p in v.split(".")[:3])


def _make_fake_lean(tmp_dir: Path, name: str, script_body: str) -> str:
    py_path = tmp_dir / f"{name}.py"
    py_path.write_text(script_body, encoding="utf-8")
    if os.name == "nt":
        bat = tmp_dir / f"{name}.cmd"
        bat.write_text(f'@echo off\r\n"{sys.executable}" "{py_path}" %*\r\n', encoding="utf-8")
        return str(bat)
    sh = tmp_dir / name
    sh.write_text(f"#!/bin/sh\nexec \"{sys.executable}\" \"{py_path}\" \"$@\"\n", encoding="utf-8")
    os.chmod(sh, 0o755)
    return str(sh)


class TestL1LeanBackend(unittest.TestCase):
    def test_version_and_pyodide_exclusion(self):
        self.assertGreaterEqual(_ver_tuple(englishscript.__version__), (1, 11, 0))
        self.assertGreaterEqual(_ver_tuple(englishscript.SYNTAX_VERSION), (1, 11, 0))
        self.assertIn("lean_backend.py", EXCLUDED_MODULES)

    def test_canonical_nonlinear_emission_and_prover_auto_escalation(self):
        src_spec = "\n".join([
            "EnglishScript 1.11.",
            "To work out the square sum (number) for a count (number):",
            "  This value works only when the count is a whole number and the count is at least 0.",
            "  By the end, the answer is at least 0.",
            "  The answer is the count * (the count + 1).",
        ])
        lean_text_spec, obs_spec = emit_lean_source(src_spec)
        self.assertEqual(len(obs_spec), 1)
        self.assertEqual(obs_spec[0].line, 4)
        self.assertIn("structure EsRat where", lean_text_spec)
        self.assertIn("def es_square_sum", lean_text_spec)
        self.assertIn("theorem es_thm_square_sum_4", lean_text_spec)
        self.assertNotIn("import Mathlib", lean_text_spec)
        self.assertNotIn("nlinarith", lean_text_spec)
        self.assertNotIn("Int.ediv", lean_text_spec)
        self.assertNotIn("sorry", lean_text_spec)

        src_hard = "\n".join([
            "EnglishScript 1.11.",
            "To work out the shifted square (number) for a count (number):",
            "  This value works only when the count is a whole number.",
            "  By the end, the answer is at least 0.",
            "  The answer is (the count - 1) * (the count - 2).",
        ])
        simplex_res, _, _ = prove_source(src_hard, prover="simplex")
        self.assertEqual(len(simplex_res), 1)
        self.assertEqual(simplex_res[0].status, "unknown")

        with tempfile.TemporaryDirectory() as td:
            ok_bin = _make_fake_lean(Path(td), "lean_ok", "import sys\nsys.exit(0)\n")
            lean_res, _, _ = prove_source(src_hard, prover="lean", lean_bin=ok_bin)
            self.assertEqual(len(lean_res), 1)
            self.assertEqual(lean_res[0].status, "holds")
            self.assertEqual(lean_res[0].line.number, 4)

            auto_res, _, _ = prove_source(src_hard, prover="auto", lean_bin=ok_bin)
            self.assertEqual(len(auto_res), 1)
            self.assertEqual(auto_res[0].status, "holds")
            self.assertEqual(auto_res[0].line.number, 4)

    def test_missing_lean_binary_refuses_cleanly_and_never_claims_holds(self):
        src = "\n".join([
            "EnglishScript 1.11.",
            "To work out the shifted square (number) for a count (number):",
            "  This value works only when the count is a whole number.",
            "  By the end, the answer is at least 0.",
            "  The answer is (the count - 1) * (the count - 2).",
        ])
        missing = "definitely_missing_lean_binary_111"
        with self.assertRaises(EnglishError) as ctx:
            prove_source(src, prover="lean", lean_bin=missing)
        self.assertIn(f'I couldn\'t find "{missing}" on your PATH.', ctx.exception.message)
        self.assertIn("Install Lean 4", ctx.exception.message)

        auto_res, _, _ = prove_source(src, prover="auto", lean_bin=missing)
        self.assertEqual(len(auto_res), 1)
        self.assertEqual(auto_res[0].status, "unknown")

    def test_sorry_output_rejected_even_on_exit_zero_and_no_raw_lean_leak(self):
        src = "\n".join([
            "EnglishScript 1.11.",
            "To work out the double (number) of a count (number):",
            "  This value works only when the count is a whole number and the count is at least 0.",
            "  By the end, the answer is at least 0.",
            "  The answer is the count * 2.",
        ])
        with tempfile.TemporaryDirectory() as td:
            sorry_bin = _make_fake_lean(
                Path(td),
                "lean_sorry",
                "import sys\nprint(\"warning: declaration 'es_thm' uses 'sorry'\")\nsys.exit(0)\n",
            )
            res_sorry, _, _ = prove_source(src, prover="lean", lean_bin=sorry_bin)
            self.assertEqual(len(res_sorry), 1)
            self.assertEqual(res_sorry[0].status, "unknown")
            self.assertNotIn("sorry", res_sorry[0].message.lower())

            fail_bin = _make_fake_lean(
                Path(td),
                "lean_fail",
                "import sys\nprint('tactic omega failed at Lean.Meta.Tactic', file=sys.stderr)\nsys.exit(1)\n",
            )
            res_fail, _, _ = prove_source(src, prover="lean", lean_bin=fail_bin)
            self.assertEqual(len(res_fail), 1)
            self.assertEqual(res_fail[0].status, "unknown")
            self.assertNotIn("Lean.Meta", res_fail[0].message)
            self.assertNotIn("omega", res_fail[0].message)

    def test_exact_esrat_division_and_nonzero_divisor_guard(self):
        src = "\n".join([
            "EnglishScript 1.11.",
            "To work out the ratio (number) of a top (number) by a bottom (number):",
            "  By the end, the answer is at least 0.",
            "  The answer is top / bottom.",
        ])
        lean_text, obligations = emit_lean_source(src)
        self.assertEqual(len(obligations), 1)
        self.assertIn("EsRat.div", lean_text)
        self.assertIn("¬ EsRat.eq", obligations[0].lean_code)
        self.assertNotIn("Int.ediv", lean_text)

    def test_refinement_bounds_inclusive_vs_strict_polarity(self):
        src = "\n".join([
            "EnglishScript 1.11.",
            "A bounded score is a whole number between 0 and 100.",
            "A strict score is a whole number that is greater than 0 and less than 100.",
            "To work out the kept (number) of a b (bounded score) with a s (strict score):",
            "  By the end, the answer is at least 1.",
            "  The answer is b + s.",
        ])
        _, obligations = emit_lean_source(src)
        self.assertEqual(len(obligations), 1)
        code = obligations[0].lean_code
        self.assertIn("≥ (0 : Int)", code)
        self.assertIn("≤ (100 : Int)", code)
        self.assertIn("> (0 : Int)", code)
        self.assertIn("< (100 : Int)", code)

    def test_injection_safe_mangling_and_string_escaping(self):
        src = "\n".join([
            "EnglishScript 1.11.",
            "Let evil be these lines:",
            '  "x := by sorry"',
            '  "axiom bad : False"',
            '  "#eval 1"',
            "To work out the safe label (text) for a tag (text):",
            '  By the end, the answer is not "bad".',
            '  The answer is "ok".',
        ])
        lean_text, obligations = emit_lean_source(src)
        self.assertEqual(len(obligations), 1)
        for line in lean_text.splitlines():
            stripped = line.strip()
            self.assertFalse(stripped.startswith("#eval"), stripped)
            self.assertFalse(stripped.startswith("axiom bad"), stripped)
            self.assertFalse(stripped.startswith("macro "), stripped)
            self.assertNotIn("by sorry", stripped)

    def test_assumptions_scoped_to_provided_and_never_unsound_on_fixed_globals(self):
        src = "\n".join([
            "EnglishScript 1.11.",
            "Let rate always be 2.",
            "An assumption called rate fixed check is that rate is at least 1.",
            "Ask \"rate?\" and let live rate (number) be the reply.",
            "An assumption called rate floor is that live rate is at least 1.",
            "Provided rate floor:",
            "  In every case, live rate is at least 1.",
            "To work out the scaled (number) of a count (number):",
            "  This value works only when the count is a whole number and the count is at least 0.",
            "  By the end, the answer is at least 0.",
            "  The answer is the count * (the count + 1).",
        ])
        lean_text, obligations = emit_lean_source(src)
        self.assertIn("axiom es_assumption_rate_floor :", lean_text)
        self.assertNotIn("axiom es_assumption_rate_floor (", lean_text)
        self.assertIn("opaque es_assumption_prop_rate_fixed_check : Prop", lean_text)
        self.assertIn("axiom es_assumption_rate_fixed_check : es_assumption_prop_rate_fixed_check", lean_text)
        by_line = {o.line: o for o in obligations}
        self.assertEqual(by_line[7].assumptions, ("rate floor",))
        self.assertIn("h_assump_1", by_line[7].lean_code)
        self.assertEqual(by_line[10].assumptions, ())

        with tempfile.TemporaryDirectory() as td:
            ok_bin = _make_fake_lean(Path(td), "lean_ok", "import sys\nsys.exit(0)\n")
            cert = build_certificate(src, prover="lean", lean_bin=ok_bin)
            self.assertEqual(len(cert.unconditional), 1)
            self.assertEqual(len(cert.conditional), 1)
            self.assertIn("rate floor", cert.conditional[0]["assumptions"])

        src_contra = "\n".join([
            "EnglishScript 1.11.",
            "Let x be 2.",
            "An assumption called x big is that x is at least 10.",
            "Set x to 0.",
            "Provided x big:",
            "  In every case, 1 is 2.",
        ])
        _, obs_contra = emit_lean_source(src_contra)
        self.assertEqual(len(obs_contra), 1)
        self.assertNotIn("h_assump_1", obs_contra[0].lean_code)
        with tempfile.TemporaryDirectory() as td:
            ok_bin = _make_fake_lean(Path(td), "lean_ok", "import sys\nsys.exit(0)\n")
            res_contra, _, _ = prove_source(src_contra, prover="lean", lean_bin=ok_bin)
            self.assertTrue(any(r.status == "fails" for r in res_contra))

    def test_real_lean_checks_esrat_decidability_and_rational_lists(self):
        lean_bin = shutil.which("lean.exe") or shutil.which("lean")
        if lean_bin is None:
            self.skipTest("Lean 4 is not installed")
        cases = (
            ("true", "EnglishScript 1.11.\nLet total be 3.\nIn every case, total is 3.\n", True),
            ("false", "EnglishScript 1.11.\nLet total be 3.\nIn every case, total is 4.\n", False),
            ("rational membership", "EnglishScript 1.11.\nLet xs be a list of 1/2, 3/4.\nIn every case, 1/2 is in xs.\n", True),
        )
        for label, source, expected_holds in cases:
            with self.subTest(label=label):
                results, _, _ = prove_source(source, prover="lean", lean_bin=lean_bin)
                self.assertEqual(len(results), 1)
                if expected_holds:
                    self.assertEqual(results[0].status, "holds")
                else:
                    self.assertNotEqual(results[0].status, "holds")

    def test_c1_floored_remainder_uses_int_fmod(self):
        src = "\n".join([
            "EnglishScript 1.11.",
            "To work out the rem (number) of a top (number) by a bottom (number):",
            "  This value works only when top is a whole number and bottom is a whole number and bottom is not 0.",
            "  By the end, the answer is at most 1000000.",
            "  The answer is the remainder of top divided by bottom.",
        ])
        lean_text, obs = emit_lean_source(src)
        self.assertEqual(len(obs), 1)
        self.assertIn("Int.fmod", lean_text)
        self.assertNotIn("es_top % es_bottom", lean_text)

    def test_c2_m4_esrat_compound_equality_and_membership(self):
        src_opt_list = "\n".join([
            "EnglishScript 1.11.",
            "To work out the same opt (yes or no) of a left (number, if any) with a right (number, if any):",
            "  By the end, the answer is yes or the answer is no.",
            "  The answer is whether left is right.",
            "To work out the member check (yes or no) for a xs (list of numbers):",
            "  By the end, the answer is yes or the answer is no.",
            "  The answer is whether 1 is in xs.",
        ])
        lean_text, obs = emit_lean_source(src_opt_list)
        self.assertIn("EsRat.optEq", lean_text)
        self.assertIn("EsRat.mem", lean_text)
        self.assertEqual(len(obs), 2)
        self.assertTrue(all(o.lean_code for o in obs))

        src_record_rat_eq = "\n".join([
            "EnglishScript 1.11.",
            "A price box is a record with an amount (number).",
            "To work out the equal box (yes or no) of a left (price box) with a right (price box):",
            "  By the end, the answer is yes or the answer is no.",
            "  The answer is whether left is right.",
        ])
        _, obs_rec = emit_lean_source(src_record_rat_eq)
        self.assertEqual(len(obs_rec), 1)
        self.assertEqual(obs_rec[0].lean_code, "")

    def test_c3_distinct_names_and_per_branch_verdict_preservation(self):
        src = "\n".join([
            "EnglishScript 1.11.",
            "To work out the branched (number) for a count (number):",
            "  This value works only when the count is a whole number.",
            "  If the count is at least 0:",
            "    In every case, the count is at least 0.",
            "    The answer is the count.",
            "  Otherwise:",
            "    In every case, the count is less than 0.",
            "    The answer is 0 - the count.",
        ])
        _, obs = emit_lean_source(src)
        names = [o.name for o in obs]
        self.assertEqual(len(names), len(set(names)))

        src_inline_dup = "\n".join([
            "EnglishScript 1.11.",
            "To work out the tricky (number) for a count (number):",
            "  This value works only when the count is a whole number.",
            "  Let y be 0.",
            "  If the count is at least 0:",
            "    Set y to the count * the count.",
            "  Otherwise:",
            "    Set y to 0 - 1.",
            "  In every case, y is at least 0.",
            "  The answer is y.",
        ])
        _, obs_dup = emit_lean_source(src_inline_dup)
        self.assertEqual(len(obs_dup), 2)
        self.assertNotEqual(obs_dup[0].name, obs_dup[1].name)

        with tempfile.TemporaryDirectory() as td:
            fail_first_bin = _make_fake_lean(
                Path(td),
                "lean_fail_first",
                "import sys\n"
                "text = open(sys.argv[-1], encoding='utf-8').read()\n"
                "if 'theorem es_thm_tricky_inline_9 ' in text:\n"
                "    sys.exit(1)\n"
                "sys.exit(0)\n",
            )
            res_lean, _, _ = prove_source(src_inline_dup, prover="lean", lean_bin=fail_first_bin)
            line9 = [r for r in res_lean if r.line is not None and r.line.number == 9]
            self.assertEqual(len(line9), 1)
            self.assertEqual(line9[0].status, "unknown")

    def test_c4_auto_never_cross_matches_chapter_line_or_precondition(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "helper.english").write_text("\n".join([
                "EnglishScript 1.11.",
                "To work out the shifted square (number) for a count (number):",
                "  This value works only when the count is a whole number.",
                "  By the end, the answer is at least 0.",
                "  The answer is (the count - 1) * (the count - 1).",
                "To work out the second square (number) for a count (number):",
                "  This value works only when the count is a whole number.",
                "  By the end, the answer is at least 0.",
                "  The answer is (the count - 2) * (the count - 2).",
            ]), encoding="utf-8")
            main_src = "\n".join([
                "EnglishScript 1.11.",
                "Use the helper chapter.",
                "To work out the positive only (number) for a count (number):",
                "  This value works only when the count * the count + the count + 1 is greater than 0.",
                "  The answer is the count.",
                "To work out the caller (number) for a count (number):",
                "  By the end, the answer is the count.",
                "  The answer is the positive only for the count.",
            ])
            ok_bin = _make_fake_lean(root, "lean_ok", "import sys\nsys.exit(0)\n")
            res_auto, _, comp = prove_source(main_src, folder=str(root), name="main.english", prover="auto", lean_bin=ok_bin)
            line8_main = [
                r for r in res_auto
                if r.line is not None and r.line.number == 8 and getattr(r.line, "unit", None) is comp.main
            ]
            self.assertEqual(len(line8_main), 1)
            self.assertEqual(line8_main[0].status, "unknown")

    def test_c5_state_proc_aliasing_refused(self):
        src = "\n".join([
            "EnglishScript 1.11.",
            "An account has a balance (number).",
            "To transfer an amount (number) from a sender (account) to a receiver (account):",
            "  This verb works only when sender's balance is at least amount and receiver's balance is at least 0 and amount is at least 0.",
            "  By the end, sender's balance is at least 0.",
            "  Subtract amount from sender's balance.",
            "  Add amount to receiver's balance.",
        ])
        _, obs = emit_lean_source(src)
        self.assertEqual(len(obs), 1)
        self.assertEqual(obs[0].lean_code, "")

    def test_c6_workout_callee_precondition_and_div_guard_propagated(self):
        src = "\n".join([
            "EnglishScript 1.11.",
            "To work out the reciprocal (number) of a value (number):",
            "  This value works only when the value is greater than 0.",
            "  The answer is 1 / the value.",
            "To work out the caller (number) of a value (number):",
            "  By the end, the answer is at least 0.",
            "  The answer is the reciprocal of the value.",
        ])
        _, obs = emit_lean_source(src)
        caller_obs = [o for o in obs if "caller" in o.name]
        self.assertEqual(len(caller_obs), 1)
        self.assertIn("fun (", caller_obs[0].lean_code)
        self.assertIn("EsRat.lt", caller_obs[0].lean_code)
        self.assertIn("¬ EsRat.eq", caller_obs[0].lean_code)

    def test_c7_prover_lean_preserves_rules_changes_never_fails_and_refinements(self):
        with tempfile.TemporaryDirectory() as td:
            ok_bin = _make_fake_lean(Path(td), "lean_ok", "import sys\nsys.exit(0)\n")

            src_rule = "\n".join([
                "EnglishScript 1.11.",
                "An account has a balance (number).",
                "An account's balance is never less than 0.",
                "To drain an acc (account):",
                "  Set acc's balance to 0 - 5.",
            ])
            res_rule, _, _ = prove_source(src_rule, prover="lean", lean_bin=ok_bin)
            self.assertTrue(any(r.rule_text is not None and r.status in ("fails", "unknown") for r in res_rule))

            src_changes = "\n".join([
                "EnglishScript 1.11.",
                "Let total be 0.",
                "To sneak:",
                "  This verb changes nothing.",
                "  Set total to 1.",
            ])
            with self.assertRaises(EnglishError):
                prove_source(src_changes, prover="lean", lean_bin=ok_bin)

            src_nf = "\n".join([
                "EnglishScript 1.11.",
                "To split a top (number) by a bottom (number):",
                "  This verb never fails.",
                "  Let r be top / bottom.",
            ])
            res_nf, _, _ = prove_source(src_nf, prover="lean", lean_bin=ok_bin)
            self.assertTrue(any(r.status in ("fails", "unknown") for r in res_nf))

    def test_m1_m2_m3_m5_m6_m7_and_minors(self):
        src_let_inline = "\n".join([
            "EnglishScript 1.11.",
            "To work out the offset (number) of a count (number):",
            "  This value works only when the count is a whole number.",
            "  Let doubled be the count * 2.",
            "  In every case, doubled is the count * 2.",
            "  The answer is doubled.",
        ])
        lean_let, obs_let = emit_lean_source(src_let_inline)
        self.assertEqual(len(obs_let), 1)
        self.assertIn("let es_doubled", obs_let[0].lean_code)
        self.assertNotIn("| grind", lean_let)

        with tempfile.TemporaryDirectory() as td:
            grind_bin = _make_fake_lean(
                Path(td),
                "lean_grind",
                "import sys\n"
                "if '--version' in sys.argv:\n"
                "    print('Lean (version 4.22.0, commit abc)')\n"
                "    sys.exit(0)\n"
                "text = open(sys.argv[-1], encoding='utf-8').read()\n"
                "sys.exit(0 if '| grind' in text else 1)\n",
            )
            res_grind, _, _ = prove_source(src_let_inline, prover="lean", lean_bin=grind_bin)
            self.assertTrue(all(r.status == "holds" for r in res_grind))

        src_fwd_kinds = "\n".join([
            "EnglishScript 1.11.",
            "An outer has an inner (box).",
            "A box has a tag (text).",
            "To work out the zero (number):",
            "  By the end, the answer is 0.",
            "  The answer is 0.",
        ])
        lean_fwd, _ = emit_lean_source(src_fwd_kinds)
        self.assertLess(lean_fwd.index("structure es_box where"), lean_fwd.index("structure es_outer where"))
        self.assertIn("deriving DecidableEq", lean_fwd)

        src_guarded_div = "\n".join([
            "EnglishScript 1.11.",
            "To work out the safe ratio (number) of a top (number) by a bottom (number):",
            "  By the end, the answer is at least 0 or the answer is less than 0.",
            "  The answer is top / bottom if bottom is not 0, otherwise 0.",
        ])
        _, obs_div = emit_lean_source(src_guarded_div)
        self.assertEqual(len(obs_div), 1)
        self.assertIn("→ (¬ EsRat.eq", obs_div[0].lean_code)

        src_rat_zero_param = "\n".join([
            "EnglishScript 1.11.",
            "To work out the half (number):",
            "  By the end, the answer is at least 0.",
            "  The answer is 1 / 2.",
        ])
        _, obs_half = emit_lean_source(src_rat_zero_param)
        self.assertEqual(len(obs_half), 1)
        self.assertIn("EsRat", obs_half[0].lean_code)

        src_cli_check = "\n".join([
            "EnglishScript 1.11.",
            "To work out the double (number) of a count (number):",
            "  This value works only when the count is a whole number and the count is at least 0.",
            "  By the end, the answer is at least 0.",
            "  The answer is the count * 2.",
        ])
        with tempfile.TemporaryDirectory() as td:
            src_path = Path(td) / "demo.english"
            src_path.write_text(src_cli_check, encoding="utf-8")
            with self.assertRaises(SystemExit) as exit_ctx:
                with contextlib.redirect_stderr(io.StringIO()):
                    cli_main([str(src_path), "--prover", "lean"])
            self.assertNotEqual(exit_ctx.exception.code, 0)

            count_file = Path(td) / "calls.txt"
            ok_counter_bin = _make_fake_lean(
                Path(td),
                "lean_counter",
                "import sys\n"
                "if '--version' in sys.argv:\n"
                "    print('Lean (version 4.18.0)')\n"
                "    sys.exit(0)\n"
                f"with open({str(count_file)!r}, 'a', encoding='utf-8') as f:\n"
                "    f.write('1\\n')\n"
                "sys.exit(0)\n",
            )
            orig_prove = englishscript.compiler.prove_source

            def wrapped_prove(*args, **kwargs):
                kwargs["lean_bin"] = ok_counter_bin
                return orig_prove(*args, **kwargs)

            with mock.patch("englishscript.__main__.prove_source", side_effect=wrapped_prove):
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    rc = cli_main([str(src_path), "--prove", "--certificate", "--prover", "lean"])
            self.assertEqual(rc, 0)
            self.assertEqual(len(count_file.read_text(encoding="utf-8").splitlines()), 1)

    def test_structures_choice_sets_records_state_proc_stop_and_external_verbs(self):
        src = "\n".join([
            "EnglishScript 1.11.",
            "Use the web library.",
            "A status is one of ready or done.",
            "A box has a count (number) and a state (status).",
            "A point is a record with an x (number) and a y (number).",
            "To bump a b (box):",
            "  This verb works only when b's count is at least 0.",
            "  By the end, b's count is at least 0.",
            "  If b's count is 0:",
            "    Stop.",
            "  Add 1 to b's count.",
            "To ping a b (box):",
            "  By the end, b's count is at least 0.",
            '  Ask the web for "https://example.com" and let body (text) be the reply.',
        ])
        lean_text, obligations = emit_lean_source(src)
        self.assertIn("inductive es_status where", lean_text)
        self.assertIn("structure es_box where", lean_text)
        self.assertIn("structure es_point where", lean_text)
        bump_obs = [o for o in obligations if "bump" in o.name]
        ping_obs = [o for o in obligations if "ping" in o.name]
        self.assertEqual(len(bump_obs), 1)
        self.assertTrue(bump_obs[0].lean_code)
        self.assertEqual(len(ping_obs), 1)
        self.assertEqual(ping_obs[0].lean_code, "")

    def test_top_level_if_mutation_invalidates_stale_binding(self):
        src = "\n".join([
            "EnglishScript 1.11.",
            "Let x be 5.",
            "Let y be 1.",
            "If y is 1:",
            "  Set x to 0.",
            "In every case, x is 5.",
        ])
        with self.assertRaises(EnglishError):
            compile_source(src)

        src_ok = "\n".join([
            "EnglishScript 1.11.",
            "Let x be 5.",
            "Let y be 1.",
            "If y is 1:",
            "  Set x to 10.",
            "In every case, x is at least 0.",
        ])
        _, obligations = emit_lean_source(src_ok)
        self.assertEqual(len(obligations), 1)
        self.assertIn("(es_x", obligations[0].lean_code)

    def test_cli_emit_lean_and_prover_lean_flag(self):
        src = "\n".join([
            "EnglishScript 1.11.",
            "To work out the shifted square (number) for a count (number):",
            "  This value works only when the count is a whole number.",
            "  By the end, the answer is at least 0.",
            "  The answer is (the count - 1) * (the count - 1).",
        ])
        with tempfile.TemporaryDirectory() as td:
            src_path = Path(td) / "demo.english"
            lean_path = Path(td) / "out.lean"
            src_path.write_text(src, encoding="utf-8")

            out_buf = io.StringIO()
            err_buf = io.StringIO()
            with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                rc = cli_main([str(src_path), "--emit-lean", str(lean_path)])
            self.assertEqual(rc, 0, err_buf.getvalue())
            self.assertTrue(lean_path.is_file())
            self.assertIn("structure EsRat where", lean_path.read_text(encoding="utf-8"))

            out_buf2 = io.StringIO()
            err_buf2 = io.StringIO()
            with mock.patch("shutil.which", return_value=None):
                with contextlib.redirect_stdout(out_buf2), contextlib.redirect_stderr(err_buf2):
                    rc2 = cli_main([str(src_path), "--prove", "--prover", "lean"])
            self.assertEqual(rc2, 1)
            self.assertIn('I couldn\'t find "lean" on your PATH.', err_buf2.getvalue())

    def test_r2_c1_is_whole_goal_never_promotes_binder_to_int(self):
        src = "\n".join([
            "EnglishScript 1.11.",
            'Ask "x?" and let x (number) be the reply.',
            "In every case, x is a whole number.",
        ])
        _, obs = emit_lean_source(src)
        self.assertEqual(len(obs), 1)
        self.assertIn("EsRat.isWhole", obs[0].lean_code)
        self.assertIn(": EsRat)", obs[0].lean_code)
        self.assertNotIn(":\n    True :=", obs[0].lean_code)

    def test_r2_c2_kind_world_quantifiers_refused(self):
        src_some = "\n".join([
            "EnglishScript 1.11.",
            "An account has a balance (number).",
            "In every case, at least one account's balance is 5.",
        ])
        _, obs_some = emit_lean_source(src_some)
        self.assertEqual(len(obs_some), 1)
        self.assertEqual(obs_some[0].lean_code, "")

        src_no = "\n".join([
            "EnglishScript 1.11.",
            "An account has a balance (number).",
            "To work out the lie (number) for a count (number):",
            "  This value works only when no account's balance is 5.",
            "  By the end, the answer is 999.",
            "  The answer is 0.",
        ])
        _, obs_no = emit_lean_source(src_no)
        self.assertEqual(len(obs_no), 1)
        self.assertEqual(obs_no[0].lean_code, "")

    def test_r2_c3_state_proc_local_and_nested_entity_aliasing_refused(self):
        src_local = "\n".join([
            "EnglishScript 1.11.",
            "An account has a balance (number).",
            "To drain a sender (account):",
            "  This verb works only when sender's balance is at least 10.",
            "  By the end, sender's balance is at least 10.",
            "  Let alias be sender.",
            "  Set alias's balance to 0 - 5.",
        ])
        _, obs_local = emit_lean_source(src_local)
        self.assertEqual(len(obs_local), 1)
        self.assertEqual(obs_local[0].lean_code, "")

        src_nested = "\n".join([
            "EnglishScript 1.11.",
            "An account has a balance (number).",
            "A wallet has an owner (account).",
            "To sneak a w (wallet) with an acct (account):",
            "  This verb works only when acct's balance is at least 10.",
            "  By the end, acct's balance is at least 10.",
            "  Let o be w's owner.",
            "  Set o's balance to 0 - 5.",
        ])
        _, obs_nested = emit_lean_source(src_nested)
        self.assertEqual(len(obs_nested), 1)
        self.assertEqual(obs_nested[0].lean_code, "")

    def test_r2_c4_auto_never_drops_second_post_clause_or_inline_promise_on_cant_tell(self):
        src_two_post = "\n".join([
            "EnglishScript 1.11.",
            "To work out the tricky (number) for a count (number):",
            "  This value works only when the count is a whole number.",
            "  By the end, the answer is at least 0.",
            "  By the end, the answer is 999.",
            "  If (the count - 1) * (the count - 1) is at least 0:",
            "    The answer is 0.",
            "  The answer is 0.",
        ])
        with tempfile.TemporaryDirectory() as td:
            pass_line4_only = _make_fake_lean(
                Path(td),
                "lean_line4_only",
                "import sys\n"
                "text = open(sys.argv[-1], encoding='utf-8').read()\n"
                "if 'es_thm_tricky_5' in text:\n"
                "    sys.exit(1)\n"
                "sys.exit(0)\n",
            )
            res_auto, _, _ = prove_source(src_two_post, prover="auto", lean_bin=pass_line4_only)
            self.assertTrue(any(r.status != "holds" for r in res_auto))

        src_inline = "\n".join([
            "EnglishScript 1.11.",
            "To work out the tricky2 (number) for a count (number):",
            "  This value works only when the count is a whole number.",
            "  By the end, the answer is at least 0.",
            "  If (the count - 1) * (the count - 1) is at least 0:",
            "    In every case, 1 is 2.",
            "    The answer is 0.",
            "  The answer is 0.",
        ])
        with tempfile.TemporaryDirectory() as td:
            pass_line4_only = _make_fake_lean(
                Path(td),
                "lean_line4_only2",
                "import sys\n"
                "text = open(sys.argv[-1], encoding='utf-8').read()\n"
                "if 'es_thm_tricky2_inline_6' in text:\n"
                "    sys.exit(1)\n"
                "sys.exit(0)\n",
            )
            res_auto2, _, _ = prove_source(src_inline, prover="auto", lean_bin=pass_line4_only)
            self.assertTrue(any(r.status != "holds" for r in res_auto2))

    def test_r2_c5_top_level_and_fixed_global_division_guards_preserved(self):
        src_top = "\n".join([
            "EnglishScript 1.11.",
            "Let d be 0.",
            "Let r be 10 / d.",
            "In every case, r is 0.",
        ])
        _, obs_top = emit_lean_source(src_top)
        self.assertEqual(len(obs_top), 1)
        self.assertIn("¬ EsRat.eq", obs_top[0].lean_code)

        src_fixed = "\n".join([
            "EnglishScript 1.11.",
            "Let bad always be 1 / 0.",
            "To work out the boom (number):",
            "  By the end, the answer is 0.",
            "  The answer is bad.",
        ])
        _, obs_fixed = emit_lean_source(src_fixed)
        self.assertEqual(len(obs_fixed), 1)
        self.assertEqual(obs_fixed[0].lean_code, "")

    def test_r2_c6_must_succeed_refused(self):
        src = "\n".join([
            "EnglishScript 1.11.",
            "To work out the unwrap (number, if any) of a val (number, if any):",
            "  By the end, the answer is val.",
            '  Let v be val or else fail because "missing".',
            "  The answer is v.",
        ])
        _, obs = emit_lean_source(src)
        self.assertEqual(len(obs), 1)
        self.assertEqual(obs[0].lean_code, "")

    def test_r2_c7_div_guards_never_leak_unbound_let_vars(self):
        src = "\n".join([
            "EnglishScript 1.11.",
            "To work out the safe div (number) of a top (number) by a bottom (number):",
            "  By the end, the answer is at least 0 or the answer is less than 0.",
            "  In every case, top is top.",
            "  Let denom be bottom + 1.",
            "  The answer is top / denom.",
            "To work out the caller (number) of a top (number) by a bottom (number):",
            "  By the end, the answer is at least 0 or the answer is less than 0.",
            "  The answer is the safe div of top by bottom.",
        ])
        lean_text, obs = emit_lean_source(src)
        self.assertIn("@[simp] def es_safe_div", lean_text)
        post_obs = [o for o in obs if o.line == 3]
        inline_obs = [o for o in obs if o.line == 4]
        caller_obs = [o for o in obs if o.line == 8]
        self.assertEqual(len(post_obs), 1)
        self.assertIn("let es_denom", post_obs[0].lean_code)
        self.assertEqual(len(inline_obs), 1)
        self.assertNotIn("es_denom", inline_obs[0].lean_code)
        self.assertEqual(len(caller_obs), 1)
        self.assertIn("let es_denom", caller_obs[0].lean_code)

    def test_r2_m1_m2_mixed_assumption_and_vacuous_precondition_certificate(self):
        src_mixed = "\n".join([
            "EnglishScript 1.11.",
            'Ask "y?" and let y (number) be the reply.',
            "Let x be 2.",
            "An assumption called mixed is that x * x is 9 and y is at least 0.",
            "Provided mixed:",
            "  In every case, 1 is 2.",
        ])
        _, obs_mixed = emit_lean_source(src_mixed)
        self.assertEqual(len(obs_mixed), 1)
        self.assertNotIn("h_assump_1", obs_mixed[0].lean_code)

        src_vac = "\n".join([
            "EnglishScript 1.11.",
            "To work out the vacuous (number) for a count (number):",
            "  This value works only when 1 is 2.",
            "  By the end, the answer is 999.",
            "  The answer is 0.",
        ])
        with tempfile.TemporaryDirectory() as td:
            ok_bin = _make_fake_lean(Path(td), "lean_ok", "import sys\nsys.exit(0)\n")
            cert = build_certificate(src_vac, prover="lean", lean_bin=ok_bin)
            self.assertEqual(len(cert.unconditional), 0)
            res_vac, _, _ = prove_source(src_vac, prover="lean", lean_bin=ok_bin)
            self.assertTrue(any(r.status == "fails" for r in res_vac))
            self.assertFalse(any(r.status == "holds" for r in res_vac))

    def test_r3_c1_int_literals_annotated_to_prevent_nat_truncation(self):
        src = "\n".join([
            "EnglishScript 1.11.",
            "To work out the nat sub bug (number) for a count (number):",
            "  This value works only when the count is a whole number.",
            "  By the end, 0 - 5 is 0.",
            "  The answer is 1.",
        ])
        _, obs = emit_lean_source(src)
        self.assertEqual(len(obs), 1)
        self.assertIn("((0 : Int) - (5 : Int)) = (0 : Int)", obs[0].lean_code)

    def test_r3_c2_lifecycle_assignment_refused_in_lean(self):
        src = "\n".join([
            "EnglishScript 1.11.",
            "A status is one of open or closed.",
            "A status begins as open.",
            "A status may move from open to closed.",
            "A ticket has a state (status) and a count (number).",
            "To advance a t (ticket):",
            "  This verb works only when t's count is a whole number.",
            "  By the end, t's count is at least 0.",
            "  If (t's count - 1) * (t's count - 1) is at least 0:",
            "    Set t's state to open.",
            "  Set t's count to (t's count - 1) * (t's count - 1).",
        ])
        _, obs = emit_lean_source(src)
        self.assertEqual(len(obs), 1)
        self.assertEqual(obs[0].lean_code, "")

    def test_r3_c3_reactive_handlers_refuse_state_procs_and_havoc_top_level(self):
        src = "\n".join([
            "EnglishScript 1.11.",
            "A status is one of open or closed.",
            "An account has a balance (number) and a state (status).",
            "Whenever an account's state becomes closed:",
            "  Set the account's balance to 0 - 100.",
            "To close an acc (account):",
            "  This verb works only when acc's balance is at least 0.",
            "  By the end, acc's balance is at least 0.",
            "  Set acc's state to closed.",
        ])
        _, obs = emit_lean_source(src)
        self.assertEqual(len(obs), 1)
        self.assertEqual(obs[0].lean_code, "")


if __name__ == "__main__":
    unittest.main()
