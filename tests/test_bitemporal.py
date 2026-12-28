import unittest
import tempfile
from pathlib import Path
from datetime import date, timedelta
from unittest.mock import patch

from englishscript import compile_source, run_source
from englishscript.lexer import EnglishError


def lower(source):
    return source


class BitemporalHistoryTests(unittest.TestCase):
    def test_effective_and_recorded_as_of_and_retroactive_correction(self):
        source = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01", by "Clerk".
Set Alice's salary to $95,000, effective on the date "2025-07-01", recorded on the date "2025-01-10", by "Clerk".
Set Alice's salary to $90,000, effective on the date "2025-01-01", recorded on the date "2025-01-15", by "Auditor".
Let March salary be Alice's salary as of the date "2025-03-01".
Say March salary or else $0.
Let January tenth salary be Alice's salary as of the date "2025-01-05", as known on the date "2025-01-10".
Say January tenth salary or else $0.
Say Alice's salary as of the date "2025-08-01".
Let before history be Alice's salary as of the date "2024-12-31".
Say whether before history is nothing.
Say Alice's salary.
Let audit be the history of Alice's salary.
Say the number of items in audit.
Say the asserted actor of the last of (audit in order of sequence).
'''
        generated = lower(source)
        compile_source(generated)
        output = []
        run_source(generated, out=output.append)
        self.assertEqual(output, ['$90,000', '$80,000', '$95,000', 'yes', '$95,000', '3', 'Auditor'])

    def test_effective_values_are_ordered_not_source_write_order(self):
        source = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Set Alice's salary to $95,000, effective on the date "2025-07-01", recorded on the date "2025-01-01".
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-02".
Say Alice's salary as of the date "2025-08-01".
Say Alice's salary.
'''
        output = []
        run_source(lower(source), out=output.append)
        self.assertEqual(output, ['$95,000', '$95,000'])

    def test_same_effective_and_recorded_time_is_idempotent_or_a_collision(self):
        repeated = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01".
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01".
Let audit be the history of Alice's salary.
Say the number of items in audit.
'''
        output = []
        run_source(lower(repeated), out=output.append)
        self.assertEqual(output, ['1'])

        collision = repeated.replace('$80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01".\nSet Alice\'s salary to $80,000', '$80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01".\nSet Alice\'s salary to $90,000', 1)
        with self.assertRaises(EnglishError) as caught:
            run_source(lower(collision), out=lambda _: None)
        self.assertIn('collide', caught.exception.message)

    def test_failed_correction_rolls_back_the_historical_log(self):
        source = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01".
Try:
  Set Alice's salary to $90,000, effective on the date "2025-01-01", recorded on the date "2025-01-02".
  Fail because "rollback".
If that fails:
  Say "rolled back".
Say Alice's salary as of the date "2025-01-01", as known on the date "2025-01-10".
Let audit be the history of Alice's salary.
Say the number of items in audit.
'''
        output = []
        run_source(source, out=output.append)
        self.assertEqual(output, ['rolled back', '$80,000', '1'])

    def test_malformed_dates_and_nonhistorical_as_of_queries_are_refused(self):
        malformed = '''Use structured English.
A worker has a historical salary (money).
Set Alice's salary to $80,000, effective on the date "2025-02-30", recorded on the date "2025-01-01".
'''
        with self.assertRaises(EnglishError):
            compile_source(lower(malformed))

        ordinary = '''A worker has a salary (money).
Say Alice's salary as of the date "2025-01-01".
'''
        with self.assertRaises(EnglishError):
            compile_source(ordinary)

    def test_historical_write_still_obeys_existing_writer_authority(self):
        source = '''Use structured English.
Only deposit may change a worker's salary after creation.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
To deposit into a worker:
  Set worker's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01".
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01", by "Admin".
'''
        with self.assertRaisesRegex(EnglishError, 'Only "deposit" may change'):
            compile_source(lower(source))

    def test_plain_set_cannot_bypass_historical_log(self):
        source = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Set Alice's salary to $80,000.
'''
        with self.assertRaisesRegex(EnglishError, 'needs an effective date'):
            compile_source(source)

    def test_recorded_dates_cannot_be_future_or_move_backwards(self):
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        future = f'''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "{tomorrow}".
'''
        with self.assertRaisesRegex(EnglishError, 'cannot be recorded in the future'):
            run_source(future, out=lambda _: None)

        backwards = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-15".
Set Alice's salary to $90,000, effective on the date "2025-01-01", recorded on the date "2025-01-02".
'''
        with self.assertRaisesRegex(EnglishError, 'cannot move backwards'):
            run_source(backwards, out=lambda _: None)

    def test_future_effective_value_does_not_become_current_early(self):
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        source = f'''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Set Alice's salary to $90,000, effective on the date "{tomorrow}".
Say Alice's salary.
Say Alice's salary as of the date "{tomorrow}".
'''
        output = []
        run_source(source, out=output.append)
        self.assertEqual(output, ['$0', '$90,000'])

    def test_current_value_refreshes_when_today_crosses_effective_date(self):
        current_date = [date(2025, 1, 1)]
        source = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Set Alice's salary to $90,000, effective on the date "2025-01-02", recorded on the date "2025-01-01".
If 1 is 2:
  Say "impossible".
Otherwise if Alice's salary is $0:
  Say "unchanged".
Otherwise:
  Say "unexpected".
