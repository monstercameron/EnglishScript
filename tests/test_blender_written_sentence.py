import unittest

from englishscript import EnglishError, compile_source, lint
from englishscript.lexer import sentence_on

QUEUE = 'Let waiting be an empty queue of text.\nAdd "Ada" to the back of waiting.\n'
AGREEMENT = ('Find agreement for day from 1 through 14:\n  Alice wants the day to be at most 9.\n'
             '  Bob wants the day to be at least 7.\n  Alice prefers the smallest day.\n'
             '  Balance everyone\'s preferences.\n  Let {} be the result.\n')


class ARefusalShowsWhatWasWritten(unittest.TestCase):
    def assert_marks(self, source, sentence, marked):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(out=lambda said: None)
        rows = caught.exception.render("p.english").splitlines()
        at = next(k for k, row in enumerate(rows) if row.strip() == sentence)
        under = rows[at + 1]
        self.assertEqual(rows[at][len(under) - len(under.lstrip()):len(under)], marked)
        found = [problem for problem in lint(source) if problem.kind == "error"][0]
        self.assertEqual(found.sentence.strip(), sentence)
        self.assertTrue(found.sentence[found.col:].startswith(marked), (found.col, found.width, found.sentence))

    def test_a_queue_sentence(self):
        for head, take, marked in (
                ("Let item be 1.\n", "Take the first of waiting as item.", "item"),
                ("Let item be 1.\n", "Take the first of waiting and let item be the item.", "item"),
                ("", "Take the first of waiting and let waiting be the item.", "waiting"),
                ("", "Take the first of nobody as person.", "nobody")):
            with self.subTest(take=take):
                self.assert_marks(QUEUE + head + take + "\n", take, marked)

    def test_an_agreement(self):
        self.assert_marks("Let chosen day be 1.\n" + AGREEMENT.format("chosen day"),
                          "Let chosen day be the result.", "chosen")
        self.assert_marks(AGREEMENT.format("the best day of all"), "Let the best day of all be the result.", "of")

    def test_a_sentence_after_a_comma(self):
        for row, marked in (("Repeat 2 times, say dragon.", "dragon"), ('For each x in a list of 1, add "a" to n.', '"a" to n'),
                            ("If n is 1, say dragon.", "dragon")):
            with self.subTest(row=row):
                with self.assertRaises(EnglishError) as caught:
                    compile_source(f"Let n be 1.\n{row}\n")
                rendered = caught.exception.render("p.english")
                self.assertEqual(rendered.count(row), 1)

    def test_each_half_of_a_short_row_keeps_to_its_own_words(self):
        program = compile_source("Let n be 0.\nRepeat 2 times, add 1 to n.\nSay n.\n")
        said = []
        program.run(out=said.append)
        self.assertEqual(said, ["2"])
        lines = []
        for line in program.compiler.analogy_unit_lines[program.compiler.main]:
            lines += [line, *line.children]
        self.assertEqual([line.text.strip() for line in lines],
                         ["Let n be 0.", "Repeat 2 times:", "add 1 to n.", "Say n."])
        self.assertEqual([sentence_on(line) for line in lines[1:3]], ["Repeat 2 times, add 1 to n."] * 2)


class AQueueSentenceBesideAName(unittest.TestCase):
    def test_a_name_that_reads_like_the_removal(self):
        for source, expected in (
                (QUEUE + "Take the first of waiting as first item.\nSay first item.\n", ["Ada"]),
                (QUEUE + 'Let first item be "x".\nTake the first of waiting as person.\nSay person.\n', ["Ada"])):
            with self.subTest(source=source):
                said = []
                compile_source(source).run(out=said.append)
                self.assertEqual(said, expected)

    def test_a_removal_the_person_wrote_is_still_asked_about(self):
        with self.assertRaisesRegex(EnglishError, "read two ways"):
            compile_source(QUEUE + 'Let first item be "x".\nRemove the first item from waiting.\n')


if __name__ == "__main__":
    unittest.main()
