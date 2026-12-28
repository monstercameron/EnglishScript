"""Verbs kept in lists, maps and properties: every use is judged by each verb the place may hold."""

import unittest

from englishscript import EnglishError, compile_source, prove_source


WORLD = '''A seat has a row (number).
A seat can be taken.
There is a seat called Front whose row is 1.
To book a seat:
  Now the seat is taken.
To shout a seat:
  Say "shout".
To rest a seat:
  Wait 0.01 seconds.
To double a n (number), giving (number):
  The answer is n * 2.
To triple a n (number), giving (number):
  The answer is n * 3.
'''
NUMBERS = "Let jobs be a list of the verb double and the verb triple.\n"
DESK = '''A desk has a job (verb taking (seat)).
There is a desk called D whose job is the verb book.
'''
CHECK = "Say whether (Front is taken).\n"
TOGETHER = "Together as one change:\n"
USE = "Perform the job with 4 and let r be the result.\n  Say r.\n"


def run(source):
    output = []
    compile_source(WORLD + source).run(out=output.append, testing=True)
    return output


class HeldVerbCase(unittest.TestCase):
    def refused(self, source, words):
        with self.assertRaises(EnglishError) as caught:
            run(source)
        self.assertIn(words, caught.exception.message)


class PlacesTests(HeldVerbCase):
    def test_a_list(self):
        self.assertEqual(run(NUMBERS + "For each job in jobs:\n  " + USE), ["8", "12"])

    def test_a_list_that_starts_empty(self):
        self.assertEqual(run("Let jobs be an empty list of verbs taking (seat).\nAdd the verb book to jobs.\n"
                             "For each job in jobs:\n  Perform the job with Front.\n" + CHECK), ["yes"])

    def test_items_are_replaced_removed_and_found(self):
        self.assertEqual(run(NUMBERS + "Set item 1 of jobs to the verb triple.\nPerform the first of jobs with 4 and "
                             "let r be the result.\nSay r.\n"), ["12"])
        self.assertEqual(run(NUMBERS + "Remove the verb double from jobs.\nFor each job in jobs:\n  " + USE), ["12"])
        self.assertEqual(run(NUMBERS + 'If the verb double is in jobs:\n  Say "in".\n'), ["in"])

    def test_the_same_verb_is_equal_and_another_is_not(self):
        self.assertEqual(run("Let job be the verb double.\nSay whether (job is the verb double).\n"
                             "Say whether (job is the verb triple).\n"), ["yes", "no"])

    def test_a_property_and_a_list_property(self):
        self.assertEqual(run(DESK + "Perform D's job with Front.\n" + CHECK), ["yes"])
        self.assertEqual(run('''A desk has a queue (list of verbs taking (seat)).
There is a desk called D whose queue is a list of the verb book.
Add the verb shout to D's queue.
For each job in D's queue:
  Perform the job with Front.
''' + CHECK), ["shout", "yes"])

    def test_a_map(self):
        self.assertEqual(run('''Let jobs be an empty map from text to verb taking (number), giving (number).
Set the entry for "b" in jobs to the verb double.
Let j be the entry for "b" in jobs.
If j is not nothing:
  Perform j with 4 and let r be the result.
  Say r.
'''), ["8"])

    def test_a_role(self):
        self.assertEqual(run('''To run a queue (list of verbs taking (seat)) on a seat:
  For each job in the queue:
    Perform the job with the seat.
Let work be a list of the verb book.
Together as one change:
  Run work on Front.
''' + CHECK), ["yes"])

    def test_a_filtered_list(self):
        self.assertEqual(run(NUMBERS + "Let some be jobs where (the result of it with 1) is 2.\nFor each job in some:\n  "
                             + USE), ["8"])

    def test_verbs_used_in_different_ways_do_not_share_a_list(self):
        self.refused("Let jobs be a list of the verb double and the verb book.\n", "all of one kind")

    def test_the_message_for_a_list_type_has_one_article(self):
        self.refused("Let jobs be an empty list of verb.\n", 'I don\'t know what an empty list of "verb" is.')


