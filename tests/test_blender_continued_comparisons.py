import tempfile
import unittest
from pathlib import Path

from englishscript import compile_file, lint
from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError

DOGS = ('A dog has an age (number) and a mood (text).\n'
        'There is a dog called Rex whose age is 3 and whose mood is "red".\n'
        'There is a dog called Bo whose age is 9 and whose mood is "".\n')
SPANISH = ("Este programa está escrito en español.\n"
           "Un producto tiene un precio (dinero) y un inventario (número).\n"
           "Hay un producto llamado Beta cuyo precio es $12.00 y cuyo inventario es 3.\n")


def said(source):
    out = []
    compile_source(source, prove=True).run(out.append)
    return out


def refusal(source):
    try:
        said(source)
    except EnglishError as error:
        return f"{error}\n{error.hint or ''}"
    raise AssertionError("not refused")


class ContinuedComparisonTests(unittest.TestCase):
    def test_it_means_what_the_sentence_with_the_subject_said_twice_means(self):
        for went_on, twice in (
            ("at least 2 and at most 4", "at least 2 and Rex's age is at most 4"),
            ("more than 3 and less than 9", "more than 3 and Rex's age is less than 9"),
            ("less than 2 or more than 9", "less than 2 or Rex's age is more than 9"),
            ("at least 2 and is at most 2", "at least 2 and Rex's age is at most 2"),
            ("not less than 4 and not more than 9", "not less than 4 and Rex's age is not more than 9"),
            ("at least 2 and at most 4 and more than 1", "at least 2 and Rex's age is at most 4 and Rex's age is more than 1"),
        ):
            for age in (1, 2, 3, 4, 9, 10):
                both = [said(f'{DOGS}Set Rex\'s age to {age}.\nSay ("y" if Rex\'s age is {words}, otherwise "n").\n')
                        for words in (went_on, twice)]
                self.assertEqual(*both, (went_on, age))

    def test_it_works_wherever_a_comparison_does(self):
        for source, expected in (
            ("Say the number of dogs whose age is at least 2 and at most 4.\n", ["1"]),
            ("Say the number of dogs where its age is at least 2 and at most 4.\n", ["1"]),
            ("A dog is young when its age is at least 2 and at most 4.\nSay whether Rex is young.\n", ["yes"]),
            ('To check a dog:\n  This verb works only when the dog\'s age is at least 2 and at most 4.\n'
             '  Say "in".\nCheck Rex.\n', ["in"]),
            ('Require Rex\'s age to be at least 2 and at most 4.\nExpect Rex\'s age to be more than 2 and less than 4.\n'
             'Say "ok".\n', ["ok"]),
            ('If every dog\'s age is at least 3 and at most 9, say "all".\n', ["all"]),
            ('If Rex\'s age > 2 and < 4, say "y".\n', ["y"]),
            ('A dog\'s age is more than 1 and less than 11.\nSay "ok".\n', ["ok"]),
        ):
            self.assertEqual(said(DOGS + source), expected, source)

    def test_a_rule_keeps_both_ends_and_is_proved(self):
        rule = "A dog's age is always more than 1 and less than 11.\n"
        for age in (1, 11):
            self.assertIn("That would break a rule", refusal(DOGS + rule + f"Set Rex's age to {age}.\n"))

    def test_what_can_be_read_two_ways_is_refused(self):
        for source, message in (
            ('If Rex\'s age is not less than 2 or more than 9, say "y".\n', 'whether "not" also covers'),
            ('If not Rex\'s age is at least 2 and at most 4, say "y".\n', '"not" in front of'),
            ('A dog\'s age is never less than 2 or more than 10.\n', '"never" in front of'),
            ('If Rex\'s mood is "" or Rex\'s age is at least 2 and at most 4, say "y".\n', 'mixes "and" with "or"'),
            ('If Rex\'s age is at least 2 and at most 4 or Rex\'s mood is "", say "y".\n', 'mixes "and" with "or"'),
            ('If Rex\'s age is at least 2 and less than 4 or more than 8, say "y".\n', 'mixes "and" with "or"'),
        ):
            self.assertIn(message, refusal(DOGS + source), source)

    def test_brackets_say_which(self):
        for source, expected in (
            ('If not (Rex\'s age is at least 2 and at most 4), say "out".\nSay "done".\n', ["done"]),
            ('If Rex\'s mood is "" or (Rex\'s age is at least 2 and at most 4), say "y".\n', ["y"]),
        ):
            self.assertEqual(said(DOGS + source), expected)

    def test_a_value_or_an_or_more_shows_the_sentence_to_write(self):
        for words, instead in (
            ('mood is "red" or "blue"', 'Rex\'s mood is "red" or Rex\'s mood is "blue"'),
            ("age is 2 or 3", "Rex's age is 2 or Rex's age is 3"),
            ("age is 3 or less", "Rex's age is at most 3"),
            ("age is 3 or more", "Rex's age is at least 3"),
        ):
            self.assertIn(instead, refusal(f'{DOGS}If Rex\'s {words}, say "y".\n'))
        band = "Depending on Rex's age:\n  For at least 2 and at most 4:\n    Say \"b\".\n  Otherwise:\n    Say \"o\".\n"
        self.assertIn("Write: For 2 to 4:", refusal(DOGS + band))

    def test_the_linter_takes_it(self):
        found = lint(DOGS + 'If Rex\'s age is at least 2 and at most 4, say "y".\n')
        self.assertEqual([warning for warning in found if warning.code == "between"], [])


class SpanishContinuedComparisonTests(unittest.TestCase):
    def run_spanish(self, body):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "programa.english"
            path.write_text(SPANISH + body, encoding="utf-8")
            out = []
            compile_file(path).run(out.append)
            return out

    def test_a_comparison_goes_on_in_spanish(self):
        for words in ("al menos 2 y como máximo 4", "mayor que 2 y menor que 9",
                      "al menos 2 y es como máximo 4", "al menos 9 o como máximo 4"):
            body = f'Para cada producto:\n  Si el inventario del producto es {words}:\n    Diga "si".\n'
            self.assertEqual(self.run_spanish(body), ["si"], words)

    def test_a_spanish_rule_takes_one_comparison(self):
        with self.assertRaises(EnglishError) as refused:
            self.run_spanish("El inventario de un producto siempre es al menos 2 y como máximo 4.\n")
        self.assertIn("una sola comparación", str(refused.exception))


if __name__ == "__main__":
    unittest.main()
