from pathlib import Path
import tempfile
import unittest

from englishscript import EnglishError, compile_source
from englishscript.models import Transcript


class AmountFormsTests(unittest.TestCase):
    def test_errors_use_the_declared_types(self):
        declarations = '''Use structured English.
A mass amount is a whole number of grams.
A distance amount is a whole number of metres.
Let total be 1 grams.
'''
        for statement in ["Set total to 3 metres.", "Say total + 3 metres.", "If total is 3 metres:\n  Say total."]:
            with self.subTest(statement=statement), self.assertRaises(EnglishError) as caught:
                compile_source(declarations + statement + "\n")
            self.assertIn("mass amount", caught.exception.message)
            self.assertIn("distance amount", caught.exception.message)
            self.assertNotIn("converted to", caught.exception.message)

    def test_generic_amount_literals_arithmetic_and_numeric_bridges(self):
        source = '''Use structured English.
A distance amount is a whole number of metres.
A mass amount is a whole number of grams.
A sample has:
  A distance (distance amount).
  A mass (mass amount).
There is a sample called Ada whose distance is 3,000 metres and whose mass is 20 grams.
Let the increased mass be Ada's mass + 5 grams.
Say "{Ada's distance / 1 metres}|{the increased mass / 1 grams}".
'''
        program = compile_source(source)
        output = []
        program.run(output.append)
        self.assertEqual(output, ["3,000|25"])

    def test_cross_unit_arithmetic_is_refused(self):
        source = '''Use structured English.
A distance amount is a whole number of metres.
A mass amount is a whole number of grams.
Say 3 metres + 1 grams.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_an_amount_needs_no_header_and_keeps_its_own_name_in_messages(self):
        declarations = "A distance amount is a whole number of metres.\n"
        output = []
        compile_source(declarations + 'Let d be 3 metres.\nSay "{d + 2 metres}".\n').run(output.append)
        self.assertEqual(output, ["5"])
        with self.assertRaises(EnglishError) as caught:
            compile_source(declarations + "Say 3 metres + 1.\n")
        self.assertIn("a distance amount", caught.exception.message)

    def test_one_unit_cannot_name_two_amounts(self):
        with self.assertRaisesRegex(EnglishError, "already the unit of"):
            compile_source("A distance amount is a whole number of metres.\n"
                           "A height amount is a whole number of metres.\n")

    def test_a_recording_made_under_the_old_code_still_replays(self):
        source = ("A distance amount is a whole number of metres.\n"
                  'Ask the model "How far?" and let far (distance amount) be the reply.\nSay "{far}".\n')
        recorded = ('{"kind": "ask", "question": "How far?", "state": null, "request": {"shape": '
                    '{"type": "VSOBL", "choices": null, "items": null, "optional": false}, '
                    '"complaint": null}, "answer": "7"}\n')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "answers.jsonl"
            path.write_text(recorded, encoding="utf-8")
            output = []
            compile_source(source).run(output.append, model=Transcript(path).model)
        self.assertEqual(output, ["7"])

    def test_a_rewritable_verb_may_take_an_amount(self):
        compile_source("A distance amount is a whole number of metres.\n"
                       "To calculate reach for a walk (distance amount), giving (distance amount):\n"
                       "  This verb may be rewritten.\n  This verb changes nothing.\n"
                       "  This verb produces no external effects.\n  This verb never fails.\n"
                       "  By the end, the answer is at least 0 metres.\n"
                       "  This verb works only when the walk is at least 0 metres.\n"
                       "  The answer is the walk.\n")

if __name__ == "__main__":
    unittest.main()
