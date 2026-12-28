import random
import unittest
from collections import defaultdict

from englishscript import EnglishError, compile_source
from englishscript.linter import lint
from tests.typos import KINDS, Program, judge, mistakes

KNIGHTS = Program("knights", """A knight has a purse (money) and a mood (text).
A knight is rich when its purse is more than $100.
There is a knight called Gawain whose purse is $300 and whose mood is "proud".
There is a knight called Robin whose purse is $20 and whose mood is "merry".
Let the toll (money) be $5.
To charge a payer (knight) for a crossing (number):
  Subtract the toll * the crossing from the payer's purse.
  If the payer's purse is less than $10:
    Say "{the payer} is nearly out."
To work out the share (money) of a sum (money) for a crowd (number):
  If the crowd is 0:
    The answer is $0.
  Otherwise:
    The answer is (the sum / the crowd) rounded to the nearest $1.
For each rich knight:
  Charge the knight for 2.
Charge Robin for 3.
Say the share of $90 for 4.
Say Gawain's purse.
""", ".")

SHOP = Program("shop", """Use structured English.

An order has:
  A total (money).
  A buyer (text).

There is an order called First whose total is $60 and whose buyer is "Ada".
There is an order called Second whose total is $12 and whose buyer is "Bo".
Let the goal be $50.

To decide the note for an order, giving (text):
  If the order's total is at least the goal, answer "thank you".
  The answer is "come again".

Let the guests be a list of "Ada", "Bo" and "Cy".
For each guest in the guests:
  Say "Hello, {the guest}."
For each order:
  Decide the note for the order and let the message be the result.
  Say "{the order's buyer}: {the message}"
Say the total total of all orders divided by 2.
""", ".")

KIND_FLOOR = 80
WHOLE_FLOOR = 95


