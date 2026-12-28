"""Verbs kept in lists, maps and properties: every use is judged by each verb the place may hold."""

import unittest

from englishscript import EnglishError, compile_source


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
    compile_source(WORLD + source).run(out=output.append)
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


if __name__ == "__main__":
    unittest.main()
