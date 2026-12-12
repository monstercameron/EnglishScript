import unittest

from englishscript import EnglishError, compile_source


BASE = '''An expense has an amount (number).
Policy for whether approval needed of an expense:
  Refuse when the expense's amount is less than 0 because "except that".
  If the expense's amount is less than 50, the answer is no.
  Normally, the answer is yes.
'''


class PolicyAnalogyTests(unittest.TestCase):
    def test_derived_policy_adds_closed_rule_without_changing_source_policy(self):
        source = BASE + '''Policy for whether corporate approval needed of an expense follows approval needed, except that:
  If the expense's amount is less than 250, the answer is no.
There is an expense called Small whose amount is 100.
There is an expense called Large whose amount is 300.
Say the approval needed of Small.
Say the corporate approval needed of Small.
Say the corporate approval needed of Large.
'''
        output = []
        compile_source(source).run(output.append, testing=True)
        self.assertEqual(output, ["yes", "no", "yes"])

    def test_named_default_replacement_keeps_inherited_refusal_and_rules(self):
        source = BASE + '''Policy for whether strict approval needed of an expense follows approval needed, except that:
  Replace the default rule with:
    Normally, the answer is no.
There is an expense called Large whose amount is 300.
Say the strict approval needed of Large.
'''
        output = []
        compile_source(source).run(output.append, testing=True)
        self.assertEqual(output, ["no"])

    def test_replacement_does_not_erase_inherited_refusal(self):
        source = BASE + '''Policy for whether strict approval needed of an expense follows approval needed, except that:
  Replace the default rule with:
    Normally, the answer is no.
There is an expense called Negative whose amount is -1.
Say the strict approval needed of Negative.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(lambda *_: None, testing=True)
        self.assertIn('because "except that"', caught.exception.message)

    def test_same_tier_overlap_is_reverified_and_rejected(self):
        source = BASE + '''Policy for whether corporate approval needed of an expense follows approval needed, except that:
  If the expense's amount is less than 100, the answer is yes.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("Two rules in this policy disagree", caught.exception.message)

    def test_self_derivation_reports_cycle(self):
        source = '''An expense has an amount (number).
Policy for whether approval needed of an expense follows approval needed, except that:
  Normally, the answer is no.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("cycle", caught.exception.message)

    def test_forward_derivation_cycle_is_found_before_missing_base_error(self):
        source = '''An expense has an amount (number).
Policy for whether corporate approval needed of an expense follows strict approval needed, except that:
  Normally, the answer is no.
Policy for whether strict approval needed of an expense follows corporate approval needed, except that:
  Normally, the answer is no.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("cycle", caught.exception.message)

    def test_unrelated_later_cycle_does_not_reject_current_derivation(self):
        source = BASE + '''Policy for whether corporate approval needed of an expense follows approval needed, except that:
  If the expense's amount is less than 250, the answer is no.
Policy for whether first approval needed of an expense follows second approval needed, except that:
  Normally, the answer is no.
Policy for whether second approval needed of an expense follows first approval needed, except that:
  Normally, the answer is no.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.line.number, 8)
        self.assertIn("cycle", caught.exception.message)

    def test_derivation_depth_is_bounded(self):
        source = BASE + '''Policy for whether corporate approval needed of an expense follows approval needed, except that:
  However, if the expense's amount is more than 100 and the expense's amount is less than 200, the answer is no.
Policy for whether executive approval needed of an expense follows corporate approval needed, except that:
  However, if the expense's amount is more than 200 and the expense's amount is less than 300, the answer is no.
Policy for whether global approval needed of an expense follows executive approval needed, except that:
  However, if the expense's amount is more than 300 and the expense's amount is less than 400, the answer is no.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("at most two levels deep", caught.exception.message)

    def test_forward_and_non_policy_sources_fail_closed(self):
        forward = '''An expense has an amount (number).
Policy for whether corporate approval needed of an expense follows approval needed, except that:
  Normally, the answer is no.
Policy for whether approval needed of an expense:
  Normally, the answer is yes.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(forward)
        self.assertIn("already declared closed Policy", caught.exception.message)
        non_policy = '''An expense has an amount (number).
To approve an expense:
  Say "approved".
Policy for whether strict approval needed of an expense follows approve an expense, except that:
  Normally, the answer is no.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(non_policy)
        self.assertIn("already declared closed Policy", caught.exception.message)

    def test_role_mismatch_is_rejected(self):
        source = BASE + '''Policy for whether corporate approval needed for an expense follows approval needed, except that:
  Normally, the answer is no.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("must keep the source Policy's role names", caught.exception.message)

    def test_default_cannot_be_added_implicitly(self):
        source = BASE + '''Policy for whether corporate approval needed of an expense follows approval needed, except that:
  Normally, the answer is no.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("Replace the default rule with", caught.exception.message)

    def test_derivation_header_must_start_with_policy_for(self):
        source = '''An expense has an amount (number).
This nonsense whether corporate approval needed of an expense follows approval needed, except that:
  Normally, the answer is no.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertNotIn("closed Policy", caught.exception.message)

    def test_added_rules_use_the_closed_policy_purity_check(self):
        source = '''An expense has an amount (number).
Let the limit be 100.
Policy for whether approval needed of an expense:
  Normally, the answer is yes.
Policy for whether corporate approval needed of an expense follows approval needed, except that:
  If the expense's amount is less than the limit, the answer is no.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("only its stated roles", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
