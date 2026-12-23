import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_file, compile_source

BASE = '''Use the page library.
A client has a title (text) and a private card (text).
There is a client called Ada whose title is "Ada" and whose card is "4000 0000 0000 0101".
An entry has a wording (text).
There is an entry called E1 whose wording is "".
There is a note called Out.
'''


def call_line_number(source, needle):
    for number, line in enumerate(source.splitlines(), 1):
        if needle in line:
            return number
    raise AssertionError(f"{needle!r} not found")


class PrivateValuesThroughVerbsTests(unittest.TestCase):
    def assert_refused(self, source, *, needle=None, expected_parts=()):
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        error = ctx.exception
        message = error.message.lower()
        for part in expected_parts:
            self.assertIn(part.lower(), message)
        if needle is not None:
            self.assertIsNotNone(error.line)
            self.assertEqual(error.line.number, call_line_number(source, needle))
        return error

    def assert_allowed(self, source):
        compile_source(source)

    def test_new_thing_in_verb_and_honest_neighbours(self):
        bad = BASE + '''
To note a wording (text):
  There is a new entry whose wording is the wording.
Note Ada's card.
'''
        self.assert_refused(bad, needle="Note Ada's card.", expected_parts=("private", "entry's wording", "note"))

        good_public = BASE + '''
To note a wording (text):
  There is a new entry whose wording is the wording.
Note Ada's title.
'''
        self.assert_allowed(good_public)

        good_client = BASE + '''
To greet a client:
  There is a new entry whose wording is the client's title.
Greet Ada.
'''
        self.assert_allowed(good_client)

    def test_new_page_element_and_called_name_in_verb(self):
        bad_note = BASE + '''
To show a wording (text):
  There is a new note whose wording is the wording.
Show Ada's card.
'''
        self.assert_refused(bad_note, needle="Show Ada's card.", expected_parts=("private", "note's wording"))

        bad_panel = BASE + '''
There is a panel called Box.
To show a wording (text):
  Inside Box:
    There is a new note whose wording is the wording.
Show Ada's card.
'''
        self.assert_refused(bad_panel, needle="Show Ada's card.", expected_parts=("private", "note's wording"))

        good_confidential = BASE + '''
There is a confidential panel called Vault.
To show a wording (text):
  Inside Vault:
    There is a new note whose wording is the wording.
Show Ada's card.
'''
        self.assert_allowed(good_confidential)

        bad_called = BASE + '''
To stamp a label (text):
  There is a new entry called the label whose wording is "ok".
Stamp Ada's card.
'''
        self.assert_refused(bad_called, needle="Stamp Ada's card.", expected_parts=("private", "entry's name"))

        good_called = BASE + '''
To stamp a label (text):
  There is a new entry called the label whose wording is "ok".
Stamp Ada's title.
'''
        self.assert_allowed(good_called)

    def test_set_field_on_role_global_and_variable_things(self):
        bad_role = BASE + '''
To copy a wording (text) onto an entry:
  Set the entry's wording to the wording.
Copy Ada's card onto E1.
'''
        self.assert_refused(bad_role, needle="Copy Ada's card onto E1.", expected_parts=("private", "entry's wording"))

        bad_global = BASE + '''
To scribe a wording (text):
  Set E1's wording to the wording.
Scribe Ada's card.
'''
        self.assert_refused(bad_global, needle="Scribe Ada's card.", expected_parts=("private", "entry's wording"))

        bad_var = BASE + '''
To scribe a wording (text):
  Let target be E1.
  Set target's wording to the wording.
Scribe Ada's card.
'''
        self.assert_refused(bad_var, needle="Scribe Ada's card.", expected_parts=("private", "entry's wording"))

        good_private_field = BASE + '''
A vault has a private code (text).
There is a vault called V1 whose code is "".
To stash a secret (text):
  Set V1's code to the secret.
Stash Ada's card.
'''
        self.assert_allowed(good_private_field)

    def test_global_variable_list_set_map_record_and_choice_flows(self):
        bad_var = BASE + '''
Let stash be "".
To hide a wording (text):
  Set stash to the wording.
Hide Ada's card.
There is a new entry whose wording is stash.
'''
        self.assert_refused(bad_var, needle="There is a new entry whose wording is stash.", expected_parts=("private", "entry's wording"))

        bad_keep = BASE + '''
Let stash be "".
To hide a wording (text):
  Set stash to the wording.
Keep Out's wording as stash.
Hide Ada's card.
'''
        self.assert_refused(bad_keep, needle="Keep Out's wording as stash.", expected_parts=("private", "note's wording"))

        bad_list = BASE + '''
Let bag be an empty list of text.
To hide a wording (text):
  Add the wording to bag.
Hide Ada's card.
For each item in bag:
  Set Out's wording to the item.
'''
        self.assert_refused(bad_list, needle="Set Out's wording to the item.", expected_parts=("private", "note's wording"))

        bad_list_item = BASE + '''
Let bag be a list of "a".
To hide a wording (text):
  Set item 1 of bag to the wording.
Hide Ada's card.
Set Out's wording to item 1 of bag or else "".
'''
        self.assert_refused(bad_list_item, needle="Set Out's wording", expected_parts=("private", "out's wording"))

        bad_set = BASE + '''
Let bag be an empty set of text.
To hide a wording (text):
  Add the wording to bag.
Hide Ada's card.
For each item in bag:
  Set Out's wording to the item.
'''
        self.assert_refused(bad_set, needle="Set Out's wording to the item.", expected_parts=("private", "note's wording"))

        bad_map_val = BASE + '''
Let bag be an empty map from text to text.
To hide a wording (text):
  Set the entry for "k" in bag to the wording.
Hide Ada's card.
Set Out's wording to the entry for "k" in bag or else "".
'''
        self.assert_refused(bad_map_val, needle="Set Out's wording", expected_parts=("private", "out's wording"))

        bad_map_key = BASE + '''
Let bag be an empty map from text to text.
To hide a wording (text):
  Set the entry for the wording in bag to "x".
Hide Ada's card.
For each k in the keys of bag:
  Set Out's wording to k.
'''
        self.assert_refused(bad_map_key, needle="Set Out's wording to k.", expected_parts=("private", "note's wording"))

        bad_thing_list = BASE + '''
A log has some lines (list of text).
There is a log called L1 whose lines are an empty list of text.
To append a wording (text):
  Add the wording to L1's lines.
Append Ada's card.
'''
        self.assert_refused(bad_thing_list, needle="Append Ada's card.", expected_parts=("private", "log's lines"))

        bad_thing_map = BASE + '''
A log has a table (map from text to text).
There is a log called L1 whose table is an empty map from text to text.
To put a wording (text):
  Set the entry for "k" in L1's table to the wording.
Put Ada's card.
'''
        self.assert_refused(bad_thing_map, needle="Put Ada's card.", expected_parts=("private", "log's table"))

        bad_record = BASE + '''
A box is a record with:
  a label (text).
To pack a wording (text), giving (box):
  The answer is a box whose label is the wording.
Pack Ada's card and let B be the result.
'''
        self.assert_refused(bad_record, needle="Pack Ada's card", expected_parts=("private", "label"))

        bad_list_role = BASE + '''
To dump a lines (list of text):
  For each item in the lines:
    There is a new entry whose wording is the item.
Let bag be a list of Ada's card.
Dump bag.
'''
        self.assert_refused(bad_list_role, needle="Dump bag.", expected_parts=("private", "creating an entry"))

        bad_choice = BASE + '''
A packet is one of:
  plain with a body (text).
  empty.
To wrap a wording (text), giving (packet):
  The answer is plain whose body is the wording.
Wrap Ada's card and let P be the result.
'''
        self.assert_refused(bad_choice, needle="Wrap Ada's card", expected_parts=("private", "body"))

        good_public_stash = BASE + '''
Let stash be "".
To hide a wording (text):
  Set stash to the wording.
Hide Ada's title.
There is a new entry whose wording is stash.
'''
        self.assert_allowed(good_public_stash)

        good_private_record = BASE + '''
A pass is a record with:
  a private code (text).
To pack a secret (text), giving (pass):
  The answer is a pass whose code is the secret.
Pack Ada's card and let P be the result.
'''
        self.assert_allowed(good_private_record)

    def test_multi_hop_forward_and_recursive_verbs(self):
        bad_two = BASE + '''
To note a wording (text):
  There is a new entry whose wording is the wording.
To relay a wording (text):
  Note the wording.
Relay Ada's card.
'''
        self.assert_refused(bad_two, needle="Relay Ada's card.", expected_parts=("private", "entry's wording", "relay"))

        bad_three = BASE + '''
To note a wording (text):
  There is a new entry whose wording is the wording.
To mid a wording (text):
  Note the wording.
To top a wording (text):
  Mid the wording.
Top Ada's card.
'''
        self.assert_refused(bad_three, needle="Top Ada's card.", expected_parts=("private", "entry's wording", "top"))

        bad_forward = BASE + '''
To relay a wording (text):
  Note the wording.
To note a wording (text):
  There is a new entry whose wording is the wording.
Relay Ada's card.
'''
        self.assert_refused(bad_forward, needle="Relay Ada's card.", expected_parts=("private", "entry's wording", "relay"))

        bad_rec = BASE + '''
To loop a wording (text) for a n (number):
  If n is 0:
    There is a new entry whose wording is the wording.
    Stop.
  Loop the wording for n - 1.
Loop Ada's card for 2.
'''
        self.assert_refused(bad_rec, needle="Loop Ada's card for 2.", expected_parts=("private", "entry's wording", "loop"))

        bad_mutual = BASE + '''
To ping a wording (text) for a n (number):
  If n is 0:
    Stop.
  Pong the wording for n - 1.
To pong a wording (text) for a n (number):
  If n is 0:
    There is a new entry whose wording is the wording.
    Stop.
  Ping the wording for n - 1.
Ping Ada's card for 2.
'''
        self.assert_refused(bad_mutual, needle="Ping Ada's card for 2.", expected_parts=("private", "entry's wording", "ping"))

        good_three = BASE + '''
To note a wording (text):
  There is a new entry whose wording is the wording.
To mid a wording (text):
  Note the wording.
To top a wording (text):
  Mid the wording.
Top Ada's title.
'''
        self.assert_allowed(good_three)

    def test_returning_verbs_and_worked_out_values(self):
        bad_ret_let = BASE + '''
To echo a wording (text), giving (text):
  The answer is the wording.
Echo Ada's card and let copy be the result.
There is a new entry whose wording is copy.
'''
        self.assert_refused(bad_ret_let, needle="There is a new entry whose wording is copy.", expected_parts=("private", "entry's wording"))

        bad_ret_set = BASE + '''
To store a wording (text):
  Echo the wording and set E1's wording to the result.
To echo a wording (text), giving (text):
  The answer is the wording.
Store Ada's card.
'''
        self.assert_refused(bad_ret_set, needle="Store Ada's card.", expected_parts=("private", "entry's wording", "store"))

        bad_workout = BASE + '''
To work out the echo (text) of a wording (text):
  The answer is the wording.
There is a new entry whose wording is the echo of Ada's card.
'''
        self.assert_refused(bad_workout, needle="There is a new entry", expected_parts=("private", "entry's wording"))

        bad_global_workout = BASE + '''
Let stash be "".
To hide a wording (text):
  Set stash to the wording.
To work out the peek (text):
  The answer is stash.
Hide Ada's card.
There is a new entry whose wording is the peek.
'''
        self.assert_refused(bad_global_workout, needle="There is a new entry whose wording is the peek.", expected_parts=("private", "entry's wording"))

        good_ret_client = BASE + '''
To label a client, giving (text):
  The answer is the client's title.
Label Ada and let who be the result.
There is a new entry whose wording is who.
'''
        self.assert_allowed(good_ret_client)

        good_workout_client = BASE + '''
To work out the display (text) of a client:
  The answer is the client's title.
There is a new entry whose wording is the display of Ada.
'''
        self.assert_allowed(good_workout_client)

    def test_verbs_called_inside_blocks_and_fill_ins(self):
        verb_def = BASE + '''
To note a wording (text):
  There is a new entry whose wording is the wording.
'''
        block_cases = (
            ("Try:\n  Note Ada's card.\nIf that fails:\n  Set Out's wording to \"err\".\n", "Note Ada's card."),
            ("For each client:\n  Note the client's card.\n", "Note the client's card."),
            ("There is a button called Go whose label is \"Go\".\nWhenever Go is pressed:\n  Note Ada's card.\n", "Note Ada's card."),
            ("Do as a step called \"s1\":\n  Note Ada's card.\n", "Note Ada's card."),
            ("Together as one change:\n  Note Ada's card.\n", "Note Ada's card."),
            ("Imagine sim (number):\n  Note Ada's card.\n  The answer is 1.\n", "Note Ada's card."),
            ("Look 1 step ahead, giving the first step (text, if any) and the score (number, if any):\n  Option \"a\":\n    Note Ada's card.\n  Score by 1.\n  Search at most 5 states.\n", "Note Ada's card."),
            ("Note \"Card: {Ada's card}\".\n", "Note \"Card: {Ada's card}\"."),
        )
        for snippet, needle in block_cases:
            self.assert_refused(verb_def + snippet, needle=needle, expected_parts=("private", "entry's wording"))

        bad_inner_fill = BASE + '''
To note a wording (text):
  There is a new entry whose wording is "Card: {the wording}".
Note Ada's card.
'''
        self.assert_refused(bad_inner_fill, needle="Note Ada's card.", expected_parts=("private", "entry's wording"))

        bad_fallback = BASE + '''
To note a wording (text, if any):
  There is a new entry whose wording is the wording or else "none".
Note Ada's card.
'''
        self.assert_refused(bad_fallback, needle="Note Ada's card.", expected_parts=("private", "entry's wording"))

        good_fallback = BASE + '''
To note a wording (text, if any):
  There is a new entry whose wording is the wording or else "none".
Note nothing.
'''
        self.assert_allowed(good_fallback)

    def test_library_verbs_indirect_flow_cross_chapter_and_escape_hatches(self):
        bad_lib = BASE + '''
Remember Ada's card under "k".
'''
        self.assert_refused(bad_lib, needle='Remember Ada\'s card under "k".', expected_parts=("private", "page library"))

        bad_lib_wrapped = BASE + '''
To save a line (text):
  Remember the line under "k".
Save Ada's card.
'''
        self.assert_refused(bad_lib_wrapped, needle="Save Ada's card.", expected_parts=("private", "page library"))

        good_lib = BASE + '''
Remember Ada's title under "k".
'''
        self.assert_allowed(good_lib)

        bad_indirect = BASE + '''
To probe a wording (text):
  If the wording is "4000 0000 0000 0101":
    Set E1's wording to "yes".
Probe Ada's card.
'''
        self.assert_refused(bad_indirect, needle="Probe Ada's card.", expected_parts=("private", "entry's wording"))

        good_indirect = BASE + '''
To probe a client:
  If the client is Ada:
    Set E1's wording to "yes".
Probe Ada.
'''
        self.assert_allowed(good_indirect)

        good_release_and_say = BASE + '''
To note a wording (text):
  There is a new entry whose wording is the wording.
Say Ada's card.
Let masked be Ada's card.
Release masked as public because "masked for display".
Note masked.
'''
        self.assert_allowed(good_release_and_say)

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "notes.english").write_text(
                '''Use structured English.
An entry has a wording (text).
To note a wording (text):
  There is a new entry whose wording is the wording.
''',
                encoding="utf-8",
            )
            bad_main = root / "bad.english"
            bad_main.write_text(
                '''Use structured English.
Use the notes chapter.
A client has a title (text) and a private card (text).
There is a client called Ada whose title is "Ada" and whose card is "4000 0000 0000 0101".
Note Ada's card.
''',
                encoding="utf-8",
            )
            with self.assertRaises(EnglishError) as ctx:
                compile_file(str(bad_main))
            self.assertEqual(ctx.exception.line.text.strip(), "Note Ada's card.")
            self.assertIn("entry's wording", ctx.exception.message.lower())

            good_main = root / "good.english"
            good_main.write_text(
                '''Use structured English.
Use the notes chapter.
A client has a title (text) and a private card (text).
There is a client called Ada whose title is "Ada" and whose card is "4000 0000 0000 0101".
Note Ada's title.
''',
                encoding="utf-8",
            )
            compile_file(str(good_main))


if __name__ == "__main__":
    unittest.main()
