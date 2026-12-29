import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from englishscript import EnglishError, compile_source
from englishscript._retention import is_forgotten
from englishscript.runtime import World


class RetentionErasureTests(unittest.TestCase):
    def test_transitive_copy_forgetting_and_erasure_reports(self):
        secret = 'TOP-SECRET-DIAGNOSIS-42'
        source = f'''Use structured English.
A patient has a forgettable note (text, if any) and a visit count (number).
There is a patient called Alice whose note is "{secret}" and whose visit count is 4.
There is a patient called Bob whose note is nothing and whose visit count is 1.
There is a patient called Carol whose note is nothing and whose visit count is 2.
Set Bob's note to Alice's note.
Set Carol's note to Bob's note.
Forget Alice's note, preserving only anonymous aggregate counts.
Say the erasure report for Alice's note.
Let report be the last erasure report.
Say report.
Say Alice's visit count.
'''
        output = []
        world = compile_source(source).run(output.append)
        for name in ('alice', 'bob', 'carol'):
            person = world.named[name]
            self.assertIsNone(person.fields['note'])
            self.assertTrue(is_forgotten(world, person, 'note'))
        self.assertEqual(output[0], output[1])
        self.assertEqual(output[2], '4')
        rendered = output[0]
        self.assertNotIn(secret, rendered)
        self.assertNotIn('guarantee', rendered.casefold())
        self.assertIn('field: 3', rendered)
        self.assertIn('files already written', rendered)
        self.assertIn('replies already sent', rendered)
        self.assertIn('backups', rendered)

    def test_overwriting_a_copy_frees_it_but_not_later_copies(self):
        source = '''Use structured English.
A patient has a forgettable note (text, if any).
There is a patient called Alice whose note is "alice-secret".
There is a patient called Bob whose note is nothing.
There is a patient called Carol whose note is nothing.
Set Bob's note to Alice's note.
Set Carol's note to Bob's note.
Set Bob's note to "bob-independent".
Forget Alice's note.
Say the erasure report for Alice's note.
'''
        output = []
        world = compile_source(source).run(output.append)
        self.assertIsNone(world.named['alice'].fields['note'])
        self.assertEqual(world.named['bob'].fields['note'], 'bob-independent')
        self.assertFalse(is_forgotten(world, world.named['bob'], 'note'))
        self.assertIsNone(world.named['carol'].fields['note'])
        self.assertTrue(is_forgotten(world, world.named['carol'], 'note'))
        self.assertIn('field: 2', output[0])
        self.assertNotIn('alice-secret', output[0])

    def test_forgetting_reaches_a_copy_of_an_earlier_value(self):
        source = '''Use structured English.
A patient has a forgettable note (text, if any).
There is a patient called Alice whose note is "first".
There is a patient called Bob whose note is nothing.
Set Bob's note to Alice's note.
Set Alice's note to "second".
Forget Alice's note.
'''
        world = compile_source(source).run(lambda _text: None)
        self.assertIsNone(world.named['alice'].fields['note'])
        self.assertIsNone(world.named['bob'].fields['note'])

    def test_forgetting_one_field_keeps_rules_about_other_fields(self):
        source = '''Use structured English.
A patient has a forgettable note (text, if any) and an age (number).
A patient's age may never decrease.
There is a patient called Alice whose note is "secret" and whose age is 5.
Set Alice's age to 9.
Forget Alice's note.
Set Alice's age to 2.
'''
        with self.assertRaisesRegex(EnglishError, 'never decrease'):
            compile_source(source).run(lambda _text: None)

    def test_forgetting_copy_first_leaves_source_intact(self):
        source = '''Use structured English.
A patient has a forgettable note (text, if any).
There is a patient called Alice whose note is "source-secret".
There is a patient called Bob whose note is nothing.
Set Bob's note to Alice's note.
Forget Bob's note.
Say the erasure report for Bob's note.
'''
        output = []
        world = compile_source(source).run(output.append)
        self.assertIsNone(world.named['bob'].fields['note'])
        self.assertEqual(world.named['alice'].fields['note'], 'source-secret')
        self.assertFalse(is_forgotten(world, world.named['alice'], 'note'))
        self.assertIn('field: 1', output[0])

    def test_failed_try_undoes_copy_and_edge(self):
        source = '''Use structured English.
A patient has a forgettable note (text, if any).
There is a patient called Alice whose note is "alice-secret".
There is a patient called Bob whose note is "bob-own".
Try:
  Set Bob's note to Alice's note.
  Fail because "undo".
If that fails:
  Say "undone".
Forget Alice's note.
Say the erasure report for Alice's note.
'''
        output = []
        world = compile_source(source).run(output.append)
        self.assertEqual(output[0], 'undone')
        self.assertIsNone(world.named['alice'].fields['note'])
        self.assertEqual(world.named['bob'].fields['note'], 'bob-own')
        self.assertFalse(is_forgotten(world, world.named['bob'], 'note'))
        self.assertIn('field: 1', output[1])

    def test_forget_inside_failed_try_stays_forgotten_in_both_source_and_copy(self):
        source = '''Use structured English.
A patient has a forgettable note (text, if any).
There is a patient called Alice whose note is "alice-secret".
There is a patient called Bob whose note is nothing.
Set Bob's note to Alice's note.
Try:
  Forget Alice's note.
  Fail because "rollback".
If that fails:
  Say "rolled back".
Say the erasure report for Alice's note.
'''
        output = []
        world = compile_source(source).run(output.append)
        self.assertEqual(output[0], 'rolled back')
        self.assertIsNone(world.named['alice'].fields['note'])
        self.assertIsNone(world.named['bob'].fields['note'])
        self.assertTrue(is_forgotten(world, world.named['alice'], 'note'))
        self.assertTrue(is_forgotten(world, world.named['bob'], 'note'))
        self.assertIn('field: 2', output[1])

    def test_copy_does_not_outlive_expiring_source(self):
        non_expiring_copy = '''Use structured English.
A token has a forgettable code (text, if any), expiring after 5 minutes.
A mirror has a forgettable code (text, if any).
There is a token called Primary whose code is "otp-123".
There is a mirror called Replica whose code is nothing.
Wait for 4 minutes.
Set Replica's code to Primary's code.
'''
        world = compile_source(non_expiring_copy).run(testing=True, out=lambda _text: None)
        self.assertEqual(world.strands.now(), Fraction(300))
        self.assertIsNone(world.named['primary'].fields['code'])
        self.assertIsNone(world.named['replica'].fields['code'])

        longer_ttl_copy_after_source_refresh = '''Use structured English.
A token has a forgettable code (text, if any), expiring after 5 minutes.
A backup has a forgettable code (text, if any), expiring after 10 minutes.
There is a token called Primary whose code is "otp-old".
There is a backup called Replica whose code is nothing.
Wait for 2 minutes.
Set Replica's code to Primary's code.
Wait for 1 minute.
Set Primary's code to "otp-new".
'''
        at_five_minutes = []

        class ObservedWorld(World):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.on_step.append(
                    lambda current: at_five_minutes.append((
                        current.named['primary'].fields['code'],
                        current.named['replica'].fields['code'],
                    )) if current.strands.now() == Fraction(300) else None
                )

        with patch('englishscript.compiler.World', ObservedWorld):
            world_two = compile_source(longer_ttl_copy_after_source_refresh).run(testing=True, out=lambda _text: None)
        self.assertIn(('otp-new', None), at_five_minutes)
        self.assertIsNone(world_two.named['primary'].fields['code'])
        self.assertIsNone(world_two.named['replica'].fields['code'])

    def test_unknown_erasure_report_is_catchable_by_try(self):
        source = '''Use structured English.
A patient has a forgettable note (text, if any).
There is a patient called Alice whose note is "secret".
Try:
  Say the erasure report for Alice's note.
If that fails:
  Say "no field report".
Try:
  Let latest be the last erasure report.
If that fails:
  Say "no last report".
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ['no field report', 'no last report'])

    def test_real_stores_unique_index_past_and_provenance_are_swept_by_forget(self):
        unique_source = '''Use structured English.
