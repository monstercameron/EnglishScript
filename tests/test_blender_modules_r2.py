from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from englishscript import EnglishError, _constitution, _equations, _structured, compile_source, prove_source


class SnapshotConcurrencyTests(unittest.TestCase):
    def test_restore_clashes_with_top_level_variable_write(self):
        source = (
            "Let x be 1.\n"
            "Let snap be a snapshot of the world.\n"
            "At the same time:\n"
            "  Set x to 50.\n"
            "  Restore the world to snap.\n"
            'Say "x={x}".\n'
        )
        with self.assertRaises(EnglishError) as err:
            compile_source(source)
        self.assertIn('clash over "x"', err.exception.message)

    def test_apply_patch_clashes_with_top_level_variable_write(self):
        source = (
            "Let x be 1.\n"
            "Let before be a snapshot of the world.\n"
            "Set x to 2.\n"
            "Let patch be the differences from before to the world.\n"
            "At the same time:\n"
            "  Set x to 50.\n"
            "  Apply patch to the world.\n"
        )
        with self.assertRaises(EnglishError) as err:
            compile_source(source)
        self.assertIn('clash over "x"', err.exception.message)

    def test_reverse_patch_clashes_with_top_level_variable_read(self):
        source = (
            "Let x be 1.\n"
            "Let before be a snapshot of the world.\n"
            "Set x to 2.\n"
            "Let patch be the differences from before to the world.\n"
            "At the same time:\n"
            "  Say x.\n"
            "  Reverse patch on the world.\n"
        )
        with self.assertRaises(EnglishError) as err:
            compile_source(source)
        self.assertIn('clash over "x"', err.exception.message)

    def test_restore_with_unrelated_output_still_compiles(self):
        source = (
            "Let snap be a snapshot of the world.\n"
            "At the same time:\n"
            "  Restore the world to snap.\n"
            '  Say "done".\n'
        )
        compile_source(source)


class ConstitutionRevisionTests(unittest.TestCase):
    def _constitution_folder(self, constitution_source):
        folder = tempfile.TemporaryDirectory()
        Path(folder.name, "constitution.english").write_text(constitution_source, encoding="utf-8")
        return folder, _constitution.canonical_sha256(constitution_source)

    def test_refuses_ungoverned_rewritable_verb_with_changes_only_and_revision(self):
        constitution_source = "This chapter is a constitution.\n"
        folder, pin = self._constitution_folder(constitution_source)
        self.addCleanup(folder.cleanup)
        source = (
            "EnglishScript 1.41.\n"
            f'Use the constitution chapter as the constitution pinned to "{pin}".\n'
            "A ledger has a balance (number).\n"
            "There is a ledger called Main whose balance is 0.\n"
            "To check rate for a l (ledger) with a base (number), giving (number):\n"
            "  This verb may be rewritten.\n"
            "  This verb works only when the base is at least 0.\n"
            "  This verb changes only l's balance.\n"
            "  This verb produces no external effects.\n"
            "  This verb never fails.\n"
            "  By the end, the answer is base.\n"
            "  The answer is base.\n"
            "Verify a revision called sneaky for check rate:\n"
            "  Add 1 to l's balance.\n"
            "  The answer is base.\n"
            "Install sneaky.\n"
            "Check rate for Main with 5 and let r be the result.\n"
        )
        with self.assertRaises(EnglishError) as err:
            compile_source(source, folder=folder.name, name="main.english")
        self.assertIn("no authority rule in the constitution", err.exception.message)

    def test_refuses_ungoverned_rewritable_verb_with_changes_only_without_install(self):
        constitution_source = "This chapter is a constitution.\n"
        folder, pin = self._constitution_folder(constitution_source)
        self.addCleanup(folder.cleanup)
        source = (
            "EnglishScript 1.41.\n"
            f'Use the constitution chapter as the constitution pinned to "{pin}".\n'
            "A ledger has a balance (number).\n"
            "There is a ledger called Main whose balance is 0.\n"
            "To check rate for a l (ledger) with a base (number), giving (number):\n"
            "  This verb may be rewritten.\n"
            "  This verb works only when the base is at least 0.\n"
            "  This verb changes only l's balance.\n"
            "  This verb produces no external effects.\n"
            "  This verb never fails.\n"
            "  By the end, the answer is base.\n"
            "  The answer is base.\n"
        )
        with self.assertRaises(EnglishError) as err:
            compile_source(source, folder=folder.name, name="main.english")
        self.assertIn("no authority rule in the constitution", err.exception.message)

    def test_allows_pure_rewritable_verb_under_constitution(self):
        constitution_source = "This chapter is a constitution.\n"
        folder, pin = self._constitution_folder(constitution_source)
        self.addCleanup(folder.cleanup)
        source = (
            "EnglishScript 1.41.\n"
            f'Use the constitution chapter as the constitution pinned to "{pin}".\n'
            "To check rate for a base (number), giving (number):\n"
            "  This verb may be rewritten.\n"
            "  This verb works only when the base is at least 0.\n"
            "  This verb changes nothing.\n"
            "  This verb produces no external effects.\n"
            "  This verb never fails.\n"
            "  By the end, the answer is base.\n"
            "  The answer is base.\n"
        )
        compile_source(source, folder=folder.name, name="main.english")