class FactTableTests(HeldVerbCase):
    MOVES = '''The moves are cost and action (verb taking (seat)), in that order:
  "a" has 1 and the verb book.
  "b" has 2 and the verb {}.
Let m be the moves for "a".
If m is not nothing:
'''

    def test_a_column_of_verbs(self):
        self.assertEqual(run(self.MOVES.format("shout") + "  Perform m's action with Front.\n" + CHECK), ["yes"])

    def test_a_column_is_judged_by_every_row(self):
        use = "  Together as one change:\n    Perform m's action with Front.\n"
        self.assertEqual(run(self.MOVES.format("book") + use + CHECK), ["yes"])
        self.refused(self.MOVES.format("shout") + use, "talks to the user")

    def test_a_column_of_pure_verbs(self):
        self.assertEqual(run('''To work out the half (number) of a n (number):
  The answer is n / 2.
The sums are way (pure verb taking (number), giving (number)) and cost, in that order:
  "a" has the verb double and 1.
  "b" has the worked-out value half and 1.
Let m be the sums for "b".
If m is not nothing:
  Say the result of m's way with 8.
'''), ["4"])

    def test_a_table_with_typed_keys(self):
        self.assertEqual(run('''The steps give an action (verb taking (seat)) for a level (number):
  1 gives the verb book.
  2 gives the verb shout.
Let m be the steps for 2.
If m is not nothing:
  Perform m's action with Front.
'''), ["shout"])

    def test_rows_that_do_not_fit(self):
        use = "  Say 1.\n"
        self.refused(self.MOVES.format("double") + use, "This column holds verbs taking (seat), but the verb double is")
        self.refused(self.MOVES.format("book").replace("the verb book", "5") + use, "each written by its name")


class WaitingVerbTests(HeldVerbCase):
    SLOW = '''To pause:
  Wait 1 second.
  Say "paused".
To hand on a job (verb taking nothing):
  If 1 is 1:
    Perform the job.
'''
    BELL = '''A bell has a tone (number).
A bell can be rung.
There is a bell called Chime whose tone is 0.
To ping:
  Add 1 to Chime's tone.
Whenever Chime becomes rung:
  Hand on the verb {}.
Now Chime is rung.
Say Chime's tone.
'''

    def test_a_verb_that_waits_can_be_performed(self):
        for use in ("Let job be the verb pause.\nPerform job.\n", "Perform the verb pause.\n", "Hand on the verb pause.\n",
                    "Let jobs be a list of the verb pause.\nFor each job in jobs:\n  Perform the job.\n"):
            with self.subTest(use):
                self.assertEqual(run(self.SLOW + use + 'Say "end".\n'), ["paused", "end"])

    def test_it_gives_its_answer(self):
        self.assertEqual(run("To slow a n (number), giving (number):\n  Wait 1 second.\n  The answer is n * 2.\n"
                             "Perform the verb slow with 3 and let r be the result.\nSay r.\n"), ["6"])

    def test_other_strands_carry_on(self):
        self.assertEqual(run(self.SLOW + 'At the same time:\n  Hand on the verb pause.\n  Say "b".\n'), ["b", "paused"])

    def test_a_reaction_is_still_carried_out_at_once_when_the_given_verb_does_not_wait(self):
        self.assertEqual(run(self.SLOW + self.BELL.format("ping")), ["1"])
        self.assertEqual(run(self.SLOW + self.BELL.format("pause")), ["0", "paused"])

    def test_a_step_refuses_it(self):
        self.refused(self.SLOW + 'Do as a step called "one":\n  Hand on the verb pause.\n', "a reversible step cannot wait")


class StepInALoopTests(HeldVerbCase):
    STEP = '  Do as a step called "one":\n    Add 1 to n.\n'

    def test_a_loop_body_that_is_read_twice_has_one_step(self):
        self.assertEqual(run("Let n be 0.\nWhile n is less than 1:\n" + self.STEP + "Say n.\n"), ["1"])
        self.assertEqual(run("Let n be 0.\nRepeat 2 times:\n" + self.STEP + '  Undo the step called "one".\nSay n.\n'), ["0"])

    def test_two_steps_with_one_name_are_still_refused(self):
        self.refused("Let n be 0.\nRepeat 1 time:\n" + self.STEP * 2, "already defined")


