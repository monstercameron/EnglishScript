import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source


ONE = "(list of at most 1 text)"
VAULT = "There is a door called Vault whose needs is 4.\n"
ADD = 'Add "a" to Vault\'s log.\n'
COUNT = "Say the number of items in Vault's log.\n"
TOO_MANY = "at most 1 item"

BOOK = """An entry has a permanent sequence (number).
A book has a tag (text) and some entries (append-only list of entries, unique by sequence).
There is a book called Ledger whose tag is "a".
There is an entry called First whose sequence is 1.
There is an entry called Second whose sequence is 2.
There is an entry called Twin whose sequence is 1.
Add First to Ledger's entries.
"""


class LimitCase(unittest.TestCase):
    def run_program(self, source, output=None, folder=None):
        output = [] if output is None else output
        name = str(Path(folder, "main.english")) if folder else None
        compile_source(source, folder=folder, name=name).run(output.append)
        return output

    def stopped(self, source, *words, folder=None):
        output = []
        with self.assertRaises(EnglishError) as caught:
            self.run_program(source, output, folder)
        self.assertEqual(caught.exception.stage, "run", caught.exception.message)
        for word in words:
            self.assertIn(word, caught.exception.message)
        return output

    def refused(self, source, *words):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        for word in words:
            self.assertIn(word, caught.exception.message)


class EveryPositionTests(LimitCase):
    def test_a_limit_holds_wherever_the_property_stands(self):
        declarations = {
            "first": f"A door has a log {ONE} and a needs (number).\n",
            "last": f"A door has a needs (number) and a log {ONE}.\n",
            "middle": f"A door has a needs (number), a log {ONE} and some tags (list of text).\n",
            "comma": f"A door has a needs (number), some tags (list of text), and a log {ONE}.\n",
            "also": f"A door has a needs (number).\nA door also has a log {ONE}.\n",
            "block": f"A door has:\n  A needs (number).\n  A log {ONE}.\n",
            "plural": f"A door (plural doorways) has a needs (number) and a log {ONE}.\n",
            "capitals": "A door has a needs (number) and a log (List Of At Most 1 text).\n",
            "optional": "A door has a needs (number) and a log (queue of at most 1 text).\n",
        }
        for name, declaration in declarations.items():
            with self.subTest(name):
                self.assertEqual(self.stopped(declaration + VAULT + ADD + COUNT + ADD, TOO_MANY), ["1"])

    def test_a_private_list_keeps_its_limit(self):
        self.stopped(f"A door has a needs (number) and a private log {ONE}.\n" + VAULT + ADD + ADD, "break a rule")

    def test_a_subkind_keeps_the_limits_of_its_kind(self):
        self.stopped(f"A door has a needs (number) and a log {ONE}.\nA gate is a kind of door.\n"
                     + VAULT.replace("a door", "a gate") + ADD + ADD, TOO_MANY)

    def test_every_way_of_changing_the_list_is_checked(self):
        door = f"A door has a needs (number) and a log {ONE}.\n"
        pair = 'Let pair be a list of "a" and "b".\n'
        for change in ("Set Vault's log to pair.\n", "Add each of pair to Vault's log.\n",
                       "Keep each door's log as pair.\n"):
            with self.subTest(change):
                self.stopped(door + VAULT + pair + change, TOO_MANY)
        for making in ("There is a door called Side whose needs is 1 and whose log is pair.\n",
                       "Let side be a new door whose needs is 1 and whose log is pair.\n"):
            with self.subTest(making):
                self.stopped(door + pair + making, TOO_MANY)

    def test_a_failed_attempt_puts_the_list_back(self):
        self.assertEqual(self.run_program(
            f"A door has a needs (number) and a log {ONE}.\n" + VAULT
            + "Try:\n  " + ADD + "  " + ADD + 'If that fails:\n  Say "full".\n' + COUNT), ["full", "0"])

    def test_distinct_items_with_and_without_a_number(self):
        for limit in ("(list of at most 3 distinct text)", "(list of distinct text)"):
            with self.subTest(limit):
                self.stopped(f"A door has a needs (number) and a log {limit}.\n" + VAULT + ADD + ADD,
                             "must contain distinct items")

    def test_a_verb_that_never_fails_must_leave_room(self):
        door = f"A door has a needs (number) and a log {ONE}.\n" + VAULT
        verb = 'To fill a door:\n  This verb never fails.\n{}Fill Vault.\nFill Vault.\n' + COUNT
        self.refused(door + verb.format('  Add "a" to the door\'s log.\n'), "can fail", TOO_MANY)
        guarded = '  If the number of items in the door\'s log is less than 1:\n    Add "a" to the door\'s log.\n'
        self.assertEqual(self.run_program(door + verb.format(guarded)), ["1"])


