import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError
from englishscript._continuations import lower


class TestContinuationLowering(unittest.TestCase):
    def test_sequential_pauses_capture_calculated_locals(self):
        source = '''A category is one of first or second.
An account has an amount (money), a category (category) and a pending action (continuation, if any).
An account starts with an amount of $0, a category of first and a pending action of nothing.
There is an account called ContainerOne.
To update a category (category):
  Let the old amount be ContainerOne's amount.
  Let the adjusted amount be the old amount + $5.
  Say "first".
  Pause and save the rest in ContainerOne's pending action.
  Set ContainerOne's amount to the adjusted amount.
  Set ContainerOne's category to the category.
  Say "second".
  Pause and save the rest in ContainerOne's pending action.
  Set ContainerOne's amount to the old amount.
To advance:
  Let the pending step be ContainerOne's pending action.
  Set ContainerOne's pending action to nothing.
  If the pending step is nothing:
    Stop.
  Resume the pending step.
Update second.
Advance.
Advance.
'''
        compiled = lower(source)
        self.assertIn('(text, if any)', compiled)
        self.assertIn('Depending on the continuation state:', compiled)
        self.assertLess(compiled.index('To process a continuation state'), compiled.index('To advance:'))
        self.assertIn("Let continuation one value two be ContainerOne's saved one value two.", compiled)
        self.assertNotIn('Set ContainerOne\'s amount to the adjusted amount.\nTo advance:', compiled)
        world = compile_source(compiled).run(lambda _: None)
        record = world.named['containerone']
        self.assertEqual(record.fields['amount'], 0)
        self.assertEqual(record.fields['category'], 'second')

    def test_sibling_declarations_supply_saved_kind_default(self):
        declarations = "A category is one of first or second.\n"
        source = '''An account has a category (category) and a pending action (continuation, if any).
An account starts with a category of first and a pending action of nothing.
There is an account called ContainerOne.
To record a category (category):
  Say "recorded".
  Pause and save the rest in ContainerOne's pending action.
  Set ContainerOne's category to the category.
To advance:
  Let the pending step be ContainerOne's pending action.
  Set ContainerOne's pending action to nothing.
  If the pending step is nothing:
    Stop.
  Resume the pending step.
'''
        compiled = lower(source, declarations=[declarations])
        compile_source(declarations + compiled)

    def test_nested_pause_is_rejected(self):
        source = '''An account has a pending action (text, if any).
There is an account called ContainerOne.
To record:
  If ContainerOne's pending action is nothing:
    Pause and save the rest in ContainerOne's pending action.
'''
        with self.assertRaises(EnglishError):
            lower(source)


if __name__ == "__main__":
    unittest.main()