A patient has a forgettable note (text, if any).
A backup has a forgettable copy (text, if any).
No two backups may have the same copy.
There is a patient called Alice whose note is "unique-secret".
There is a backup called Vault whose copy is nothing.
Set Vault's copy to Alice's note.
Forget Alice's note.
Say the erasure report for Alice's note.
'''
        unique_out = []
        unique_world = compile_source(unique_source).run(unique_out.append)
        self.assertEqual(unique_world.unique_index.get(('backup', 'copy'), {}), {})
        self.assertIn('field: 2', unique_out[0])
        self.assertIn('cache: 1', unique_out[0])
        self.assertNotIn('unique-secret', unique_out[0])

        past_source = '''Use structured English.
A patient has a forgettable score (number, if any).
A patient's score may never decrease.
There is a patient called Alice whose score is 10.
Forget Alice's score.
Say the erasure report for Alice's score.
'''
        past_out = []
        past_world = compile_source(past_source).run(past_out.append)
        self.assertEqual(past_world.past, {})
        self.assertIn('field: 1', past_out[0])
        self.assertIn('history: 1', past_out[0])

        provenance_source = '''Use structured English.
A patient has a forgettable note (text, if any) and a visits (number).
There is a patient called Alice whose note is "prov-secret" and whose visits is 5.
To work out the label (text) for a patient:
  The answer is "gold".
