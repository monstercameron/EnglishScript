import unittest

from englishscript import EnglishError, _examples, compile_source


PROGRAM = '''Use structured English.
A dog has a size (number).
There is a dog called Rex whose size is 3.

Who is big enough?
  Answer with a dog, if any.
  For each dog:
    If the dog's size is 4, answer the dog.
  The answer is nothing.

Example "sizes":
  Set Rex's size to 5.
  Expect whoever is big enough to be nothing.
  Expect Rex's size to be 5.
  Expect whoever is big enough to be nothing.
'''
PLAIN = PROGRAM.replace("Use structured English.\n", "")


def outcomes(source):
    program = compile_source(source)
    return [outcome for block in program.compiler.examples
            for result in _examples.run_block(program, block, None)[0] for outcome in result.outcomes]


class ExampleLines(unittest.TestCase):
    def assert_as_written(self, source, held):
        rows = source.splitlines()
        expected = [(number, row.strip(), holds) for (number, row), holds in zip(
            ((number, row) for number, row in enumerate(rows, 1) if row.startswith("  Expect ")), held, strict=True)]
        self.assertEqual([(found.line, found.sentence, found.held) for found in outcomes(source)], expected)

    def test_a_check_that_asks_a_question_is_reported_where_and_as_it_was_written(self):
        for source in (PROGRAM, PLAIN):
            with self.subTest(source=source.splitlines()[0]):
                self.assert_as_written(source, [True, True, True])

    def test_a_check_that_fails_is_reported_where_and_as_it_was_written(self):
        for source in (PROGRAM, PLAIN):
            with self.subTest(source=source.splitlines()[0]):
                self.assert_as_written(source.replace("to 5.", "to 4."), [False, False, False])

    def test_a_mistake_beside_a_question_is_marked_in_the_written_sentence(self):
        for source in (PROGRAM, PLAIN):
            with self.subTest(source=source.splitlines()[0]):
                wrong = source.replace("whoever is big enough to be nothing", "whoever is big enough to be Rexx")
                row = "  Expect whoever is big enough to be Rexx."
                with self.assertRaises(EnglishError) as caught:
                    compile_source(wrong)
                shown = caught.exception.render()
                self.assertIn(f"line {wrong.splitlines().index(row) + 1})", shown)
                self.assertIn(row.strip(), shown)
                self.assertNotIn("question_", shown)

    def test_a_question_that_cannot_be_read_is_shown_where_it_was_asked(self):
        for source in (PROGRAM, PLAIN):
            with self.subTest(source=source.splitlines()[0]):
                wrong = source.replace("Answer with a dog, if any.", "Answer with a wolf, if any.")
                with self.assertRaises(EnglishError) as caught:
                    compile_source(wrong)
                shown = caught.exception.render()
                self.assertIn(f"line {wrong.splitlines().index('Who is big enough?') + 1})", shown)
                self.assertIn("Who is big enough?", shown)
                self.assertNotIn("question_", shown)


if __name__ == "__main__":
    unittest.main()
