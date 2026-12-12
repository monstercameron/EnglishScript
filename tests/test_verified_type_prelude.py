import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError


REFINED = '''A grade is a whole number between 1 and 5.
{outer}
Ask the model for a verified calculation (grade) called identity for "copy a grade":
  Inputs:
    The score (grade).
  In every case, the answer is between 1 and 5.
Let result be identity with score as 4.
Say result.
'''


class VerifiedTypePreludeTests(unittest.TestCase):
    def test_named_numeric_refinement_is_available_and_exact_value_is_kept(self):
        prompts = []

        def model(_question, about, _shape, _complaint):
            prompts.append(about)
            return "The answer is score."

        output = []
        compile_source(REFINED.format(outer="")).run(output.append, model=model, testing=True)
        self.assertEqual(output, ["4"])
        self.assertEqual(len(prompts), 1)

    def test_candidate_that_escapes_refinement_is_rejected(self):
        prompts = []

        def model(_question, about, _shape, _complaint):
            prompts.append(about)
            return "The answer is score + 1."

        with self.assertRaises(EnglishError) as raised:
            compile_source(REFINED.format(outer="")).run(
                lambda _text: None, model=model, testing=True
            )
        self.assertEqual(raised.exception.stage, "run")
        self.assertEqual(len(prompts), 3)
        self.assertIn("previous reply was rejected", prompts[1].lower())

    def test_flat_choice_input_is_available_to_the_sandbox(self):
        source = '''A mood is one of calm, alert or fierce.
Ask the model for a verified calculation (number) called rank for "rank a mood":
  Inputs:
    The feeling (mood).
  In every case, the answer is between 1 and 3.
Let result be rank with feeling as alert.
Say result.
'''
        prompts = []

        def model(_question, about, _shape, _complaint):
            prompts.append(about)
            return (
                "If the feeling is calm:\n  The answer is 1.\n"
                "Otherwise if the feeling is alert:\n  The answer is 2.\n"
                "Otherwise:\n  The answer is 3."
            )

        output = []
        compile_source(source).run(output.append, model=model, testing=True)
        self.assertEqual(output, ["2"])

    def test_unrelated_caller_global_is_not_in_prelude_or_visible_to_candidate(self):
        prompts = []

        def model(_question, about, _shape, _complaint):
            prompts.append(about)
            return "The answer is secret."

        with self.assertRaises(EnglishError) as raised:
            compile_source(REFINED.format(outer="Let secret be 7.")).run(
                lambda _text: None, model=model, testing=True
            )
        self.assertEqual(raised.exception.stage, "run")
        self.assertEqual(len(prompts), 3)
        self.assertNotIn("secret", prompts[0].lower())

    def test_invalid_value_does_not_pass_a_named_refinement(self):
        source = REFINED.format(outer="").replace("score as 4", "score as 6")

        def model(*_args):
            return "The answer is score."

        with self.assertRaises(EnglishError) as raised:
            compile_source(source).run(lambda _text: None, model=model, testing=True)
        self.assertEqual(raised.exception.stage, "run")
        self.assertTrue(raised.exception.recoverable)


if __name__ == "__main__":
    unittest.main()
