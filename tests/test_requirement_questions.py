import unittest

from englishscript._questions import add_source_evidence, web_mutation_questions
from englishscript.describe import _compile_full_steps


class RequirementQuestionTests(unittest.TestCase):
    def compile(self, *, submit_is_authorized):
        authority = (
            "A buyer may submit a packet.\n"
            if submit_is_authorized
            else "A buyer may review a packet.\n"
        )
        source = (
            "Use the web library.\n"
            "A buyer has a title (text).\n"
            "A packet has a label (text).\n"
            "To submit a packet:\n"
            '  Send the packet to "https://example.com/submit".\n'
            "To review a packet:\n"
            '  Say "Reviewed".\n'
            + authority
        )
        _, _, _, compiler, lines = _compile_full_steps(source)
        return source, compiler, lines

    def test_web_post_without_matching_authority_is_questioned_at_source(self):
        _, compiler, lines = self.compile(submit_is_authorized=False)
        questions = web_mutation_questions(compiler, lines, "orders.english")

        self.assertEqual(len(questions), 1)
        question = questions[0]
        self.assertEqual(question["check"], "unguarded_web_mutation")
        self.assertEqual(question["file"], "orders.english")
        self.assertEqual(question["line"], 5)
        self.assertEqual(question["evidence"], 'Send the packet to "https://example.com/submit".')
        self.assertIn("receiving server", question["question"])
        self.assertEqual(question["source"], "static")
        self.assertFalse(question["advisory"])

    def test_local_authority_rule_does_not_prove_server_authority(self):
        _, compiler, lines = self.compile(submit_is_authorized=True)
        questions = web_mutation_questions(compiler, lines, "orders.english")
        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0]["operation"], "HTTP POST")
        self.assertIn("receiving server", questions[0]["question"])

    def test_top_level_post_is_also_questioned(self):
        source = (
            "Use the web library.\n"
            "A packet has a label (text).\n"
            'There is a packet called p whose label is "hello".\n'
            'Send p to "https://example.com/submit".\n'
        )
        _, _, _, compiler, lines = _compile_full_steps(source)
        questions = web_mutation_questions(compiler, lines, "orders.english")
        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0]["line"], 4)
        self.assertEqual(questions[0]["evidence"], source.splitlines()[3])

    def test_static_question_evidence_comes_from_its_source_location(self):
        source, _, lines = self.compile(submit_is_authorized=False)
        entry = {
            "source": "static",
            "file": "orders.english",
            "line": 5,
            "question": "Who may submit?",
        }
        self.assertEqual(add_source_evidence([entry], lines, "orders.english"), [entry])
        self.assertEqual(entry["evidence"], source.splitlines()[4].strip())


if __name__ == "__main__":
    unittest.main()
