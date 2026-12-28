import unittest

from englishscript import lint

DOGS = ("A dog has an age (number).\nThere is a dog called Rex whose age is 2.\nThere is a dog called Fido whose age is 3.\n"
        "Let the pack be a list of Rex and Fido.\n")
FINDS = 'Let the finds be a list of "cup" and "ring".\nLet the arrivals be an empty list of text.\nLet n be 0.\n'
SEATS = ("A seat has a row (number).\nA seat can be taken.\nThere is a seat called Front whose row is 1.\n"
         "To book a seat:\n  Now the seat is taken.\nTo double a n (number), giving (number):\n  The answer is n * 2.\n")
QUESTION = ("Let the tally be 0.\nIt is undecided whether:\n  weekends count.\nUntil decided:\n  Say \"Ask.\"\n")
GUESS = "Imagine guess (number):\n  The answer is 5.\nLet the total be 0.\n"
SESSIONS = ('The sessions give 1 to 3 sessions in order for a program (text):\n  Each entry reads "{course} at level {level}".\n'
            '  For "Design":\n    "Sketching" at level 1.\n    %s\n')
STEPS = "A phase is one of draft or done.\nThe steps give a fee (number) and a note (text) for each phase (phase):\n%s"
RANKS = "A place is a whole number from %s.\nThe prizes give a sum (number) for each row (place):\n%s"
FORECAST = ("Imagine a choice over 90 days:\n  Spend $1 today.\n  Within 90 days, each return contributes $50.\n"
            "  Consider these outcomes:\n    40%% %s.\n    60%% have neither.\n  Call the forecast x.\n")
VISITS = "A customer has a nickname (text) and a visit count (number).\n"
FEE = ("To work out the discount (number) for a customer:\n  Changing only the customer's nickname %s never change the answer.\n"
       "  The answer is the customer's visit count.")

