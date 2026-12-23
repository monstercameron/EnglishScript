import unittest

from englishscript import EnglishError, compile_source


class ClosedPolicyReasonTests(unittest.TestCase):
    def test_explanation_names_the_selected_tier_rule(self):
        source = '''EnglishScript 1.28.
A person has an amount (USD).
Policy for whether eligible of a person:
  Refuse when the person's amount is more than $200 because "Blocked".
  However, if the person's amount is less than $100, the answer is yes.
  If the person's amount is less than $150, the answer is yes.
  Normally, the answer is no.
There is a person called Ada whose amount is $40.
There is a person called Bea whose amount is $120.
There is a person called Cal whose amount is $180.
Let first be the eligible of Ada.
Explain first.
Let second be the eligible of Bea.
Explain second.
Let third be the eligible of Cal.
Explain third.
'''
        output = []
        compile_source(source).run(out=output.append, testing=True)
        self.assertEqual(output, [
            "first is yes. The mandatory exception on line 5 applied. The refusal on line 4 did not apply.",
            "second is yes. The ordinary exception on line 6 applied. The refusal on line 4 and the mandatory exception on line 5 did not apply.",
            "third is no. The default on line 7 applied. The refusal on line 4, the mandatory exception on line 5, and the ordinary exception on line 6 did not apply.",
        ])

    def test_explanation_does_not_reuse_trace_after_value_overwrite(self):
        source = '''EnglishScript 1.28.
A person has an amount (USD).
Policy for whether eligible of a person:
  If the person's amount is less than $100, the answer is yes.
  Normally, the answer is no.
There is a person called Ada whose amount is $40.
Let verdict be the eligible of Ada.
Set verdict to no.
Explain verdict.
'''
        output = []
        compile_source(source).run(out=output.append, testing=True)
        self.assertEqual(output, ["No decision trace is recorded for verdict."])

    def test_private_policy_inputs_block_rule_explanation(self):
        source = '''EnglishScript 1.28.
A person has a private salary (number).
Policy for whether executive of a person:
  If the person's salary is more than 100, the answer is yes.
  Normally, the answer is no.
There is a person called Alice whose salary is 150.
Let verdict be the executive of Alice.
Explain verdict.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "privacy")
        self.assertIn("person's private salary", caught.exception.message)

    def test_policy_trace_does_not_evaluate_a_rule_twice(self):
        source = '''EnglishScript 1.28.
A person has an amount (USD).
Policy for whether eligible of a person:
  If the person's amount is less than $100, the answer is yes.
  Normally, the answer is no.
There is a person called Ada whose amount is $40.
Let verdict be the eligible of Ada.
Explain verdict.
'''
        program = compile_source(source)
        policy = program.compiler.workouts["eligible"].closed_policy
        rule = policy.rules[0]
        original = rule.cond_fn
        calls = []

        def counted(context):
            calls.append(None)
            return original(context)

        rule.cond_fn = counted
        output = []
        program.run(out=output.append, testing=True)
        self.assertEqual(len(calls), 1)
        self.assertIn("The ordinary exception on line 4 applied", output[0])

    def test_a_refusal_shows_its_reason_and_its_line(self):
        program = compile_source("""A pack has a potion count (number).
There is a pack called Stock whose potion count is 0.
Policy for whether potion allowed from a pack:
  Refuse when the pack's potion count is less than 1 because "NO POTIONS".
  Normally, the answer is yes.
Let ruling be the potion allowed from Stock.
""")
        with self.assertRaises(EnglishError) as caught:
            program.run(out=lambda text: None)
        self.assertEqual(caught.exception.message, "NO POTIONS.")
        self.assertIn('The policy "potion allowed" refuses this.', caught.exception.render())
        self.assertIn("line 4", caught.exception.render())


if __name__ == "__main__":
    unittest.main()
