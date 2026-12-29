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


class AWhereFilterKeepsWhatItsConditionReads(unittest.TestCase):
    def test_a_private_value_compared_with_a_public_property_stays_private(self):
        ranked = VOTERS.replace("and a ward (number).", "and a private rank (number) and a ward (number).") \
            .replace('choice is "red" and', 'choice is "red" and whose rank is 3 and') \
            .replace('choice is "blue" and', 'choice is "blue" and whose rank is 5 and')
        for condition in ("each voter's ward is Ann's rank - 2", "each voter's ward is less than Ann's rank - 1",
                          'each voter\'s ward is 1 and Ann\'s choice is "red"'):
            for body in (f"Set Hall's turnout to the number of voters where {condition}.\n",
                         f"Set Hall's turnout to the number of items in (all voters where {condition}).\n",
                         f"Let picked be all voters where {condition}.\n"
                         "Set Hall's turnout to the number of items in picked.\n"):
                with self.assertRaisesRegex(EnglishError, "private (rank|choice)", msg=body):
                    compile_source(ranked + body)

    def test_a_condition_on_public_properties_alone_is_still_public(self):
        self.assertEqual(counted("Set Hall's turnout to the number of voters where each voter's ward is 1.\n"), ['1'])


class APrivateCheckIsNotReadBackOutOfAProperty(unittest.TestCase):
    def test_a_map_property_changed_under_a_private_check_stays_private(self):
        shelf = ('A shelf has a rows (map from number to list of voters).\n'
                 'There is a shelf called S whose rows is an empty map from number to list of voters.\n'
                 "Set the entry for 1 in S's rows to a list of Bo.\n")
        changes = ('Set the entry for 1 in S\'s rows to a list of Ann.\n', "Add Ann to the entry for 1 in S's rows.\n",
                   "Remove the entry for 1 from S's rows.\n")
        uses = ("Let none be an empty list of voters.\nFor each voter in (the entry for 1 in S's rows or else none):\n"
                "  Add 1 to Hall's turnout.\n",
                "For each held in the values of S's rows:\n  For each voter in held:\n    Add 1 to Hall's turnout.\n")
        for change in changes:
            for use in uses:
                with self.assertRaisesRegex(EnglishError, "private", msg=change + use):
                    compile_source(VOTERS + shelf + 'If Ann\'s choice is "red":\n  ' + change + use)


class AListIsPrivateForWhatDecidedIt(unittest.TestCase):
    """A list built, picked or changed under something private stays private. A list filled from a whole kind, or by
    adding to an empty one, can be counted. One written out by naming things is still refused."""

    CHECK = 'If Ann\'s choice is "red":\n  '

    def test_a_list_filled_without_anything_private_can_be_counted(self):
        for body in ('Let reds be an empty list of voters.\nAdd each of all voters to reds.\n',
                     'Let reds be an empty list of voters.\nIf Bo\'s ward is 2:\n  Add Ann to reds.\n  Add Bo to reds.\n'):
            self.assertEqual(counted(body + "Set Hall's turnout to the number of items in reds.\n"), ['2'], body)

    def test_a_list_written_out_by_name_can_be_counted_and_read(self):
        for body in ('Let reds be a list of Ann and Bo.\n',
                     'Let reds be a list of Ann.\nSet reds to a list of Ann and Bo.\n'):
            self.assertEqual(counted(body + "Set Hall's turnout to the number of items in reds.\n"), ['2'], body)
        for body in ('Let reds be a list of Ann and Bo.\nFor each voter in reds:\n'
                     "  Add the voter's ward to Hall's turnout.\n",
                     "Let reds be a list of Ann and Bo.\n"
                     "Set Hall's turnout to the total of (the ward of each voter in reds).\n"):
            self.assertEqual(counted(body), ['3'], body)

    def test_a_thing_picked_out_of_an_ordered_list_cannot_yet_be_changed(self):
        change = ('Let top be item 1 of leaders or else Ann.\nSet top\'s ward to 9.\n'
                  "For each voter in all voters:\n  Add the voter's ward to Hall's turnout.\n")
        for order in ("in reverse order of ward", "in order of choice"):
            with self.assertRaisesRegex(EnglishError, "private", msg=order):
                counted(f'Let leaders be all voters {order}.\n' + change)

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


PETS = '''A pet has a private weight (number) and an age (number).
A card is a record with a private secret (number) and a face (number).
A lobby has a count (number).
There is a lobby called Front whose count is 0.
There is a pet called Rex whose weight is 9 and whose age is 3.
There is a pet called Tom whose weight is 5 and whose age is 4.
Let low be a card whose secret is 1 and whose face is 3.
Let high be a card whose secret is 5 and whose face is 4.
'''
HEAVY = "If Rex's weight is more than 5:\n  "
PICK = 'Let picked be low.\n' + HEAVY + 'Set picked to high.\n'
FACE = "Set Front's count to D's top's face.\n"
DESK = 'A desk has a top (card).\nThere is a desk called D whose top is low.\n'
PLACE = "To place a choice (card):\n  Set D's top to the choice.\n"
SHELF = ('A shelf has a rows (map from number to list of numbers).\n'
         'There is a shelf called S whose rows is an empty map from number to list of numbers.\n'
         "Let row be a list of 3.\nSet the entry for 1 in S's rows to row.\n")