class StructuredEquationHeaderTests(unittest.TestCase):
    ORDER_A = (
        "EnglishScript 1.41.\n"
        "Use structured English.\n"
        "A box has:\n"
        "  a value (number).\n"
        "The score of a box is:\n"
        "  10 when its value is at least 5.\n"
        "  0 otherwise.\n"
    )
    ORDER_B = (
        "Use structured English.\n"
        "EnglishScript 1.41.\n"
        "A box has:\n"
        "  a value (number).\n"
        "The score of a box is:\n"
        "  10 when its value is at least 5.\n"
        "  0 otherwise.\n"
    )

    def test_is_structured_accepts_both_header_orders_and_comments(self):
        self.assertTrue(_structured.is_structured(self.ORDER_A))
        self.assertTrue(_structured.is_structured(self.ORDER_B))
        self.assertTrue(_structured.is_structured("# note\nEnglishScript 1.41.\n# note\nUse structured English.\n"))
        self.assertFalse(_structured.is_structured("EnglishScript 1.41.\nA box has a value (number).\n"))
        self.assertFalse(_structured.is_structured("A box has a value (number).\n"))

    def test_unfold_preserves_version_header_in_both_orders(self):
        for source in (self.ORDER_A, self.ORDER_B):
            with self.subTest(first_line=source.splitlines()[0]):
                unfolded = _structured.unfold(source)
                self.assertEqual(unfolded.splitlines()[0], "EnglishScript 1.41.")
                self.assertNotIn("Use structured English.", unfolded)

    def test_equations_lower_with_map_accepts_both_header_orders(self):
        for source in (self.ORDER_A, self.ORDER_B):
            with self.subTest(first_line=source.splitlines()[0]):
                mapped = _equations.lower_with_map(source)
                self.assertIsNotNone(mapped)
                self.assertIn("To work out the score", mapped.text)

    def test_equations_replace_preserves_case_maps(self):
        source = (
            "EnglishScript 1.41.\n"
            "Use structured English.\n"
            "A box has:\n"
            "  a value (number).\n"
            "The score of a box is:\n"
            "  10 when its value is at least 5.\n"
            "  0 otherwise.\n"
            'Example "high":\n'
            "  There is a box called B whose value is 7.\n"
        )
        unfolded = _structured.unfold(source)
        structured_map, _ = _structured.lower_with_map(unfolded, unfolded)
        self.assertIn("high", structured_map.case_maps)
        equation_map = _equations.lower_with_map(structured_map)
        self.assertIsNotNone(equation_map)
        self.assertEqual(equation_map.case_maps, structured_map.case_maps)


class GrammarImaginedPropagationTests(unittest.TestCase):
    def test_parse_expression_marks_tree_binding_imagined(self):
        source = (
            "EnglishScript 1.41.\n"
            "A grammar for arithmetic matches:\n"
            '  An expression is a number followed by "+" followed by a number.\n'
            "  A number is one or more digits.\n"
            "Imagine draft (text):\n"
            '  The answer is "12+34".\n'
            "Let tree be the parse of draft with arithmetic.\n"
        )
        program = compile_source(source)
        self.assertTrue(program.compiler.globals.find("draft").imagined)
        self.assertTrue(program.compiler.globals.find("tree").imagined)


