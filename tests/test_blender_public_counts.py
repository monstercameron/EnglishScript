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


class AListIsPrivateForWhatDecidedIt(unittest.TestCase):
    """Holding things that have private properties is not what makes a list private; being built, picked or changed
    under something private is."""

    CHECK = 'If Ann\'s choice is "red":\n  '

    def test_a_programs_own_lists_of_things_can_be_counted_and_read(self):
        for body in ('Let reds be a list of Ann and Bo.\n',
                     'Let reds be an empty list of voters.\nAdd each of all voters to reds.\n',
                     'Let reds be a list of Ann.\nSet reds to a list of Ann and Bo.\n',
                     'Let reds be an empty list of voters.\nIf Bo\'s ward is 2:\n  Add Ann to reds.\n  Add Bo to reds.\n'):
            with self.assertRaisesRegex(EnglishError, "private"):
                counted(body + "Set Hall's turnout to the number of items in reds.\n")
        self.assertEqual(counted('Let reds be a list of Ann and Bo.\nFor each voter in reds:\n'
                                 "  Add the voter's ward to Hall's turnout.\n"), ['3'])

    def test_a_thing_picked_by_a_public_order_can_be_changed_and_one_picked_by_a_private_order_cannot(self):
        change = ('Let top be item 1 of leaders or else Ann.\nSet top\'s ward to 9.\n'
                  "For each voter in all voters:\n  Add the voter's ward to Hall's turnout.\n")
        self.assertEqual(counted('Let leaders be all voters in reverse order of ward.\n' + change), ['10'])
        with self.assertRaisesRegex(EnglishError, "private"):
            counted('Let leaders be all voters in order of choice.\n' + change)

    def test_a_list_changed_under_a_private_check_stays_private_however_it_is_used(self):
        changes = (
            'Let reds be a list of Bo.\n' + self.CHECK + 'Set reds to a list of Ann.\n',
            'Let reds be a list of Ann and Bo.\n' + self.CHECK + 'Remove Ann from reds.\n',
            'Let reds be a list of Ann and Bo.\n' + self.CHECK + 'Remove item 1 from reds.\n',
            'Let reds be a list of Ann and Bo.\n' + self.CHECK + 'Set item 1 of reds to Bo.\n',
            'Let reds be a list of Bo.\n' + self.CHECK + 'Add Ann to reds.\n',
        )
        uses = (
            "Set Hall's turnout to the number of items in reds.\n",
            "For each voter in reds:\n  Add the voter's ward to Hall's turnout.\n",
            "For each voter in reds:\n  Set the voter's ward to 9.\n",
            'Ask the model "who {the number of items in reds}" and let guess (text) be the reply.\n',
        )
        for change in changes:
            for use in uses:
                with self.assertRaises(EnglishError, msg=change + use) as refused:
                    counted(change + use)
                self.assertIn('private', str(refused.exception), change + use)


if __name__ == '__main__':
    unittest.main()
