import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_file, compile_source
from englishscript.libraries import page


def run(source):
    output = []
    compile_source(source).run(output.append)
    return output


class PluralProperties(unittest.TestCase):
    def test_some_accepts_are_and_is(self):
        for verb in ("are", "is"):
            with self.subTest(verb=verb):
                self.assertEqual(run(f'''A basket has some words (list of text).
There is a basket called Box whose words {verb} a list of "one" and "two".
Say the number of items in Box's words.
'''), ["2"])

    def test_singular_refuses_are(self):
        with self.assertRaisesRegex(EnglishError, 'write "is", not "are"'):
            compile_source('''A purse has a balance (number).
There is a purse called Bag whose balance are 5.
''')


class MomentaryAndCombinedReactions(unittest.TestCase):
    def test_page_momentary_accepts_is_and_or(self):
        output = []
        world = compile_source('''Use the page library.
There is a field called Entry whose wording is "milk".
There is a button called Adder whose label is "Add".
Whenever Adder is pressed or Entry is entered:
  Say Entry's wording.
''').run(output.append)
        output.clear()
        page.press(world, world.named["adder"])
        page.type_in(world, world.named["entry"], "milk", enter=True)
        self.assertEqual(output, ["milk", "milk"])

    def test_or_reaction_shares_kind_when_all_triggers_match(self):
        output = []
        world = compile_source('''Use the page library.
There is a button called First whose label is "One".
There is a button called Second whose label is "Two".
Whenever First is pressed or Second is pressed:
  Say the button's label.
''').run(output.append)
        output.clear()
        page.press(world, world.named["first"])
        page.press(world, world.named["second"])
        self.assertEqual(output, ["One", "Two"])

    def test_lasting_adjective_refuses_is(self):
        with self.assertRaisesRegex(EnglishError, 'written with "becomes", not "is"'):
            compile_source('''A door has a size (number).
A door can be open.
There is a door called Gate whose size is 1.
Whenever Gate is open:
  Say "open".
''')


class KindsOfKinds(unittest.TestCase):
    def test_subkind_inherits_properties_defaults_adjectives_rules_and_groups(self):
        source = '''A person (plural people) has an age (number).
A person starts with an age of 20.
A person's age is never less than 0.
A person is grown when its age is at least 18.
A knight is a kind of person.
A knight has a purse (money).
A knight starts with a purse of $10.
There is a person called Bard whose age is 15.
There is a knight called Gawain.
Say the number of people.
Say the number of knights.
For each person:
  If the person is a knight:
    Say "{the person} has {the person's purse}".
  Otherwise:
    Say "{the person} is {the person's age}".
If Gawain is grown:
  Say "grown".
'''
        self.assertEqual(run(source), ["2", "1", "Bard is 15", "Gawain has $10", "grown"])

    def test_ghost_is_kind_of_thing_with_no_properties(self):
        source = '''A ghost is a kind of thing.
There is a ghost called Banquo.
If Banquo is a thing and Banquo is a ghost:
  Say Banquo's name.
'''
        self.assertEqual(run(source), ["Banquo"])

    def test_subkind_inherits_parent_rule_and_blocks_also_has_on_parent(self):
        with self.assertRaises(EnglishError):
            run('''A person has an age (number).
A person's age is never less than 0.
A knight is a kind of person.
There is a knight called Bad whose age is -1.
''')
        with self.assertRaises(EnglishError):
            compile_source('''A person has an age (number).
A knight is a kind of person.
A person also has a title (text).
''')

    def test_optional_is_a_kind_narrows_and_checks_presence(self):
        source = '''A panel has a title (text, if any).
A counter is a kind of panel.
A counter has a count (number).
A widget has a holder (panel, if any).
There is a counter called Apples whose count is 7.
There is a widget called Pin whose holder is Apples.
There is a widget called Loose.
If Pin's holder is a counter:
  Say Pin's holder's count.
If Loose's holder is a counter:
  Say "never".
'''
        self.assertEqual(run(source), ["7"])

    def test_subkind_of_page_button_inherits_momentary_is(self):
        output = []
        world = compile_source('''Use the page library.
A view is one of whole or settled.
A filter is a kind of button.
A filter has a view (view).
There is a filter called Everything whose label is "All" and whose view is whole.
Whenever a filter is pressed:
  Say "{the filter's label}: {the filter's view}".
''').run(output.append)
        output.clear()
        page.press(world, world.named["everything"])
        self.assertEqual(output, ["All: whole"])