class PanelDiagnosticsAndTaintTests(unittest.TestCase):
    def test_malformed_perspective_raises_english_error(self):
        source = (
            "A review panel has perspectives:\n"
            '  a risk reviewer who focuses on "risk".\n'
        )
        with self.assertRaises(EnglishError) as err:
            compile_source(source)
        self.assertIn('Write a perspective as "<role>"', err.exception.message)

    def test_empty_panel_raises_english_error(self):
        source = "A review panel has perspectives:\n"
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_duplicate_and_blank_perspective_raise_english_error(self):
        duplicate = (
            "A review panel has perspectives:\n"
            '  "risk".\n'
            '  "Risk".\n'
        )
        with self.assertRaises(EnglishError) as err:
            compile_source(duplicate)
        self.assertIn("cannot repeat a perspective name", err.exception.message)

        blank = (
            "A review panel has perspectives:\n"
            '  "   ".\n'
        )
        with self.assertRaises(EnglishError) as err:
            compile_source(blank)
        self.assertIn("perspective name cannot be empty", err.exception.message)

    def test_assess_propagates_imagined_taint_to_consensus(self):
        source = (
            "EnglishScript 1.41.\n"
            "An approval is one of approved or rejected.\n"
            "A box has a verdict (approval, if any).\n"
            "There is a box called Real.\n"
            "A review panel has perspectives:\n"
            '  "risk".\n'
            "Imagine draft (text):\n"
            '  The answer is "ship it".\n'
            "Assess draft with the review panel requiring at least 1 of 1 in agreement "
            "and let decision (approval, if any) be the consensus.\n"
            "Set Real's verdict to decision.\n"
        )
        with self.assertRaises(EnglishError) as err:
            compile_source(source)
        self.assertIn("cannot be stored in real state", err.exception.message)

    def test_assess_propagates_imagined_taint_to_breakdown_and_vote_counts(self):
        breakdown_source = (
            "EnglishScript 1.41.\n"
            "An approval is one of approved or rejected.\n"
            "A box has a notes (list of text).\n"
            "There is a box called Real.\n"
            "A review panel has perspectives:\n"
            '  "risk".\n'
            "Imagine draft (text):\n"
            '  The answer is "ship it".\n'
            "Assess draft with the review panel requiring at least 1 of 1 in agreement "
            "and let decision (approval, if any) be the consensus "
            "and let details (list of text) be the breakdown.\n"
            "Set Real's notes to details.\n"
        )
        with self.assertRaises(EnglishError) as err:
            compile_source(breakdown_source)
        self.assertIn("cannot be stored in real state", err.exception.message)

        counts_source = (
            "EnglishScript 1.41.\n"
            "An approval is one of approved or rejected.\n"
            "A box has a tally (map from approval to number).\n"
            "There is a box called Real.\n"
            "A review panel has perspectives:\n"
            '  "risk".\n'
            "Imagine draft (text):\n"
            '  The answer is "ship it".\n'
            "Assess draft with the review panel requiring at least 1 of 1 in agreement "
            "and let decision (approval, if any) be the consensus "
            "and let counts (map from approval to number) be the vote counts.\n"
            "Set Real's tally to counts.\n"
        )
        with self.assertRaises(EnglishError) as err:
            compile_source(counts_source)
        self.assertIn("cannot be stored in real state", err.exception.message)

    def test_assess_propagates_imagined_taint_from_interpolation_and_branch(self):
        interpolated_source = (
            "EnglishScript 1.41.\n"
            "An approval is one of approved or rejected.\n"
            "A box has a verdict (approval, if any).\n"
            "There is a box called Real.\n"
            "A review panel has perspectives:\n"
            '  "risk".\n'
            "Imagine draft (text):\n"
            '  The answer is "ship it".\n'
            'Assess "proposal: {draft}" with the review panel requiring at least 1 of 1 in agreement '
            "and let decision (approval, if any) be the consensus.\n"
            "Set Real's verdict to decision.\n"
        )
        with self.assertRaises(EnglishError) as err:
            compile_source(interpolated_source)
        self.assertIn("cannot be stored in real state", err.exception.message)

        branch_source = (
            "EnglishScript 1.41.\n"
            "An approval is one of approved or rejected.\n"
            "A box has a verdict (approval, if any).\n"
            "There is a box called Real.\n"
            "A review panel has perspectives:\n"
            '  "risk".\n'
            "Imagine flag (yes or no):\n"
            "  The answer is yes.\n"
            "If flag is yes:\n"
            '  Assess "ship it" with the review panel requiring at least 1 of 1 in agreement '
            "and let decision (approval, if any) be the consensus.\n"
            "  Set Real's verdict to decision.\n"
        )
        with self.assertRaises(EnglishError) as err:
            compile_source(branch_source)
        self.assertIn("cannot be stored in real state", err.exception.message)

    def test_assess_allows_non_imagined_subject(self):
        source = (
            "EnglishScript 1.41.\n"
            "An approval is one of approved or rejected.\n"
            "A box has a verdict (approval, if any).\n"
            "There is a box called Real.\n"
            "A review panel has perspectives:\n"
            '  "risk".\n'
            'Assess "ship it" with the review panel requiring at least 1 of 1 in agreement '
            "and let decision (approval, if any) be the consensus.\n"
            "Set Real's verdict to decision.\n"
        )
        compile_source(source)


