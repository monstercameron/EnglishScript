import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source, run_source


class BitemporalCorrectionsTests(unittest.TestCase):
    def test_retroactive_correction_keeps_old_version_and_distinguishes_as_of_and_as_recorded_on(self):
        source = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01", by "Clerk".
Correct Alice's salary to $90,000, effective on the date "2025-01-01", recorded on the date "2025-01-15", by "Auditor".
Say Alice's salary as of the date "2025-01-05".
Say Alice's salary as of the date "2025-01-05", as recorded on the date "2025-01-10".
Say Alice's salary as recorded on the date "2025-01-10".
Say Alice's salary as recorded on the date "2025-01-15".
Let recorded salary be Alice's salary as recorded on the date "2025-01-10".
Say recorded salary or else $0.
Let audit be the history of Alice's salary.
Let fixes be the corrections of Alice's salary.
Say the number of items in audit.
Say the number of items in fixes.
Say the asserted actor of the last of (fixes in order of sequence).
'''
        output = []
        run_source(source, out=output.append)
        self.assertEqual(output, ['$90,000', '$80,000', '$80,000', '$90,000', '$80,000', '2', '1', 'Auditor'])

    def test_correction_requires_prior_entry_and_retroactive_effective_date(self):
        no_prior = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Correct Alice's salary to $90,000, effective on the date "2025-01-01", recorded on the date "2025-01-15", by "Auditor".
'''
        with self.assertRaisesRegex(EnglishError, 'existing historical entry'):
            run_source(no_prior, out=lambda _text: None)

        future_effective = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01".
Correct Alice's salary to $90,000, effective on the date "2025-06-01", recorded on the date "2025-01-15".
'''
        with self.assertRaisesRegex(EnglishError, 'effective date after its recorded date'):
            compile_source(future_effective)

    def test_recorded_time_never_goes_backwards_at_compile_time_or_runtime(self):
        straight_line = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-15".
Correct Alice's salary to $90,000, effective on the date "2025-01-01", recorded on the date "2025-01-02".
'''
        with self.assertRaisesRegex(EnglishError, 'cannot move backwards'):
            compile_source(straight_line)

        caught_in_try = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-15".
Try:
  Correct Alice's salary to $90,000, effective on the date "2025-01-01", recorded on the date "2025-01-02".
If that fails:
  Say "refused backwards".
Say Alice's salary as of the date "2025-01-05".
'''
        output = []
        run_source(caught_in_try, out=output.append)
        self.assertEqual(output, ['refused backwards', '$80,000'])

    def test_failed_try_rolls_back_monotonic_clock_for_later_valid_writes(self):
        source = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01".
Try:
  Correct Alice's salary to $95,000, effective on the date "2025-01-01", recorded on the date "2025-01-20".
  Fail because "abort".
If that fails:
  Say "aborted".
Correct Alice's salary to $85,000, effective on the date "2025-01-01", recorded on the date "2025-01-10".
Say Alice's salary as of the date "2025-01-05".
Say Alice's salary as recorded on the date "2025-01-05".
'''
        output = []
        run_source(source, out=output.append)
        self.assertEqual(output, ['aborted', '$85,000', '$80,000'])

    def test_independent_holders_keep_separate_monotonic_clocks(self):
        source = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
There is a worker called Bob whose salary is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-20".
Set Bob's salary to $70,000, effective on the date "2025-01-01", recorded on the date "2025-01-05".
Say Alice's salary as of the date "2025-01-10".
Say Bob's salary as of the date "2025-01-10".
'''
        output = []
        run_source(source, out=output.append)
        self.assertEqual(output, ['$80,000', '$70,000'])

    def test_forgotten_value_cannot_enter_or_return_through_historical_property(self):
        allowed_separate = '''Use structured English.