class InsideAndRemoveInside(unittest.TestCase):
    def test_inside_sets_unique_container_property_and_nests(self):
        source = '''A box has a title (text) and a parent (box, if any).
A jewel has a worth (money) and a box (box).
There is a box called Vault whose title is "Vault".
Inside Vault:
  There is a box called Tray whose title is "Tray".
  Inside Tray:
    There is a jewel called Ruby whose worth is $100.
    Repeat 2 times:
      There is a new jewel whose worth is $50.
Say Tray's parent's title.
Say Ruby's box's title.
Say the total worth of all jewels.
'''
        self.assertEqual(run(source), ["Vault", "Tray", "$200"])

    def test_inside_refuses_explicit_container_property_or_no_match_or_ambiguous(self):
        with self.assertRaises(EnglishError):
            compile_source('''A box has a title (text).
A jewel has a box (box).
There is a box called Vault whose title is "Vault".
Inside Vault:
  There is a jewel called Ruby whose box is Vault.
''')
        with self.assertRaises(EnglishError):
            compile_source('''A box has a title (text).
A pebble has a weight (number).
There is a box called Vault whose title is "Vault".
Inside Vault:
  There is a pebble called Grit whose weight is 1.
''')
        with self.assertRaises(EnglishError):
            compile_source('''A box has a title (text).
A bridge has a start (box) and a finish (box).
There is a box called Vault whose title is "Vault".
Inside Vault:
  There is a bridge called Span.
''')

    def test_inside_does_not_apply_inside_called_verb(self):
        with self.assertRaises(EnglishError):
            compile_source('''A box has a title (text).
A jewel has a box (box).
To make one:
  There is a new jewel.
There is a box called Vault whose title is "Vault".
Inside Vault:
  Make one.
''')

    def test_remove_and_everything_inside_it(self):
        source = '''A shelf (plural shelves) has a label (text).
A row has a shelf (shelf).
A cell has a wording (text) and a row (row).
There is a shelf called Roster whose label is "Roster".
Inside Roster:
  There is a row called First.
  Inside First:
    There is a new cell whose wording is "A".
    There is a new cell whose wording is "B".
Remove Roster and everything inside it.
Say the number of shelves.
Say the number of rows.
Say the number of cells.
'''
        self.assertEqual(run(source), ["0", "0", "0"])

    def test_remove_and_everything_inside_it_is_atomic_on_blocker(self):
        source = '''A shelf (plural shelves) has a label (text).
A row has a shelf (shelf).
A pin has a primary (row) and a backup (row).
There is a shelf called Roster whose label is "Roster".
Inside Roster:
  There is a row called First.
  There is a row called Second.
There is a pin called Marker whose primary is First and whose backup is Second.
Try:
  Remove Roster and everything inside it.
If that fails because of a refused removal:
  Say "blocked".
Say the number of shelves.
Say the number of rows.
'''
        self.assertEqual(run(source), ["blocked", "1", "2"])


class CombinedUse(unittest.TestCase):
    def test_library_and_chapters_in_one_use(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            book = root / "notes"
            book.mkdir()
            (book / "one.english").write_text('Let the greeting be "hello".\n', encoding="utf-8")
            (book / "two.english").write_text('Let the target be "world".\n', encoding="utf-8")
            main = root / "main.english"
            main.write_text('''Use the page library and the one and two chapters of the notes book.
There is a heading called Title whose wording is "{the greeting}, {the target}".
Say Title's wording.
''', encoding="utf-8")
            output = []
            compile_file(main).run(output.append)
            self.assertEqual(output[0], "hello, world")

    def test_chapter_before_library_still_refused(self):
        with self.assertRaises(EnglishError):
            compile_source('Use the layout chapter and the page library.\n')


if __name__ == "__main__":
    unittest.main()
