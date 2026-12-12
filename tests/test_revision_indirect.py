import asyncio
import unittest

from englishscript import compile_source
from englishscript._revision import offer_revision


TARGET = '''To compute fee for a purchase (money), giving (money):
  This verb may be rewritten.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  The answer is $1.
'''

CANDIDATE = '''Verify a revision called alternate for compute fee:
  The answer is $2.
'''


class RevisionIndirectTests(unittest.TestCase):
    def test_captured_verb_uses_installed_and_restored_revision(self):
        source = (TARGET + CANDIDATE +
                  'Let operation (verb taking (money), giving (money)) be the verb compute fee.\n'
                  'Install alternate.\n'
                  'Perform operation with $100 and let installed be the result.\n'
                  'Restore compute fee to revision 1.\n'
                  'Perform operation with $100 and let restored be the result.\n'
                  'Say installed.\nSay restored.\n')
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ['$2', '$1'])

    def test_async_captured_call_uses_revision_installed_during_question(self):
        source = (TARGET + CANDIDATE +
                  'Let operation (verb taking (money), giving (money)) be the verb compute fee.\n'
                  'Ask "Continue?" and let confirmation (text) be the reply.\n'
                  'Perform operation with $100 and let result be the result.\n'
                  'Say result.\n')
        program = compile_source(source)
        state = {}
        output = []

        def on_world(world):
            state['world'] = world

        async def ask(_question):
            result = offer_revision(state['world'], 'compute fee', 'The answer is $2.')
            self.assertIsNone(result.error)
            state['world'].settle()
            return 'yes'

        world = asyncio.run(program.run_async(out=output.append, ask=ask, on_world=on_world))
        self.assertEqual(output, ['$2'])
        self.assertEqual(world.revisions['compute fee'].active_rev, 2)

    def test_captured_verb_keeps_strand_revision_pin_after_install(self):
        source = (TARGET + CANDIDATE +
                  'Let operation (verb taking (money), giving (money)) be the verb compute fee.\n'
                  'Perform operation with $100 and let first be the result.\n'
                  'Ask "Continue?" and let confirmation (text) be the reply.\n'
                  'Perform operation with $100 and let second be the result.\n'
                  'Say first.\nSay second.\n')
        program = compile_source(source)
        state = {}
        output = []

        def on_world(world):
            state['world'] = world

        async def ask(_question):
            result = offer_revision(state['world'], 'compute fee', 'The answer is $2.')
            self.assertIsNone(result.error)
            state['world'].settle()
            return 'yes'

        world = asyncio.run(program.run_async(out=output.append, ask=ask, on_world=on_world))
        self.assertEqual(output, ['$1', '$1'])
        self.assertEqual(world.revisions['compute fee'].active_rev, 2)

    def test_captured_verb_preserves_authority_rules(self):
        header = ("A person has a title (text).\n"
                  'There is a person called Alice whose title is "Lead".\n'
                  'There is a person called Bob whose title is "Guest".\n')
        gated = (TARGET + CANDIDATE +
                 'Let operation (verb taking (money), giving (money)) be the verb compute fee.\n'
                 "A person may compute fee when the person's title is \"Lead\".\n"
                 'Install alternate.\n'
                 'Acting as Bob:\n'
                 '  Try:\n'
                 '    Perform operation with $100 and let denied result be the result.\n'
                 '  If that fails:\n'
                 '    Say "denied".\n'
                 'Acting as Alice:\n'
                 '  Perform operation with $100 and let allowed result be the result.\n'
                 '  Say allowed result.\n')
        output = []
        compile_source(header + gated).run(out=output.append)
        self.assertEqual(output, ['denied', '$2'])


if __name__ == '__main__':
    unittest.main()
