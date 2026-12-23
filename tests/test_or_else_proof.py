import unittest

from englishscript import prove_source


class OrElseProofTests(unittest.TestCase):
    KINDS = '''EnglishScript 1.41.
A quantity is a whole number between 1 and 99.
A box has a size (quantity, if any).
'''

    def statuses(self, body):
        return [result.status for result in prove_source(self.KINDS + body)[0]]

    def test_a_value_after_or_else_fail_keeps_the_limits_of_its_type(self):
        self.assertEqual(self.statuses('''To ship a box:
  Let amount be the box's size or else fail because "It has no size.".
  In every case, amount is at least 1.
  In every case, the box's size is amount.
  In every case, amount is at least 2.
'''), ["holds", "holds", "fails"])

    def test_a_default_is_a_case_of_its_own(self):
        self.assertEqual(self.statuses('''To ship a box:
  Let amount be the box's size or else 0.
  In every case, amount is at least 0.
  In every case, amount is at least 1.
'''), ["holds", "fails"])

    def test_a_missing_value_can_still_fail(self):
        self.assertEqual(self.statuses('''To ship a box:
  This verb never fails.
  Let amount be the box's size or else fail because "It has no size.".
  Say amount.
'''), ["fails"])

    def test_a_role_that_may_be_nothing(self):
        self.assertEqual(self.statuses('''To ship a size (quantity, if any):
  Let amount be the size or else fail because "It has no size.".
  In every case, amount is at most 99.
'''), ["holds"])


if __name__ == "__main__":
    unittest.main()
