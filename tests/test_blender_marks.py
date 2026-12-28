import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_file, compile_source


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


FEES = '''A fee engine must know how to:
  work out the fee (money) for an amount (money).
  quote an amount (money), giving (number).
'''
CHAPTER = '''This chapter shares only quote and fee.
Imagine ideal (number):
  The answer is 7.
To work out the fee (money) for an amount (money):
  The answer is ideal * $1.
To quote an amount (money), giving (number):
  The answer is ideal.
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


class Providers(unittest.TestCase):
    def refused_with_chapter(self, body):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "flat.english").write_text(CHAPTER)
            main = Path(folder, "main.english")
            main.write_text("EnglishScript 1.41.\nUse the flat chapter as Flat.\n" + FEES + "Flat is a fee engine.\n"
                            + HEAD.split("\n", 1)[1] + body)
            with self.assertRaises(EnglishError) as caught:
                compile_file(str(main))
            self.assertIn("imagined", caught.exception.message.lower())

    def test_a_chapter_verb_supplied_through_using(self):
        self.refused_with_chapter('''Using Flat as the fee engine:
  Quote $1 and let got be the result.
  Set Alice's balance to got * $1.
''')

    def test_a_chapter_value_and_a_contract_role(self):
        self.refused_with_chapter("Set Alice's balance to Flat's fee for $1.\n")
        self.refused_with_chapter('''To apply an engine (fee engine):
  In the engine, quote $1 and let got be the result.
  Set Alice's balance to got * $1.
Apply Flat.
''')

    def test_a_provider_that_only_says_an_imagined_value_may_be_used_to_act(self):
        source = HEAD + SEVEN + '''A clerk must know how to:
  note an amount (money).
Ink is a clerk:
  To note an amount (money):
    Say ideal.
Using Ink as the clerk:
  Note $1.
Set Alice's balance to $5.
Say Alice's balance.
'''
        self.assertEqual(run(source), ["7", "$5"])

    def test_a_provider_that_writes_what_it_is_given(self):
        with self.assertRaises(EnglishError):
            compile_source(HEAD + SEVEN + '''A clerk must know how to:
  adjust an amount (number).
Ink is a clerk:
  To adjust an amount (number):
    Set Alice's balance to the amount * $1.
In Ink, adjust ideal.
''')


OPINION = '''EnglishScript 1.41.
A clerk must know how to:
  record a note (text).
  pick a tier (text), giving (text).
A customer has a tier (text).
No model's opinion alone may establish customer's tier.
There is a customer called Alice whose tier is "basic".
Ask the model "Choose?" and let guess (text) be the reply.
'''
STORE = '''Ink is a clerk:
  To record a note (text):
    Set Alice's tier to the note.
  To pick a tier (text), giving (text):
    Ask the model "Choose?" and let thought (text) be the reply.
    The answer is thought.
'''
APPLY = '''To apply a helper (clerk):
  In the helper, pick "a" and let got be the result.
  Set Alice's tier to got.
'''


class Opinions(unittest.TestCase):
    def refused(self, body):
        with self.assertRaises(EnglishError) as caught:
            compile_source(OPINION + body)
        self.assertIn("opinion", caught.exception.message)

    def test_a_provider_defined_after_the_call_that_reaches_it(self):
        self.refused(APPLY + STORE + "Apply Ink.\n")
        self.refused('''To apply a helper (clerk):
  In the helper, record guess.
''' + STORE + "Apply Ink.\n")
        self.refused(APPLY.replace("  Set Alice's tier to got.\n", "  In the helper, record got.\n") + STORE + "Apply Ink.\n")

    def test_every_way_of_reaching_a_provider(self):
        self.refused(STORE + APPLY + "Apply Ink.\n")
        self.refused(STORE + '''Using Ink as the clerk:
  Pick "a" and let got be the result.
  Set Alice's tier to got.
''')

    def test_a_provider_supplied_by_a_chapter(self):
        chapter = '''This chapter shares only pick.
Ask the model "Choose?" and let thought (text) be the reply.
To pick a tier (text), giving (text):
  The answer is thought.
