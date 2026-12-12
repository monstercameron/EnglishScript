import unittest

from englishscript import EnglishError, compile_source


class SelfReportedEvidenceTests(unittest.TestCase):
    def source(self, tail):
        return (
            "EnglishScript 1.9.\n"
            "A customer has a verified identity (verified evidence of text, if any).\n"
            "There is a customer called Alice.\n"
            'Ask "What is your ID?" and let claim (self-reported evidence of text) be the reply.\n'
            + tail
        )

    def test_self_report_is_explicitly_distinct_and_cannot_establish_verified_fact(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(self.source("Establish Alice\'s verified identity using claim.\n"))
        self.assertEqual(caught.exception.key, "evidence")
        self.assertIn("the user's report", caught.exception.message)
        self.assertIn("self-reported evidence", caught.exception.message)
        self.assertIn("not verified evidence", caught.exception.message)

    def test_self_report_remains_tainted_through_local_copy(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(self.source(
                "Let copied claim be claim.\n"
                "Establish Alice\'s verified identity using copied claim.\n"
            ))
        self.assertEqual(caught.exception.key, "evidence")
        self.assertIn("the user's report", caught.exception.message)

    def test_self_report_stays_distinct_through_a_returning_verb(self):
        source = self.source(
            "To quote a statement (self-reported evidence of text), giving (text):\n"
            "  The answer is the statement.\n"
            "Quote claim and let copied be the result.\n"
            "Establish Alice's verified identity using copied.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "evidence")
        self.assertIn("self-report", caught.exception.message)

    def test_self_report_condition_cannot_establish_verified_fact(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(self.source(
                'If claim is "ID-1":\n'
                '  Establish Alice\'s verified identity using "ID-1".\n'
            ))
        self.assertEqual(caught.exception.key, "evidence")
        self.assertIn("depends on", caught.exception.message)
        self.assertIn("self-report alone", caught.exception.message)

    def test_unverified_input_stays_unverified(self):
        source = self.source("")
        source = source.replace("self-reported evidence of text", "text") + "Establish Alice\'s verified identity using claim.\n"
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("unverified input", caught.exception.message)

    def test_self_report_cannot_be_passed_to_a_helper_that_establishes_it(self):
        source = self.source(
            "To register a code (text):\n"
            "  Establish Alice's verified identity using the code.\n"
            "Register claim.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "evidence")
        self.assertIn("unverified input", caught.exception.message)

    def test_self_report_is_preserved_through_plain_text_helper_return(self):
        source = self.source(
            "To quote a statement (text), giving (text):\n"
            "  The answer is the statement.\n"
            "Quote claim and let copied be the result.\n"
            "Establish Alice's verified identity using copied.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "evidence")
        self.assertIn("self-reported evidence", caught.exception.message)
        self.assertIn("not verified evidence", caught.exception.message)

    def test_call_in_self_reported_branch_cannot_hide_establish(self):
        source = self.source(
            "To register:\n"
            "  Establish Alice's verified identity using \"ID-1\".\n"
            'If claim is "ID-1":\n'
            "  Register.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "evidence")
        self.assertIn("depends on the user's report", caught.exception.message)

    def test_global_self_report_cannot_be_laundered_by_a_helper(self):
        source = self.source(
            "To return the saved claim, giving (text):\n"
            "  The answer is claim.\n"
            "Return the saved claim and let copied be the result.\n"
            "Establish Alice's verified identity using copied.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "evidence")
        self.assertIn("self-reported evidence", caught.exception.message)

    def test_self_reported_refinement_reply_checks_the_refinement(self):
        source = (
            "EnglishScript 1.9.\n"
            "A label is text that is never empty.\n"
            'Ask "Label?" and let label (self-reported evidence of label) be the reply.\n'
            "Say label.\n"
        )
        out = []
        answers = iter(("", "hello"))
        compile_source(source).run(out.append, ask=lambda _: next(answers), testing=True)
        self.assertTrue(any("must be text that is never empty" in line for line in out))
        self.assertEqual(out[-1], "hello")

    def test_self_reported_pattern_reply_checks_the_pattern(self):
        source = (
            "EnglishScript 1.9.\n"
            'A code pattern looks like "#" and 3 digits.\n'
            'Ask "Code?" and let code (self-reported evidence of code pattern) be the reply.\n'
            "Say code.\n"
        )
        out = []
        answers = iter(("bad", "#123"))
        compile_source(source).run(out.append, ask=lambda _: next(answers), testing=True)
        self.assertTrue(any("It should look like" in line for line in out))
        self.assertEqual(out[-1], "#123")

    def test_named_call_checks_self_reported_argument_roles(self):
        source = self.source(
            "To register a code (text):\n"
            '  If the code is "ID-1":\n'
            '    Establish Alice\'s verified identity using "ID-1".\n'
            "Register claim.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "evidence")
        self.assertIn("self-reported evidence", caught.exception.message)
        self.assertIn("register", caught.exception.message)

    def test_perform_call_checks_self_reported_argument_roles(self):
        source = self.source(
            "To register a code (text):\n"
            '  If the code is "ID-1":\n'
            '    Establish Alice\'s verified identity using "ID-1".\n'
            "Perform the verb register with claim.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "evidence")
        self.assertIn("self-reported evidence", caught.exception.message)
        self.assertIn("register", caught.exception.message)

    def test_self_reported_argument_taints_global_written_by_helper_condition(self):
        source = self.source(
            'Let status be "unknown".\n'
            "To review a code (text):\n"
            '  If the code is "ID-1":\n'
            '    Set status to "matched".\n'
            "Review claim.\n"
            'If status is "matched":\n'
            '  Establish Alice\'s verified identity using "ID-1".\n'
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "evidence")
        self.assertIn("self-reported evidence", caught.exception.message)
        self.assertIn("not verified evidence", caught.exception.message)

    def test_self_reported_argument_taints_field_written_by_helper_condition(self):
        source = (
            "EnglishScript 1.9.\n"
            "A customer has a status (text) and a verified identity (verified evidence of text, if any).\n"
            'There is a customer called Alice whose status is "unknown".\n'
            'Ask "What is your ID?" and let claim (self-reported evidence of text) be the reply.\n'
            "To review a code (text) for a customer:\n"
            '  If the code is "ID-1":\n'
            '    Set the customer\'s status to "matched".\n'
            "Review claim for Alice.\n"
            'If Alice\'s status is "matched":\n'
            '  Establish Alice\'s verified identity using "ID-1".\n'
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "evidence")
        self.assertIn("self-reported evidence", caught.exception.message)
        self.assertIn("not verified evidence", caught.exception.message)

    def test_literal_helper_argument_does_not_taint_global_status(self):
        source = self.source(
            'Let status be "unknown".\n'
            "To review a code (text):\n"
            '  If the code is "ID-1":\n'
            '    Set status to "matched".\n'
            'Review "ID-1".\n'
            'If status is "matched":\n'
            '  Establish Alice\'s verified identity using "ID-1".\n'
        )
        compile_source(source)

    def test_model_opinion_keeps_existing_rejection(self):
        source = (
            "EnglishScript 1.9.\n"
            "A customer has a verified identity (verified evidence of text, if any).\n"
            "There is a customer called Alice.\n"
            'Ask the model "Guess an ID" and let guess (text) be the reply.\n'
            "Establish Alice\'s verified identity using guess.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("opinion", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
