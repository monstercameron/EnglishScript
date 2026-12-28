import unittest

from englishscript import EnglishError, compile_source


HEAD = '''EnglishScript 1.41.
An account has a balance (USD).
There is an account called Alice whose balance is $100.
'''
SEVEN = '''Imagine ideal (number):
  The answer is 7.
'''
PRICE = '''Imagine ideal (USD):
  The answer is $42.
'''
HISTORY = '''Use structured English.
A worker has a historical pay (money).
There is a worker called Bob whose pay is $0.
'''


def run(source):
    out = []
    compile_source(source).run(out.append)
    return out


class Refusals(unittest.TestCase):
    def refused(self, body, head=HEAD):
        with self.assertRaises(EnglishError) as caught:
            compile_source(head + body)
        self.assertIn("imagined", caught.exception.message.lower())

    def test_a_verb_used_as_a_value(self):
        self.refused(SEVEN + '''To double a n (number), giving (number):
  The answer is n * 2.
Let action be the verb double.
Perform action with ideal and let doubled be the result.
Set Alice's balance to doubled * $1.
''')

    def test_a_worked_out_value_used_as_a_value(self):
        self.refused(SEVEN + '''To work out the copy (number) of an n (number):
  The answer is n.
Let f be the worked-out value copy.
Perform f with ideal and let got be the result.
Set Alice's balance to got * $1.
''')

    def test_a_verb_value_handed_to_another_verb(self):
        self.refused(SEVEN + '''To adjust a n (number):
  Set Alice's balance to n * $1.
To apply an action (verb taking (number)) with a n (number):
  Perform the action with n.
Let action be the verb adjust.
Apply action with ideal.
''')

    def test_a_given_next_value(self):
        self.refused(SEVEN + '''To produce numbers, giving each (number):
  Give the next value ideal.
For each item in produce numbers:
  Set Alice's balance to item * $1.
''')

    def test_a_given_next_value_from_an_imagined_role(self):
        self.refused(SEVEN + '''To produce numbers from a n (number), giving each (number):
  Give the next value n.
For each item in produce numbers from ideal:
  Set Alice's balance to item * $1.
''')

    def test_keep(self):
        self.refused(PRICE + "Keep Alice's balance as ideal.\n")

    def test_keep_each(self):
        self.refused(PRICE + '''A card has a score (USD).
There is a card called Ace whose score is $1.
Keep each card's score as ideal.
''')

    def test_according_to(self):
        self.refused('''A package has a status (text).
A participant has a role (text).
Let parcel be a new package whose status is "pending".
Let customer be a new participant whose role is "c".
Imagine ideal (text):
  The answer is "lost".
According to the customer, the parcel's status is ideal.
''')

    def test_a_historical_property_set_to_an_imagined_value(self):
        self.refused('''Imagine ideal (USD):
  The answer is $42.
Set Bob's pay to ideal, effective on the date "2025-01-01", recorded on the date "2025-01-01".
''', HISTORY)

    def test_a_historical_property_corrected_or_set_for_an_imagined_holder(self):
        self.refused('''Imagine ideal (USD):
  The answer is $42.
Set Bob's pay to $5, effective on the date "2025-01-01", recorded on the date "2025-01-01".
Correct Bob's pay to ideal, effective on the date "2025-01-01", recorded on the date "2025-01-02".
''', HISTORY)
        self.refused('''There is a worker called Ann whose pay is $0.
Imagine ideal (text):
  The answer is "Ann".
For each worker:
  If the worker's name is ideal:
    Set the worker's pay to $7, effective on the date "2025-01-01", recorded on the date "2025-01-01".
''', HISTORY)

    def test_look_days_ahead_for_cash(self):
        self.refused('''Imagine ideal (money):
  The answer is $42.
Look 3 days ahead for cash, giving the outcome (text), the first draw (money, if any), the draws (list of money), the price (money, if any), and the bad day (number, if any):
  Start with ideal.
  Keep at least $20.
  Credit line up to $50 per day, at most $100 in total, costing 5%.
Set Alice's balance to first draw or else $0.
''')

    def test_look_ahead(self):
        self.refused(SEVEN + '''Look 2 steps ahead, giving the first action (text, if any) and the total value (number, if any):
  Score by ideal.
  Option "wait" does nothing.
  Search at most 10 states.
Let points be total value or else 0.
Set Alice's balance to points * $1.
''')

    def test_explain_why(self):
        self.refused(SEVEN + '''To check a n (number), giving (text):
  If n is more than 5:
    The answer is "big" because "Large input.".
  The answer is "small" because "Small input.".
Check ideal and let verdict be the result.
Explain why verdict is "big" and let why be the explanation.
A note has a body (text).
There is a note called Memo whose body is "".
Set Memo's body to why's summary.
''')

    def test_a_worked_out_value_that_reads_an_imagined_one(self):
        self.refused(SEVEN + '''To work out the goal (number):
  The answer is ideal.
Set Alice's balance to the goal * $1.
''')

    def test_worked_out_values_described_after_they_are_used(self):
        self.refused(SEVEN + '''To reset:
  Let x be the middle.
  Set Alice's balance to x * $1.
To work out the middle (number):
  The answer is the goal.
To work out the goal (number):
  The answer is ideal.
Reset.
''')

    def test_a_verb_answer_that_reads_an_imagined_value(self):
        self.refused(SEVEN + '''To fetch a n (number), giving (number):
  The answer is n + ideal.
Fetch 1 and let got be the result.
Set Alice's balance to got * $1.
''')

    def test_an_adjective_that_reads_an_imagined_value(self):
        self.refused(SEVEN + '''An account is rich when its balance is more than ideal * $1.
If Alice is rich:
  Set Alice's balance to $1.
''')

    def test_a_reaction_to_an_adjective_that_reads_an_imagined_value(self):
        self.refused(SEVEN + '''A lamp has a heat (number).
There is a lamp called Glow whose heat is 0.
A lamp is hot when its heat is more than ideal.
Whenever a lamp becomes hot:
  Set Alice's balance to $1.
Set Glow's heat to 9.
''')

    def test_leaving_a_verb_on_an_imagined_condition(self):
        self.refused(SEVEN + '''To adjust:
  If ideal is more than 5:
    Stop.
  Set Alice's balance to $1.
Adjust.
''')

    def test_stopping_a_loop_on_an_imagined_condition_after_a_change(self):
        self.refused(SEVEN + '''Repeat 5 times:
  Add $1 to Alice's balance.
  If ideal is more than 5:
    Stop repeating.
''')

    def test_an_imagined_number_of_rounds(self):
        self.refused(SEVEN + "Repeat ideal times:\n  Add $1 to Alice's balance.\n")

    def test_a_list_that_grew_on_an_imagined_condition(self):
        self.refused(SEVEN + '''Let xs be an empty list of numbers.
If ideal is more than 5:
  Add 1 to xs.
Set Alice's balance to (the number of items in xs) * $1.
''')

    def test_a_new_thing(self):
        self.refused(SEVEN + "Let extra be a new account whose balance is ideal * $1.\n")

    def test_a_file(self):
        self.refused(SEVEN + 'Write "{ideal}" to the file "out.txt".\n')


