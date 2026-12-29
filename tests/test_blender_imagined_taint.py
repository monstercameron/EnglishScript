import unittest

from englishscript import EnglishError, compile_source


def run_output(source):
    out = []
    compile_source(source).run(out=out.append)
    return out


class BlenderImaginedTaintTests(unittest.TestCase):
    def test_find_propagates_imagined_taint(self):
        leak = '''EnglishScript 1.41.
An account has a balance (USD).
There is an account called Alice whose balance is $100.
Imagine ideal (number):
  The answer is 42.
Find a real num (whole number between 0 and 100) where:
  real num is ideal.
Maximize real num.
If none exists:
  Fail because "none".
Set Alice's balance to real num * $1.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(leak)
        self.assertIn("imagined", ctx.exception.message.lower())

        adapted = '''EnglishScript 1.41.
An account has a balance (USD).
There is an account called Alice whose balance is $100.
Imagine planned (number):
  Find a real num (whole number between 0 and 100) where:
    real num is 42.
  Maximize real num.
  If none exists:
    Fail because "none".
  The answer is real num.
Adapt planned to reality and let approved be the result where:
  approved is between 0 and 100.
Set Alice's balance to approved * $1.
Say Alice's balance.
'''
        self.assertEqual(run_output(adapted), ["$42"])

    def test_wish_for_changes_propagates_imagined_taint(self):
        leak = '''EnglishScript 1.41.
An account has a balance (USD).
There is an account called Alice whose balance is $100.
Imagine ideal (USD):
  The answer is $60.
Wish for changes:
  Propose planned for Alice's balance with weight 1.
  Require planned is at least ideal.
  Require planned is at most ideal.
Set Alice's balance to planned.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(leak)
        self.assertIn("imagined", ctx.exception.message.lower())

    def test_find_agreement_propagates_imagined_taint(self):
        leak = '''EnglishScript 1.41.
An account has a balance (USD).
There is an account called Alice whose balance is $100.
Imagine ideal (USD):
  The answer is $80.
Find agreement for price from $50 through $100 in steps of $10:
  Alice wants the price to be at most ideal.
  Alice prefers the largest price.
  Call the result agreed price.
  Call the conflicts objections.
If agreed price is not nothing:
  Set Alice's balance to agreed price.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(leak)
        self.assertIn("imagined", ctx.exception.message.lower())


if __name__ == "__main__":
    unittest.main()
