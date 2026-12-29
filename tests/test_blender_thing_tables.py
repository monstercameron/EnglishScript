import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript.compiler import compile_file
from englishscript.native.build import NativeBuildError, _find_compiler
from englishscript.native.c_program import build_c_program
from englishscript.rename import rename

KIND = (
    "A goblin has a loot (number), a nap duration (time), a friend (goblin, if any) and a tag (list of text).\n"
    "A goblin starts with a loot of 0.\n"
    "A goblin can be sleepy.\n"
)

HEAD = "There are goblins with a loot and a nap duration, in that order:\n"

HEIST = KIND + HEAD + (
    "  Nib has 0 and 3 seconds.\n"
    "  Pock has 2 and 5 seconds.\n"
    "Say Nib's nap duration.\n"
    "Say the total loot of goblins.\n"
)


def have_compiler():
    try:
        _find_compiler(None)
    except NativeBuildError:
        return False
    return True


def said(source):
    out = []
    compile_source(source).run(out=out.append)
    return out


class ThingTableTests(unittest.TestCase):
    def refused(self, source, words):
        with self.assertRaises(EnglishError) as caught:
            compile_source(KIND + source)
        self.assertIn(words, caught.exception.message)

    def test_each_row_is_a_there_is_sentence(self):
        self.assertEqual(said(HEIST), ["3 seconds", "2"])

    @unittest.skipUnless(have_compiler(), "no C compiler")
    def test_a_built_program_makes_them_too(self):
        with tempfile.TemporaryDirectory() as folder:
            path, built = Path(folder) / "program.english", Path(folder) / "program"
            path.write_text(HEIST, encoding="utf-8")
            build_c_program(compile_file(path), built, source_name=str(path), optimize="O0")
            ran = subprocess.run([str(built)], capture_output=True, text=True, encoding="utf-8", timeout=60)
            self.assertEqual(ran.stdout.splitlines(), ["3 seconds", "2"])

    def test_rows_use_earlier_names_starting_values_and_adjectives(self):
        self.assertEqual(said(KIND + (
            "There are sleepy goblins with a friend, a nap duration and a tag, in that order:\n"
            "  Nib has nothing, 1 second and a list of \"a\" and \"b\".\n"
            "  Pock has Nib, 2 seconds and a list of \"c\".\n"
            "Say Pock's friend.\n"
            "Say Nib's tag joined with \"+\".\n"
            "Say whether Pock is sleepy.\n"
            "Say Pock's loot.\n")), ["Nib", "a+b", "yes", "0"])

    def test_reactions_and_rules_see_each_thing_as_it_is_made(self):
        watch = "Whenever a goblin's loot becomes more than 1:\n  Say \"rich {the goblin}\".\n"
        change = "Say \"made\".\nSet Nib's loot to 0.\nSet Nib's loot to 9.\n"
        table = "There are goblins with a loot and a nap duration, in that order:\n  Nib has 5 and 1 second.\n"
        single = "There is a goblin called Nib whose loot is 5 and whose nap duration is 1 second.\n"
        self.assertEqual(said(KIND + watch + table + change), said(KIND + watch + single + change))
        with self.assertRaises(EnglishError) as caught:
            said(KIND + "A goblin's loot is never more than 9.\n" + HEAD + "  Nib has 10 and 1 second.\n")
        self.assertIn("Nib would break a rule", caught.exception.message)

    def test_a_row_that_does_not_fit_is_refused(self):
        self.refused(HEAD + "  Nib has 0.\n", "Each row gives 2 values, for loot and nap duration")
        self.refused(HEAD + "  Nib has 0, 1 second and 4.\n", "Each row gives 2 values")
        self.refused(HEAD + "  Nib has 1 second and 0.\n", "but 1 second is a length of time")
        self.refused(HEAD + "  Nib has a loot of 0 and 1 second.\n", "A row gives only the values")
        self.refused(HEAD + "  Nib gets 0 and 1 second.\n", 'A row of this table is "<name> has <values>."')
        self.refused(HEAD + "  Nib has 0 and 1 second.\n  Nib has 0 and 1 second.\n", "is already a goblin")
        self.refused("There are goblins with a loot:\n  Nib has 0.\n", "A goblin also needs a nap duration")
        self.refused(HEAD, "nothing is indented under it")

    def test_one_column_has_no_order_to_say(self):
        table = "There are goblins with a nap duration:\n  Nib has 1 second.\n  Pock has 2 seconds.\n"
        self.assertEqual(said(KIND + table + "Say Pock's nap duration.\n"), ["2 seconds"])
        self.refused("There are goblins with a nap duration, in that order:\n  Nib has 1 second.\n",
                     'Write: "There are goblins with a nap duration:"')
        self.refused("There are goblins with a loot and a nap duration:\n  Nib has 0 and 1 second.\n",
                     'followed by ", in that order:"')
        self.refused("There are goblins with a nap duration:\n  Nib has 1 second and 2 seconds.\n",
                     "Each row gives one value, for nap duration.")

    def test_a_table_stands_where_there_is_stands(self):
        self.refused("If 1 is 1:\n  There are goblins with a nap duration:\n    Nib has 1 second.\n",
                     "This definition belongs at the top level")

    def test_renaming_reaches_the_heading_and_the_rows(self):
        renamed = rename(HEIST, "nap duration", "rest")
        self.assertIn("with a loot and a rest, in that order:", renamed)
        self.assertIn("  Grub has 0 and 3 seconds.", rename(HEIST, "Nib", "Grub"))


if __name__ == "__main__":
    unittest.main()
