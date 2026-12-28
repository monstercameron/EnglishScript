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

RUN = '''To run a task (verb taking (seat)) on a seat:
  Perform the task with the seat.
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

    def in_each_block(self, source, call, expected=None, words=None):
        for block in ('Do as a step called "one":', "Together as one change:"):
            with self.subTest(block=block):
                program = f"{source}{block}\n  {call}\n{CHECK}"
                if words is None:
                    self.assertEqual(run(program), expected)
                else:
                    self.refused(program, words)

    def test_a_role_has_the_effects_of_the_verb_it_is_given(self):
        source = SEAT + SHOUT + RUN
        self.in_each_block(source, "Run (the verb book) on Front.", ["yes"])
        self.in_each_block(source, "Run (the verb shout) on Front.", words="user")
        self.assertEqual(run(source + '''Do as a step called "one":
  Run (the verb book) on Front.
Undo the step called "one".
''' + CHECK), ["no"])

    def test_a_role_passed_on_or_renamed_keeps_its_effects(self):
        for verb in ('''To pass a task (verb taking (seat)) on a seat:
  Run the task on the seat.
''', '''To pass a task (verb taking (seat)) on a seat:
  Let job be the task.
  Perform job with the seat.
'''):
            source = SEAT + SHOUT + RUN + verb
            self.in_each_block(source, "Pass (the verb book) on Front.", ["yes"])
            self.in_each_block(source, "Pass (the verb shout) on Front.", words="user")

    def test_a_verb_that_chooses_what_to_pass_is_judged_by_its_choice(self):
        source = SEAT + SHOUT + RUN + '''To hold a seat:
  Run (the verb book) on the seat.
To announce a seat:
  Run (the verb shout) on the seat.
'''
        self.in_each_block(source, "Hold Front.", ["yes"])
        self.in_each_block(source, "Announce Front.", words="user")

    def test_what_a_higher_order_verb_does_itself_still_counts(self):
        self.in_each_block(SEAT + '''To run a task (verb taking (seat)) on a seat:
  Perform the task with the seat.
  Say "done".
''', "Run (the verb book) on Front.", words="user")

    def test_a_reaction_to_the_given_verb_still_counts(self):
        self.in_each_block(SEAT + RUN + '''Whenever a seat becomes taken:
  Say "reacted".
''', "Run (the verb book) on Front.", words="reaction")

    def test_a_variable_given_another_verb_later_counts_as_both(self):
        source = SEAT + SHOUT + RUN + "Let job be the verb book.\n"
        for block in ('Do as a step called "one":', "Together as one change:"):
            with self.subTest(block=block):
                self.refused(source + block + "\n  Run job on Front.\nSet job to the verb shout.\n", "user")

    def test_imagining_judges_the_verb_that_is_given(self):
        passing = SEAT + RUN + '''To pass a task (verb taking (seat)) on a seat:
  Run the task on the seat.
To stall a seat:
  Wait 1 second.
To linger with a task (verb taking (seat)) on a seat:
  Perform the task with the seat.
  Wait 1 second.
'''
        imagined = "Suppose:\n  {} on Front.\n  " + CHECK + CHECK
        for call in ("Run (the verb book)", "Pass (the verb book)"):
            with self.subTest(call=call):
                self.assertEqual(run(passing + imagined.format(call)), ["yes", "no"])
        for call in ("Run (the verb stall)", "Pass (the verb stall)", "Linger with (the verb book)"):
            with self.subTest(call=call):
                self.refused(passing + imagined.format(call), 'Inside "Suppose:"')
        self.refused(passing + '''Whenever a seat becomes taken:
  Stall it.
''' + imagined.format("Pass (the verb book)"), 'Inside "Suppose:"')
        self.refused(passing + '''To guess with a task (verb taking (seat)):
  Suppose:
    Run the task on Front.
Guess with (the verb book).
''', 'Inside "Suppose:"')

    def test_a_verb_that_calls_itself_is_judged_by_what_it_does_in_a_step(self):
        step = 'Do as a step called "one":\n  {} 3.\nUndo the step called "one".\n' + CHECK
        fill = '''To fill a n (number):
  If the n is more than 0:
    {}
    Fill (the n - 1).
'''
        ping = '''To ping a n (number):
  If the n is more than 0:
    Pong (the n - 1).
To pong a n (number):
  {}
  Ping the n.
'''
        for verb, source in (("Fill", fill), ("Ping", ping)):
            with self.subTest(verb=verb):
                self.assertEqual(run(SEAT + source.format("Now Front is taken.") + step.format(verb)), ["no"])
                self.refused(SEAT + source.format("Wait 1 second.") + step.format(verb), "waits while running")
        self.refused(SEAT + fill.format('Ask "Name?" and let q (number) be the reply.') + step.format("Fill"),
                     "cannot wait or pause")
        self.refused(SEAT + fill.format("End the program.") + step.format("Fill"), "ends the program")

    def test_a_role_that_is_not_known_is_refused_for_what_is_wrong_with_it(self):
        self.refused(SEAT + RUN + '''To bundle a task (verb taking (seat)) on a seat:
  Together as one change:
    Run the task on the seat.
Bundle (the verb book) on Front.
''', "which has no effect bound")


if __name__ == "__main__":
    unittest.main()
