import unittest

from englishscript import EnglishError, compile_source


TARGET = '''A user has a private pin (number).
There is a user called Ada whose pin is 42.
To reveal for a value (number), giving (number):
  This verb may be rewritten.
  This verb works only when the value is at least 0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least 0.
  By the end, the answer is at most 1.
  The answer is 0.
Verify a revision called expose for reveal:
  If the value is at least 42:
    The answer is 1.
  Otherwise:
    The answer is 0.
'''


class RevisionPrivacyTests(unittest.TestCase):
    def assert_private_result_refused(self, sink):
        source = TARGET + '''Install expose.
Reveal for Ada's pin and let exposed be the result.
Let captured be exposed.
''' + sink
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        self.assertEqual(ctx.exception.key, 'privacy', ctx.exception.message)
        self.assertIn('private', ctx.exception.message.lower())

    def test_installed_revision_result_cannot_reach_model_after_capture(self):
        self.assert_private_result_refused(
            'Ask the model "Value {captured}" and let x (text) be the reply.\n'
        )

    def test_installed_revision_result_cannot_reach_web_after_capture(self):
        source = '''Use the web library.
''' + TARGET + '''To lookup an address (text), giving (text):
  This verb may contact the web.
  Ask the web for address and let body (text, if any) be the reply.
  The answer is body or else "empty".
Install expose.
Reveal for Ada's pin and let exposed be the result.
Let captured be exposed.
Lookup "https://example.com/{captured}" and let fetched be the result.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        self.assertEqual(ctx.exception.key, 'privacy', ctx.exception.message)
        self.assertIn('private', ctx.exception.message.lower())

    def test_installed_revision_with_public_input_still_works(self):
        output = []
        compile_source(
            TARGET + 'Install expose.\n'
            'Reveal for 7 and let result value be the result.\n'
            'Say result value.\n'
        ).run(out=output.append)
        self.assertEqual(output, ['0'])


if __name__ == '__main__':
    unittest.main()
