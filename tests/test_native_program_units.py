import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_file, compile_source
from englishscript.native.build import NativeBuildError, _find_compiler
from englishscript.native.c_program import build_c_program, emit_c_program
from englishscript.native.ir import UnsupportedSemanticsError
from englishscript.runtime import BUILTIN_CURRENCIES

ROOT = Path(__file__).resolve().parents[1]

TIME_UNITS = ("millisecond", "second", "minute", "hour", "day", "week")

MEASURES_PROGRAM = '''A metre (plural metres) is a unit of length.
A centimetre (plural centimetres) is 0.01 metres.
A kilometre (plural kilometres) is 1,000 metres.
A kilogram (plural kilograms) is a unit of mass.
A gram (plural grams) is 0.001 kilograms.
A degree (plural degrees) is a unit of angle.
A turn (plural turns) is 360 degrees.
A kelvin (plural kelvins) is an affine unit of temperature.
A degree Celsius (plural degrees Celsius) is 1 kelvin with zero at 273.15 kelvins.
A degree Fahrenheit (plural degrees Fahrenheit) is 5/9 kelvins with zero at 45967/180 kelvins.
A speed is a length per time.
An area is a square length.
A moment is a length * mass.
'''


def have_compiler():
    try:
        _find_compiler(None)
    except NativeBuildError:
        return False
    return True


