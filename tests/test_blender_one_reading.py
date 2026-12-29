from pathlib import Path
import tempfile
import unittest

from englishscript import EnglishError, run_source


PRICES = 'The prices are cost and weight, in that order:\n  "a" has 1 and 2.\n'
KEEPING = ('Let the spare (text, if any) be nothing.\n'
           'To work out the sparing (yes or no):\n  The answer is whether the spare is not nothing.\n')


def said(source, folder=None):
    output = []
    run_source(source, out=output.append, folder=folder)
    return output


class OneReadingTests(unittest.TestCase):
    def test_structured_english_and_the_shared_names_may_come_in_either_order(self):
        heads = ("Use structured English.\nThis chapter shares only sparing.\n",
                 "This chapter shares only sparing.\nUse structured English.\n")
        for head in heads:
            with self.subTest(head=head), tempfile.TemporaryDirectory() as folder:
                Path(folder, "keeping.english").write_text(head + KEEPING, encoding="utf-8")
                self.assertEqual(said("Use the keeping chapter.\nSay the sparing.\n", folder), ["no"])
                with self.assertRaises(EnglishError):
                    said("Use the keeping chapter.\nSay the spare.\n", folder)

    def test_a_possessive_after_a_fact_table_key_needs_no_brackets(self):
        for line in ('Say (the prices for "a")\'s cost or else 0.', 'Say the prices for "a"\'s cost or else 0.',
                     'Say the cost of the prices for "a" or else 0.',
                     'Let code be "a".\nSay the prices for code\'s cost or else 0.'):
            with self.subTest(line=line):
                self.assertEqual(said(PRICES + line + "\n"), ["1"])

    def test_a_yes_or_no_value_used_as_a_condition_says_how_to_write_it(self):
        head = 'To work out the sparing (yes or no):\n  The answer is whether 1 is 1.\n'
        for line in ("Say whether (the sparing).", "Say whether the sparing.", 'If the sparing:\n  Say "y".',
                     'If the sparing and 1 is 1:\n  Say "y".'):
            with self.subTest(line=line):
                with self.assertRaisesRegex(EnglishError, "is a yes-or-no value, and a condition is a comparison"):
                    said(head + line + "\n")
        self.assertEqual(said(head + "Say the sparing.\nSay whether the sparing is yes.\n"), ["yes", "yes"])

    def test_the_article_of_another_chapters_problem_goes_with_the_word_after_it(self):
        chapter = 'An overflow is a kind of problem.\nTo pay an amount (number):\n  Fail because of an overflow.\n'
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "till.english").write_text(chapter, encoding="utf-8")
            for name, right, wrong in (("Orchard", "an", "a"), ("Garden", "a", "an")):
                body = (f"Use the till chapter as {name}.\nTry:\n  In {name}, pay 3.\n"
                        "If that fails because of {0} " + name + '\'s overflow:\n  Say "over".\n')
                with self.subTest(name=name):
                    self.assertEqual(said(body.replace("{0}", right), folder), ["over"])
                    with self.assertRaisesRegex(EnglishError, f'Write "{right} {name}\'s overflow"'):
                        said(body.replace("{0}", wrong), folder)


if __name__ == "__main__":
    unittest.main()