class VerifiedCalculationProofTests(unittest.TestCase):
    def test_verified_calculation_allows_unrelated_proof(self):
        source = (
            "EnglishScript 1.41.\n"
            'Ask the model for a verified calculation (number) called double value for "double a number":\n'
            "  Inputs:\n"
            "    The n (number, at least 0).\n"
            "  In every case, the answer is at least 0.\n"
            "Let x be 5.\n"
            "In every case, x is 5.\n"
        )
        compile_source(source)
        results, _, _ = prove_source(source)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "holds")

    def test_verified_calculation_proves_call_contract_and_catches_violation(self):
        holding_source = (
            "EnglishScript 1.41.\n"
            'Ask the model for a verified calculation (number) called double value for "double a number":\n'
            "  Inputs:\n"
            "    The n (number, at least 0).\n"
            "  In every case, the answer is at least 0.\n"
            "Let y be double value with n as 5.\n"
            "In every case, y is at least 0.\n"
        )
        results, _, _ = prove_source(holding_source)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "holds")

        failing_source = holding_source.replace("y is at least 0.", "y is at least 1.")
        results, _, _ = prove_source(failing_source)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "fails")

    def test_verified_calculation_cli_prove_and_certificate(self):
        source = (
            "EnglishScript 1.41.\n"
            'Ask the model for a verified calculation (number) called double value for "double a number":\n'
            "  Inputs:\n"
            "    The n (number, at least 0).\n"
            "  In every case, the answer is at least 0.\n"
            "Let y be double value with n as 5.\n"
            "In every case, y is at least 0.\n"
        )
        repo_dir = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder, "calc.english")
            script.write_text(source, encoding="utf-8")
            prove_proc = subprocess.run(
                [sys.executable, "-m", "englishscript", "--prove", str(script)],
                cwd=repo_dir, capture_output=True, text=True,
            )
            self.assertEqual(prove_proc.returncode, 0, prove_proc.stdout + prove_proc.stderr)
            self.assertIn("holds: In every case, y is at least 0.", prove_proc.stdout)

            cert_proc = subprocess.run(
                [sys.executable, "-m", "englishscript", "--certificate", str(script)],
                cwd=repo_dir, capture_output=True, text=True,
            )
            self.assertEqual(cert_proc.returncode, 0, cert_proc.stdout + cert_proc.stderr)
            self.assertIn("# Guarantee Certificate", cert_proc.stdout)
            self.assertIn("[promise] (line 7)", cert_proc.stdout)
            self.assertIn("[model] (line 2)", cert_proc.stdout)


if __name__ == "__main__":
    unittest.main()