Say Alice's salary + $1,000.
Let next salary be Alice's salary + $1,000.
Say next salary.
'''
        output = []

        def collect(value):
            output.append(value)
            if len(output) == 1:
                current_date[0] = date(2025, 1, 3)

        with patch('englishscript.compiler.today_date', side_effect=lambda world=None: current_date[0]):
            run_source(source, out=collect)
        self.assertEqual(output, ['unchanged', '$91,000', '$91,000'])

    def test_loop_guard_reloads_the_current_historical_value_each_iteration(self):
        source = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $50.
Let attempts be 0.
While Alice's salary is less than $100:
  Add 1 to attempts.
  Set Alice's salary to $100, effective on the date "2026-01-01".
Say attempts.
Say Alice's salary.
'''
        output = []
        run_source(source, out=output.append)
        self.assertEqual(output, ['1', '$100'])

    def test_optional_owner_guard_runs_before_the_historical_read(self):
        source = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $50.
Let selected worker (worker, if any) be nothing.
If selected worker is not nothing and selected worker's salary is less than $100:
  Say "unexpected".
Otherwise:
  Say "guarded".
'''
        output = []
        run_source(source, out=output.append)
        self.assertEqual(output, ['guarded'])

    def test_arithmetic_mutations_of_historical_values_are_rejected(self):
        for sentence in (
            "Add $10 to Alice's salary.",
            "Subtract $10 from Alice's salary.",
            "Multiply Alice's salary by 2.",
            "Divide Alice's salary by 2.",
        ):
            source = f'''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $50.
{sentence}
'''
            with self.subTest(sentence=sentence), self.assertRaisesRegex(EnglishError, 'effective-dated Set'):
                compile_source(source)

        collection = '''Use structured English.
A worker has a historical tags (list of text).
There is a worker called Alice whose tags is an empty list of text.
Add "private" to Alice's tags.
'''
        with self.assertRaisesRegex(EnglishError, 'effective-dated Set'):
            compile_source(collection)

    def test_effective_dated_write_reads_the_latest_historical_value(self):
        source = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01".
Set Alice's salary to Alice's salary + $10,000, effective on the date "2026-01-01".
Say Alice's salary as of the date "2026-02-01".
'''
        output = []
        run_source(source, out=output.append)
        self.assertEqual(output, ['$90,000'])

    def test_authored_recorded_date_is_separate_from_actual_entry_date(self):
        source = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-02", by "Clerk".
Let audit be the history of Alice's salary.
Say the recorded date of the last of (audit in order of sequence).
Say the entered date of the last of (audit in order of sequence).
'''
        output = []
        run_source(source, out=output.append)
        self.assertEqual(output, ['2025-01-02', date.today().isoformat()])

    def test_imported_historical_property_uses_owning_chapters_shared_log(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'payroll.english').write_text(
                'Use structured English.\nThis chapter shares only worker.\nA worker has a historical salary (money).\n',
                encoding='utf-8',
            )
            source = '''Use structured English.
Use the payroll chapter.
There is a worker called Alice whose salary is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01".
Say Alice's salary as of the date "2025-02-01".
'''
            program = compile_source(source, folder=root, name='main.english')
            output = []
            program.run(output.append)
            self.assertEqual(output, ['$80,000'])

    def test_imported_private_history_does_not_expose_its_values(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'payroll.english').write_text(
                'Use structured English.\nThis chapter shares only worker.\n'
                'A worker has a private historical salary (money).\n',
                encoding='utf-8',
            )
            source = '''Use structured English.
Use the payroll chapter.
There is a worker called Alice whose salary is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01".
Let pay be Alice's salary as of the date "2025-02-01" or else $0.
If pay is more than $5:
  Fail because "high".
'''
            with self.assertRaises(EnglishError) as caught:
                compile_source(source, folder=root, name='main.english')
            self.assertEqual(caught.exception.key, 'privacy')

            current = source.replace(
                'Let pay be Alice\'s salary as of the date "2025-02-01" or else $0.\nIf pay is',
                'If Alice\'s salary is',
            )
            with self.assertRaises(EnglishError) as caught:
                compile_source(current, folder=root, name='main.english')
            self.assertEqual(caught.exception.key, 'privacy')

    def test_private_historical_value_cannot_be_revealed_by_as_of_query(self):
        source = '''Use structured English.
A worker has a private historical salary (money).
There is a worker called Alice whose salary is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01".
Let pay be Alice's salary as of the date "2025-02-01" or else $0.
If pay is more than $5:
  Fail because "high".
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(lower(source))
        self.assertEqual(caught.exception.key, 'privacy')

    def test_private_current_historical_value_cannot_be_revealed(self):
        source = '''Use structured English.
A worker has a private historical salary (money).
There is a worker called Alice whose salary is $0.
Set Alice's salary to $80,000, effective on the date "2025-01-01".
If Alice's salary is more than $5:
  Fail because "high".
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, 'privacy')

    def test_generated_names_cannot_shadow_user_names(self):
        source = '''Use structured English.
A worker has a historical salary (money).
Let salary records be an empty list of numbers.
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01".
'''
        with self.assertRaisesRegex(EnglishError, 'reserved for historical records'):
            compile_source(source)

    def test_history_like_text_is_not_rewritten_as_a_write_or_query(self):
        source = '''Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Say "Set Alice's salary to $80,000, effective on the date 2025-01-01".
Say "Alice's salary as of the date 2025-01-01".
Say "Alice's salary".
'''
        output = []
        run_source(source, out=output.append)
        self.assertEqual(output, ['Set Alice\'s salary to $80,000, effective on the date 2025-01-01',
                                  'Alice\'s salary as of the date 2025-01-01', "Alice's salary"])


if __name__ == '__main__':
    unittest.main()