class WhatAPrivateCheckPickedIsNotReadBack(unittest.TestCase):
    def refused(self, bodies):
        for body in bodies:
            with self.assertRaisesRegex(EnglishError, 'private', msg=body):
                compile_source(PETS + body)

    def test_a_record_picked_under_a_private_check_cannot_go_into_an_ordinary_property(self):
        swap = 'To swap:\n  If Rex\'s weight is more than 5:\n    Set held to high.\n'
        self.refused((
            DESK + PICK + "Set D's top to picked.\n" + FACE,
            'A desk has a top (card).\n' + PICK + 'There is a desk called D whose top is picked.\n' + FACE,
            DESK + PLACE + PICK + 'Place picked.\n' + FACE,
            DESK + PLACE + "To relay a selection (card):\n  Place the selection.\n" + PICK + 'Relay picked.\n' + FACE,
            DESK + 'Let held be low.\nTo place:\n  Set D\'s top to held.\n' + swap + 'Swap.\nPlace.\n' + FACE,
            'A desk has a deck (list of cards).\nThere is a desk called D whose deck is an empty list of cards.\n'
            'Let held be an empty list of cards.\n' + HEAVY + "Add high to held.\nSet D's deck to held.\n",
        ))

    def test_a_global_first_private_only_by_its_type_and_later_by_a_check(self):
        start = ('A desk has a deck (list of cards).\nThere is a desk called D whose deck is an empty list of cards.\n'
                 'Let held be a list of low.\nLet spare be an empty list of cards.\nLet made be an empty list of cards.\n'
                 + HEAVY + 'Add high to made.\n')
        stash = 'To stash a group (list of cards):\n  Set spare to the group.\n'
        place = "To place:\n  Set D's deck to spare.\n"
        given = ('To work out the pick (list of cards):\n  The answer is spare.\n'
                 "To place:\n  Set D's deck to the pick.\n")
        self.refused(start + body + 'Place.\n' for body in (
            stash + place + 'Stash held.\nStash made.\n', stash + 'Stash held.\nStash made.\n' + place,
            stash + given + 'Stash held.\nStash made.\n'))
        compile_source(PETS + start + stash + place + 'Stash held.\nPlace.\n', prove=False)

    def test_a_record_that_no_private_check_picked_still_goes_in(self):
        for body in (PLACE + 'Place high.\n', 'Let held be low.\nTo place:\n  Set D\'s top to held.\nPlace.\n',
                     PLACE + 'To relay a selection (card):\n  Place the selection.\nRelay high.\n'):
            compile_source(PETS + DESK + body + FACE, prove=False)

    def test_a_list_or_map_changed_under_a_private_check(self):
        box = ('Let box be an empty map from number to list of numbers.\nLet row be a list of 3.\n'
               'Set the entry for 1 in box to row.\n')
        count = "For each inner in (the values of box):\n  Add the number of items in inner to Front's count.\n"
        self.refused((
            box + HEAVY + 'Add 4 to the entry for 1 in box.\n' + count,
            box + HEAVY + 'Remove 3 from the entry for 1 in box.\n' + count,
            SHELF + HEAVY + "Add 4 to the entry for 1 in S's rows.\n",
            SHELF + "Add 4 to the entry for Rex's weight in S's rows.\n",
            SHELF + "Remove 3 from the entry for Rex's weight in S's rows.\n",
        ))

    def test_each_of_a_list_changed_under_a_private_check(self):
        box = 'Let box be a list of Rex and Tom.\n' + HEAVY + 'Add Tom to box.\n'
        self.refused(box + f"Set Front's count to the {whole} of (the age of each pet in box){stand_in}.\n"
                     for whole, stand_in in (('total', ''), ('average', ' or else 0'), ('largest', ' or else 0')))

    def test_a_set_property_changed_under_a_private_check(self):
        shelf = 'A shelf has a box (set of pets).\nThere is a shelf called S whose box is a set of Rex and Tom.\n'
        self.refused(shelf + HEAVY + change + '\n' for change in
                     ("Remove Rex from S's box.", "Add Tom to S's box.", "Set S's box to a set of Tom."))

    def test_a_total_over_a_list_nothing_private_decided_is_public(self):
        for items in ('box', "all pets where each pet's age is more than 1"):
            compile_source(PETS + 'Let box be a list of Rex and Tom.\n'
                           + f"Set Front's count to the total of (the age of each pet in {items}).\n", prove=False)