class AppendOnlyTests(LimitCase):
    def test_items_stay_and_come_one_at_a_time(self):
        for change in ("Remove First from Ledger's entries.\n", "Set Ledger's entries to a list of Second.\n"):
            with self.subTest(change):
                self.stopped(BOOK + change, "must keep every item it has")
        self.stopped(BOOK + "Add Twin to Ledger's entries.\n", "unique by sequence")
        self.stopped(BOOK + "Remove First.\n", "I can't remove First")
        self.assertEqual(self.run_program(
            BOOK + "Add Second to Ledger's entries.\nSay the number of items in Ledger's entries.\n"), ["2"])

    def test_undoing_an_addition_names_the_rule_it_would_break(self):
        self.stopped(BOOK.replace("Add First", "Let saved be a snapshot of the world.\nAdd First")
                     + "Let patch be the differences from saved to the world.\nReverse patch on the world.\n",
                     "A book's entries must keep every item it has")

    def test_the_key_has_to_tell_items_apart_for_good(self):
        self.refused(BOOK.replace("a permanent sequence", "a sequence"), "can be changed later")
        self.refused(BOOK.replace("unique by sequence", "unique by page"), 'no "page"')
        self.refused("A book has some entries (append-only list of text, unique by page).\n", "things or records")
        self.refused(BOOK.replace(", unique by sequence", ""), "what tells its items apart")


class RefusedElsewhereTests(LimitCase):
    def test_a_limit_that_would_not_be_kept_is_refused(self):
        for source in (
            f"A note is a record with a page (number) and some marks {ONE}.\n",
            f'To go with a log {ONE}:\n  Say "a".\n',
            "A door has a log (set of at most 1 text).\n",
            "A door has a log (list of at least 1 text).\n",
            "A door has a log (list of at most one text).\n",
            "A door has a log (list of lists of at most 2 text).\n",
            "A door has a log (map from text to list of at most 2 text).\n",
            "Use structured English.\nA door has a historical log (list of at most 1 text).\n",
        ):
            with self.subTest(source):
                self.refused(source)


class UpgradeTests(LimitCase):
    CHAPTER = ("This chapter shares only door, stamp.\n"
               f"A door has a needs (number) and a log {ONE}.\n"
               'To stamp a door:\n  Add "a" to the door\'s log.\n')

    def upgraded(self, first, second, main):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        Path(folder.name, "calc.english").write_text(first, encoding="utf-8")
        Path(folder.name, "calc_v2.english").write_text(second, encoding="utf-8")
        return self.stopped("Use the calc chapter.\n" + main, folder=folder.name)

    def test_a_limit_goes_on_through_a_replacement(self):
        replace = 'Replace the calc chapter with "calc_v2.english".\n'
        self.assertEqual(self.upgraded(self.CHAPTER, self.CHAPTER,
                                       VAULT + "Stamp Vault.\n" + replace + COUNT + "Stamp Vault.\n"), ["1"])
        self.upgraded(self.CHAPTER, self.CHAPTER.replace("at most 1", "at most 2"), VAULT + replace)

    def test_an_append_only_list_remembers_across_a_replacement(self):
        chapter = ("This chapter shares only entry, book, wipe.\n" + "\n".join(BOOK.splitlines()[:2])
                   + "\nTo wipe a book with an entry:\n  Set the book's entries to a list of the entry.\n")
        main = ("\n".join(BOOK.splitlines()[2:]) + '\nReplace the calc chapter with "calc_v2.english".\n'
                'Say "replaced".\nWipe Ledger with Second.\nSay "wiped".\n')
        self.assertEqual(self.upgraded(chapter, chapter, main), ["replaced"])

    def test_a_limit_follows_a_renamed_property(self):
        self.stopped(f"A door has a needs (number) and a log {ONE}.\n" + VAULT
                     + "A revision called wider for door:\n  Rename log to marks.\nInstall wider.\n"
                     + ADD.replace("log", "marks") * 2, TOO_MANY)


if __name__ == "__main__":
    unittest.main()