def spread(items, most):
    return items if len(items) <= most else [items[k * len(items) // most] for k in range(most)]


class TheMessagesOfEverydayMistakes(unittest.TestCase):
    def test_a_fixed_sample_of_slips_is_refused_marked_named_and_mended(self):
        scores = defaultdict(list)
        for program in (KNIGHTS, SHOP):
            compile_source(program.source)
            for name in KINDS:
                for mistake in spread(list(mistakes(name, program, random.Random(name))), 4):
                    verdict = judge(mistake)
                    with self.subTest(kind=name, line=mistake.source.split("\n")[mistake.line - 1]):
                        self.assertNotEqual(verdict.outcome, "changed", "accepted, with another meaning")
                    scores[name].append(verdict.score)
        worst = {name: round(100 * sum(found) / len(found)) for name, found in scores.items()}
        for name, score in worst.items():
            self.assertGreaterEqual(score, KIND_FLOOR, (name, worst))
        every = [score for found in scores.values() for score in found]
        self.assertGreaterEqual(100 * sum(every) / len(every), WHOLE_FLOOR, worst)


class TheCauseIsTold(unittest.TestCase):
    def first(self, source):
        return next(problem for problem in lint(source) if problem.kind == "error")

    def told(self, source, line, message, fix=None):
        problem = self.first(source)
        self.assertEqual(problem.line, line, problem.message)
        self.assertIn(message, problem.message + " " + (problem.hint or ""))
        self.assertEqual(problem.fix["text"] if problem.fix else None, fix)

    def test_a_block_with_a_refused_sentence_is_not_told_it_misses_an_answer(self):
        source = "To work out the size (number) of a thing (number):\n  The anwser is the thing.\nSay the size of 2.\n"
        self.told(source, 2, 'Did you mean "answer"?', "  The answer is the thing.")
        errors = [problem for problem in lint(source) if problem.kind == "error"]
        self.assertEqual(len(errors), 1)

    def test_a_block_that_misses_an_answer_is_still_told(self):
        self.told("To work out the size (number) of a thing (number):\n  Let x be 2.\nSay the size of 2.\n", 1,
                  "Not every path")

    def test_a_misspelt_declaration_is_mended_where_it_is_made(self):
        self.told("Let the amont be 5.\nSay the amount.\nAdd 1 to the amount.\nSay the amount.\n", 1,
                  'Did you mean "amount"?', "Let the amount be 5.")

    def test_a_quote_is_only_mended_where_the_end_is_certain(self):
        self.told('Let x be the words of "a b.\nSay x.\n', 1, "no closing quote")
        self.told('Say "a b"   #> x\nSay "c   #> y\n', 2, "no closing quote")
        self.told('Say "a b\n', 1, "no closing quote", 'Say "a b"')
        self.told('Say hello".\n', 1, "no opening quote")
        self.told('Let n be 1.\nSay {n} is one".\n', 2, "no opening quote")

    def test_brackets_of_other_languages(self):
        self.told("Let x <number> be 3.\nSay x.\n", 1, "round brackets", "Let x (number) be 3.")
        self.told("Let x be [1 + 2] * 3.\nSay x.\n", 1, 'write "(1 + 2)"')
        self.told("Let xs be [1, 2, 3].\nSay xs.\n", 1, '"a list of 1, 2 and 3"')

    def test_tabs_and_spaces_are_mended_to_the_block_they_belong_to(self):
        self.told("If 1 is 1:\n\tSay 1.\nIf 1 is 1:\n    Say 2.\n", 2, "tab", "    Say 1.")
        self.told("Say 1.\n Say 2.\nSay 3.\n", 2, "does not open a block", "Say 2.")
        self.told("If 1 is 1:\n    Say 1.\n   Say 2.\n", 3, "does not line up", "    Say 2.")
        self.told("If 1 is 1:\n  Say 1.\n Say 2.\n", 3, "does not line up")

    def test_the_first_line_of_a_block_is_marked_when_the_others_line_up(self):
        usual = "If 1 is 1:\n  Say 4.\n"
        self.told("If 1 is 1:\n   Say 1.\n  Say 2.\n  Say 3.\n" + usual * 2, 2, "with the sentences after it", "  Say 1.")
        self.told("If 1 is 1:\n   Say 1.\n  Say 2.\n", 3, "with any sentence above it", "   Say 2.")

    def test_the_words_a_sentence_lacks_are_put_in(self):
        self.told("To charge payer (number) for a crossing (number):\n  Say the payer + the crossing.\nCharge 1 for 2.\n", 1,
                  "takes an article", "To charge a payer (number) for a crossing (number):")
        self.told("To work out size (number) of a thing (number):\n  The answer is the thing.\nSay the size of 2.\n", 1,
                  'comes "the"', "To work out the size (number) of a thing (number):")
        self.told("To work out the size (number) of a thing (number):\n  The answer is the thing.\nSay size of 2.\n", 3,
                  'with "the" in front', "Say the size of 2.")

    def test_the_use_is_mended_when_the_declaration_is_right_and_the_other_way_round(self):
        table = ('An effect is one of burn, sleep or flinch.\n'
                 'The battle moves are power and effect (effect), in that order:\n  "Ember" has 40 and burn.\n'
                 'Let the move be the battle move for "Ember".\nIf the move is not nothing:\n  Say the move\'s power.\n')
        self.told(table, 4, 'Did you mean "battle moves"?', 'Let the move be the battle moves for "Ember".')
        page = 'A page has a title (text).\nThere is a page called Side Link whose title is "a".\n'
        source = page + "Say Side Links's title.\n" * 2
        self.told(source, 2, 'Did you mean "Links"?', 'There is a page called Side Links whose title is "a".')
        self.assertEqual(len([problem for problem in lint(source) if problem.kind == "error"]), 1)

    def test_a_comma_for_and_is_mended(self):
        cat = "A cat has an age (number).\nA cat can be grumpy.\nThere is a cat called Tom whose age is 3.\n"
        self.told(cat + "If Tom's age is 3, Tom is grumpy:\n  Say 1.\n", 4, 'write "and"', "If Tom's age is 3 and Tom is grumpy:")
        self.told(cat + "A cat is tardy when its age is 1, it is not grumpy.\nSay the number of tardy cats.\n", 4, 'write "and"',
                  "A cat is tardy when its age is 1 and it is not grumpy.")

    def test_a_condition_with_a_number_and_another_part_is_not_a_unit(self):
        said = []
        compile_source("A cat has an age (number).\nA cat can be grumpy.\nThere is a cat called Tom whose age is 1.\n"
                       "A cat is tardy when its age is 1 and it is not grumpy.\n"
                       "Say the number of tardy cats.\n").run(out=said.append)
        self.assertEqual(said, ["1"])

    def test_a_sentence_indented_with_a_structured_group_is_told_so(self):
        group = "Use structured English.\n\nSay 1.\nA customer has:\n  An email (text).\n  A balance (money).\n"
        for indent in ("  ", "    "):
            for entry in ("Say 1.", 'There is a customer called Ada whose email is "a".', "A customer can be late."):
                self.told(group + indent + entry + "\nSay 2.\n", 7, "indented with what a customer has", entry)

    def test_a_longer_verb_is_named_only_when_a_word_follows(self):
        taught = "To pick up:\n  Say 1.\n"
        self.told(taught + "Pick.\n", 3, 'I don\'t know the verb "Pick"')
        self.told(taught + "Pick 3.\n", 3, 'I don\'t know the verb "Pick"')
        self.told(taught + "Pick upp.\n", 3, 'The verb is "Pick up".', "Pick up.")

    def test_a_missing_period_does_not_swallow_the_next_sentence_of_structured_english(self):
        source = "Use structured English.\n\nLet x be 1\nLet y be 2.\nSay x + y.\n"
        self.told(source, 3, "no period", "Let x be 1.")

    def test_a_grouped_property_is_marked_on_its_own_line(self):
        source = "Use structured English.\n\nA customer has:\n  An email (text).\n  A balance <money>.\nThere is a customer called Ada.\n"
        self.told(source, 5, "round brackets", "  A balance (money).")

    def test_an_answer_that_ends_with_its_quote_reads_the_same_as_one_with_a_period(self):
        source = ('Use structured English.\n\nTo decide the note for a count (number), giving (text):\n'
                  '  If the count is 0, answer "none"%s\n  The answer is "some".\n'
                  'Decide the note for 0 and let the first be the result.\nSay the first.\n')
        for end in (".", ""):
            said = []
            compile_source(source % end).run(out=said.append)
            self.assertEqual(said, ["none"])

    def test_the_program_that_has_a_slip_is_still_refused(self):
        for source in ("Say thhe answer.\n", "Let x be 5.\nSay x divided to 2.\n"):
            with self.assertRaises(EnglishError):
                compile_source(source)


if __name__ == "__main__":
    unittest.main()
