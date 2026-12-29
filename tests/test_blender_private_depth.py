"""How deeply a body that uses itself goes, and whether a call is made because of what a role holds, tell what
decided them."""

import unittest

from englishscript import EnglishError, compile_source

WORLD = '''A pet has a private weight (number) and an age (number).
A lobby has a count (number).
There is a lobby called Front whose count is 0.
There is a pet called Rex whose weight is 9 and whose age is 3.
'''

SEND = 'Write "done" to the file "out.txt".\n'

DOWN = '''To count down on a n (number):
  If the n is more than 0:
    Count down on (the n - 1).
'''

DEPTH = '''To work out the depth (number) of a n (number):
  If the n is 0:
    The answer is 0.
  The answer is the depth of (the n - 1).
'''

BUMP = '''To bump:
  Add 1 to Front's count.
'''

MAYBE = '''To maybe on a n (number):
  If the n is more than 5:
    Bump.
'''

DEEP = "decides whether or how deeply it calls itself"
DECIDES = "decides there whether"


def refused(source):
    try:
        compile_source(WORLD + source, prove=False)
    except EnglishError as error:
        return error.message
    raise AssertionError("compiled")


def said(source):
    out = []
    compile_source(WORLD + source, prove=False).run(out=out.append, simulated=True)
    return out


class Depth(unittest.TestCase):
    def test_a_role_that_was_handed_private_data(self):
        self.assertIn(DEEP, refused(DOWN + "Count down on Rex's weight.\n" + SEND))

    def test_through_a_second_verb_however_they_are_ordered(self):
        outer = "To start on a m (number):\n  Count down on the m.\n"
        for definitions in (DOWN + outer, outer + DOWN):
            self.assertIn(DEEP, refused(definitions + "Start on Rex's weight.\n" + SEND))
        ping = ('To ping on a n (number):\n  If the n is more than 0:\n    Pong on (the n - 1).\n'
                'To pong on a k (number):\n  Ping on the k.\n')
        self.assertIn(DEEP, refused(ping + "Ping on Rex's weight.\n" + SEND))

    def test_a_worked_out_value(self):
        self.assertIn(DEEP, refused(DEPTH + "Let d be the depth of Rex's weight.\n" + SEND))
        guarded = ('To work out the fall (number) of a n (number):\n  If Rex\'s weight is less than the n:\n'
                   '    The answer is 0.\n  The answer is the fall of (the n + 1).\n')
        self.assertIn(DEEP, refused(guarded + "Let d be the fall of 0.\n" + SEND))

    def test_entering_one_under_a_private_check(self):
        message = refused(DEPTH + "If Rex's weight is more than 5:\n  Let d be the depth of 100.\n" + SEND)
        self.assertIn("private", message)

    def test_nothing_to_see_afterwards(self):
        said(DOWN + "Count down on Rex's weight.\nSay \"ok\".\n")
        said(SEND.replace("out.txt", "/dev/null") + DOWN + "Count down on Rex's weight.\n")

    def test_public_depth_is_as_before(self):
        said(DOWN + "Count down on Rex's age.\n" + SEND.replace("out.txt", "/dev/null"))
        carried = ('To walk on a n (number) to a s (number):\n  If the n is more than 0:\n'
                   '    Walk on (the n - 1) to the s.\n')
        said(carried + "Walk on 3 to Rex's weight.\n" + SEND.replace("out.txt", "/dev/null"))


class Calls(unittest.TestCase):
    def test_a_call_under_a_condition_on_a_role(self):
        for definitions in (BUMP + MAYBE, MAYBE + BUMP):
            self.assertIn(DECIDES, refused(definitions + "Maybe on Rex's weight.\n"))

    def test_after_leaving_early_and_in_a_loop(self):
        early = ('To maybe on a n (number):\n  If the n is less than 5:\n    Stop.\n  Bump.\n')
        loop = 'To maybe on a n (number):\n  Repeat the n times:\n    Bump.\n'
        for definition in (early, loop):
            self.assertIn(DECIDES, refused(BUMP + definition + "Maybe on Rex's weight.\n"))

    def test_counting_the_rounds(self):
        counted = DOWN + "  Add 1 to Front's count.\n"
        self.assertIn(DECIDES, refused(counted + "Count down on Rex's weight.\n"))

    def test_public_values_and_private_changes_still_run(self):
        self.assertEqual(said(BUMP + MAYBE + "Maybe on Rex's age.\nSay Front's count.\n"), ["0"])
        hush = 'To hush:\n  Set Rex\'s weight to 1.\n' + MAYBE.replace("Bump", "Hush")
        said(hush + "Maybe on Rex's weight.\n")


class Attempts(unittest.TestCase):
    TRIES = ('  Write "x" to the file "out.txt".\n  Fail because "stuck".\n'
             'If that fails:\n  Say "no".\n')

    def test_a_private_number_of_attempts(self):
        for count in ("Try up to Rex's weight times:\n", "Let limit be Rex's weight.\nTry up to limit times:\n"):
            self.assertIn("private", refused(count + self.TRIES))
        knock = "To knock on a n (number):\n  Try up to the n times:\n" + self.TRIES.replace("\n  ", "\n    ")
        knock = knock.replace('  Write "x"', '    Write "x"', 1).replace("\nIf that", "\n  If that")
        self.assertIn("private", refused(knock + "Knock on Rex's weight.\n"))

    def test_a_public_number_of_attempts(self):
        compile_source(WORLD + "Try up to Rex's age times:\n" + self.TRIES, prove=False)


if __name__ == "__main__":
    unittest.main()
