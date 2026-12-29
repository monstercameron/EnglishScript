import pathlib
import tempfile
import unittest

from englishscript import EnglishError, compile_source


def ran(source, **kwargs):
    out = []
    compile_source(source).run(out=out.append, **kwargs)
    return out


WARD = '''Use structured English.
A patient has a private illness (text) and a ward (text).
There is a patient called Ann whose illness is "flu" and whose ward is "A".
There is a patient called Bob whose illness is "cold" and whose ward is "A".
Let everyone be all patients.
'''


class GroupingAList(unittest.TestCase):
    def test_grouping_by_a_private_property_names_the_sentence(self):
        source = WARD + '''For each batch of everyone grouped by illness:
  Say "one".
'''
        with self.assertRaisesRegex(EnglishError, 'Grouping by the private property "illness"') as caught:
            compile_source(source)
        self.assertIn("line 6", caught.exception.render())

    def test_a_name_that_ends_like_another_kind_does_not_change_the_refusal(self):
        source = '''A guest has a table (number).
A member has a private table (number).
There is a member called Ann whose table is 4321.
Let old guests be all members whose table is 4321.
For each batch of the old guests grouped by table:
  Say "{batch's key}: {the number of items in batch's items}".
'''
        with self.assertRaisesRegex(EnglishError, 'Grouping by the private property "table"') as caught:
            compile_source(source)
        self.assertEqual(caught.exception.line.number, 5)
        self.assertNotIn("esgroup", caught.exception.render())

    def test_a_list_made_with_all_can_be_grouped(self):
        source = WARD + '''For each batch of everyone grouped by ward:
  Say "{batch's key}: {the number of items in batch's items}".
'''
        self.assertEqual(ran(source), ["A: 2"])


class TheShortFormsInThePageGuide(unittest.TestCase):
    def test_a_level_heading_can_be_written_inside_a_holder(self):
        source = '''Use the page library.
There is a navigation called Top Nav.
Inside Top Nav:
  A level 2 heading saying "Menu".
'''
        world = compile_source(source).run(out=lambda _: None)
        headings = [thing for thing in world.things["heading"]]
        self.assertEqual([(t.fields["level"], t.fields["wording"]) for t in headings], [(2, "Menu")])


class RefusalsNameWhatTheProgramWrote(unittest.TestCase):
    def test_a_forgettable_value_in_brackets_is_about_forgettable_data(self):
        source = '''Use structured English.
A person has a forgettable note (text, if any).
There is a person called Alice whose note is "x".
Say whether (Alice's note is nothing).
'''
        with self.assertRaisesRegex(EnglishError, "Forgettable data cannot control a branch"):
            compile_source(source)

    def test_forgettable_and_expiring_mean_the_same_without_the_header(self):
        declared = 'A code has a forgettable digest (text, if any), expiring after 5 seconds.\n'
        made = 'There is a code called C whose digest is "x".\n'
        world = compile_source(declared + made + "Wait for 6 seconds.\n").run(out=lambda _: None, simulated=True)
        self.assertIsNone(world.things["code"][0].fields["digest"])
        with self.assertRaisesRegex(EnglishError, "Forgettable data cannot be shown"):
            compile_source(declared + made + "Say C's digest.\n")
        self.assertEqual(ran(declared + made + "Forget C's digest.\nSay \"ok\".\n"), ["ok"])

    def test_a_forgettable_property_is_never_just_part_of_a_name(self):
        with self.assertRaisesRegex(EnglishError, "declared on one line"):
            compile_source("A code has:\n  A forgettable digest (text, if any).\n")

    def test_a_single_use_value_in_suppose_is_not_called_try(self):
        source = '''EnglishScript 1.41.
A pass is a single-use record with a code (text).
To redeem an entry (consuming pass):
  This verb produces no external effects.
  Let c be the entry's code.
Let ticket be a pass whose code is "A1".
Suppose:
  Redeem ticket.
Redeem ticket.
'''
        with self.assertRaisesRegex(EnglishError, '"Suppose:"') as caught:
            compile_source(source)
        self.assertNotIn('"Try:"', caught.exception.message)

    def test_interpret_can_set_a_property_that_may_hold_nothing(self):
        source = '''A booking has a day (date, if any).
There is a booking called B whose day is nothing.
Interpret "next Thursday" as a date using a model and set B's day to the result.
If B's day is not nothing:
  Say "{B's day}".
'''
        self.assertEqual(ran(source, model=lambda *_: '"2026-12-31"'), ["2026-12-31"])

    def test_interpret_into_a_property_that_always_has_a_value_is_explained(self):
        source = '''A booking has a day (date).
There is a booking called B whose day is the date "2026-01-01".
Interpret "next Thursday" as a date using a model and set B's day to the result.
'''
        with self.assertRaisesRegex(EnglishError, 'may give nothing, so "B\'s day" cannot hold it'):
            compile_source(source)

    def test_restoring_across_recorded_history_says_why(self):
        source = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $10.
Let saved be a snapshot of the world.
Set Alice's salary to $50, effective on the date "2025-01-01", recorded on the date "2025-01-02".
Restore the world to saved.
'''
        with self.assertRaisesRegex(EnglishError, "history is never rewound"):
            ran(source)

    def test_restoring_something_that_is_not_a_snapshot_asks_for_one(self):
        with self.assertRaisesRegex(EnglishError, "needs a world snapshot, but P is a plain number") as caught:
            compile_source("Let P be 3.\nRestore the world to P.\n")
        self.assertIn("snapshot of the world", caught.exception.hint)

    def test_a_private_name_of_another_file_is_shown_as_written(self):
        chapter = ('This chapter shares only width.\nLet width be 2.\nA patient has a private illness (text).\n'
                   'There is a patient called Ann whose illness is "flu".\nLet x be 0.\n'
                   'If Ann\'s illness is "flu":\n  Set x to 1.\n')
        with tempfile.TemporaryDirectory() as folder:
            (pathlib.Path(folder) / "other.english").write_text(chapter)
            with self.assertRaises(EnglishError) as caught:
                compile_source("Use the other chapter.\nLet x be 5.\nSay x.\n", pathlib.Path(folder))
        self.assertIn('Changing "x" runs only', caught.exception.message)

    def test_a_two_word_name_in_spanish_is_told_that_names_are_one_word(self):
        source = ('Este programa está escrito en español.\nSea valor (número) igual a 1.\n'
                  'Sea valor doble (número) igual a valor más valor.\n')
        with self.assertRaisesRegex(EnglishError, "son dos"):
            compile_source(source)

    def test_a_sentence_that_only_names_its_result_says_so(self):
        source = '''A tally has a gist (text).
There is a tally called T whose gist is "".
Summarize T's gist and set T's gist to the result.
'''
        with self.assertRaisesRegex(EnglishError, 'then write "Set T\'s gist to <name>."'):
            compile_source(source)


if __name__ == "__main__":
    unittest.main()