class Allowed(unittest.TestCase):
    def test_an_imagined_value_may_be_said_and_changes_nothing_after(self):
        source = HEAD + SEVEN + '''Let x be ideal + 1.
Say x.
If ideal is more than 5:
  Say "big".
Set Alice's balance to $5.
Say Alice's balance.
'''
        self.assertEqual(run(source), ["8", "big", "$5"])

    def test_adapting_a_verb_answer_makes_it_real(self):
        source = HEAD + SEVEN + '''To fetch a n (number), giving (number):
  The answer is n + ideal.
Fetch 1 and let got be the result.
Adapt got to reality and let real be the result where:
  real is between 0 and 10.
Set Alice's balance to real * $1.
Say Alice's balance.
'''
        self.assertEqual(run(source), ["$8"])

    def test_a_verb_may_imagine_adapt_and_then_act(self):
        source = HEAD + '''To plan:
  Imagine guess (number):
    The answer is 3.
  Adapt guess to reality and let real be the result where:
    real is between 0 and 10.
  Set Alice's balance to real * $1.
Plan.
Say Alice's balance.
'''
        self.assertEqual(run(source), ["$3"])

    def test_a_verb_that_only_says_an_imagined_value_may_act(self):
        source = HEAD + SEVEN + '''To report:
  Say ideal.
  Set Alice's balance to $5.
Report.
Say Alice's balance.
'''
        self.assertEqual(run(source), ["7", "$5"])

    def test_a_variable_given_a_real_value_again_is_real(self):
        source = HEAD + SEVEN + '''Let n be ideal.
Set n to 2.
Set Alice's balance to n * $1.
Say Alice's balance.
'''
        self.assertEqual(run(source), ["$2"])

    def test_leaving_early_inside_an_imagined_block_stays_there(self):
        source = HEAD + SEVEN + '''Imagine other (number):
  Repeat 3 times:
    If ideal is more than 5:
      Stop repeating.
  The answer is 1.
Set Alice's balance to $5.
Say Alice's balance.
'''
        self.assertEqual(run(source), ["$5"])


if __name__ == "__main__":
    unittest.main()
