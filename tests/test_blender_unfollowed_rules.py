import unittest

from englishscript import EnglishError, compile_source

CRATE = '''A crate has a weight (number) and a mass (number) and a label (text).
There is a crate called Box whose weight is 1 and whose mass is 2 and whose label is "x".
A crate's label may never depend on the crate's mass.
To mark a crate:
  Set the crate's weight to 3.
Do as a step called "s":
  Mark Box.
'''


class ASentenceTheRuleCannotFollowIsNamedInWords(unittest.TestCase):
    def test_an_undo_is_refused_and_called_an_undo(self):
        with self.assertRaises(EnglishError) as refused:
            compile_source(CRATE + 'Undo the step called "s".\n')
        self.assertIn('uses an Undo, whose changes are not recorded.', str(refused.exception))
        self.assertNotIn('undostep', str(refused.exception))


if __name__ == '__main__':
    unittest.main()
