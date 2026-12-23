import asyncio
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source, prove_source
from englishscript.lexer import EnglishError


TARGET = '''To compute fee for a purchase (money), giving (money):
  This verb may be rewritten.
  This verb works only when the purchase is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most 20% of the purchase.
  The answer is 10% of the purchase.
'''

CANDIDATE = '''Verify a revision called alternate for compute fee:
  The answer is 5% of the purchase.
'''


class RevisionSyntaxTests(unittest.TestCase):
    def test_verify_install_query_and_restore(self):
        source = (TARGET + CANDIDATE +
                  'Install alternate.\nCompute fee for $100 and let first be the result.\nSay first.\n'
                  'Let current be the active revision of compute fee.\nSay current.\n'
                  'Restore compute fee to revision 1.\n'
                  'Compute fee for $100 and let second be the result.\nSay second.\n')
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ['$5', '2', '$10'])

    def test_revision_declaration_original_restore_and_reinstall_reuse(self):
        declaration = '''A revision called spring rates for compute fee:
  The answer is 5% of the purchase.
'''
        source = (TARGET + declaration + 'Install spring rates.\n'
                  'Let first revision be the active revision of compute fee.\nSay first revision.\n'
                  'Restore compute fee to the original.\n'
                  'Let original revision be the active revision of compute fee.\nSay original revision.\n'
                  'Install spring rates.\n'
                  'Let later revision be the active revision of compute fee.\nSay later revision.\n'
                  'Compute fee for $100 and let result value be the result.\nSay result value.\n')
        output = []
        world = compile_source(source).run(out=output.append)
        self.assertEqual(output, ['2', '1', '2', '$5'])
        self.assertEqual(sorted(world.revisions['compute fee'].revisions), [1, 2])

    def test_a_verb_can_be_revised_when_its_input_has_no_linking_word(self):
        output = []
        compile_source("""To halve an amount (money), giving (money):
  This verb may be rewritten.
  This verb works only when the amount is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at most the amount.
  By the end, the answer is at least $0.
  The answer is the amount / 2.
A revision called quarter for halve:
  The answer is the amount / 4.
Halve $8 and let first be the result.
Say first.
Install quarter.
Halve $8 and let second be the result.
Say second.
""").run(out=output.append)
        self.assertEqual(output, ["$4", "$2"])

    def test_original_kind_declaration_keeps_its_meaning(self):
        source = ('A revision has a label (text).\n'
                  'There is a revision called Draft whose label is "ordinary".\nSay Draft\'s label.\n')
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ['ordinary'])

    def test_undeclared_install_can_remain_a_user_verb(self):
        source = 'To install a package (text):\n  Say the package.\nInstall "ordinary".\n'
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ['ordinary'])

    def test_unproved_revision_declaration_is_refused(self):
        source = TARGET + 'A revision called bad for compute fee:\n  The answer is 30% of the purchase.\n'
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_verification_is_not_installation(self):
        output = []
        compile_source(TARGET + CANDIDATE +
                       'Compute fee for $100 and let original be the result.\nSay original.\n').run(out=output.append)
        self.assertEqual(output, ['$10'])

    def test_invalid_candidate_is_rejected_at_compile_time(self):
        source = TARGET + CANDIDATE.replace('5% of the purchase', '30% of the purchase')
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_unknown_target_revision_and_effects_are_refused(self):
        cases = (TARGET + 'Install missing.\n',
                 TARGET + 'Restore missing to revision 1.\n',
                 TARGET + 'Verify a revision called bad for compute fee:\n  Say "side effect".\n  The answer is $0.\n',
                 TARGET + CANDIDATE + 'Try:\n  Install alternate.\nIf that fails:\n  Say "no".\n')
        for source in cases:
            with self.subTest(source=source), self.assertRaises(EnglishError):
                compile_source(source)

    def test_nested_actions_are_refused(self):
        contexts = (
            'If 1 is 1:\n  Install alternate.\n',
            'Repeat 1 times:\n  Install alternate.\n',
            'Whenever everything has settled:\n  Install alternate.\n',
            'Suppose, giving (number) and let preview be the result:\n'
            '  Install alternate.\n  The answer is 1.\n',
        )
        for context in contexts:
            with self.subTest(context=context), self.assertRaisesRegex(EnglishError, 'top level'):
                compile_source(TARGET + CANDIDATE + context)

    def test_revision_name_collisions_are_refused(self):
        for declaration in ('Let alternate be 1.\n', 'To alternate:\n  Say "hello".\n'):
            with self.subTest(declaration=declaration), self.assertRaises(EnglishError):
                compile_source(TARGET + declaration + CANDIDATE)
        with self.assertRaises(EnglishError):
            compile_source(TARGET + CANDIDATE + 'Let alternate be 1.\n')
        with self.assertRaises(EnglishError):
            compile_source(TARGET + CANDIDATE + CANDIDATE)

    def test_user_install_verb_keeps_its_meaning(self):
        source = 'To install a package (text):\n  Say the package.\nInstall "ordinary".\n'
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ['ordinary'])

    def test_user_verb_cannot_steal_explicit_revision_install(self):
        source = (TARGET + 'To install alternate:\n  Say "ordinary".\n' + CANDIDATE + 'Install alternate.\n')
        with self.assertRaisesRegex(EnglishError, 'could also be a user verb'):
            compile_source(source)

    def test_active_revision_query_cannot_hide_worked_out_value(self):
        source = (TARGET + 'To work out the active revision (number) of a rate (number):\n'
                  '  The answer is the rate.\n'
                  'Let current be the active revision of compute fee.\n')
        with self.assertRaisesRegex(EnglishError, 'worked-out value'):
            compile_source(source)

    def test_unknown_revision_number_fails_at_runtime(self):
        with self.assertRaisesRegex(EnglishError, 'does not exist'):
            compile_source(TARGET + 'Restore compute fee to revision 99.\n').run()

    def test_imported_target_cannot_be_rewritten_from_entry(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'helper.english').write_text(TARGET, encoding='utf-8')
            source = 'Use the helper chapter.\n' + CANDIDATE
            with self.assertRaisesRegex(EnglishError, 'entry-program'):
                compile_source(source, folder=root)

    def test_async_program_installs_before_first_call(self):
        source = (TARGET + CANDIDATE + 'Ask "Ready?" and let response (text) be the reply.\nInstall alternate.\n'
                  'Compute fee for $100 and let result value be the result.\nSay result value.\n')
        output = []
        async def ask(_question):
            return 'yes'
        asyncio.run(compile_source(source).run_async(out=output.append, ask=ask, simulated=True))
        self.assertEqual(output, ['$5'])

    def test_first_class_verb_uses_active_revision(self):
        target = '''To compute fee for a purchase (money), giving (money):
  This verb may be rewritten.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  The answer is $1.
'''
        candidate = '''Verify a revision called alternate for compute fee:
  The answer is $2.
'''
        source = (target + candidate +
                  'Let operation (verb taking (money), giving (money)) be the verb compute fee.\n'
                  'Install alternate.\nPerform operation with $100 and let result value be the result.\n'
                  'Say result value.\n')
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ['$2'])

    def test_proof_does_not_assume_original_implementation(self):
        source = (TARGET + CANDIDATE + 'Install alternate.\n'
                  'Compute fee for $100 and let result value be the result.\n'
                  'In every case, result value is $10.\n')
        results, _, _ = prove_source(source)
        self.assertTrue(results)
        claim = next(result for result in results if result.line.text.strip() == 'In every case, result value is $10.')
        self.assertNotEqual(claim.status, 'holds')

    def test_proof_does_not_assume_active_revision_number(self):
        source = (TARGET + CANDIDATE + 'Install alternate.\n'
                  'Let current be the active revision of compute fee.\n'
                  'In every case, current is 1.\n')
        results, _, _ = prove_source(source)
        self.assertTrue(results)
        claim = next(result for result in results if result.line.text.strip() == 'In every case, current is 1.')
        self.assertNotEqual(claim.status, 'holds')


if __name__ == '__main__':
    unittest.main()