class JudgedByEveryVerbTests(HeldVerbCase):
    BOTH = "Let jobs be a list of the verb book and the verb {}.\n"
    EACH = "For each job in jobs:\n    Perform the job with Front.\n"

    def test_one_change(self):
        self.refused(self.BOTH.format("shout") + TOGETHER + "  " + self.EACH, "talks to the user")
        self.assertEqual(run("Let jobs be a list of the verb book.\n" + TOGETHER + "  " + self.EACH + CHECK), ["yes"])

    def test_a_verb_that_waits(self):
        self.refused(self.BOTH.format("rest") + TOGETHER + "  " + self.EACH, "wait")

    def test_a_property_filled_after_the_verb_that_uses_it(self):
        source = '''A desk has a job (verb taking (seat)).
To serve a desk:
  Perform the desk's job with Front.
There is a desk called D whose job is the verb {}.
Together as one change:
  Serve D.
'''
        self.assertEqual(run(source.format("book") + CHECK), ["yes"])
        self.refused(source.format("shout"), "talks to the user")

    def test_another_verb_added_later(self):
        self.refused(DESK + TOGETHER + "  Perform D's job with Front.\nSet D's job to the verb shout.\n",
                     "given another verb further on")
        self.refused("Let jobs be a list of the verb book.\nRepeat 2 times:\n  For each job in jobs:\n"
                     "    Perform the job with Front.\n  Add the verb shout to jobs.\n", "given another verb further on")

    def test_a_variable_with_one_pure_verb_can_be_set_again(self):
        self.assertEqual(run("Let job be the verb double.\nSay the result of job with 4.\nSet job to the verb triple.\n"
                             "Say the result of job with 4.\n"), ["8", "12"])

    def test_charges(self):
        charges = '''To charge one dollar:
  This verb spends $1.
  Say "charged".
To bill one dollar:
  This verb spends $1.
  Say "billed".
Let jobs be a list of the verb charge one dollar and the verb bill one dollar.
Within an allowance of {}:
  For each job in jobs:
    Perform the job.
'''
        self.assertEqual(run(charges.format("$2")), ["charged", "billed"])
        self.refused(charges.format("$1.50"), "only $0.50 remains")

    def test_an_answer_makes_the_place_unknown(self):
        pick = "To pick a seat, giving (verb taking (seat)):\n  The answer is the verb shout.\n"
        self.refused(DESK + pick + "Pick Front and set D's job to the result.\n" + TOGETHER
                     + "  Perform D's job with Front.\n", "a verb that is known here")
        self.refused("To pick a seat, giving (list of verbs taking (seat)):\n  The answer is a list of the verb shout.\n"
                     "Pick Front and let jobs be the result.\n" + TOGETHER + "  " + self.EACH, "a verb that is known here")

    def test_supposing_and_imagining(self):
        self.assertEqual(run(DESK + "Suppose:\n  Perform D's job with Front.\n  " + CHECK + CHECK), ["yes", "no"])
        imagine = "Imagine guess (number):\n  Perform D's job with Front.\n  The answer is 1.\n"
        self.assertEqual(run(DESK + imagine + CHECK), ["no"])
        fetch = 'To keep a seat:\n  Write "a" to the file "x.txt".\n'
        self.refused(fetch + DESK + "Set D's job to the verb keep.\n" + imagine, "write files")

    def test_opinions(self):
        world = '''A tray has an amount (number).
There is a tray called Tin whose amount is 0.
A tray's amount may never depend on an unconfirmed opinion.
To guess a n (number), giving (number):
  Ask the model "Echo {the n}" and let heard (number) be the reply.
  The answer is heard.
'''
        run_it = "Perform {} with 7 and let r be the result.\nSet Tin's amount to r.\n"
        places = {
            "D's job": "A desk has a job (verb taking (number), giving (number)).\n"
                       "There is a desk called D whose job is the verb guess.\n" + run_it.format("D's job"),
            "the job": "Let jobs be a list of the verb double and the verb guess.\nFor each job in jobs:\n"
                       "  Perform the job with 7 and let r be the result.\n  Set Tin's amount to r.\n",
            "m's way": 'The ways are way (verb taking (number), giving (number)), in that order:\n  "a" has the verb guess.\n'
                       'Let m be the ways for "a".\nIf m is not nothing:\n  Perform m\'s way with 7 and let r be the result.\n'
                       "  Set Tin's amount to r.\n"}
        for text, source in places.items():
            with self.subTest(text):
                self.refused(world + source, f"depends on an unconfirmed opinion ({text})")

    def test_the_answer_of_a_verb_that_never_asks_a_model_is_no_opinion(self):
        world = '''A tray has an amount (number).
There is a tray called Tin whose amount is 0.
A tray's amount may never depend on an unconfirmed opinion.
To twice a n (number), giving (number):
  The answer is the n * 2.
To guess a n (number), giving (number):
  Ask the model "Echo {the n}" and let heard (number) be the reply.
  The answer is heard.
To relay a n (number), giving (number):
  Guess the n and let g be the result.
  The answer is g.
'''
        perform = "Perform {} with 7 and let r be the result.\nSet Tin's amount to r.\nSay Tin's amount.\n"
        held = "Let job be the verb {}.\n" + perform.format("job")
        self.assertEqual(run(world + held.format("twice")), ["14"])
        self.assertEqual(run(world + "A desk has a job (verb taking (number), giving (number)).\n"
                             "There is a desk called D whose job is the verb twice.\n" + perform.format("D's job")), ["14"])
        for verb in ("guess", "relay"):
            self.refused(world + held.format(verb), "depends on an unconfirmed opinion")
        self.refused(world + "A desk has a job (verb taking (number), giving (number)).\n"
                     "There is a desk called D whose job is the verb twice.\n" + perform.format("D's job")
                     + "Set D's job to the verb guess.\n", ".")
        self.refused(world + "To apply a job (verb taking (number), giving (number)):\n  Perform the job with 7 and let r be the "
                     "result.\n  Set Tin's amount to r.\nApply the verb twice.\n", "depends on an unconfirmed opinion")

    def test_a_verb_chosen_by_an_opinion(self):
        world = '''A tray has an amount (number).
There is a tray called Tin whose amount is 0.
A tray's amount may never depend on an unconfirmed opinion.
To fill:
  Set Tin's amount to 7.
To empty:
  Set Tin's amount to 0.
{}Let job be the verb fill.
If heard is more than 5:
  Set job to the verb empty.
Perform job.
Say Tin's amount.
'''
        self.assertEqual(run(world.format("Let heard be 9.\n")), ["0"])
        self.refused(world.format('Ask the model "Echo 9" and let heard (number) be the reply.\n'),
                     "depends on an unconfirmed opinion")

    def test_an_opinion_given_to_a_held_verb(self):
        self.refused('''A tray has an amount (number).
There is a tray called Tin whose amount is 0.
A tray's amount may never depend on an unconfirmed opinion.
To store a n (number):
  Set Tin's amount to the n.
Ask the model "Echo 9" and let heard (number) be the reply.
Let jobs be a list of the verb store.
For each job in jobs:
  Perform the job with heard.
''', "depends on an unconfirmed opinion (a model)")

    def test_looking_ahead(self):
        look = '''A tray has an amount (number).
There is a tray called Tin whose amount is 0.
To fill:
  Set Tin's amount to 7.
To query:
  Ask the model "Echo 7" and let heard (number) be the reply.
To pause:
  Wait 1 second.
To hand on a job (verb taking nothing):
  Perform the job.
Look 1 step ahead, giving the act (text, if any) and the score (number, if any):
  Option "go":
    Hand on the verb {}.
  Score by Tin's amount.
  Search at most 10 states.
Say the score or else 0.
'''
        self.assertEqual(run(look.format("fill")), ["7"])
        self.refused(look.format("query"), "model or judge")
        self.refused(look.format("pause"), "wait")

    def test_an_open_question_after_a_verb_that_was_given(self):
        question = '''A file has a first count (number) and a second count (number).
A file can be parked.
There is a file called F whose first count is 1 and whose second count is 1.
It is undecided how to work out the age (number) of a file:
  By first days, use the file's first count.
  By second days, use the file's second count.
Until decided, if they disagree:
  Now the file is parked.
To rest:
  Set F's first count to 1.
To store:
  Add "x" to the file "a.txt".
To wonder:
  Set F's second count to the age of F.
To hand a job (verb taking nothing):
  Perform the job.
'''
        carry = question + "To carry a job (verb taking nothing):\n  Perform the job.\n  Set F's second count to the age of F.\n"
        block = question + "If 2 is more than 1:\n  Hand the verb {}.\n  Set F's second count to the age of F.\n"
        early = "reads or writes files before an open question"
        self.assertEqual(run(block.format("rest") + "Say F's second count.\n"), ["1"])
        self.assertEqual(run(carry + "Carry the verb rest.\nSay F's second count.\n"), ["1"])
        self.refused(block.format("store"), early)
        self.refused(carry + "Carry the verb rest.\nCarry the verb store.\n", early)
        self.refused(carry, "runs a verb that isn't known here before an open question")
        first = question + 'To save a job (verb taking nothing):\n  Add "x" to the file "a.txt".\n  Perform the job.\n'
        self.refused(first + "Save the verb wonder.\n", early)

    def test_undoing_a_step(self):
        step = 'Do as a step called "one":\n  Perform D\'s job with Front.\n'
        self.assertEqual(run(DESK + step + 'Undo the step called "one".\n' + CHECK), ["no"])
        self.refused(DESK + "Set D's job to the verb shout.\n" + step, "has an outside effect")

    def test_a_pure_list_takes_only_pure_verbs(self):
        self.refused("To loud a n (number), giving (number):\n  Say n.\n  The answer is n.\n"
                     "Let jobs be an empty list of pure verbs taking (number), giving (number).\n"
                     "Add the verb loud to jobs.\n", "pure")

    def test_private_data_stays_out_of_a_place_that_gives_a_plain_value(self):
        self.refused('''A person has a private salary (number).
There is a person called Ann whose salary is 9.
To work out the pay (number) for a person:
  The answer is the person's salary.
A box has a rule (pure verb taking (person), giving (number)).
There is a box called B whose rule is the worked-out value pay.
Say the result of B's rule with Ann.
''', "private")


