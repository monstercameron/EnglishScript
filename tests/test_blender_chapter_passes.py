import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript._decision_view import render_decision


SECRET = '''A user has a private pin (number).
There is a user called Ada whose pin is 42.
Let stash be 0.
A door has a height (number).
There is a door called Gate whose height is 1.
To work out the outer clue (number) for a n (number):
  If the n is at most 0:
    The answer is 1.
  The answer is the hidden clue for (the n - 1).
To work out the hidden clue (number) for a n (number):
  If the n is at most 0:
    The answer is stash.
  The answer is the outer clue for (the n - 1).
To load:
  Set stash to Ada's pin.
'''

OPEN = '''To open a size (number):
  Set Gate's height to the size.
'''

OFFER = '''Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Gate to:
  Open a size.
'''

GUESS = '''A customer has a tier (text).
No model's opinion alone may establish customer's tier.
There is a customer called Alice whose tier is "basic".
Let guess be "no".
To work out the hidden view (text):
  The answer is the deeper view.
To work out the deeper view (text):
  The answer is guess.
To consult:
  Ask the model "Choose?" and let r (text) be the reply.
  Set guess to r.
'''


class ChapterCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name

    def write(self, name, text):
        Path(self.folder, f"{name}.english").write_text(text, encoding="utf-8")

    def compile(self, source):
        return compile_source(source, folder=self.folder, name=str(Path(self.folder, "main.english")))

    def run_program(self, source):
        output = []
        self.compile(source).run(output.append)
        return output


class PrivateChapterValuesAreCheckedTests(ChapterCase):
    def refused(self, shared, chapter, source, key):
        for head in ("", f"This chapter shares only {shared}.\n"):
            with self.subTest(head=head):
                self.write("vault", head + chapter)
                with self.assertRaises(EnglishError) as caught:
                    self.compile("Use the vault chapter.\n" + source)
                self.assertEqual(caught.exception.key, key)

    def test_a_private_value_copied_from_a_hidden_worked_out_value(self):
        self.refused("load, copy, seen", SECRET + '''Let seen be 0.
To copy:
  Set seen to the outer clue for 3.
''', '''Load.
Copy.
Ask the model "Q {seen}" and let r (text) be the reply.
''', "privacy")

    def test_a_tool_whose_spending_uses_a_hidden_worked_out_value(self):
        self.refused("open, gate", SECRET + '''To open a size (number):
  This verb spends $1 * the outer clue for 3.
  Set Gate's height to the size.
''', OFFER, "privacy")

    def test_a_tool_whose_assumption_uses_a_hidden_worked_out_value(self):
        self.refused("open, gate", SECRET + OPEN
                     + "An assumption called calm is that the outer clue for 3 is at most 100.\n", OFFER, "privacy")

    def test_a_tool_whose_permission_uses_a_hidden_worked_out_value(self):
        self.refused("open, gate, boss", SECRET + '''A person has a rank (number).
There is a person called Boss whose rank is 1.
''' + OPEN + "A person may open a size when the outer clue for 3 is 1.\n",
                     '''Acting as Boss:
  Ask the model "Q" and let r (text) be the reply, allowing up to 1 call allowing changes under Gate to:
    Open a size.
''', "privacy")

    def test_an_opinion_seen_through_a_hidden_worked_out_value(self):
        for crown in ("To crown:\n  Set Alice's tier to the hidden view.\n",
                      '''To crown:
  If the hidden view is "yes":
    Bless.
To bless:
  Set Alice's tier to "gold".
'''):
            self.refused("consult, crown", GUESS + crown, "Consult.\nCrown.\n", "evidence")

    def test_a_decision_page_counts_limits_in_private_verbs(self):
        self.write("tax", '''This chapter shares only order, check.
An order has a total (number).
To audit an order:
  If the order's total is more than 200:
    Say "audit".
To check an order:
  Audit the order.
''')
        page = render_decision(self.compile('''Use the tax chapter.
To approve an order:
  If the order's total is more than 200:
    Say "stop".
'''), "approve")
        self.assertIn("1 more in sentences that this entry can't see.", page)


