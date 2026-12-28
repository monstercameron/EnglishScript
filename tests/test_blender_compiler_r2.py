import unittest

from englishscript import EnglishError, compile_source, prove_source
from englishscript._structured import lower_with_map as structured_lower
from englishscript._equations import lower_with_map as equation_lower


def run_source(source, *, simulated=False, files=None):
    out = []
    read = (lambda path: files.get(path.name)) if files is not None else None
    world = compile_source(source, read=read).run(out=out.append, simulated=simulated)
    return out, world


class Bug15MeanwhileSharedStrandsTests(unittest.TestCase):
    def test_meanwhile_hides_uncommitted_try_writes_and_keeps_committed_writes(self):
        source = '''Let committed be 0.
Let tentative be 0.
Meanwhile:
  Wait 1 second.
  Say "during try: tentative={tentative}".
  Set committed to 100.
Try:
  Set tentative to 42.
  Wait 2 seconds.
  Fail because "boom".
If that fails:
  Say "rolled back".
Say "after: committed={committed}, tentative={tentative}".
'''
        out, world = run_source(source, simulated=True)
        self.assertEqual(
            out,
            ["during try: tentative=0", "rolled back", "after: committed=100, tentative=0"],
        )
        self.assertTrue(world.strands.shared)

    def test_meanwhile_with_committing_try_merges_both_writes(self):
        source = '''Let committed be 0.
Let tentative be 0.
Meanwhile:
  Wait 1 second.
  Say "during try: tentative={tentative}".
  Set committed to 100.
Try:
  Set tentative to 42.
  Wait 2 seconds.
If that fails:
  Say "failed".
Say "after: committed={committed}, tentative={tentative}".
'''
        out, _ = run_source(source, simulated=True)
        self.assertEqual(
            out,
            ["during try: tentative=0", "after: committed=100, tentative=42"],
        )


class Bug16RacerDropsStepsTests(unittest.TestCase):
    def test_abandoned_racer_drops_pure_compensated_step(self):
        source = '''EnglishScript 1.41.
Let x be 0.
Let y be 0.
To bump:
  Set x to 99.
To compensate for bumping:
  Say "COMPENSATED LOSER".
  Set x to -1.
To slow branch:
  Do as a step called "slow":
    Bump.
  Wait 5 seconds.
To fast branch:
  Wait 1 second.
  Set y to 5.
Whichever finishes first:
  Slow branch.
  Fast branch.
Undo the step called "slow".
'''
        with self.assertRaisesRegex(EnglishError, 'No step called "slow" has been recorded\\.'):
            run_source(source, simulated=True)

    def test_losing_racer_after_tie_drops_pure_compensated_step(self):
        source = '''EnglishScript 1.41.
Let x be 0.
Let winner be 0.
To bump:
  Set x to 99.
To compensate for bumping:
  Say "COMPENSATED LOSER".
  Set x to -1.
To first branch:
  Wait 1 second.
  Set winner to 1.
To second branch:
  Wait 1 second.
  Do as a step called "late":
    Bump.
Whichever finishes first:
  First branch.
  Second branch.
Try:
  Undo the step called "late".
If that fails:
  Say the problem.
Say "winner={winner}, x={x}".
'''
        out, _ = run_source(source, simulated=True)
        self.assertEqual(out, ['No step called "late" has been recorded.', "winner=1, x=0"])

    def test_winning_racer_keeps_pure_compensated_step(self):
        source = '''EnglishScript 1.41.
Let x be 0.
Let y be 0.
To bump:
  Set x to 99.
To compensate for bumping:
  Say "COMPENSATED WINNER".
  Set x to -1.
To fast branch:
  Do as a step called "fast":
    Bump.
  Wait 1 second.
To slow branch:
  Wait 5 seconds.
  Set y to 5.
Whichever finishes first:
  Fast branch.
  Slow branch.
Say "before={x}".
Undo the step called "fast".
Say "after={x}, y={y}".
'''
        out, _ = run_source(source, simulated=True)
        self.assertEqual(out, ["before=99", "COMPENSATED WINNER", "after=-1, y=0"])

    def test_abandoned_racer_keeps_step_with_external_effect(self):
        source = '''EnglishScript 1.41.
Let x be 0.
Let y be 0.
To charge:
  Set x to 99.
  Say "CHARGED".
To compensate for charging:
  Say "COMPENSATED".
  Set x to -1.
To slow branch:
  Do as a step called "slow":
    Charge.
  Wait 5 seconds.
To fast branch:
  Wait 1 second.
  Set y to 5.
Whichever finishes first:
  Slow branch.
  Fast branch.
Undo the step called "slow".
Say "after={x}, y={y}".
'''
        out, _ = run_source(source, simulated=True)
        self.assertEqual(out, ["CHARGED", "COMPENSATED", "after=-1, y=5"])


