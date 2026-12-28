import unittest

from englishscript import EnglishError, compile_source


class TestUIInvariantProofs(unittest.TestCase):
    def test_matching_keep_proves_disabled_promise_from_source(self):
        program = compile_source(
            "Use the page library.\n"
            "Let item count be 0.\n"
            'There is a button called Checkout whose label is "Pay now".\n'
            "Keep Checkout disabled when item count is 0.\n"
            "Checkout is provably disabled when item count is 0.\n"
        )
        results = [result for result in program.compiler.proof_results
                   if result.line.text.startswith("Checkout is provably")]
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "holds")

    def test_mismatched_keep_is_rejected_with_a_counterexample(self):
        source = (
            "Use the page library.\n"
            "Let item count be 0.\n"
            'There is a button called Checkout whose label is "Pay now".\n'
            "Keep Checkout disabled when item count is 1.\n"
            "Checkout is provably disabled when item count is 0.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.message, "Checkout can remain enabled when item count is 0.")

    def test_missing_keep_is_checked_against_the_real_default_mark(self):
        source = (
            "Use the page library.\n"
            "Let item count be 0.\n"
            'There is a button called Checkout whose label is "Pay now".\n'
            "Checkout is provably disabled when item count is 0.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.message, "Checkout can remain enabled when item count is 0.")

    def test_keep_is_rechecked_after_later_top_level_changes(self):
        source = (
            "Use the page library.\n"
            "Let item count be 1.\n"
            'There is a button called Checkout whose label is "Pay now".\n'
            "Keep Checkout disabled when item count is 1.\n"
            "Checkout is provably always disabled when item count is a whole number.\n"
            "Set item count to 0.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(
            caught.exception.message,
            "Checkout can remain enabled when item count is a whole number.",
        )

    def test_unless_in_keep_and_promise_uses_the_complement(self):
        program = compile_source(
            "Use the page library.\n"
            "Let admin access be no.\n"
            'There is a button called Wipe whose label is "Wipe".\n'
            "Keep Wipe omitted unless admin access is yes.\n"
            "Wipe is provably omitted unless admin access is yes.\n"
        )
        results = [result for result in program.compiler.proof_results
                   if result.line.text.startswith("Wipe is provably")]
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "holds")

    def test_kind_wide_keep_applies_when_a_later_page_element_is_created(self):
        program = compile_source(
            "Use the page library.\n"
            "Let admin access be no.\n"
            "Keep each button omitted unless admin access is yes.\n"
            'There is a button called Wipe whose label is "Wipe".\n'
            "Wipe is provably omitted unless admin access is yes.\n"
        )
        results = [result for result in program.compiler.proof_results
                   if result.line.text.startswith("Wipe is provably")]
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "holds")

    def test_unmodelled_keep_condition_is_refused_as_unknown(self):
        source = (
            "Use the page library.\n"
            'Ask "Choose a count." and let item count (number) be the reply.\n'
            'There is a button called Checkout whose label is "Pay now".\n'
            "Keep Checkout disabled when item count is 2.\n"
            "Checkout is provably disabled when item count times item count times item count is 8.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("I can't tell whether this UI promise holds in every settled state", caught.exception.message)
        self.assertIn("a product whose bounds are too loose", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