CASES = (
    ("", 'Let guest-name be "Ada".', 'Let guest_name be "Ada".', '"guest_name"'),
    ("Let n be $7.50.\n", "Say (n rounded to 2 decimal places).", "Say (n rounded to the nearest $0.01).",
     '"rounded to the nearest $0.01"'),
    ("A doctor has a count (number).\n", "A doctor can be free or busy.", "A doctor can be free.", '"A doctor can be free."'),
    ("A doctor has a count (number).\n", "A doctor can be free or busy.", "A stage is one of waiting, serving or finished.",
     '"A stage is one of waiting, serving or finished."'),
    ("A result is one of win or loss.\n", 'To record a result:\n  Say "x".', 'To record a chosen result (result):\n  Say "x".',
     '"a chosen result (result)"'),
    ("A player has a rank (number).\n", 'To pair a player with another player:\n  Say "x".',
     'To pair a player with a rival (player):\n  Say "x".', '"a rival (player)"'),
    ("To work out the sparing (yes or no):\n  The answer is whether 1 is 1.\n", "Say whether the sparing.",
     "Say whether the sparing is yes.", '"the sparing is yes"'),
    ("To greet a person (text), giving (text):\n  The answer is the person.\n", 'Let x be greet "Ann".',
     'Greet "Ann" and let x be the result.', 'Greet "Ann" and let x be the result.'),
    ("A tool has a price (number).\nThere is a tool called Saw whose price is 1.\n", "Say the sum of the price of all tools.",
     "Say the total price of all tools.", '"the total price of ..."'),
    ("A doctor has a count (number).\nA doctor can be free.\n", "There is a doctor called Osei whose count is 0 and who is free.",
     "There is a free doctor called Osei whose count is 0.", '"There is a free doctor called ..."'),
    ("", "To work out the fee (number) for an amount (number):\n  This verb works even when the amount is less than 0.\n"
         "  The answer is the amount.",
     "To work out the fee (number) for an amount (number):\n  This value works even when the amount is less than 0.\n"
     "  The answer is the amount.", '"This value works even when ..."'),
    (DOGS, "Add each of Rex to the pack.", "Add Rex to the pack.", "Add Rex to the pack."),
    (FINDS, "Add the finds to the arrivals.", "Add each of the finds to the arrivals.", "Add each of the finds to the arrivals."),
    (FINDS + "Let the sums be a list of 1 and 2.\n", "Add each of the sums to n.", "Add the total of the sums to n.",
     "Add the total of the sums to n."),
    (FINDS, "Add each of the finds to n.", "Let the kept be an empty list of text.\nAdd each of the finds to the kept.",
     "Let the kept be an empty list of text."),
    (DOGS, "Say the number of dogs whose age is 2 or whose age is 3.",
     "Say the number of dogs where the dog's age is 2 or the dog's age is 3.", '"where the dog\'s age is 2 or the dog\'s age is 3"'),
    ("", "Say the number of items in a list of 1 and 2.", "Let the scores be a list of 3, 8 and 5.\nSay the number of items in the scores.",
     '"Let the scores be a list of 3, 8 and 5."'),
    (SEATS, "Let jobs be an empty list of verb.", "Let jobs be an empty list of verbs taking (number).", '"verbs taking (number)"'),
    (SEATS, 'The moves are cost and action (verb taking (seat)), in that order:\n  "a" has 1 and 5.',
     'The moves are cost and action (verb taking (seat)), in that order:\n  "a" has 1 and the verb book.', '"the verb book"'),
    ("Let n be 1.\n", "Say whether n is one of 1, 1.", "Say whether n is one of 1.", '"1" is listed twice.'),
    ("A height amount is a whole number of metres.\n", "A distance amount is a whole number of metres.",
     "A distance amount is a whole number of steps.", 'Use "height amount" here too, or name another unit.'),
    (GUESS, "Set the total to guess.",
     "Adapt guess to reality and let the amount be the result where:\n  the amount is at most 100.\nSet the total to the amount.",
     '"Adapt guess to reality and let the amount be the result where:"'),
    ("", SESSIONS % '"Typing" on level 2.', SESSIONS % '"Typing" at level 2.', '"{course} at level {level}"'),
    ("", SESSIONS % '"Typing" at level "two".', SESSIONS % '"Typing" at level 2.', "The level is a text here and a number in a row above."),
    ("", SESSIONS % '"Typing" at level 2.\n  For "Design":\n    "Drawing" at level 1.', SESSIONS % '"Typing" at level 2.',
     '"Design" is listed twice.'),
    ("", STEPS % '  draft gives 1 and "x".\n', STEPS % '  draft gives 1 and "x".\n  done gives 2 and "y".\n', "Add: done gives <fee> and <note>."),
    ("", STEPS % '  draft gives 1.\n  done gives 2 and "y".\n', STEPS % '  draft gives 1 and "x".\n  done gives 2 and "y".\n',
     "This row gives 1 value, and the heading names 2: fee and note."),
    ("", STEPS % '  draft gives 1 and "x".\n  late gives 2 and "y".\n', STEPS % '  draft gives 1 and "x".\n  done gives 2 and "y".\n',
     "A phase is one of these: draft, done."),
    ("", RANKS % ("1 through 2", "  1 gives 5.\n"), RANKS % ("1 through 2", "  1 gives 5.\n  2 gives 3.\n"), "Add: 2 gives <sum>."),
    ("", (RANKS % ("1 through 2", "  1 gives 5.\n  2 gives 3.\n")) + "The prizes are also indexed by cost.",
     (RANKS % ("1 through 2", "  1 gives 5.\n  2 gives 3.\n")) + "The prizes are also indexed by sum.", "The columns are: sum."),
    (QUESTION, "If not weekends count:\n  Say 1.", "If weekends count:\n  Say 2.\nOtherwise:\n  Say 1.", '"Otherwise:"'),
    ("", FORECAST % "have a discount", FORECAST % "have a return", "Events here: return."),
    ("", FORECAST % "have a discount", FORECAST % "have a return", '"discount" isn\'t an event of this forecast.'),
    ("", 'Read the file "a.txt" and let x be the result.', 'Let the response be the text of the file "a.txt".',
     'Let the response be the text of the file "a.txt".'),
    ('An applicant has a nickname (text).\nA loan has a status (text).\nThere is an applicant called Alice whose nickname is "Al".\n'
     'There is a loan called Home whose status is "new".\n',
     "A loan's status must never depend on the applicant's nickname.",
     "A loan's status may never depend on the applicant's nickname.", '"may never depend on"'),
    (VISITS, FEE % "must", FEE % "may", '"may never change"'),
    ("Use structured English.\nA customer has:\n  An email (text).\n", "  There is a customer called Ada.",
     'There is a customer called Ada whose email is "a".', "Start it at the left edge."),
)


def errors(source):
    return [problem for problem in lint(source) if problem.kind == "error"]


class ShownSentences(unittest.TestCase):
    def test_what_a_refusal_shows_works_when_put_in_place(self):
        for before, wrong, right, shown in CASES:
            with self.subTest(wrong=wrong.split("\n")[-1]):
                found = errors(before + wrong + "\n")
                self.assertTrue(found, "accepted")
                said = " ".join(f"{problem.message} {problem.hint or ''}" for problem in found)
                self.assertIn(shown, said)
                self.assertEqual([problem.message for problem in errors(before + right + "\n")], [])


if __name__ == "__main__":
    unittest.main()
