import unittest

from englishscript import EnglishError, compile_source


class UiConjunctionProofsTests(unittest.TestCase):
    def source(self, promised_condition):
        return (
            "Use the page library.\n"
            'Ask "Is the user an administrator?" and let admin (yes or no) be the reply.\n'
            'Ask "Has the order been paid?" and let paid (yes or no) be the reply.\n'
            'There is a button called Checkout whose label is "Pay now".\n'
            "If admin is yes and paid is yes:\n"
            "  Now Checkout is disabled.\n"
            f"Checkout is provably disabled when {promised_condition}.\n"
        )

    def test_branch_effect_proves_conjunction_of_independent_boolean_answers(self):
        program = compile_source(self.source("admin is yes and paid is yes"))
        results = [result for result in program.compiler.proof_results
                   if result.line.text.startswith("Checkout is provably")]
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "holds")

    def test_wrong_boolean_conjunction_returns_counterexample(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(self.source("admin is yes and paid is no"))
        self.assertEqual(
            caught.exception.message,
            "Checkout can remain enabled when admin is yes and paid is no.",
        )


if __name__ == "__main__":
    unittest.main()