'''
        contract = 'A clerk must know how to:\n  pick a tier (text), giving (text).\nPick is a clerk.\n'
        for use in ('Using Pick as the clerk:\n  Pick "a" and let got be the result.\n  Set Alice\'s tier to got.\n',
                    APPLY + "Apply Pick.\n"):
            with tempfile.TemporaryDirectory() as folder:
                Path(folder, "pick.english").write_text(chapter)
                main = Path(folder, "main.english")
                main.write_text('EnglishScript 1.41.\nUse the pick chapter as Pick.\n' + contract
                                + 'A customer has a tier (text).\nNo model\'s opinion alone may establish customer\'s tier.\n'
                                + 'There is a customer called Alice whose tier is "basic".\n' + use)
                with self.assertRaises(EnglishError) as caught:
                    compile_file(str(main))
                self.assertIn("opinion", caught.exception.message)

    def test_an_answer_that_is_not_the_opinion_may_be_stored(self):
        source = OPINION + '''To settle a note (text), giving (text):
  The answer is "gold".
To work out the flat (text) of a note (text):
  The answer is "silver".
Settle guess and let got be the result.
Set Alice's tier to got.
Say Alice's tier.
Set Alice's tier to the flat of guess.
Say Alice's tier.
'''
        out = []
        compile_source(source).run(out.append, model=lambda prompt, *rest: "x")
        self.assertEqual(out, ["gold", "silver"])


NOTICES = '''EnglishScript 1.41.
A notice has a wording (text).
A warning is a kind of notice.
A letter is a kind of notice.
An applicant has a tier (text).
A loan has a note (text).
There is an applicant called Alice whose tier is "t".
There is a loan called Home whose note is "".
There is a warning called Red whose wording is "".
There is a letter called Post whose wording is "".
Ask the model "Choose?" and let guess (text) be the reply.
'''
ON_THE_NOTE = "No model's opinion alone may establish a loan's note.\n"
ON_NOTICES = "No model's opinion alone may establish a notice's wording.\n"
ON_WARNINGS = "No model's opinion alone may establish a warning's wording.\n"


class OpinionsThroughAnotherName(unittest.TestCase):
    def refused(self, rule, body):
        with self.assertRaises(EnglishError) as caught:
            compile_source(NOTICES + rule + body)
        self.assertIn("opinion", caught.exception.message)

    def test_a_narrower_kind_written_and_a_wider_one_read(self):
        self.refused(ON_THE_NOTE, '''Set Red's wording to guess.
For each notice:
  Set Home's note to the notice's wording.
''')

    def test_a_wider_kind_written_and_a_narrower_one_read(self):
        self.refused(ON_THE_NOTE, '''For each notice:
  Set the notice's wording to guess.
Set Home's note to Red's wording.
''')

    def test_a_rule_on_a_wider_kind_covers_a_narrower_thing(self):
        self.refused(ON_NOTICES, "Set Alice's tier to guess.\nSet Red's wording to Alice's tier.\n")

    def test_a_rule_on_a_narrower_kind_covers_a_write_that_names_no_thing(self):
        self.refused(ON_WARNINGS, "For each notice:\n  Set the notice's wording to guess.\n")
        self.refused(ON_WARNINGS, '''Set Alice's tier to guess.
For each notice:
  Set the notice's wording to Alice's tier.
''')

    def test_which_things_there_are_may_be_an_opinion(self):
        made = 'If guess is "a":\n  Let fresh be a new letter whose wording is "".\n'
        stored = 'Set Home\'s note to "{the number of letters}".\n'
        self.refused(ON_THE_NOTE, made + stored)
        self.refused(ON_THE_NOTE, 'If guess is "a":\n  Remove Post.\n' + stored)
        self.refused(ON_THE_NOTE, made + 'For each letter:\n  Set Home\'s note to "seen".\n')
        self.refused(ON_THE_NOTE, 'To post for a word (text):\n  If the word is "a":\n'
                                  '    Let fresh be a new letter whose wording is "".\nPost for guess.\n' + stored)

    def test_things_made_without_an_opinion_may_be_counted(self):
        compile_source(NOTICES + ON_THE_NOTE + 'Let fresh be a new letter whose wording is "".\n'
                       'Set Home\'s note to "{the number of letters}".\nIf guess is "a":\n  Say "a".\n')

    def test_a_rule_on_one_kind_leaves_another_kind_alone(self):
        compile_source(NOTICES + ON_WARNINGS + "Set Post's wording to guess.\n")

    def test_a_verb_passed_in_takes_what_it_is_given(self):
        self.refused(ON_THE_NOTE, '''To mark an applicant with a word (text):
  Set the applicant's tier to the word.
