import unittest

from englishscript import EnglishError, compile_source


def said(source):
    lines = []
    compile_source(source).run(out=lines.append)
    return lines


class APluralRoleName(unittest.TestCase):
    def test_it_takes_some_as_a_property_does(self):
        for source in ("To count some days (number):\n  Say the days.\nCount 3.\n",
                       "To count for some days (number):\n  Say the days.\nCount for 3.\n",
                       "To count some extra days (number):\n  Say the extra days.\nCount 3.\n"):
            with self.subTest(source):
                self.assertEqual(said(source), ["3"])
        self.assertEqual(said("To work out the fee (money) of some days (number):\n  The answer is $1 * the days.\n"
                              "Say the fee of 3.\n"), ["$3"])

    def test_the_refusals_name_the_right_article(self):
        for head, message in (("To count days (number):", 'A role takes an article: "some days".'),
                              ("To count bus (number):", 'A role takes an article: "a bus".'),
                              ("To count some level (number):", '"level" is one value, so it takes "a", not "some".')):
            with self.subTest(head):
                with self.assertRaises(EnglishError) as caught:
                    compile_source(f"{head}\n  Say 1.\n")
                self.assertEqual(caught.exception.message, message)


class AVariableOfABlockThatHasEnded(unittest.TestCase):
    def test_the_refusal_names_the_block(self):
        source = ("Let the day be 3.\nIf the day is 3:\n  Let the winner be 4.\n  Say the winner.\nSay the winner.\n")
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.message,
                         '"the winner" is made on line 3, inside the block of line 2, and lasts only until that '
                         "block ends.")
        self.assertIn("make it before line 2", caught.exception.hint)

    def test_after_a_comma(self):
        with self.assertRaisesRegex(EnglishError, "lasts only until that block ends"):
            compile_source("Let n be 1.\nIf n is 1, let the winner be 4.\nSay the winner.\n")


if __name__ == "__main__":
    unittest.main()
