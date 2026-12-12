import unittest

from englishscript import compile_source
from englishscript._expect_forms import lower


class ExpectFormsTests(unittest.TestCase):
    def test_expect_checks_compile_as_examples(self):
        source = '''A customer has a balance (number) and a label (text).
There is a customer called Ada whose balance is 3 and whose label is "Ada".
To inspect a customer:
  Expect the customer's balance to be 3.
  Expect the customer's label not to be "missing.".
'''
        lowered = lower(source)
        self.assertIn('For example, the customer\'s balance is 3.', lowered)
        self.assertIn('For example, the customer\'s label is not "missing.".', lowered)
        compile_source(lowered)

    def test_require_compiles_and_narrows_optional_parameter(self):
        source = '''A person has a label (text).
To greet a person (person, if any):
  Require the person not to be nothing.
  Expect the person's label to be "Ada".
'''
        lowered = lower(source)
        self.assertIn('If the person is nothing:', lowered)
        self.assertIn('Fail because "Requirement failed: the person is not nothing.".', lowered)
        compile_source(lowered)

    def test_require_negates_named_state_predicate(self):
        source = '''A session has a status (text).
A session is open when its status is "open".
To inspect a session (session):
  Require the session not to be open.
'''
        lowered = lower(source)
        self.assertIn('If the session is open:', lowered)
        compile_source(lowered)

    def test_require_inverts_a_lower_bound(self):
        source = '''To accept an amount (number):
  Require the amount to be at least 0.
'''
        lowered = lower(source)
        self.assertIn('If the amount is less than 0:', lowered)
        compile_source(lowered)

    def test_verb_checks_translate_possession_and_identity(self):
        source = '''Expect Office to have received mail.
Expect Office's lead to be the same manager as Office's deputy.
Expect the count to be more than 0.
'''
        lowered = lower(source)
        self.assertIn('For example, Office has received mail.', lowered)
        self.assertIn('For example, Office\'s lead is the same manager as Office\'s deputy.', lowered)
        self.assertIn('For example, the count is more than 0.', lowered)

    def test_only_one_expression_checks_ambiguity_then_returns_optional_first(self):
        source = '''A person (plural persons) has a label (text).
To work out the chosen one (person, if any) for a pool (list of persons):
  The answer is the only one of the pool, if any.
'''
        lowered = lower(source)
        self.assertIn('If the number of items in pool is more than 1:', lowered)
        self.assertIn('Fail because "Expected at most one result, but pool has more than one.".', lowered)
        self.assertIn('The answer is item 1 of pool.', lowered)
        compile_source(lowered)


if __name__ == "__main__":
    unittest.main()
