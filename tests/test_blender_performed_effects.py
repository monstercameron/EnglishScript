import unittest

from englishscript import EnglishError, compile_source


SEAT = '''A seat has a row (number).
A seat can be taken.
There is a seat called Front whose row is 1.
To book a seat:
  Now the seat is taken.
'''

SHOUT = '''To shout a seat:
  Say "taken".
'''

CHECK = "Say whether (Front is taken).\n"


def run(source):
    output = []
    compile_source(source).run(out=output.append)
    return output


class PerformedEffectTests(unittest.TestCase):
    def refused(self, source, words):
        with self.assertRaises(EnglishError) as caught:
            run(source)
        self.assertIn(words, caught.exception.message)

    def test_a_known_verb_can_be_performed_in_a_step_and_undone(self):
        self.assertEqual(run(SEAT + '''Do as a step called "one":
  Let booking be the verb book.
  Perform booking with Front.
Undo the step called "one".
''' + CHECK), ["no"])

    def test_a_known_verb_can_be_performed_in_an_imagined_copy(self):
        self.assertEqual(run(SEAT + '''Let booking be the verb book.
Imagine guess (number):
  Perform booking with Front.
  The answer is 1.
''' + CHECK), ["no"])

    def test_a_known_verb_keeps_its_real_effects(self):
        self.refused(SEAT + SHOUT + '''Do as a step called "one":
  Perform the verb shout with Front.
''', "has an outside effect")
        self.refused(SEAT + SHOUT + '''To relay a seat:
  Let job be the verb shout.
  Perform job with the seat.
Together as one change:
  Relay Front.
''', "talks to the user")

    def test_a_variable_given_another_verb_later_is_refused(self):
        self.refused(SEAT + SHOUT + '''Let job be the verb book.
Repeat 2 times:
  Together as one change:
    Perform job with Front.
  Set job to the verb shout.
''', "is given another verb further on")

    def test_a_bounded_role_can_be_used_in_a_step_and_as_one_change(self):
        self.assertEqual(run(SEAT + '''To run a task (verb taking (seat) with no external effects) on a seat:
  Perform the task with the seat.
Do as a step called "one":
  Run (the verb book) on Front.
Together as one change:
  Run (the verb book) on Front.
Undo the step called "one".
''' + CHECK), ["no"])

    def test_an_unbounded_role_is_refused_for_what_is_wrong_with_it(self):
        source = SEAT + '''To run a task (verb taking (seat)) on a seat:
  Perform the task with the seat.
'''
        for block in ('Do as a step called "one":', "Together as one change:"):
            with self.subTest(block=block):
                self.refused(source + block + "\n  Run (the verb book) on Front.\n", "which has no effect bound")


if __name__ == "__main__":
    unittest.main()
