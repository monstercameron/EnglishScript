import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source, prove_source
from englishscript.lexer import EnglishError
from englishscript._checked_rules import bind, apply
from englishscript._revision import offer_revision
from tests.test_checked_rules import evidence_for


TARGET = '''To calculate discount for a purchase (money), giving (money):
  This verb may be rewritten.
  This verb works only when the purchase is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most 20% of the purchase.
  The answer is 10% of the purchase.
'''


class CheckedRuleSyntaxTests(unittest.TestCase):
    def test_admit_and_withdraw_call_checked_rule_api(self):
        program = compile_source(TARGET +
            'Admit the checked rule "weekday rate" for calculate discount.\n'
            'Withdraw the checked rule "weekday rate" for calculate discount.\n')

        def bind_real_evidence(env):
            bind(env.world, {'weekday rate': evidence_for(env.world.revisions['calculate discount'])})

        program.steps.insert(0, bind_real_evidence)
        world = program.run(out=lambda _text: None)
        self.assertNotIn('weekday rate', world._checked_rules_active)
        self.assertEqual(apply(world, 'calculate discount', {'purchase': 100}, lambda _args: 'teacher'),
                         'teacher')

    def test_missing_trust_denial_is_propagated(self):
        program = compile_source(TARGET +
            'Admit the checked rule "weekday rate" for calculate discount.\n')
        program.steps.insert(0, lambda env: bind(env.world, None))
        with self.assertRaisesRegex(EnglishError, 'No checked evidence is bound'):
            program.run(out=lambda _text: None)

    def test_stale_acceptance_is_rejected_by_real_checker(self):
        program = compile_source(TARGET +
            'Admit the checked rule "weekday rate" for calculate discount.\n')

        def bind_then_change(env):
            slot = env.world.revisions['calculate discount']
            bind(env.world, {'weekday rate': evidence_for(slot)})
            proposal = offer_revision(env.world, 'calculate discount', 'The answer is 5% of the purchase.')
            self.assertIsNotNone(proposal.revision)
            env.world._commit_pending_swaps()

        program.steps.insert(0, bind_then_change)
        with self.assertRaisesRegex(EnglishError, 'changed after'):
            program.run(out=lambda _text: None)

    def test_target_must_be_one_directly_visible_rewritable_verb(self):
        ordinary = TARGET.replace('calculate discount', 'calculate tax').replace(
            '  This verb may be rewritten.\n', '')
        with self.assertRaisesRegex(EnglishError, 'rewritable'):
            compile_source(ordinary +
                'Admit the checked rule "weekday rate" for calculate tax.\n')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'helper.english').write_text(TARGET, encoding='utf-8')
            with self.assertRaisesRegex(EnglishError, 'entry-program'):
                compile_source(
                    'Use the helper chapter.\n'
                    'Withdraw the checked rule "weekday rate" for calculate discount.\n',
                    folder=root)

    def test_actions_are_top_level_only_even_inside_helpers(self):
        source = TARGET + '''To update discounts:
  Admit the checked rule "weekday rate" for calculate discount.
'''
        with self.assertRaisesRegex(EnglishError, 'top level'):
            compile_source(source)

    def test_empty_or_padded_names_are_rejected(self):
        for name in ('', ' weekday rate '):
            with self.subTest(name=name), self.assertRaises(EnglishError):
                compile_source(TARGET +
                    f'Admit the checked rule "{name}" for calculate discount.\n')

    def test_rule_actions_do_not_accept_dynamic_code_blocks(self):
        source = TARGET + '''Admit the checked rule "weekday rate" for calculate discount:
  Run the rule's source.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_explicit_action_cannot_collide_with_user_verb(self):
        source = TARGET + '''To admit the checked rule:
  Say "user verb".
Admit the checked rule "weekday rate" for calculate discount.
'''
        with self.assertRaisesRegex(EnglishError, 'could also be a user verb'):
            compile_source(source)

    def test_admission_action_is_opaque_to_proofs(self):
        source = TARGET + '''Admit the checked rule "weekday rate" for calculate discount.
Calculate discount for $100 and let result value be the result.
In every case, result value is $10.
'''
        results, _, _ = prove_source(source)
        claim = next(result for result in results if result.line.text.strip() ==
                     'In every case, result value is $10.')
        self.assertNotEqual(claim.status, 'holds')


if __name__ == '__main__':
    unittest.main()