@unittest.skipUnless(have_compiler(), "no C compiler")
class UnitsProgramTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)

    def assert_same(self, source):
        path = self.folder / "program.english"
        path.write_text(source, encoding="utf-8")
        output = self.folder / "program"
        build_c_program(compile_file(path), output, source_name=str(path), optimize="O1")
        built = self.run_program([str(output)])
        told = self.run_program([sys.executable, "-m", "englishscript", str(path)])
        self.assertEqual((told.stdout, told.stderr, told.returncode), (built.stdout, built.stderr, built.returncode))
        return built

    def run_program(self, command):
        return subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                              stdin=subprocess.DEVNULL, timeout=60)

    def test_builtin_currencies_over_all_ranges(self):
        lines = ["Let huge be 1,000,000,000,000 * 1,000,000,000,000."]
        for code in BUILTIN_CURRENCIES:
            name = code.lower()
            lines += [
                f"Let z_{name} ({code}) be 0 {code}.",
                f"Let n_{name} ({code}) be -12.50 {code}.",
                f"Let tiny_{name} ({code}) be -0.001 {code}.",
                f"Let half_{name} ({code}) be 0.5 {code}.",
                f"Let nhalf_{name} ({code}) be -0.5 {code}.",
                f"Let third_{name} ({code}) be 1 {code} / 3.",
                f"Let thou_{name} ({code}) be 12,345.67 {code}.",
                f"Let nthou_{name} ({code}) be -12,345.67 {code}.",
                f"Let big_{name} ({code}) be 1 {code} * huge.",
                f"Let nbig_{name} ({code}) be -1 {code} * huge.",
                f"Let bigf_{name} ({code}) be big_{name} + 0.50 {code}.",
                f'Say "{{z_{name}}} | {{n_{name}}} | {{tiny_{name}}} | {{half_{name}}} | {{nhalf_{name}}} | {{third_{name}}}".',
                f'Say "{{thou_{name}}} | {{nthou_{name}}} | {{big_{name}}} | {{nbig_{name}}} | {{bigf_{name}}}".',
            ]
        self.assertEqual(0, self.assert_same("\n".join(lines) + "\n").returncode)

    def test_custom_currencies_and_conversions(self):
        source = '''BRL (written "R$") is a currency.
BHD (written "BD") with 3 decimal places is a currency.
KWD with 3 decimal places is a currency.
MIC with 6 decimal places is a currency.
XYZ with 0 decimal places is a currency.
Let huge be 1,000,000,000,000 * 1,000,000,000,000.
Say 0 BRL.
Say R$1,234.50 + 5.50 BRL.
Say -R$0.001.
Say 1.5 BHD.
Say -12,345.6789 BHD.
Say 12,345.6789 KWD.
Say 1.000001 MIC.
Say -0.0000004 MIC.
Say 1,234.5 XYZ.
Say 1 BRL * huge.
Say 10 EUR converted to USD at 1.25.
Say 10 EUR converted to JPY at 160.5.
Let prices be a list of €20, €5 and €10.
Say prices joined with ", ".
Say "{the smallest of prices or else €0} {the largest of prices or else €0} {the average of prices or else €0} {the total of prices}".
If €10 < €20 and €5 is at least €5 and €5 is between €1 and €10:
  Say "ordered".
Say 20 EUR per hour shown per hour.
Say 20 EUR per hour shown per minute.
Say $20 per hour shown per hour.
Let zero rate be 0.
Try:
  Let bad be 10 EUR converted to USD at zero rate.
If that fails:
  Say "bad rate".
'''
        self.assertEqual(0, self.assert_same(source).returncode)

    def test_dates_operations_and_boundaries(self):
        source = '''Let start be the date "0001-01-01".
Let epoch be the date "1970-01-01".
Let leap be the date "2000-02-29".
Let sample be the date "2026-12-09".
Let century be the date "2100-02-28".
Let finish be the date "9999-12-31".
Say "{start} | {epoch} | {leap} | {sample} | {century} | {finish}".
Say 1 day after leap.
Say 1 day before leap.
Say 14 days after sample.
Say 14 days before sample.
Say 1 day after century.
Say the days from start to finish.
Say the days from finish to start.
Say the days from leap to leap.
Say "{the year of sample}-{the month of sample}-{the day of sample} {the weekday of sample}".
Say "{the weekday of start} {the weekday of leap} {the weekday of finish}".
Let raw be "  2026-12-09  ".
Say (raw as a date or else start).
Say ("2025-02-29" as a date or else start).
Say ("not-a-date" as a date or else start).
Let dates be a list of sample, start and finish.
Say "{the smallest of dates or else epoch} {the largest of dates or else epoch}".
If start < leap and sample is between leap and finish and leap is not epoch:
  Say "dates ok".
'''
        self.assertEqual(0, self.assert_same(source).returncode)

    def test_date_errors(self):
        bad_shift = '''Let d be the date "2026-12-09".
Try:
  Say 1.5 days after d.
If that fails:
  Say "bad shift".
'''
        self.assertEqual(0, self.assert_same(bad_shift).returncode)

    def test_time_values_over_all_units_and_ranges(self):
        lines = ["Let huge be 1,000,000,000,000 * 1,000,000,000,000."]
        for unit in TIME_UNITS:
            lines += [
                f"Say 0 {unit}.",
                f"Say 1 {unit}.",
                f"Say -1 {unit}.",
                f"Say (1 {unit}) / 3.",
                f"Say 1,234 {unit}s.",
                f"Say 1 {unit} * huge.",
            ]
        lines += [
            "Say 1.00001 seconds.",
            "Say -0.00001 seconds.",
            "Say 1 minute + 30 seconds.",
            "Say (90 seconds) in minutes.",
            'Say (90 seconds) shown in minutes.',
            "Let spans be a list of 30 minutes, 10 seconds and 1 hour.",
            'Say "{the smallest of spans or else 0 seconds} | {the largest of spans or else 0 seconds} | {the average of spans or else 0 seconds} | {the total of spans}".',
            'If 30 minutes < 1 hour and 1 minute is between 30 seconds and 2 minutes:',
            '  Say "times ok".',
        ]
        self.assertEqual(0, self.assert_same("\n".join(lines) + "\n").returncode)

    def test_measures_over_all_units_and_ranges(self):
        body = '''Let huge be 1,000,000,000,000 * 1,000,000,000,000.
Say 0 metres.
Say 1 metre.
Say -1 metre.
Say (1 metre) / 3.
Say (1234567 metres) / 100.
Say (-1 metre) / 100,000.
Say 12,345 metres.
Say 1 metre * huge.
Say -1 metre * huge.
Say (1 metre * huge + 1 metre) / 3.
Say 2 kilometres in metres.
Say 2 kilometres shown in metres.
Say 500 grams in kilograms.
Say 0.5 turn in degrees.
Say 100 degrees Celsius in kelvins.
Say 0 degrees Celsius shown in degrees Fahrenheit.
Say 32 degrees Fahrenheit shown in degrees Celsius.
Say 100 metres / 10 seconds.
Say (100 metres / 10 seconds) shown in kilometres per hour.
Say (3 metres * 4 metres) shown in square metres.
Say (2 metres * 5 kilograms).
Let lengths be a list of 3 metres, 1 metre and 2 kilometres.
Say "{the smallest of lengths or else 0 metres} | {the largest of lengths or else 0 metres} | {the average of lengths or else 0 metres} | {the total of lengths}".
If 1 metre < 2 kilometres and 50 centimetres is between 0 metres and 1 metre:
  Say "measures ok".
'''
        self.assertEqual(0, self.assert_same(MEASURES_PROGRAM + body).returncode)

    def test_refused_types_and_clock_and_waiting(self):
        refused = [
            ("approximate", "Let x (approximate number) be 1.\nSay x.\n"),
            ("interval", "Let x be from 1 to 2.\nSay x.\n"),
            ("measure interval", MEASURES_PROGRAM + "Let x be from 1 metre to 2 metres.\nSay x.\n"),
            ("wait", "Wait 1 second.\n"),
            ("every", "Let n be 0.\nEvery 1 second until n is 1:\n  Set n to 1.\n"),
            ("try within", "Try within 1 second:\n  Say \"hi\".\nIf that fails:\n  Say \"no\".\n"),
            ("today", "Say today.\n"),
            ("tomorrow", "Say tomorrow.\n"),
            ("yesterday", "Say yesterday.\n"),
        ]
        for label, source in refused:
            with self.subTest(label):
                with self.assertRaisesRegex(UnsupportedSemanticsError, "doesn't support"):
                    emit_c_program(compile_source(source))


if __name__ == "__main__":
    unittest.main()
