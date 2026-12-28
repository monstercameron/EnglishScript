import unittest

from englishscript import EnglishError, compile_source

PROGRAM = '''A boat has a fog (number) and a swell (number).
A boat can be waiting.
There is a boat called Red whose fog is 9 and whose swell is 90.
There is a boat called Blue whose fog is 1 and whose swell is 1.
To halve a part (number):
  This verb works only when the part is at least 0.
  Say the part / 2.
It is undecided how to work out the pause (number) for a {role} (boat):
  By the bell, use the {role}'s fog.
  By the swell, use the {role}'s swell.
Until decided, if they disagree:
  {until}
To clear a boat:
  If the pause for the boat is at most 10:
    Say "go".
  Otherwise:
    Say "no".
Let the ship be Blue.
Clear Red.
{last}
'''


def compiled(role, until, last):
    return compile_source(PROGRAM.format(role=role, until=until.format(role=role), last=last))


class NamesInAnOpenQuestion(unittest.TestCase):
    def test_a_role_is_not_taken_for_a_variable_of_the_same_name(self):
        for role in ("ship", "craft"):
            for last in ("Halve Red's swell.", "Halve Blue's swell."):
                with self.subTest(role=role, last=last), self.assertRaises(EnglishError) as caught:
                    compiled(role, "Set the {role}'s swell to -5.", last)
                self.assertIn("promise", caught.exception.render())

    def test_what_the_steps_leave_alone_can_still_be_relied_on(self):
        for until in ("Now the {role} is waiting.", "Set the {role}'s swell to -5.", 'Say "Ask about {{the {role}}}.".'):
            with self.subTest(until=until):
                said = []
                compiled("ship", until, "Halve 4.").run(said.append)
                self.assertEqual(said[-1], "2")


if __name__ == "__main__":
    unittest.main()
