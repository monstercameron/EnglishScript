import unittest

from englishscript import EnglishError, compile_source

WARD = '''A patient has a private fever (number), a private flag (number), a private notes (list of numbers) and an age (number).
A lobby has a count (number).
There is a lobby called Front whose count is 0.
There is a patient called Ann whose fever is FEVER and whose flag is 0 and whose notes is an empty list of numbers and whose age is 3.
Let turns be 0.
'''
FEVERISH = "Ann's fever is more than 39"


def verb(body, header="To flag a patient:"):
    return header + "\n" + "".join(f"  {line}\n" for line in body.split("\n"))


FLAG = verb("Set the patient's flag to 1.")
UNDER = f"If {FEVERISH}:\n  Flag Ann.\n"


def said(top, body=UNDER, fever="40"):
    out = []
    compile_source(WARD.replace("FEVER", fever) + top + body + 'Say "{turns} {Front\'s count}".\n').run(out=out.append)
    return out


class AVerbThatShowsNothingMayRunUnderAPrivateCheck(unittest.TestCase):
    def shows_nothing(self, top, body=UNDER):
        self.assertEqual(said(top, body), said(top, body, fever="37"))
        self.assertEqual(said(top, body), ["0 0"])

    def test_one_that_changes_a_private_property(self):
        self.shows_nothing(FLAG)
        self.shows_nothing(FLAG, f"If {FEVERISH}, flag Ann.\n")
        self.shows_nothing(verb("Add 1 to the patient's flag.\nAdd 2 to the patient's notes."))

    def test_one_that_says_something_as_a_sentence_there_may(self):
        self.assertEqual(said(verb('Say "flagged".\nSet the patient\'s flag to 1.')), ["flagged", "0 0"])

    def test_one_that_loops_decides_or_calls_another(self):
        self.shows_nothing(verb("For each n among 1 and 2:\n  Add n to the patient's flag."))
        self.shows_nothing(verb("If the patient's age is more than 2:\n  Set the patient's flag to 2."))
        self.shows_nothing(FLAG + verb("Flag Ann.", "To start:"), f"If {FEVERISH}:\n  Start.\n")

    def test_a_rule_on_another_property_does_not_make_it_fail(self):
        self.shows_nothing("A patient's age is never more than 150.\n" + FLAG)


class AVerbThatShowsItRanMayNot(unittest.TestCase):
    def refused(self, top, why, body=UNDER):
        with self.assertRaises(EnglishError) as caught:
            said(top, body)
        self.assertIn("private check", str(caught.exception))
        self.assertIn(why, str(caught.exception))

    def test_it_changes_something_public(self):
        why = "changes something that is not private"
        self.refused(verb("Set the patient's flag to 1.\nAdd 1 to the patient's age."), why)
        self.refused(verb("Set the patient's flag to 1.\nSet turns to 1."), why)
        self.refused(verb("Add 1 to Front's count.", "To tally:") + verb("Set the patient's flag to 1.\nTally."), why)
        self.refused("Use the random library.\n" + verb(
            "Set the patient's flag to 1.\nDraw a whole number from 1 to 6 and let roll be the result."), why)

    def test_it_changes_a_public_container_even_of_things_with_private_properties(self):
        why = "changes something that is not private"
        for type_, empty, change in (("list of patients", "an empty list of patients", "Add Ann to S's box."),
                                     ("set of patients", "an empty set of patients", "Add Ann to S's box."),
                                     ("queue of patients", "an empty queue of patients", "Add Ann to the back of S's box."),
                                     ("map from number to patient", "an empty map from number to patient",
                                      "Set the entry for 1 in S's box to Ann."),
                                     ("list of patients", "an empty list of patients",
                                      "Set S's box to an empty list of patients.")):
            shelf = f"A shelf has a box ({type_}).\nThere is a shelf called S whose box is {empty}.\n"
            with self.subTest(change=change, type=type_):
                self.refused(shelf + verb(change, "To fill:"), why, f"If {FEVERISH}:\n  Fill.\n")

    def test_it_can_fail_or_waits(self):
        why = "can fail, end the program or wait"
        self.refused(verb("Set the patient's flag to 4 divided by Front's count."), why)
        self.refused(verb("Set the patient's flag to 1.\nWait for 1 second."), why)

    def test_it_is_kept_for_undoing_or_needs_permission(self):
        why = "is recorded for undoing or needs permission"
        self.refused(FLAG + "To compensate for flag a patient:\n  Set the patient's flag to 0.\n", why)
        self.refused("A nurse is a kind of patient.\n" + FLAG + "Only a nurse may flag.\n", why)

    def test_it_sets_off_a_reaction_that_says_something(self):
        self.refused('Whenever a patient\'s flag changes, say "flagged".\n' + FLAG, "sets off a reaction")

    def test_a_try_around_it_may_not_change_what_is_public(self):
        rule = "A patient's flag is never more than 0.\n" + FLAG
        tried = f"Try:\n  If {FEVERISH}:\n    Flag Ann.\nIf that fails:\n  Set turns to 7.\n"
        with self.assertRaisesRegex(EnglishError, "private"):
            said(rule, tried)


class APublicContainerOfThingsIsPublic(unittest.TestCase):
    SHELF = ("A shelf has a box (set of patients).\n"
             "There is a shelf called S whose box is an empty set of patients.\n")

    def test_a_try_around_a_verb_that_fills_it_may_not_fail_privately(self):
        tried = (verb("Add Ann to S's box.", "To fill:")
                 + "Try:\n  Fill.\n  Let x be 1 divided by (Ann's fever - 40).\nIf that fails:\n  Say \"no\".\n")
        with self.assertRaisesRegex(EnglishError, "changes public state"):
            said(self.SHELF, tried)

    def test_a_result_cannot_be_put_there_under_a_private_check(self):
        build = verb("The answer is a set of Ann.", "To build, giving (set of patients):")
        with self.assertRaisesRegex(EnglishError, "private check"):
            said(self.SHELF + build, f"If {FEVERISH}:\n  Build and set S's box to the result.\n")
        said(self.SHELF + build, "Build and set S's box to the result.\n")

    def test_nor_can_a_result_that_something_private_decided(self):
        build = verb(f"Let made be an empty set of patients.\nIf {FEVERISH}:\n  Add Ann to made.\nThe answer is made.",
                     "To build, giving (set of patients):")
        with self.assertRaisesRegex(EnglishError, "cannot store private data"):
            said(self.SHELF + build, "Build and set S's box to the result.\n")


if __name__ == "__main__":
    unittest.main()
