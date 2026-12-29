import unittest

from englishscript import EnglishError, compile_source, lint
from englishscript._languages import parse, translate_source
from englishscript._languages.base import ControlledLanguageError


def said(source):
    out = []
    compile_source(source).run(out=out.append)
    return out


class OneTimeTests(unittest.TestCase):
    def test_once_is_one_time(self):
        for opening in ("Repeat 1 time:", "Repeat 1 times:", "Try up to 1 time:"):
            otherwise = 'If that fails:\n  Say "no".\n' if opening.startswith("Try") else ""
            with self.subTest(opening):
                self.assertEqual(said(f'{opening}\n  Say "x".\n{otherwise}'), ["x"])

    def test_any_other_count_is_times(self):
        for opening in ("Repeat 2 time:", "Repeat n time:", "Try up to 2 time:"):
            with self.subTest(opening), self.assertRaisesRegex(EnglishError, 'Did you mean "times"'):
                compile_source(f'Let n be 1.\n{opening}\n  Say "x".\n')

    def test_spanish_and_controlled_english_agree(self):
        english, spanish = 'Repeat 1 time:\n  Say "x".\n', 'Repita 1 vez:\n  Diga "x".\n'
        self.assertEqual(parse(english, "en"), parse(spanish, "es"))
        self.assertEqual(parse(english, "en"), parse(english.replace("time", "times"), "en"))
        self.assertIn("Repita 1 vez:", translate_source(english, "es", source_language="en"))
        with self.assertRaises(ControlledLanguageError):
            parse('Repita 2 vez:\n  Diga "x".\n', "es")


class BracketTests(unittest.TestCase):
    PROGRAM = "Let p be 9.\nLet q be 4.\nLet r be 10.\nLet total be {}.\nSay total.\n"

    @staticmethod
    def suggested(source):
        return [problem for problem in lint(source) if problem.code == "value_order"]

    def test_the_linter_suggests_brackets_and_the_meaning_stays(self):
        source = self.PROGRAM.format("the smaller of p and q + r")
        found = [problem for problem in lint(source) if problem.kind == "warning"]
        self.assertEqual([problem.message for problem in found],
                         ['"+" goes with the whole of "the smaller of p and q", not with q alone.'])
        self.assertEqual(found[0].fix["text"], "Let total be (the smaller of p and q) + r.")
        fixed = source.replace("Let total be the smaller of p and q + r.", found[0].fix["text"])
        self.assertEqual((said(source), said(fixed), lint(fixed)), (["14"], ["14"], []))

    def test_the_linter_suggests_brackets_after_one_value_too(self):
        for phrase, last, before in (("the remainder of r divided by q", "q", "3"), ("the square root of p", "p", "4"),
                                     ("the absolute value of q", "q", "5")):
            with self.subTest(phrase):
                source = self.PROGRAM.format(f"{phrase} + 1")
                found = self.suggested(source)
                self.assertEqual([problem.message for problem in found],
                                 [f'"+" goes with the whole of "{phrase}", not with {last} alone.'])
                fixed = source.replace(f"Let total be {phrase} + 1.", found[0].fix["text"])
                self.assertIn(f"({phrase}) + 1", fixed)
                self.assertEqual((said(source), said(fixed), self.suggested(fixed)), ([before], [before], []))

    def test_what_reads_one_way_is_left_alone(self):
        for value in ("(the square root of p) + r", "the remainder of r divided by (q + 1)",
                      "1 + the absolute value of q", "(the smaller of p and q) + r", "the smaller of p and (q + r)", "r + the larger of p and q"):
            with self.subTest(value):
                self.assertEqual(self.suggested(self.PROGRAM.format(value)), [])


if __name__ == "__main__":
    unittest.main()