class Bug17STryImplicitFailuresTests(unittest.TestCase):
    def test_try_within_records_timeout_implicit_failure(self):
        source = '''EnglishScript 1.41.
To test timeout, giving (number):
  This verb never fails.
  Try within 1 second:
    The answer is 1.
  If that fails because of a missing file:
    The answer is 0.
'''
        results, _, _ = prove_source(source)
        self.assertTrue(results)
        self.assertNotEqual(results[0].status, "holds")
        self.assertIn("timeout", results[0].message)

    def test_try_while_records_interruption_implicit_failure(self):
        source = '''EnglishScript 1.41.
To test interrupt with an active (yes or no), giving (number):
  This verb never fails.
  Try while active is yes:
    The answer is 1.
  If that fails because of a missing file:
    The answer is 0.
'''
        results, _, _ = prove_source(source)
        self.assertTrue(results)
        self.assertNotEqual(results[0].status, "holds")
        self.assertIn("interruption", results[0].message)

    def test_try_within_while_carries_both_implicit_failures(self):
        source = '''EnglishScript 1.41.
To test both with an active (yes or no), giving (number):
  Try within 1 second while active is yes:
    The answer is 1.
  If that fails because of a timeout:
    The answer is 0.
'''
        prog = compile_source(source)
        stry = prog.compiler.procs["test both"].sym_body[0]
        self.assertEqual(stry.implicit_failures, ("timeout", "interruption"))


class Bug19ComponentPagePrivacyTests(unittest.TestCase):
    def test_public_panel_component_refuses_confidential_child_note(self):
        source = '''Use the page library.
No confidential value may be shown in any public panel.
A customer has a confidential secret (text).
There is a customer called Ada whose secret is "SSN-999".
A usercard is a kind of panel.
A usercard has a customer (customer).
Inside each usercard:
  There is a note called Display whose wording is its customer's secret.
There is a usercard called Ada View whose customer is Ada.
'''
        with self.assertRaises(EnglishError) as err:
            compile_source(source)
        self.assertIn("sink in a public panel", err.exception.message)

    def test_public_panel_component_instantiated_by_keep_refuses_confidential_note(self):
        source = '''Use the page library.
No confidential value may be shown in any public panel.
A customer has a confidential secret (text).
There is a customer called Ada whose secret is "SSN-999".
A usercard is a kind of panel.
A usercard has a customer (customer).
Inside each usercard:
  There is a note called Display whose wording is its customer's secret.
Keep a usercard for each customer:
  Its customer is the customer.
'''
        with self.assertRaises(EnglishError) as err:
            compile_source(source)
        self.assertIn("sink in a public panel", err.exception.message)

    def test_public_panel_component_refuses_private_child_note_without_policy(self):
        source = '''Use the page library.
A customer has a private secret (text).
There is a customer called Ada whose secret is "SSN-999".
A usercard is a kind of panel.
A usercard has a customer (customer).
Inside each usercard:
  There is a note called Display whose wording is its customer's secret.
There is a usercard called Ada View whose customer is Ada.
'''
        with self.assertRaises(EnglishError) as err:
            compile_source(source)
        self.assertIn("sink in a public panel", err.exception.message)

    def test_confidential_panel_component_allows_confidential_child_note(self):
        source = '''Use the page library.
No confidential value may be shown in any public panel.
A customer has a confidential secret (text).
There is a customer called Ada whose secret is "SSN-999".
A secretcard is a kind of confidential panel.
A secretcard has a customer (customer).
Inside each secretcard:
  There is a note called Display whose wording is its customer's secret.
There is a secretcard called Ada Secret whose customer is Ada.
'''
        compile_source(source)

    def test_public_panel_component_allows_non_private_child_note(self):
        source = '''Use the page library.
No confidential value may be shown in any public panel.
A customer has a greeting (text) and a confidential secret (text).
There is a customer called Ada whose greeting is "Ada" and whose secret is "SSN-999".
A usercard is a kind of panel.
A usercard has a customer (customer).
Inside each usercard:
  There is a note called Display whose wording is its customer's greeting.
There is a usercard called Ada View whose customer is Ada.
'''
        compile_source(source)


