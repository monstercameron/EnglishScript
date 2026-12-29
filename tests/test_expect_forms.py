import unittest

from englishscript import EnglishError, compile_source


def run(source):
    output = []
    compile_source(source).run(output.append)
    return output


class ExpectFormsTests(unittest.TestCase):
    def test_expect_checks_run_as_examples(self):
        source = '''A customer has a balance (number) and a label (text).
There is a customer called Ada whose balance is 3 and whose label is "Ada".
To inspect a customer:
  Expect the customer's balance to be 3.
  Expect the customer's label not to be "missing.".
  Say "seen".
Inspect Ada.
'''
        self.assertEqual(run(source), ["seen"])

    def test_a_failed_expectation_shows_the_line_as_written(self):
        with self.assertRaisesRegex(EnglishError, "doesn't hold") as caught:
            run("Let n be 2.\nExpect n to be 1.\n")
        self.assertEqual(caught.exception.line.text, "Expect n to be 1.")
        self.assertEqual(caught.exception.hint, "In fact, n is 2.")

    def test_require_narrows_an_optional_parameter(self):
        source = '''A person has a label (text).
To greet a person (person, if any):
  Require the person not to be nothing.
  Say the person's label.
There is a person called Ada whose label is "Ada".
Greet Ada.
'''
        self.assertEqual(run(source), ["Ada"])

    def test_require_negates_a_named_state(self):
        source = '''A session has a status (text).
A session is open when its status is "open".
To inspect a session (session):
  Require the session not to be open.
  Say "closed".
Let thing be a new session whose status is "shut".
Let other be a new session whose status is "open".
Inspect thing.
Inspect other.
'''
        output = []
        with self.assertRaisesRegex(EnglishError, "Requirement failed: the session is not open."):
            compile_source(source).run(output.append)
        self.assertEqual(output, ["closed"])

    def test_require_inverts_a_lower_bound(self):
        source = '''To accept an amount (number):
  Require the amount to be at least 0.
  Say the amount.
Accept 0.
Accept -1.
'''
        output = []
        with self.assertRaisesRegex(EnglishError, "Requirement failed: the amount is at least 0."):
            compile_source(source).run(output.append)
        self.assertEqual(output, ["0"])

    def test_checks_read_possession_and_identity(self):
        source = '''A person has a label (text).
An office has a lead (person) and a deputy (person).
There is a person called Ann whose label is "A".
There is an office called Main whose lead is Ann and whose deputy is Ann.
Expect Main's lead to be the same person as Main's deputy.
Say "ok".
'''
        self.assertEqual(run(source), ["ok"])

    def test_only_one_checks_ambiguity_then_returns_the_first(self):
        source = '''A person (plural persons) has a label (text).
To work out the chosen one (person, if any) for a pool (list of persons):
  The answer is the only one of the pool, if any.
There is a person called Ann whose label is "A".
There is a person called Bo whose label is "B".
Let one be a list of Ann.
Let two be a list of Ann and Bo.
Say the label of (the chosen one for one) or else "none".
Say the label of (the chosen one for two) or else "none".
'''
        output = []
        with self.assertRaisesRegex(EnglishError, "Expected at most one result, but pool has more than one."):
            compile_source(source).run(output.append)
        self.assertEqual(output, ["A"])


if __name__ == "__main__":
    unittest.main()
