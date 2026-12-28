import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript.compiler import compile_file
from englishscript.native.build import NativeBuildError, _find_compiler
from englishscript.native.c_program import build_c_program

UNITS = (
    "A kilogram is a unit of mass.\n"
    "A coin is a unit of treasure.\n"
    "A wage is money per time.\n"
)

GOBLINS = UNITS + (
    "A goblin has a nap (time), a born (date), a weight (mass), a wage (wage) and a sum (treasure).\n"
    'A goblin starts with a nap of 2 seconds, a born of the date "2026-01-05", a weight of 3 kilograms, '
    "a wage of $2 per second and a sum of 0 coins.\n"
    'There is a goblin called Nib.\n'
    'There is a new goblin called "Zed".\n'
    "Say Nib's nap.\n"
    "Say Nib's born.\n"
    "Say Nib's weight.\n"
    "Say Nib's wage.\n"
    "Say Nib's sum.\n"
    "Say the total nap of goblins.\n"
)

TOLD = ["2 seconds", "2026-01-05", "3", "2", "0", "4 seconds"]

DRAGON = (
    "A color is one of red or green.\n"
    "A dragon has a hoard (money).\n"
    "There is a dragon called Smaug whose hoard is $5.\n"
    "A revision called extras for dragon:\n"
    "  Add a extra ({}) starting as {}.\n"
    "Install extras.\n"
    "Say Smaug's extra.\n"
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


class StartingValueTests(unittest.TestCase):
    def refused(self, source, *words):
        with self.assertRaises(EnglishError) as caught:
            said(source)
        for wanted in words:
            self.assertIn(wanted, caught.exception.message)

    def test_times_dates_measures_and_rates_start_a_property(self):
        self.assertEqual(said(GOBLINS), TOLD)

    @unittest.skipUnless(have_compiler(), "no C compiler")
    def test_a_built_program_starts_them_too(self):
        with tempfile.TemporaryDirectory() as folder:
            path, built = Path(folder) / "program.english", Path(folder) / "program"
            path.write_text(GOBLINS, encoding="utf-8")
            build_c_program(compile_file(path), built, source_name=str(path), optimize="O0")
            ran = subprocess.run([str(built)], capture_output=True, text=True, encoding="utf-8", timeout=60)
            self.assertEqual(ran.stdout.splitlines(), TOLD)

    def test_a_value_of_the_wrong_kind_is_named_whole(self):
        start = UNITS + "A goblin has a nap (time).\nA goblin starts with a nap of {}.\n"
        self.refused(start.format("2 kilograms"), "but 2 kilograms is a mass")
        self.refused(start.format("nothing"), "but nothing is nothing")
        self.refused(start.format("2026-01-05"), 'A date is written the date "2026-01-05"')

    def test_a_revision_reads_the_same_written_values(self):
        for kind, written, told in (
                ("time", "2 seconds", "2 seconds"), ("time", "-2 minutes", "-120 seconds"),
                ("date", 'the date "2026-02-03"', "2026-02-03"), ("money", "2 USD", "$2"),
                ("color", "green", "green")):
            with self.subTest(written=written):
                self.assertEqual(said(DRAGON.format(kind, written)), [told])

    def test_a_revision_refuses_what_is_not_a_written_value(self):
        self.refused(DRAGON.format("time", "soon"), "A starting value is written out")
        self.refused(DRAGON.format("dragon", "Smaug"), "A starting value is written out")
        self.refused(DRAGON.format("color", "purple"), '"purple" is not one of the colors')
        self.refused(DRAGON.format("number", "2 + 3"), "A starting value is one value written out")
        self.refused(DRAGON.format("date", 'the date "2026-02-30"'), "is not a valid calendar date")


if __name__ == "__main__":
    unittest.main()