class ProofTests(unittest.TestCase):
    START = """EnglishScript 1.41.
To work out the gauge (number) for a sum (number):
  The answer is the sum.
Let r be the worked-out value gauge.
Let t be an empty {0}.
To fill:
  By the end, {1}.
  Set t to an empty {0}.
  {2}
Fill.
"""

    def proved(self, *parts):
        return [result.status for result in prove_source(self.START.format(*parts))[0]]

    def test_a_result_the_prover_cannot_follow_may_be_any_value(self):
        given = "(the result of r with 7)"
        entry = "(the entry for 7 in t or else 0) is 0"
        self.assertNotIn("holds", self.proved("list of numbers", "7 is not in t", f"Add {given} to t."))
        self.assertNotIn("holds", self.proved("set of numbers", "7 is not in t", f"Add {given} to t."))
        self.assertNotIn("holds", self.proved("map from number to number", entry, f"Set the entry for {given} in t to 1."))
        self.assertEqual(["holds"], self.proved("list of numbers", "the number of items in t is 1", f"Add {given} to t."))

    def test_an_entry_set_to_such_a_result_can_be_read_with_or_else(self):
        self.assertEqual(["unknown"], self.proved("map from number to number", "(the entry for 7 in t or else 0) is 0",
                                                  "Set the entry for 7 in t to (the result of r with 7)."))


