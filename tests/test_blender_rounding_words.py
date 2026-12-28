import unittest

from englishscript.compiler import compile_source, prove_source
from englishscript.lexer import EnglishError


def said(source):
    heard = []
    compile_source(source, prove=False).run(out=heard.append)
    return heard


def refusal(source):
    try:
        compile_source(source, prove=False)
    except EnglishError as error:
        return f"{error} {error.hint or ''}"
    raise AssertionError("not refused")


class RoundingWords(unittest.TestCase):
    def test_decimal_places_mean_the_same_step_for_exact_and_approximate_numbers(self):
        for head in ("Let n be 7.256.\n", "EnglishScript 1.25.\nLet n (real) be the square root of 52.65.\n"):
            for words, step in (("", "to the nearest 0.01"), ("up ", "up to the nearest 0.01"),
                                ("down ", "down to the nearest 0.01")):
                with self.subTest(head=head, words=words):
                    self.assertEqual(said(f"{head}Say n rounded {words}to 2 decimal places.\n"),
                                     said(f"{head}Say n rounded {step}.\n"))

    def test_a_promise_reads_decimal_places_as_the_step(self):
        for words in ("to 1 decimal place", "to the nearest 0.1"):
            source = ("To work out the result (number) for an amount (number):\n"
                      "  By the end, the answer is at least the amount - 0.05.\n"
                      f"  The answer is the amount rounded {words}.\n")
            with self.subTest(words):
                found = [one.status for one in prove_source(source)[0]
                         if one.line is not None and one.line.text.strip().startswith("By the end")]
                self.assertEqual(found, ["holds"])

    def test_a_length_is_rounded_to_a_step(self):
        head = "A metre is a unit of length.\nLet n be 7.256 metres.\n"
        self.assertEqual(said(head + "Say n rounded to the nearest 5 metres.\n"), ["5"])

    def test_a_refusal_says_the_step_to_write(self):
        for declared, sentence, wanted in (
            ("Let n be $7.256.\n", "n rounded to 2 decimal places", '"rounded to the nearest $0.01"'),
            ("Let n be 7.256%.\n", "n rounded up to 1 decimal place", '"rounded up to the nearest 0.1%"'),
            ("A metre is a unit of length.\nLet n be 7.256 metres.\n", "n rounded to 2 decimal places",
             '"rounded to the nearest 0.01 metres"'),
            ("A metre is a unit of length.\nLet n be 7.256 metres.\n", "n rounded",
             '"rounded to the nearest 1 metre"'),
            ("A metre is a unit of length.\nLet n be 7.256 metres.\n", "n rounded to the nearest metre",
             '"to the nearest 1 metre"'),
            ("Let n be $7.256.\n", "n rounded to the nearest 0.05", '"to the nearest $0.05"'),
        ):
            with self.subTest(sentence):
                self.assertIn(wanted, refusal(f"{declared}Say {sentence}.\n"))


if __name__ == "__main__":
    unittest.main()
