import unittest

from englishscript import EnglishError, compile_source

HEAD = '''EnglishScript 1.41.
An applicant has a nickname (text), a spend (money) and a tier (text).
A loan has an amount (money) and a status (text).
A loan can be approved.
There is an applicant called Alice whose nickname is "Al" and whose spend is $5 and whose tier is "basic".
There is a loan called Home whose amount is $5 and whose status is "new".
'''
STATUS = "A loan's status must never depend on the applicant's nickname.\n"
APPROVED = '''Whether a loan is approved must never depend on:
  The applicant's nickname.
  An imagined outcome.
  An unconfirmed opinion.
'''
ASK = 'Ask the model "Approve?" and let guess (text) be the reply.\n'


class NeverDepends(unittest.TestCase):
    def refused(self, body, rule=STATUS, says="must never depend on"):
        with self.assertRaises(EnglishError) as caught:
            compile_source(HEAD + rule + body)
        self.assertIn(says, caught.exception.message)
        return caught.exception.message

    def test_every_route_a_value_can_take(self):
        routes = {
            "direct": "Set Home's status to Alice's nickname.\n",
            "condition": 'If Alice\'s nickname is "Al":\n  Set Home\'s status to "x".\n',
            "loop": 'Repeat the length of Alice\'s nickname times:\n  Set Home\'s status to "x".\n',
            "another property": "Set Alice's tier to Alice's nickname.\nSet Home's status to Alice's tier.\n",
            "a role": "To mark a loan with a word (text):\n  Set the loan's status to the word.\n"
                      "Mark Home with Alice's nickname.\n",
            "an answer": 'To fee an applicant, giving (text):\n  If the applicant\'s nickname is "Al":\n'
                         '    The answer is "a".\n  The answer is "b".\nFee Alice and let f be the result.\n'
                         "Set Home's status to f.\n",
            "a call under a condition": 'To mark a loan:\n  Set the loan\'s status to "x".\n'
                                        'If Alice\'s nickname is "Al":\n  Mark Home.\n',
            "a verb as a value": "To mark a t (text):\n  Set Home's status to the t.\nLet act be the verb mark.\n"
                                 "Perform act with Alice's nickname.\n",
            "an adjective": "An applicant is short when the length of its nickname is less than 3.\n"
                            'If Alice is short:\n  Set Home\'s status to "x".\n',
            "a reaction": 'An applicant is vip when its tier is "vip".\nWhenever an applicant becomes vip:\n'
                          '  Set Home\'s status to "seen".\nSet Alice\'s tier to Alice\'s nickname.\n',
            "leaving early": 'To mark an applicant:\n  If the applicant\'s nickname is "Al":\n    Stop.\n'
                             '  Set Home\'s status to "x".\nMark Alice.\n',
            "a caught failure": 'To check an applicant:\n  If the applicant\'s nickname is "Al":\n'
                                '    Fail because "no".\nTry:\n  Check Alice.\nIf that fails:\n'
                                '  Set Home\'s status to "bad".\n',
            "a count": 'Let xs be an empty list of text.\nIf Alice\'s nickname is "Al":\n  Add "a" to xs.\n'
                       'If the number of items in xs is 1:\n  Set Home\'s status to "x".\n',
            "keep": "Keep Home's status as Alice's nickname.\n",
            "a provider defined later": "A namer must know how to:\n  note a word (text).\n"
                                        "To apply a helper (namer):\n  In the helper, note Alice's nickname.\n"
                                        "Ink is a namer:\n  To note a word (text):\n"
                                        "    Set Home's status to the word.\nApply Ink.\n",
        }
        for route, body in routes.items():
            with self.subTest(route):
                self.refused(body)

    def test_what_does_not_influence_it_is_allowed(self):
        compile_source(HEAD + STATUS + '''Say Alice's nickname.
If Alice's nickname is "Al":
  Say "hi".
Set Home's status to "x".
If Alice's spend is more than $1:
  Set Home's status to "big".
''')

    def test_the_path_is_told_sentence_by_sentence(self):
        message = self.refused('If Alice\'s nickname is "Al":\n  Set Home\'s status to "x".\n')
        self.assertIn('line 9 "Set Home\'s status to "x".", reached through line 8 "If Alice\'s nickname is "Al":"',
                      message)

    def test_the_list_form_with_names_imagination_and_opinions(self):
        compile_source(HEAD + APPROVED + ASK + 'Say guess.\nNow Home is approved.\n')
        self.refused('If Alice\'s nickname is "Al":\n  Now Home is approved.\n', APPROVED)
        self.refused(ASK + 'If guess is "yes":\n  Now Home is approved.\n', APPROVED, "an unconfirmed opinion")
        self.refused(ASK + 'Set Alice\'s tier to guess.\nIf Alice\'s tier is "yes":\n  Now Home is approved.\n',
                     APPROVED, "an unconfirmed opinion")
        self.refused('''Imagine hope (number):
  The answer is 7.
Adapt hope to reality and let n be the result where:
  n is between 0 and 10.
If n is more than 1:
  Now Home is approved.
''', APPROVED, "an imagined outcome")

    def test_a_name_that_means_nothing_is_not_a_silent_pass(self):
        self.refused("", "A loan's status must never depend on the applicant's shoe size.\n", "I don't know what")
        self.refused("", "The mood must never depend on the applicant's nickname.\n", "I don't know what")


class DependsOnlyThroughHelpers(unittest.TestCase):
    CUSTOMER = 'EnglishScript 1.41.\nA customer has a nickname (text), a spend (money) and a price (money).\n'

    def refused(self, body):
        with self.assertRaises(EnglishError) as caught:
            compile_source(self.CUSTOMER + body)
        self.assertIn("depends", caught.exception.message)

    def test_an_answer_that_comes_through_a_helper(self):
        self.refused('''To fee a customer, giving (money):
  If the customer's nickname is "Bob":
    The answer is $2.
  The answer is $1.
To quote a customer, giving (money):
  The answer depends only on the customer's spend.
  Fee the customer and let f be the result.
  The answer is f.
''')

    def test_a_property_written_by_a_helper(self):
        self.refused('''To mark a customer:
  If the customer's nickname is "Bob":
    Set the customer's price to $2.
To quote a customer:
  The customer's price depends only on the customer's spend.
  Mark the customer.
''')

    def test_a_subject_that_cannot_be_resolved(self):
        self.refused('''To quote a customer:
  The quote depends only on the customer's spend.
  Set the customer's price to $1 * the length of the customer's nickname.
''')

    def test_a_helper_that_reads_only_what_is_listed(self):
        compile_source(self.CUSTOMER + '''To fee a customer, giving (money):
  The answer is the customer's spend.
To quote a customer, giving (money):
  The answer depends only on the customer's spend.
  Fee the customer and let f be the result.
  The answer is f.
''')


if __name__ == "__main__":
    unittest.main()