A patient has a forgettable note (text, if any).
A worker has a historical title (text).
There is a patient called Pat whose note is "private".
There is a worker called Alice whose title is "Junior".
Set Alice's title to "Senior", effective on the date "2025-01-01", recorded on the date "2025-01-01".
Forget Pat's note.
Say Alice's title as of the date "2025-01-02".
'''
        output = []
        world = run_source(allowed_separate, out=output.append)
        self.assertEqual(output, ['Senior'])
        pat = next(thing for thing in world.named.values() if thing.name == 'Pat')
        self.assertIsNone(pat.fields['note'])

        forbidden_copy = '''Use structured English.
A patient has a forgettable note (text, if any).
A worker has a historical summary (text, if any).
There is a patient called Pat whose note is "secret".
There is a worker called Alice whose summary is nothing.
Set Alice's summary to Pat's note, effective on the date "2025-01-01", recorded on the date "2025-01-01".
'''
        with self.assertRaises(EnglishError):
            compile_source(forbidden_copy)

    def test_cli_entry_point_runs_retroactive_correction_program(self):
        source = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01", by "Clerk".
Correct Alice's salary to $90,000, effective on the date "2025-01-01", recorded on the date "2025-01-15", by "Auditor".
Say Alice's salary as of the date "2025-01-05".
Say Alice's salary as of the date "2025-01-05", as recorded on the date "2025-01-10".
'''
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / 'payroll.english'
            script.write_text(source, encoding='utf-8')
            completed = subprocess.run(
                [sys.executable, '-m', 'englishscript', str(script)],
                capture_output=True,
                text=True,
                check=True,
            )
        self.assertEqual(completed.stdout.splitlines(), ['$90,000', '$80,000'])

    def test_two_historical_properties_live_in_one_program(self):
        source = '''Use structured English.
A worker has a historical salary (money) and a historical grade (number).
There is a worker called Alice whose salary is $0 and whose grade is 1.
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01".
Set Alice's grade to 3, effective on the date "2025-01-01", recorded on the date "2025-01-02".
Say Alice's salary as of the date "2025-02-01".
Say Alice's grade as of the date "2025-02-01".
'''
        output = []
        run_source(source, out=output.append)
        self.assertEqual(output, ['$80,000', '3'])


class RetroactiveReactionTests(unittest.TestCase):
    KIND = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
'''
    REACTION = '''Whenever a worker's salary is retroactively changed:
  Say "Back pay from {the effective date} for {the worker's name}: {the worker's salary}".
'''
    ON_TIME = 'Set Alice\'s salary to $80, effective on the date "2025-01-01", recorded on the date "2025-01-01".\n'
    LATE = 'Correct Alice\'s salary to $90, effective on the date "2025-01-01", recorded on the date "2025-01-15".\n'

    def test_only_a_change_for_a_past_date_is_announced(self):
        output = []
        run_source(self.KIND + self.REACTION + self.ON_TIME + self.LATE, out=output.append)
        self.assertEqual(output, ['Back pay from 2025-01-01 for Alice: $90'])

    def test_a_reaction_that_cannot_be_followed_is_refused(self):
        loop = 'Whenever a worker\'s salary is retroactively changed:\n  ' + self.LATE.replace("Alice's", "the worker's")
        cases = (
            (self.KIND + self.ON_TIME + self.REACTION, 'before the first sentence'),
            (self.KIND + self.REACTION + self.REACTION, 'only once'),
            (self.KIND + self.REACTION.replace("salary is", "height is"), 'not a historical property'),
            (self.KIND + loop, 'cannot change salary again'),
        )
        for source, message in cases:
            with self.subTest(message=message):
                with self.assertRaisesRegex(EnglishError, message):
                    compile_source(source)

    def test_a_reaction_in_another_file_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, 'pay.english').write_text(self.KIND + self.REACTION, encoding='utf-8')
            main = 'Use structured English.\nUse the pay chapter.\n' + self.ON_TIME
            with self.assertRaisesRegex(EnglishError, 'same file'):
                compile_source(main, folder=folder)


if __name__ == '__main__':
    unittest.main()