class Bug21QualifiedChapterReadConflictTests(unittest.TestCase):
    CHAPTER = {
        "alpha.english": (
            "Let tally be 0.\n"
            "To bump by an amount (number):\n"
            "  Set tally to tally + amount.\n"
        )
    }

    def test_qualified_chapter_var_read_conflicts_with_chapter_write(self):
        source = '''Use the alpha chapter as Alpha.
At the same time:
  In Alpha, bump by 1.
  Say Alpha's tally.
'''
        with self.assertRaises(EnglishError) as err:
            compile_source(source, read=lambda p: self.CHAPTER.get(p.name))
        self.assertIn('clash over "tally"', err.exception.message)

    def test_qualified_chapter_var_read_without_write_compiles_and_runs(self):
        source = '''Use the alpha chapter as Alpha.
In Alpha, bump by 3.
At the same time:
  Say Alpha's tally.
  Say "ok".
'''
        out, _ = run_source(source, files=self.CHAPTER)
        self.assertEqual(sorted(out), ["3", "ok"])


class Bug23RewritableVerbEffectsTests(unittest.TestCase):
    def _rewritable_source(self, tail):
        return (
            "EnglishScript 1.41.\n"
            "A ledger has a balance (number) and a limit (number).\n"
            "There is a ledger called Main whose balance is 0 and whose limit is 50.\n"
            "To check rate for a l (ledger) with a base (number), giving (number):\n"
            "  This verb may be rewritten.\n"
            "  This verb works only when the base is at least 0.\n"
            "  This verb changes only l's balance.\n"
            "  This verb produces no external effects.\n"
            "  This verb never fails.\n"
            "  By the end, the answer is base.\n"
            "  The answer is base.\n"
            + tail
        )

    def test_claim_pure_calling_rewritable_mutator_is_refused(self):
        source = self._rewritable_source(
            "To claim pure:\n"
            "  This verb changes nothing.\n"
            "  Check rate for Main with 1 and ignore the result.\n"
        )
        with self.assertRaises(EnglishError) as err:
            compile_source(source)
        self.assertIn("Main's balance", err.exception.message)

    def test_transitive_claim_pure_calling_rewritable_mutator_is_refused(self):
        source = self._rewritable_source(
            "To wrapper:\n"
            "  Check rate for Main with 1 and ignore the result.\n"
            "To claim pure:\n"
            "  This verb changes nothing.\n"
            "  Wrapper.\n"
        )
        with self.assertRaises(EnglishError) as err:
            compile_source(source)
        self.assertIn("Main's balance", err.exception.message)

    def test_concurrent_call_to_rewritable_mutator_conflicts_with_read(self):
        source = self._rewritable_source(
            "At the same time:\n"
            "  Check rate for Main with 1 and ignore the result.\n"
            "  Say Main's balance.\n"
        )
        with self.assertRaises(EnglishError) as err:
            compile_source(source)
        self.assertIn('clash over "balance"', err.exception.message)

    def test_concurrent_call_to_rewritable_mutator_allows_unrelated_field_read(self):
        source = self._rewritable_source(
            "At the same time:\n"
            "  Check rate for Main with 1 and ignore the result.\n"
            "  Say Main's limit.\n"
        )
        out, _ = run_source(source)
        self.assertEqual(out, ["50"])

    def test_caller_declaring_matching_frame_is_allowed(self):
        source = self._rewritable_source(
            "To wrap Main:\n"
            "  This verb changes only Main's balance.\n"
            "  Check rate for Main with 1 and ignore the result.\n"
        )
        compile_source(source)

    def test_unbounded_rewritable_verb_is_conservatively_state_changing(self):
        source = '''EnglishScript 1.41.
To helper, giving (number):
  The answer is 1.
To claim pure:
  This verb changes nothing.
  Helper and ignore the result.
'''
        compiler = compile_source(source).compiler
        helper = compiler.procs["helper"]
        helper.may_be_rewritten = True
        helper.changes_only = None
        compiler.procs["claim pure"].effects.changes.clear()
        with self.assertRaises(EnglishError) as err:
            compiler.check_change_promises()
        self.assertIn("helper", err.exception.message)

    def test_pure_rewritable_verb_still_allowed_in_claim_pure_and_parallel(self):
        source = '''EnglishScript 1.41.
Let tally be 5.
To pure rate for a base (number), giving (number):
  This verb may be rewritten.
  This verb works only when the base is at least 0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is base.
  The answer is base.
To claim pure:
  This verb changes nothing.
  Pure rate for 1 and ignore the result.
At the same time:
  Pure rate for 1 and ignore the result.
  Say tally.
'''
        out, _ = run_source(source)
        self.assertEqual(out, ["5"])