class WhichThingsThereAreIsPublicUntilSomethingPrivateDecidesIt(unittest.TestCase):
    def test_a_group_of_a_kind_can_be_counted_and_its_things_changed(self):
        for body, said in (
                ("Let roll be all voters.\nFor each batch of roll grouped by ward:\n"
                 "  Add the number of items in batch's items to Hall's turnout.\n", ['2']),
                ("For each batch of all voters grouped by ward:\n  For each voter in batch's items:\n"
                 "    Add 1 to Hall's turnout.\n", ['2']),
                ("For each batch of all voters grouped by ward:\n  For each voter in batch's items:\n"
                 "    Set the voter's ward to 7.\nSet Hall's turnout to the number of voters where each voter's ward is 7.\n",
                 ['2'])):
            self.assertEqual(counted(body), said, body)

    def test_a_read_that_comes_before_the_private_change_is_refused_too(self):
        check = 'If Ann\'s choice is "red":\n  Add Ann to reds.\n'
        read = "Set Hall's turnout to the number of items in reds.\n"

        def inside(text):
            return ''.join(f'  {line}\n' for line in text.splitlines())

        turns = 'For each n among 1 and 2:\n'
        for body in (
                'Let reds be a list of Bo.\n' + turns + inside(read + check),
                'Let reds be a list of Bo.\nTo look:\n' + inside(read) + 'To grow:\n' + inside(check) + 'Grow.\nLook.\n',
                'To run:\n' + inside('Let reds be a list of Bo.\n' + turns + inside(read + check)) + 'Run.\n'):
            with self.assertRaisesRegex(EnglishError, "private", msg=body):
                counted(body)

    def test_a_map_of_things_built_from_privately_picked_ones_through_a_verb(self):
        body = ('A shelf has a book (map from number to list of voters).\n'
                'There is a shelf called K whose book is an empty map from number to list of voters.\n'
                'Let held be an empty list of voters.\nLet picked be all voters where each voter\'s choice is "red".\n'
                'Let plain be all voters.\nTo copy a given (list of voters):\n  Set held to the given.\n'
                "Copy plain.\nCopy picked.\nSet the entry for 1 in K's book to held.\n"
                'Let none be an empty list of voters.\n'
                "Set Hall's turnout to the number of items in (the entry for 1 in K's book or else none).\n")
        with self.assertRaisesRegex(EnglishError, "private"):
            counted(body)


class AQuestionAboutEveryItemIsAsPrivateAsTheListAndWhatItAsks(unittest.TestCase):
    BOX = 'Let box be a list of Rex and Tom.\n'
    THEN = "  Set Front's count to 1.\n"

    def asked(self, body):
        out = []
        compile_source(PETS + body + "Say Front's count.\n").run(out=out.append, simulated=True, seed=1)
        return out

    def test_a_public_question_about_a_list_of_things_is_public(self):
        for body in ("If for every z in box, z's age is at least 3:\n", "If for no z in box, z's age is 9:\n", "If for at least one z in box, z is Tom:\n",
                     "If for every a and b in box, a's age is a's age:\n",
                     "If for every z in all pets, z's age is at least 3:\n"):
            self.assertEqual(self.asked(self.BOX + body + self.THEN), ['1'], body)

    PICKED = "Pick from box and let one be the result.\nIf one is not nothing:\n  Set Front's count to 1.\n"
    CAUGHT = "If that fails:\n  Set Front's count to 3.\n"

    def drawn(self, body):
        out = []
        compile_source('Use the random library.\n' + PETS + body + "Say Front's count.\n").run(
            out=out.append, simulated=True, seed=1)
        return out

    def test_a_pick_from_a_list_of_things_and_a_try_that_adds_one_are_public(self):
        for body in (self.BOX + self.PICKED,
                     'Let box be a list of Rex.\nTry:\n  Add Tom to box.\n' + self.CAUGHT + "Set Front's count to 1.\n"):
            self.assertEqual(self.drawn(body), ['1'], body)

    def test_a_pick_or_a_try_after_something_private_decided_the_list_stays_private(self):
        start = 'Let box be a list of Tom.\n' + HEAVY + 'Add Rex to box.\n'
        for body in (start + self.PICKED, start + 'Try:\n  Remove Rex from box.\n' + self.CAUGHT):
            with self.assertRaisesRegex(EnglishError, 'private', msg=body):
                self.drawn(body)

    def test_a_private_question_or_a_privately_decided_list_stays_private(self):
        for body in (self.BOX + "If for at least one z in box, z's weight is more than 7:\n",
                     self.BOX + "If for every a and b in box, a's weight is b's weight:\n",
                     self.BOX + HEAVY + "Set box to a list of Tom.\nIf for every z in box, z's age is 4:\n",
                     self.BOX + HEAVY + "Remove Rex from box.\nIf for every a and b in box, a is b:\n",
                     'Let k be Tom.\n' + HEAVY + "Set k to Rex.\nLet box be a list of k.\n"
                     "If for every z in box, z is Tom:\n"):
            with self.assertRaisesRegex(EnglishError, 'private', msg=body):
                self.asked(body + self.THEN)


if __name__ == '__main__':
    unittest.main()
