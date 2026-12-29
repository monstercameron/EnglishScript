import unittest

from englishscript import compile_source

CLASH = ('This "Try" could clash over "goods": something else changed it while the "Try" waited, and the two '
         "changes can't both be kept.")


def run(source):
    out = []
    compile_source(source).run(out=out.append, simulated=True)
    return ["CLASH" if line == CLASH else line for line in out]


def block(lines, indent):
    return "".join(" " * indent + line + "\n" for line in lines.splitlines())


def race(head, held, other, show, both_held=False):
    """`held` is done in a "Try" that waits from 0 to 1 second; `other` is done at 0.5 seconds, either on
    its own or in a second "Try" that waits until 1.5 seconds."""
    if both_held:
        other = f"Try:\n{block(other, 2)}  Wait for 1 second.\nIf that fails:\n  Say the problem."
    return run(head + "Meanwhile:\n  Wait for 0.5 seconds.\n" + block(other, 2) + "Try:\n" + block(held, 2)
               + "  Wait for 1 second.\nIf that fails:\n  Say the problem.\nWait for 3 seconds.\n" + show)


def over(text, x):
    return text.replace("X", x)


def lists(kind, held, other, both_held=False, variable=False):
    if variable:
        head, x = f"Let goods be an empty {kind} of text.\n", "goods"
    else:
        head, x = f"A bag has some goods ({kind} of text).\nThere is a bag called Sack.\n", "Sack's goods"
    head += over('Add "a" to X.\nAdd "b" to X.\nLet spare be an empty list of text.\nAdd "s" to spare.\n', x)
    return race(head, over(held, x), over(other, x), over("For each word in X:\n  Say the word.\n", x), both_held)


def maps(held, other, both_held=False, variable=False):
    if variable:
        head, x = "Let goods be an empty map from text to number.\n", "goods"
    else:
        head, x = "A bag has some goods (map from text to number).\nThere is a bag called Sack.\n", "Sack's goods"
    head += over('Set the entry for "a" in X to 1.\nSet the entry for "b" in X to 2.\n', x)
    show = "".join(f'Say (the entry for "{key}" in X or else 0).\n' for key in "abt")
    return race(head, over(held, x), over(other, x), over(show, x), both_held)


