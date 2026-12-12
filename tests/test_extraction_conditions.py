import json
import unittest

from englishscript import EnglishError, compile_source


SOURCE = '''EnglishScript 1.15.
A price summary is a record with a subtotal (number) and a total (number).
A price summary is understood from a message (text), grounded in its passages, where:
  its subtotal must be less than its total.
Let message be "The subtotal is 50 and the total is 80.".
Understand message as a price summary and let extracted be the result.
'''


def reply(subtotal=50, total=80, subtotal_passage="50", total_passage="80"):
    return json.dumps({
        "subtotal": {"value": subtotal, "passage": subtotal_passage, "start": 17},
        "total": {"value": total, "passage": total_passage, "start": 37},
    })


class CrossFieldUnderstandTests(unittest.TestCase):
    def test_cross_field_must_reads_typed_grounded_values(self):
        output = []
        compile_source(SOURCE).run(output.append, model=lambda *args: reply())
        self.assertEqual(output, [])

    def test_false_cross_field_must_fails_after_grounded_extraction(self):
        with self.assertRaises(EnglishError) as caught:
            source = SOURCE.replace("subtotal is 50", "subtotal is 90")
            compile_source(source).run(lambda _: None, model=lambda *args: reply(90, 80, "90", "80"))
        self.assertEqual(caught.exception.problem, "must rule")
        self.assertIn('"subtotal"', caught.exception.message)
        self.assertIn('"total"', caught.exception.message)

    def test_cross_field_rule_requires_matching_numeric_types(self):
        source = SOURCE.replace("a total (number)", "a total (percent)")
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("same numeric type", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