class Bug24StructuredEquationsLoweringTests(unittest.TestCase):
    def test_structured_before_version_compiles_and_runs_piecewise_equation(self):
        source = '''Use structured English.
EnglishScript 1.41.
A box has:
  a value (number).
The score of a box is:
  10 when its value is at least 5.
  0 otherwise.
There is a box called High whose value is 7.
There is a box called Low whose value is 2.
Say "{the score of High},{the score of Low}".
'''
        out, _ = run_source(source)
        self.assertEqual(out, ["10,0"])

    def test_structured_and_equation_maps_preserve_case_maps_for_both_orders(self):
        for header in (
            "Use structured English.\nEnglishScript 1.41.\n",
            "EnglishScript 1.41.\nUse structured English.\n",
        ):
            with self.subTest(header=header.strip()):
                source = header + '''A box has:
  a value (number).
The score of a box is:
  10 when its value is at least 5.
  0 otherwise.
Example "high":
  There is a box called B whose value is 7.
'''
                smap, _ = structured_lower(source, source)
                emap = equation_lower(smap)
                self.assertIsNotNone(emap)
                self.assertEqual(emap.case_maps, smap.case_maps)


class Bug25MemberExprImaginedTests(unittest.TestCase):
    def test_member_read_from_imagined_parse_tree_cannot_be_stored_in_real_state(self):
        source = '''EnglishScript 1.41.
A real has a label (text).
There is a real called Main whose label is "".
A grammar for arithmetic matches:
  An expression is a number followed by "+" followed by a number.
  A number is one or more digits.
Imagine draft (text):
  The answer is "1+2".
Let tree be the parse of draft with arithmetic.
Set Main's label to tree's text.
'''
        with self.assertRaises(EnglishError) as err:
            compile_source(source)
        self.assertIn("cannot be stored in real state", err.exception.message)

    def test_member_read_from_real_parse_tree_still_allowed(self):
        source = '''EnglishScript 1.41.
A real has a label (text).
There is a real called Main whose label is "".
A grammar for arithmetic matches:
  An expression is a number followed by "+" followed by a number.
  A number is one or more digits.
Let tree be the parse of "1+2" with arithmetic.
Set Main's label to tree's text.
Say Main's label.
'''
        out, _ = run_source(source)
        self.assertEqual(out, ["1+2"])


