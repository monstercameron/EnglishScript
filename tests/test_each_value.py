import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source, prove_source
from englishscript.runtime import ESSet


SETUP = '''A customer has a balance (money), a rate (percent) and a sponsor (customer, if any).
There is a customer called Ada whose balance is $10 and whose rate is 5%.
There is a customer called Bob whose balance is $3 and whose rate is 7%.
A customer is wealthy when its balance is more than $4.
Let scores be a list of 1, 2, 2 and 3.
Let empty be an empty list of numbers.
'''


def value_of(expression):
    return compile_source(f"{SETUP}Let result be {expression}.\n").run(lambda _: None).globals.vars["result"]


def statuses(source):
    return [result.status for result in prove_source(source)[0]]


def never_fails(expression):
    return statuses(f'''To check a samples (list of numbers):
  This verb never fails.
  Let result be {expression}.

Let scores be a list of 0 and 1.
Check scores.
''')


class EachValueTests(unittest.TestCase):
    def test_each_form_gathers_exact_values(self):
        cases = {
            "the list of x * 2 for each x in scores": (Fraction(2), Fraction(4), Fraction(4), Fraction(6)),
            "the set of x * 2 for each x in scores": ESSet((Fraction(2), Fraction(4), Fraction(6))),
            "the total of x * x for each x in scores where x is more than 1": Fraction(17),
            "the product of x / 3 for each x in scores": Fraction(4, 27),
            "the total of x for each x in empty": Fraction(0),
            "the product of x for each x in empty": Fraction(1),
            "the total of c's balance for each c in customers": Fraction(13),
            "the total of c's rate for each c in wealthy customers": Fraction(5, 100),
            "(the total of x for each x in scores) + 1": Fraction(9),
            "the total of (the total of x * y for each y in scores) for each x in scores": Fraction(64),
        }
        for expression, expected in cases.items():
            with self.subTest(expression=expression):
                self.assertEqual(value_of(expression), expected)

    def test_a_check_in_the_condition_protects_the_value(self):
        expression = "the total of c's sponsor's balance for each c in customers"
        with self.assertRaisesRegex(EnglishError, "may be nothing"):
            value_of(expression)
        self.assertEqual(value_of(expression + " where c's sponsor is not nothing"), Fraction(0))

    def test_unclear_or_impossible_forms_are_refused(self):
        cases = {
            "the total of x * y for each y in scores for each x in scores": "in brackets",
            "the total of c for each c in customers": "can't be added up",
            "the product of c's balance for each c in customers": "Only numbers can be multiplied",
            "the total of scores for each scores in scores": "already in view",
            "the list of x for each x in 5": "not a group of things",
            "the set of c's sponsor for each c in customers": "may be nothing",
        }
        for expression, reason in cases.items():
            with self.subTest(expression=expression), self.assertRaisesRegex(EnglishError, reason):
                value_of(expression)

    def test_asking_a_model_for_each_item_is_refused(self):
        source = '''To work out the mood (text) for a note (text):
  Ask the model "How does this feel?" about the note and let feeling (text) be the reply.
  The answer is feeling.
Let notes be a list of "a" and "b".
Let moods be the list of the mood for n for each n in notes.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_private_values_stay_private(self):
        agents = '''An agent has a private code (text) and a fee (number).
There is an agent called Ada whose code is "x" and whose fee is 1.
'''
        for value in ("the total of 2 for each p in agents where p's code is \"x\"",
                      "the list of p's code for each p in agents"):
            source = f'''{agents}Let found be {value}.
Ask the model "What is this?" about found and let guess (text) be the reply.
'''
            with self.subTest(value=value), self.assertRaisesRegex(EnglishError, "private data"):
                compile_source(source)

    def test_the_number_of_results_is_proved(self):
        self.assertEqual(statuses('''To check a samples (list of numbers):
  Let doubled be the list of x * 2 for each x in samples.
  In every case, the number of items in doubled is the number of items in the samples.
  Let kept be the set of x * 2 for each x in samples where x is more than 1.
  In every case, the number of items in kept is at most the number of items in the samples.
'''), ["holds", "holds"])
        self.assertEqual(statuses('''To check a samples (list of numbers):
  Let kept be the list of x for each x in samples where x is more than 1.
  In every case, the number of items in kept is the number of items in the samples.
'''), ["fails"])

    def test_known_items_give_a_known_result(self):
        self.assertEqual(statuses(SETUP + '''Let sum be the total of x + 1 for each x in scores where x is more than 1.
In every case, sum is 10.
Let sizes be the set of x * 2 for each x in scores.
In every case, the number of items in sizes is 3.
'''), ["holds", "holds"])

    def test_every_chosen_item_passed_the_condition(self):
        source = SETUP + '''Let chosen be the set of c for each c in customers where c's balance is more than $4.
For each buyer in chosen:
  In every case, the buyer is wealthy.
'''
        self.assertEqual(statuses(source), ["holds"])

    def test_working_out_each_value_can_fail(self):
        self.assertEqual(never_fails("the total of 1 / x for each x in samples"), ["fails"])
        self.assertEqual(never_fails("the list of x for each x in samples where 1 / x is more than 2"), ["fails"])
        self.assertEqual(never_fails("the total of 1 / x for each x in samples where x is more than 0"), ["holds"])
        self.assertEqual(never_fails("the total of x * x for each x in samples"), ["holds"])

    def test_an_item_can_have_a_name_of_several_words(self):
        output = []
        compile_source("""To work out the factor (number) of an amount (number) against a hard wall (number):
  The answer is the amount * the hard wall.
Let walls be a list of 1, 2 and 4.
Say the product of the factor of 2 against the soft wall for each soft wall in walls.
Say the total of the soft wall for each soft wall in walls where the soft wall is more than 1.
""").run(out=output.append)
        self.assertEqual(output, ["64", "6"])


if __name__ == "__main__":
    unittest.main()