CALC = '''This chapter shares only double, rate, produce numbers.
To double a n (number), giving (number):
  The answer is n * {0}.
To work out the rate (number) for a n (number):
  The answer is n * {0}.
To produce numbers, giving each (number):
  Give the next value {0}.
'''

REPLACE = 'Replace the calc chapter with "calc_v2.english".\n'


class UpgradedChapterTests(ChapterCase):
    def setUp(self):
        super().setUp()
        self.write("calc", CALC.format(2))
        self.write("calc_v2", CALC.format(20))

    def test_a_verb_value_made_before_the_upgrade_uses_it(self):
        self.assertEqual(self.run_program('''Use the calc chapter.
Let job be the verb double.
Perform job with 1 and let before be the result.
''' + REPLACE + '''Perform job with 1 and let later be the result.
Say "{before} {later}".
'''), ["2 20"])

    def test_a_verb_given_to_a_role_uses_the_upgrade(self):
        self.assertEqual(self.run_program('''Use the calc chapter.
To relay a job (verb taking (number), giving (number)) on a n (number):
  Perform the job with the n and let found be the result.
  Say found.
''' + REPLACE + "Relay (the verb double) on 1.\n"), ["20"])

    def test_a_worked_out_value_passed_as_a_verb_uses_the_upgrade(self):
        self.assertEqual(self.run_program("Use the calc chapter.\nLet job be the worked-out value rate.\n" + REPLACE
                                          + "Let later be the result of job with 1.\nSay later.\n"), ["20"])

    def test_a_pull_stream_uses_the_upgrade(self):
        self.assertEqual(self.run_program("Use the calc chapter.\n" + REPLACE
                                          + "For each item in produce numbers:\n  Say item.\n"), ["20"])

    def test_a_model_calling_a_tool_uses_the_upgrade(self):
        results = []

        def model(question, state, shape, complaint=None):
            if not shape["tool_history"]:
                return {"tool_call": {"name": "work out the rate", "args": {"n": 1}}}
            results.extend(call["result"] for call in shape["tool_history"])
            return "done"

        self.compile("Use the calc chapter.\n" + REPLACE + '''Ask the model "Q" and let r (text) be the reply, allowing up to 1 call to:
  Work out the rate for a n.
''').run(out=lambda _: None, model=model)
        self.assertEqual(results, ["20"])

    def test_an_upgrade_may_rename_a_role(self):
        self.write("calc_v2", CALC.format(20).replace("a n (number), giving", "an amount (number), giving")
                   .replace("The answer is n * 20", "The answer is amount * 20", 1))
        self.assertEqual(self.run_program("Use the calc chapter.\n" + REPLACE
                                          + "Double 1 and let later be the result.\nSay later.\n"), ["20"])

    def test_an_upgrade_cannot_add_effects_to_a_verb_passed_as_pure(self):
        self.write("calc_v2", CALC.format(20).replace("giving (number):\n", 'giving (number):\n  Say "outside".\n', 1))
        with self.assertRaises(EnglishError) as caught:
            self.run_program("""Use the calc chapter.
To relay a job (pure verb taking (number), giving (number)) on a n (number):
  Perform the job with the n and let found be the result.
  Say found.
Let job be the verb double.
""" + REPLACE + "Relay job on 1.\n")
        self.assertIn('"double" now talks to the user', caught.exception.message)
        self.assertIn('"Relay job on 1."', caught.exception.message)

    def test_a_verb_value_no_one_needs_to_be_pure_may_gain_effects(self):
        self.write("calc_v2", CALC.format(20).replace("giving (number):\n", 'giving (number):\n  Say "outside".\n', 1))
        self.assertEqual(self.run_program("Use the calc chapter.\nLet job be the verb double.\n" + REPLACE
                                          + "Perform job with 1 and let later be the result.\nSay later.\n"),
                         ["outside", "20"])

    def test_an_upgrade_under_another_name_must_keep_worked_out_values(self):
        self.write("calc_v2", '''This chapter shares only double.
To double a n (number), giving (number):
  The answer is n * 20.
''')
        with self.assertRaises(EnglishError) as caught:
            self.run_program("Use the calc chapter as Calc.\n" + REPLACE)
        self.assertIn("no longer shares", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