class Bug26FactTableTaintPropagationTests(unittest.TestCase):
    def test_single_key_fact_table_propagates_private_taint(self):
        source = '''A user has a private code (text).
There is a user called Ada whose code is "secret".
The base stats are health, category and speed, in that order:
  "secret" has 100, "poison" and 50.
Let stats be the base stats for Ada's code.
Say the json of (stats's health or else 0).
'''
        with self.assertRaises(EnglishError) as err:
            compile_source(source)
        self.assertIn("private data", err.exception.message)

    def test_threshold_fact_table_propagates_imagined_taint(self):
        source = '''EnglishScript 1.41.
A real has a count (number).
There is a real called Main whose count is 0.
The tiers are rate in that order:
  "Plan" from 1 has 10.
Imagine sim level (number):
  The answer is 1.
Let row be the tiers for "Plan" at sim level.
Set Main's count to row's rate or else 0.
'''
        with self.assertRaises(EnglishError) as err:
            compile_source(source)
        self.assertIn("cannot be stored in real state", err.exception.message)

    def test_multi_key_fact_table_propagates_private_taint(self):
        source = '''A user has a private code (text).
There is a user called Ada whose code is "gold".
The multipliers give a factor (number) for a plan (text) against a region (text):
  "gold" against "us" gives 2.
Let row be the multipliers for Ada's code against "us".
Say the json of (row's factor or else 1).
'''
        with self.assertRaises(EnglishError) as err:
            compile_source(source)
        self.assertIn("private data", err.exception.message)

    def test_qualified_chapter_fact_table_propagates_private_taint(self):
        files = {
            "tables.english": (
                "The base stats are health, in that order:\n"
                '  "secret" has 100.\n'
            )
        }
        source = '''Use the tables chapter as Tables.
A user has a private code (text).
There is a user called Ada whose code is "secret".
Let stats be Tables's base stats for Ada's code.
Say the json of (stats's health or else 0).
'''
        with self.assertRaises(EnglishError) as err:
            compile_source(source, read=lambda p: files.get(p.name))
        self.assertIn("private data", err.exception.message)

    def test_clean_fact_table_lookup_still_works(self):
        source = '''The base stats are health, in that order:
  "hero" has 100.
Let stats be the base stats for "hero".
Say stats's health or else 0.
'''
        out, _ = run_source(source)
        self.assertEqual(out, ["100"])


class Bug28AskModelImaginedTaintTests(unittest.TestCase):
    def test_interpolated_imagined_prompt_marks_reply_imagined(self):
        source = '''EnglishScript 1.41.
A real has a label (text).
There is a real called Main whose label is "".
Imagine draft (text):
  The answer is "hi".
Ask the model "Echo {draft}" and let echoed (text) be the reply.
Set Main's label to echoed.
'''
        with self.assertRaises(EnglishError) as err:
            compile_source(source)
        self.assertIn("cannot be stored in real state", err.exception.message)

    def test_imagined_about_subject_marks_reply_imagined(self):
        source = '''EnglishScript 1.41.
A real has a label (text).
There is a real called Main whose label is "".
Imagine draft (text):
  The answer is "hi".
Ask the model "Summarize this." about draft and let summary (text) be the reply.
Set Main's label to summary.
'''
        with self.assertRaises(EnglishError) as err:
            compile_source(source)
        self.assertIn("cannot be stored in real state", err.exception.message)

    def test_ask_model_under_imagined_branch_marks_reply_imagined(self):
        source = '''EnglishScript 1.41.
A real has a label (text).
There is a real called Main whose label is "".
Imagine flag (yes or no):
  The answer is yes.
If flag is yes:
  Ask the model "Say ok." and let outcome (text) be the reply.
  Set Main's label to outcome.
'''
        with self.assertRaises(EnglishError) as err:
            compile_source(source)
        self.assertIn("cannot be stored in real state", err.exception.message)

    def test_ask_model_from_real_prompt_is_not_marked_imagined(self):
        source = '''EnglishScript 1.41.
A real has a label (text).
There is a real called Main whose label is "".
Ask the model "Say ok." and let echoed (text) be the reply.
Set Main's label to echoed.
'''
        prog = compile_source(source)
        self.assertFalse(prog.compiler.globals.find("echoed").imagined)


if __name__ == "__main__":
    unittest.main()