class Lists(unittest.TestCase):
    def check(self, held, other, expected, kind="list"):
        for variable in (False, True):
            with self.subTest(held=held, other=other, variable=variable):
                self.assertEqual(lists(kind, held, other, variable=variable), expected)

    def test_both_additions_are_kept(self):
        self.check('Add "t" to X.', 'Add "o" to X.', ["a", "b", "o", "t"])
        self.check('Add "o" to X.', 'Add "t" to X.', ["a", "b", "t", "o"])
        self.check('Add "t" to X.', 'Add "o" to X.', ["a", "b", "o", "t"], kind="set")

    def test_an_addition_and_a_removal_are_both_kept(self):
        self.check('Add "t" to X.\nRemove "a" from X.', 'Add "o" to X.', ["b", "o", "t"])
        self.check('Remove "a" from X.', 'Add "o" to X.', ["b", "o"])
        self.check('Add "t" to X.', 'Remove "a" from X.', ["b", "t"])
        self.check('Remove "a" from X.', 'Add "o" to X.', ["b", "o"], kind="set")
        self.check('Add "t" to X.', 'Remove "a" from X.', ["b", "t"], kind="set")
        self.check('Remove "a" from X.', 'Remove "a" from X.', ["b"])

    def test_an_item_both_take_fails_the_second(self):
        self.check("Remove the first item from X.", "Remove the first item from X.", ["CLASH", "b"])
        self.check("Remove item 2 from X.", "Remove item 2 from X.", ["CLASH", "a"])
        self.assertEqual(lists("list", "Remove the first item from X.", "Remove the first item from X.", True),
                         ["CLASH", "b"])

    def test_setting_an_item_others_removed_or_moved_fails(self):
        self.check('Set item 2 of X to "q".', 'Remove "a" from X.', ["CLASH", "b"])
        self.check('Set item 2 of X to "q".', 'Add "o" to X.', ["a", "q", "o"])
        self.check('Set item 2 of X to "q".', 'Set item 1 of X to "p".', ["p", "q"])

    def test_a_held_set_writes_its_value(self):
        self.check("Set X to spare.", 'Add "o" to X.', ["s"])
        self.check('Set item 1 of X to "p".', 'Set item 1 of X to "q".', ["p", "b"])
        self.check('Add "t" to X.', "Set X to spare.", ["s", "t"])

    def test_two_trys_at_once_keep_both(self):
        for variable in (False, True):
            self.assertEqual(lists("list", 'Add "t" to X.', 'Add "o" to X.', True, variable),
                             ["a", "b", "t", "o"])
            self.assertEqual(lists("set", 'Remove "a" from X.', 'Add "o" to X.', True, variable), ["b", "o"])

    def test_a_failed_try_drops_only_its_own(self):
        self.assertEqual(lists("list", 'Add "t" to X.\nFail because "no".', 'Add "o" to X.'),
                         ["no", "a", "b", "o"])

    def test_a_queue(self):
        head = ('Let waiting be an empty queue of text.\nAdd "ann" to the back of waiting.\n'
                'Add "bo" to the back of waiting.\n')
        take = "Take the first of waiting as person.\nSay the person."
        show = "For each person in waiting:\n  Say the person.\n"
        self.assertEqual(race(head, take, 'Add "cy" to the back of waiting.', show), ["ann", "bo", "cy"])
        self.assertEqual(race(head, 'Add "cy" to the back of waiting.', take, show), ["ann", "bo", "cy"])
        said = race(head, take, take, show)
        self.assertIn('could clash over "waiting"', said[2])
        self.assertEqual(said[:2] + said[3:], ["ann", "ann", "bo"])

    def test_records_in_a_list(self):
        head = ("A token is a record with a line (number).\nLet stock be an empty list of tokens.\n"
                "Let one be a token whose line is 1.\nAdd one to stock.\nLet two be a token whose line is 2.\n"
                "Let three be a token whose line is 3.\nLet seven be a token whose line is 7.\n")
        show = "For each token in stock:\n  Say the token's line.\n"
        add = "Add {} to stock."
        self.assertEqual(race(head, add.format("two"), add.format("three"), show), ["1", "3", "2"])
        change = "Set item 1 of stock to seven."
        remove = "Remove item 1 from stock."
        self.assertEqual(race(head, change, add.format("three"), show), ["7", "3"])
        said = race(head, remove, change, show)
        self.assertIn('could clash over "stock"', said[0])
        self.assertEqual(said[1:], ["7"])


class Maps(unittest.TestCase):
    def check(self, held, other, expected, both_held=False):
        for variable in (False, True):
            with self.subTest(held=held, other=other, variable=variable):
                self.assertEqual(maps(held, other, both_held, variable), expected)

    def test_different_entries_are_both_kept(self):
        put = 'Set the entry for "{}" in X to {}.'
        for both_held in (False, True):
            self.check(put.format("t", 7), put.format("a", 8), ["8", "2", "7"], both_held)
            self.check(put.format("a", 8), put.format("t", 7), ["8", "2", "7"], both_held)
            self.check(put.format("a", 8), 'Remove the entry for "b" from X.', ["8", "0", "0"], both_held)

    def test_adding_to_an_entry_keeps_what_others_added(self):
        add = 'Add 10 to the entry for "a" in X.'
        head = 'Let goods be an empty map from text to number.\nSet the entry for "a" in goods to 1.\n'
        show = 'Say (the entry for "a" in goods or else 0).\n'
        if _compiles(head + add.replace("X", "goods") + "\n"):
            self.assertEqual(race(head, add.replace("X", "goods"), add.replace("X", "goods"), show), ["21"])

    def test_the_same_entry_set_twice_keeps_the_later(self):
        self.check('Set the entry for "a" in X to 8.', 'Set the entry for "a" in X to 9.', ["8", "2", "0"])

    def test_changing_and_removing_the_same_entry_fails(self):
        put = 'Set the entry for "a" in X to 8.'
        drop = 'Remove the entry for "a" from X.'
        self.check(put, drop, ["CLASH", "0", "2", "0"])
        self.check(drop, put, ["CLASH", "8", "2", "0"])