To run a job (verb taking (applicant), (text)) on a word (text):
  Perform the job with Alice and the word.
Run the verb mark on guess.
Set Home's note to Alice's tier.
''')

    def test_a_relation_answers_from_what_its_body_reads(self):
        self.refused(ON_THE_NOTE, '''A seeker (applicant) suits a deal (loan) when:
  the seeker's tier is "a".
Set Alice's tier to guess.
If Alice suits Home:
  Set Home's note to "yes".
''')


def passed_along(count, source):
    """A loop that moves a value one variable nearer each round, and stores the far end."""
    names = [f"k{i}" for i in range(1, count + 1)]
    lines = [f'Let {name} be "".' for name in names] + ["Repeat 40 times:", "  Set Home's note to k1."]
    lines += [f"  Set {near} to {far}." for near, far in zip(names, names[1:])] + [f"  Set {names[-1]} to {source}."]
    return "To go along:\n" + "".join(f"  {line}\n" for line in lines) + "Go along.\n"


class LongChainsInLoops(unittest.TestCase):
    def refused(self, source, word):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn(word, caught.exception.message)

    def test_an_opinion_passed_along_many_variables(self):
        self.refused(NOTICES + ON_THE_NOTE + passed_along(30, "guess"), "opinion")

    def test_a_dependence_passed_along_many_variables(self):
        rule = "A loan's note may never depend on the applicant's tier.\n"
        self.refused(NOTICES + rule + passed_along(30, "Alice's tier"), "depend")

    def test_private_data_passed_along_many_variables(self):
        head = NOTICES.replace("A loan has a note (text).", "A loan has a note (text).\nA vault has a private code (text).")
        vault = 'There is a vault called Safe whose code is "s".\n'
        self.refused(head + vault + passed_along(30, "Safe's code"), "private")


class ShippedLoopsSettle(unittest.TestCase):
    def test_no_loop_in_an_app_or_example_reaches_the_limit(self):
        root = Path(__file__).resolve().parents[1]
        paths = sorted([*root.glob("apps/**/*.english"), *root.glob("examples/**/*.english")])
        self.assertIn(root / "apps/support/desk.english", paths)
        unsettled = []
        for path in paths:
            try:
                compile_file(str(path))
            except EnglishError as error:
                if "hands values on through more names" in error.message:
                    unsettled.append(str(path.relative_to(root)))
        self.assertEqual(unsettled, [])


class BeforeLeavingSettles(unittest.TestCase):
    def said(self, source):
        out = []
        compile_source(source).run(out=out.append)
        return out

    def test_a_local_number_changed_before_leaving_in_a_loop(self):
        source = '''To count:
  Let total be 0.
  Repeat 3 times:
    Before leaving:
      Add 1 to total.
    Say "round".
  Say total.
Count.
'''
        self.assertEqual(self.said(source), ["round", "round", "round", "3"])

    def test_the_same_in_a_try_in_a_loop(self):
        source = '''To count:
  Let total be 0.
  Repeat 3 times:
    Try:
      Before leaving:
        Add 1 to total.
      Say "round".
    If that fails:
      Say "failed".
  Say total.
Count.
'''
        self.assertEqual(self.said(source), ["round", "round", "round", "3"])


class PlainSetsCannotFail(unittest.TestCase):
    def going(self, body):
        return HEAD + SEVEN + "To go along:\n" + body + "Go along.\nSay Alice's balance.\n"

    def test_putting_an_imagined_value_in_a_local_name_stops_nothing(self):
        source = self.going('''  Let z be 0.
  Repeat 2 times:
    Set Alice's balance to $5.
    Set z to ideal.
  Set Alice's balance to $6.
''')
        self.assertEqual(run(source), ["$6"])

    def test_a_value_that_can_fail_still_stops_what_follows(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(self.going('''  Let z be 0.
  Set z to 1 / ideal.
  Set Alice's balance to $5.
'''))
        self.assertIn("imagined", caught.exception.message)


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
