import unittest

from englishscript import EnglishError, compile_source

VOTERS = '''A voter has a private choice (text) and a ward (number).
A tin has a turnout (number).
There is a tin called Hall whose turnout is 0.
There is a voter called Ann whose choice is "red" and whose ward is 1.
There is a voter called Bo whose choice is "blue" and whose ward is 2.
'''


def counted(body):
    out = []
    compile_source(VOTERS + body + "Say Hall's turnout.\n").run(out=out.append, simulated=True, seed=1)
    return out


class HowManyThereAreIsPublic(unittest.TestCase):
    def test_a_whole_kind_can_be_counted_into_a_public_property(self):
        self.assertEqual(counted("Set Hall's turnout to the number of items in all voters.\n"), ['2'])

    def test_so_can_those_picked_by_a_public_property(self):
        self.assertEqual(counted("Set Hall's turnout to the number of items in all voters whose ward is 1.\n"), ['1'])

    def test_a_list_picked_or_built_by_something_private_stays_private(self):
        bodies = (
            '''Set Hall's turnout to the number of items in all voters whose choice is "red".\n''',
            '''Set Hall's turnout to the number of items in (all voters where each voter's choice is "red").\n''',
            '''Let reds be an empty list of voters.
For each voter in all voters:
  If voter's choice is "red":
    Add voter to reds.
Set Hall's turnout to the number of items in reds.
''',
            '''Let reds be an empty list of voters.
If Ann's choice is "red":
  Set reds to a list of Ann.
Set Hall's turnout to the number of items in reds.
''',
            '''Let reds be a list of Ann and Bo.
If Ann's choice is "red":
  Remove Ann from reds.
Set Hall's turnout to the number of items in reds.
''',
            '''To tally a roll (list of voters):
  Set Hall's turnout to the number of items in the roll.
Tally all voters whose choice is "red".
''',
            '''If Ann's choice is "red":
  Set Hall's turnout to the number of items in all voters.
''',
        )
        for body in bodies:
            with self.assertRaises(EnglishError, msg=body) as refused:
                counted(body)
            self.assertIn('private', str(refused.exception), body)


if __name__ == '__main__':
    unittest.main()