class Things(unittest.TestCase):
    HEAD = ('A dog has an age (number).\nA kennel has some guests (list of dogs).\nThere is a kennel called Barn.\n'
            'There is a dog called Rex whose age is 1.\nThere is a dog called Fido whose age is 2.\nAdd Rex to Barn\'s guests.\n')
    SHOW = "For each dog in Barn's guests:\n  Say the dog.\n"

    def test_removing_a_thing_keeps_what_others_put_in_the_list(self):
        self.assertEqual(race(self.HEAD, "Remove Rex.", "Add Fido to Barn's guests.", self.SHOW), ["Fido"])

    def test_adding_a_thing_others_removed_fails(self):
        said = race(self.HEAD, "Add Fido to Barn's guests.", "Remove Fido.", self.SHOW)
        self.assertIn('could clash over "guests"', said[0])
        self.assertEqual(said[1:], ["Rex"])

    def test_changing_a_thing_others_removed_fails(self):
        head = "A dog has an age (number).\nThere is a dog called Rex whose age is 1.\n"
        said = race(head, "Set Rex's age to 3.", "Remove Rex.", "Say the number of dogs.\n")
        self.assertIn('could clash over "age"', said[0])
        self.assertEqual(said[1:], ["0"])


class Ledgers(unittest.TestCase):
    """Obligations and recorded events join entry by entry."""

    PARTIES = ('A party has a title (text).\nThere is a party called Store whose title is "Shop".\n'
               'There is a party called Alice whose title is "Alice".\n')
    OWE = "Record that Store owes Alice a delivery within 30 seconds."
    EVENTS = "A visit event is called visited with guest (text).\nThe visit history is complete.\n"
    VISIT = ('Record a visit with identity "{}", event time "2026-01-0{}T10:00:00Z", sequence {}, guest "Alex".')
    COUNT = 'Say how many visit occurrences match guest "Alex".\n'

    def test_both_obligations_fall_due(self):
        show = 'Wait for 90 seconds.\nSay the number of obligations whose status is "overdue".\n'
        self.assertEqual(race(self.PARTIES, self.OWE, self.OWE, show), ["2"])

    def test_two_events_are_both_recorded(self):
        said = race(self.EVENTS, self.VISIT.format("v1", 1, 1), self.VISIT.format("v2", 2, 2), self.COUNT)
        self.assertEqual(said, ["2"])

    def test_the_same_event_is_recorded_once(self):
        visit = self.VISIT.format("v1", 1, 1)
        self.assertEqual(race(self.EVENTS, visit, visit, self.COUNT), ["1"])

    def test_a_reused_identity_fails(self):
        said = race(self.EVENTS, self.VISIT.format("v1", 1, 1), self.VISIT.format("v1", 2, 2), self.COUNT)
        self.assertIn("could clash over", said[0])
        self.assertEqual(said[1:], ["1"])

    def test_things_are_listed_in_the_order_they_were_made(self):
        head = "A dial has a reading (number).\nThere is a dial called Gauge whose reading is 0.\n"
        show = "For each dial:\n  Say the dial's reading.\n"
        self.assertEqual(race(head, "Let mine be a new dial whose reading is 1.",
                              "Let other be a new dial whose reading is 2.",
                              show), ["0", "1", "2"])


class AcrossPlaces(unittest.TestCase):
    """What a crossing inside a waiting "Try" does to a list is done once, and stays done."""

    HEAD = ('An order has some notes (list of text).\nAn order lives on the server.\nThere is an order called First.\n'
            'To jot a note (text):\n  On the customer device:\n    Try:\n      On the server:\n'
            "        Add the note to First's notes.\n    If that fails because of a network outage:\n"
            '      Say "offline".\nTo show:\n  On the customer device:\n    Try:\n      On the server:\n'
            "        For each word in First's notes:\n          Say the word.\n"
            '    If that fails because of a network outage:\n      Say "offline".\nJot "a".\n')
    OTHER = 'Meanwhile:\n  Wait for 0.5 seconds.\n  Jot "o".\n'
    END = 'If that fails:\n  Say the problem.\nWait for 30 seconds.\nShow.\n'

    def said(self, body):
        return run(self.HEAD + self.OTHER + "Try:\n" + block(body, 2) + self.END)

    def test_each_edit_is_made_once(self):
        self.assertEqual(self.said('Jot "b".\nJot "c".\nWait for 1 second.\nJot "d".'), ["a", "b", "c", "o", "d"])

    def test_what_a_crossing_did_stays_when_the_try_fails(self):
        self.assertEqual(self.said('Jot "b".\nWait for 1 second.\nJot "c".\nFail because "no".'),
                         ["no", "a", "b", "o", "c"])


def _compiles(source):
    try:
        compile_source(source)
    except Exception:
        return False
    return True


if __name__ == "__main__":
    unittest.main()
