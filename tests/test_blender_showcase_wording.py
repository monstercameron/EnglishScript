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


NURSES = ("A nurse has a load (number).\nA nurse can be senior.\n"
          "There is a senior nurse called Maren whose load is 0.\nTo give:\n  Say 1.\n")


class WhoMayDoIt(unittest.TestCase):
    def test_an_adjective_before_the_kind_is_answered_with_the_condition(self):
        for rule, written in (("Only a senior nurse may give.", "Only a nurse may give when the nurse is senior."),
                              ("A senior nurse may give.", "A nurse may give when the nurse is senior.")):
            with self.subTest(rule):
                with self.assertRaises(EnglishError) as caught:
                    compile_source(NURSES + rule + "\n")
                self.assertEqual(caught.exception.message, '"senior" says which nurses, so it goes in the condition.')
                self.assertEqual(caught.exception.hint, f"Write: {written}")
                self.assertEqual(said(NURSES + written + "\nActing as Maren:\n  Give.\n"), ["1"])

    def test_a_number_in_a_whose_clause_is_not_a_unit(self):
        for rule in ("A nurse whose load is 0 may give.",
                     "A nurse whose load is 0 may give when the nurse is senior."):
            with self.subTest(rule):
                self.assertEqual(said(NURSES + rule + "\nActing as Maren:\n  Give.\n"), ["1"])


class MessagesThatSayWhy(unittest.TestCase):
    def refused(self, source):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        return caught.exception

    def test_a_private_check_points_to_release(self):
        head = ("A lot has a price (money) and a private reserve (money).\n"
                "There is a lot called Clock whose price is $1 and whose reserve is $5.\nTo sell a lot:\n")
        error = self.refused(head + "  If the lot's reserve is more than $3:\n    Set its price to $2.\nSell Clock.\n")
        self.assertIn("Release allowed as public because", error.hint)
        self.assertEqual(said(head + "  Let allowed be whether the lot's reserve is more than $3.\n"
                                     '  Release allowed as public because "agreed".\n  If allowed is yes:\n'
                                     "    Set its price to $2.\nSell Clock.\nSay Clock's price.\n"), ["$2"])

    def test_an_apostrophe_is_named_as_the_reason(self):
        head = "A lot has a price (money).\n"
        for source in (head + "There is a lot called Ship's Clock whose price is $1.\n",
                       "To tell:\n  On the bidder's telephone:\n    Say 1.\nTell.\n"):
            with self.subTest(source):
                self.assertIn("can't have an apostrophe", self.refused(source).message)

    def test_a_word_that_links_no_role(self):
        error = self.refused("A sale has an amount (money).\nTo return a sale after a delay (number):\n  Say 1.\n")
        self.assertEqual(error.message, '"After" is not a linking word, so nothing can follow it here.')

    def test_an_order_written_twice(self):
        error = self.refused("A sale has an amount (money).\nThere is a sale called Ham whose amount is $1.\n"
                             "For each sale in order of amount, largest first:\n  Say the sale.\n")
        self.assertEqual(error.hint, 'Write "in reverse order of amount", with nothing after it.')


if __name__ == "__main__":
    unittest.main()