class ImaginedTests(unittest.TestCase):
    """A verb that imagines inside is no imagined verb, and "Perform" is held to what a call by name is."""

    WORLD = '''A tray has an amount (number).
There is a tray called Tin whose amount is 0.
To plan:
  Imagine guess (number):
    The answer is 3.
  Let near be guess + 1.
  Adapt near to reality using (the smaller of near and 5) and let real be the result.
  Set Tin's amount to real.
To guess wildly, giving (number):
  Imagine guess (number):
    The answer is 3.
  The answer is guess.
To fill:
  Set Tin's amount to 9.
To calm:
  Set Tin's amount to 1.
To hand a job (verb taking nothing):
  Perform the job.
'''

    def refused(self, source):
        with self.assertRaises(EnglishError) as caught:
            compile_source(self.WORLD + source)
        self.assertRegex(caught.exception.message, "Adapt it to reality first")

    def test_a_verb_that_imagines_inside_can_be_held(self):
        for use in ("Let job be the verb plan.\nPerform job.\n", "Hand the verb plan.\n",
                    "Let jobs be a list of the verb plan.\nFor each job in jobs:\n  Perform job.\n"):
            with self.subTest(use):
                self.assertEqual(run(self.WORLD + use + "Say Tin's amount.\n"), ["4"])

    def test_an_imagined_answer_stays_imagined(self):
        self.refused("Let job be the verb guess wildly.\nPerform job and let k be the result.\nSet Tin's amount to k.\n")
        self.refused("Let jobs be a list of the verb guess wildly.\nFor each job in jobs:\n"
                     "  Perform job and let k be the result.\n  Set Tin's amount to k.\n")

    def test_an_imagined_condition_cannot_perform(self):
        go = "To go:\n  Imagine guess (number):\n    The answer is 3.\n  Let job be the verb fill.\n"
        for body in ("  If guess is 3:\n    Perform job.\n",
                     "  If guess is 4:\n    Say \"no\".\n  Otherwise:\n    Perform job.\n",
                     "  If guess is 3:\n    Set job to the verb calm.\n  Perform job.\n",
                     "  If guess is 3:\n    Hand job.\n",
                     "  Let jobs be a list of job.\n  If guess is 3:\n    For each each one in jobs:\n      Perform each one.\n"):
            with self.subTest(body):
                self.refused(go + body.replace("each one", "chore") + "Go.\n")


if __name__ == "__main__":
    unittest.main()
