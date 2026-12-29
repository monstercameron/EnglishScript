import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError


class TickMemoryTests(unittest.TestCase):
    def output(self, source):
        result = []
        compile_source(source).run(out=result.append, simulated=True)
        return result

    def test_initial_and_subsequent_tick_values(self):
        source = ('Let ticks be 0.\n'
                  'Every 1 second until ticks is 2:\n'
                  '  Add 1 to ticks.\n'
                  '  Say the value of ticks at the start of this tick.\n')
        self.assertEqual(self.output(source), ['0', '1'])

    def test_simultaneous_property_and_variable_snapshot(self):
        source = ('A tank has a level (number).\n'
                  'There is a tank called Vessel whose level is 10.\n'
                  'Let count be 0.\n'
                  'Every 1 second until count is 1:\n'
                  '  Set Vessel\'s level to 20.\n'
                  '  Add 1 to count.\n'
                  '  Say the value of Vessel\'s level at the start of this tick.\n'
                  '  Say the value of count at the start of this tick.\n'
                  '  Say the value of Vessel\'s level at the start of this tick.\n')
        self.assertEqual(self.output(source), ['10', '0', '10'])

    def test_previous_value_survives_suspension(self):
        source = ('Let count be 0.\n'
                  'Every 1 second until count is 1:\n'
                  '  Add 1 to count.\n'
                  '  Wait for 2 seconds.\n'
                  '  Say the value of count at the start of this tick.\n')
        self.assertEqual(self.output(source), ['0'])

    def test_simultaneous_clocks_keep_separate_snapshots(self):
        source = ('Let alpha be 0.\nLet beta be 0.\nLet total be 0.\n'
                  'Meanwhile:\n  Every 1 second until alpha is 1:\n'
                  '    Add 1 to alpha.\n    Add 1 to total.\n    Wait for 2 seconds.\n'
                  '    Say the value of total at the start of this tick.\n'
                  'Every 2 seconds until beta is 1:\n'
                  '  Add 1 to beta.\n  Add 1 to total.\n'
                  '  Say the value of total at the start of this tick.\n')
        self.assertEqual(self.output(source), ['1', '0'])

    def test_cancelled_tick_rolls_back(self):
        source = ('Let count be 0.\nTry within 2 seconds:\n'
                  '  Every 1 second until count is 1:\n'
                  '    Add 1 to count.\n    Wait for 5 seconds.\n'
                  '    Say the value of count at the start of this tick.\n'
                  'If that fails because of a timeout:\n  Say "cancelled".\nSay count.\n')
        self.assertEqual(self.output(source), ['cancelled', '0'])

    def test_previous_outside_tick_is_refused(self):
        for source in ('Let x be 1.\nSay the value of x at the start of this tick.',
                       'Let x be 1.\nEvery 1 second until the value of x at the start of this tick is 1:\n  Say "x".'):
            with self.subTest(source=source), self.assertRaises(EnglishError):
                compile_source(source)

    def test_variable_created_within_tick_is_refused(self):
        source = ('Let x be 0.\nEvery 1 second until x is 1:\n'
                  '  Let temporary be 2.\n  Say the value of temporary at the start of this tick.\n  Add 1 to x.\n')
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_snapshot_works_in_arithmetic_and_conditions(self):
        source = ('Let count be 0.\nEvery 1 second until count is 1:\n'
                  '  Add 1 to count.\n'
                  '  If the value of count at the start of this tick + 1 is 1:\n'
                  '    Say the value of count at the start of this tick + 5.\n')
        self.assertEqual(self.output(source), ['5'])

    def test_ordinary_value_of_is_not_intercepted(self):
        source = ('To work out the value (number) of an amount (number):\n'
                  '  The answer is the amount + 1.\n'
                  'Let count be 0.\nEvery 1 second until count is 1:\n'
                  '  Add 1 to count.\n'
                  '  Say the value of 3 + the value of count at the start of this tick.\n')
        self.assertEqual(self.output(source), ['4'])

    def test_interleaved_ticks_observe_separate_start_values(self):
        source = ('Let alpha be 0.\nLet beta be 0.\nLet total be 0.\n'
                  'Meanwhile:\n  Every 1 second until alpha is 1:\n'
                  '    Add 1 to alpha.\n    Add 1 to total.\n    Wait for 2 seconds.\n'
                  '    Say total.\n    Say the value of total at the start of this tick.\n'
                  'Every 2 seconds until beta is 1:\n'
                  '  Add 1 to beta.\n  Add 1 to total.\n'
                  '  Say total.\n  Say the value of total at the start of this tick.\n')
        self.assertEqual(self.output(source), ['2', '1', '2', '0'])

    def test_confidential_value_remains_protected(self):
        source = ('A patient has a confidential diagnosis (text).\n'
                  'There is a patient called Pat whose diagnosis is "secret".\n'
                  'Let ticks be 0.\nEvery 1 second until ticks is 1:\n'
                  '  Judge "Q" about the value of Pat\'s diagnosis at the start of this tick and let answer (percent) be the chance.\n'
                  '  Add 1 to ticks.\n')
        with self.assertRaisesRegex(EnglishError, 'private'):
            compile_source(source)


if __name__ == '__main__':
    unittest.main()