Let res be the label for Alice.
Explain res.
Forget Alice's note.
Say the erasure report for Alice's note.
'''
        prov_out = []
        prov_world = compile_source(provenance_source).run(prov_out.append)
        self.assertEqual(prov_world.globals.provenance, {})
        self.assertIn('field: 1', prov_out[-1])
        self.assertIn('provenance: 1', prov_out[-1])
        self.assertNotIn('prov-secret', prov_out[-1])

    def test_privacy_downgrade_and_non_forgettable_copies_stay_refused(self):
        downgrade = '''Use structured English.
A patient has a private forgettable note (text, if any).
A mirror has a forgettable note (text, if any).
There is a patient called Alice whose note is "secret".
There is a mirror called Bob whose note is nothing.
Set Bob's note to Alice's note.
'''
        with self.assertRaisesRegex(EnglishError, 'non-private forgettable'):
            compile_source(downgrade)

        permanent = '''Use structured English.
A patient has a forgettable note (text, if any) and an archive (text, if any).
There is a patient called Alice whose note is "secret" and whose archive is nothing.
Set Alice's archive to Alice's note.
'''
        with self.assertRaisesRegex(EnglishError, 'cannot be copied'):
            compile_source(permanent)

    def test_cli_entry_point_runs_copy_forget_and_prints_erasure_report(self):
        source = '''Use structured English.
A patient has a forgettable medical history (text, if any) and a visit count (number).
There is a patient called Alice whose medical history is "asthma" and whose visit count is 4.
There is a patient called Bob whose medical history is nothing and whose visit count is 1.
Set Bob's medical history to Alice's medical history.
Forget Alice's medical history, preserving only anonymous aggregate counts.
Say the erasure report for Alice's medical history.
Say Alice's visit count.
'''
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / 'retention.english'
            script.write_text(source, encoding='utf-8')
            completed = subprocess.run(
                [sys.executable, '-m', 'englishscript', str(script)],
                capture_output=True,
                text=True,
                check=True,
            )
        lines = completed.stdout.splitlines()
        self.assertEqual(lines[-1], '4')
        self.assertIn('field: 2', completed.stdout)
        self.assertNotIn('asthma', completed.stdout)
        self.assertNotIn('guarantee', completed.stdout.casefold())
        self.assertIn('Not checked (outside program reach):', completed.stdout)


if __name__ == '__main__':
    unittest.main()
