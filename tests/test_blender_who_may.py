import unittest

from englishscript import EnglishError, compile_source, lint

NURSES = ("A nurse has a load (number).\nA nurse can be senior.\n"
          "There is a senior nurse called Maren whose load is 0.\nThere is a nurse called Ivo whose load is 0.\n")
HIRE = "To hire for a nurse:\n  Add 1 to the nurse's load.\n"
CHOSEN = "To hire for a chosen nurse (nurse):\n  Add 1 to the chosen nurse's load.\n"

CUSTOMERS = ('A customer has a label (text) and a private pin (number).\n'
             'There is a customer called Ada whose label is "Ada" and whose pin is 314159.\n'
             "To greet a customer:\n  Say the customer's label.\n")


def said(source):
    lines = []
    compile_source(source).run(out=lines.append)
    return lines


class OneNameOnePersonInARuleAboutWhoMay(unittest.TestCase):
    def assert_two_readings(self, source, role, verb):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.message,
                         f'This rule can be read two ways: "the {role}" could be the one acting, or the {role} '
                         f'given to "{verb}".')
        self.assertIn(f'"a chosen {role} ({role})"', caught.exception.hint)
        self.assertIn(caught.exception.message, [problem.message for problem in lint(source)])

    def test_every_form_of_the_rule(self):
        for rule in ("Only a nurse may hire when the nurse is senior.", "A nurse may hire when the nurse is senior.",
                     "Maren may hire when the nurse is senior.",
                     "A nurse whose load is 0 may hire when the nurse is senior.",
                     "Only a nurse may hire.\nNobody may hire when the nurse is senior.",
                     "Nobody may hire when the nurse is senior.\nA nurse may hire."):
            with self.subTest(rule):
                self.assert_two_readings(NURSES + HIRE + rule + "\n", "nurse", "hire")

    def test_the_older_wordings(self):
        for rules in ("A customer may greet when the customer's pin is 314159.",
                      'A customer may greet when the customer\'s label is "Ada".\n'
                      "Nobody may greet when the customer's pin is 314159."):
            with self.subTest(rules):
                self.assert_two_readings(CUSTOMERS + rules + "\n", "customer", "greet")
        self.assert_two_readings(
            "A customer has a private pin (number).\nAn order has a total (money).\n"
            "To place an order for a customer:\n  Say the order's total.\n"
            "A customer may place when the order's total is at most $100.\n"
            "Nobody may place when the customer's pin is 314159.\n", "customer", "place")
        self.assert_two_readings(
            "A keeper is a kind of thing.\nA keeper has a private rank (number).\n"
            "To send Puffin out as a keeper:\n  Say 1.\n"
            "Only a keeper may send Puffin out when the keeper's rank is 0.\n", "keeper", "send puffin out")

    def test_a_role_of_a_broader_kind(self):
        self.assert_two_readings(
            "A person has a fever (number).\nA doctor is a kind of person.\n"
            "To treat for a person:\n  Say 1.\nA doctor may treat when the person's fever is 9.\n", "person", "treat")

    def test_the_sentence_it_says_to_write(self):
        for rule, allowed in (("A nurse may hire when the nurse is senior.", ("Maren", "Ivo")),
                              ("Only a nurse may hire when the chosen nurse is senior.", ("Ivo", "Maren"))):
            actor, chosen = allowed
            with self.subTest(rule):
                source = NURSES + CHOSEN + rule + f"\nActing as {actor}:\n  Hire for {chosen}.\nSay 5.\n"
                self.assertEqual(said(source), ["5"])

    def test_a_role_that_nobody_acts_as(self):
        said(NURSES + HIRE + "Nobody may hire when the nurse is senior.\n")
        said("A customer has a label (text).\nAn order has a total (money).\n"
             "To purchase an order:\n  Say the order's total.\nA customer may purchase.\n"
             "Nobody may purchase an order when the order's total is more than $1000.\n")


if __name__ == "__main__":
    unittest.main()
