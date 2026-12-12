from __future__ import annotations

import unittest

from englishscript import EnglishError, compile_source


class TestSnapshotSyntax(unittest.TestCase):
    def test_frozen_query_redacted_summary_restore_apply_and_reverse(self):
        source = '''Use structured English.
A dial has a reading (number).
Only calibrate may change a dial's reading after creation.
There is a dial called Gauge whose reading is 0.
To calibrate a dial:
  This verb changes only each dial's reading.
  Let saved be a snapshot of the world.
  Set the dial's reading to 1.
  Say the reading of Gauge in saved.
  Let patch be the differences from saved to the world.
  Say the summary of patch.
  Restore the world to saved.
  Apply patch to the world.
  Reverse patch on the world.
  Say the world is the same as saved.
Calibrate Gauge.
'''
        output = []
        world = compile_source(source).run(output.append)
        self.assertEqual(output, ["0", "1 field change", "yes"])
        self.assertEqual(world.named["gauge"].fields["reading"], 0)

    def test_writer_rule_rejects_wrong_verb(self):
        source = '''Use structured English.
A dial has a reading (number).
Only calibrate may change a dial's reading after creation.
To calibrate a dial:
  This verb changes only each dial's reading.
  Say "ready".
To inspect a dial:
  This verb changes only each dial's reading.
  Let saved be a snapshot of the world.
  Let patch be the differences from saved to the world.
  Apply patch to the world.
'''
        with self.assertRaisesRegex(EnglishError, 'Only "calibrate" may change'):
            compile_source(source)

    def test_parent_writer_rule_blocks_child_frame_and_reverse(self):
        with self.assertRaisesRegex(EnglishError, 'Only "deposit" may change'):
            compile_source('''Use structured English.
An account has a balance (number).
A savings account is a kind of account.
Only deposit may change an account's balance after creation.
To deposit into an account:
  This verb changes only each account's balance.
  Say "deposited".
To adjust a savings account:
  This verb changes only each savings account's balance.
  Let saved be a snapshot of the world.
  Let patch be the differences from saved to the world.
  Apply patch to the world.
''')

    def test_parent_writer_rule_blocks_child_patch_at_runtime(self):
        source = '''Use structured English.
An account has a balance (number).
A savings account is a kind of account.
Only deposit may change an account's balance after creation.
There is a savings account called Rainy whose balance is 100.
To deposit into an account:
  This verb changes only each account's balance.
  Set the account's balance to 150.
Let before be a snapshot of the world.
Deposit into Rainy.
Let patch be the differences from before to the world.
Reverse patch on the world.
'''
        with self.assertRaisesRegex(EnglishError, "not authorized"):
            compile_source(source).run(lambda text: None)

    def test_world_summary_and_comparison_refuse_private_worlds(self):
        header = '''Use structured English.
A vault has a label (text) and a private code (number).
There is a vault called Safe whose label is "front" and whose code is 4321.
Let before be a snapshot of the world.
'''
        for ending in (
            'Say the world is the same as before.\n',
            'Let change be the differences from before to the world.\nSay the summary of change.\n',
        ):
            with self.subTest(ending=ending):
                with self.assertRaisesRegex(EnglishError, "protected data"):
                    compile_source(header + ending)

    def test_snapshot_read_refuses_private_stored_field(self):
        source = '''Use structured English.
A vault has a private code (number).
There is a vault called Safe whose code is 4321.
Let saved be a snapshot of the world.
Say the code of Safe in saved.
'''
        with self.assertRaisesRegex(EnglishError, "private vault's code"):
            compile_source(source)

    def test_snapshot_read_refuses_private_choice_projection(self):
        source = '''Use structured English.
An auth is one of:
  guest.
  signed with a label (text) and a private hash (text).
A worker has an auth (auth).
There is a worker called Ada whose auth is signed whose label is "A" and whose hash is "secret".
Let saved be a snapshot of the world.
Say the auth of Ada in saved.
'''
        with self.assertRaisesRegex(EnglishError, "protected information"):
            compile_source(source)

    def test_snapshot_read_refuses_confidential_page_projection(self):
        source = '''EnglishScript 1.13.
Use the page library.
There is a confidential panel called Secret Box whose title is "Payroll".
There is a paragraph called Salary whose wording is "CEO 9,000,000".
Set Salary's panel to Secret Box.
Now Secret Box is omitted.
There is a paragraph called Public.
Let saved be a snapshot of the world.
Set Public's wording to the wording of Salary in saved.
'''
        with self.assertRaisesRegex(EnglishError, "protected information"):
            compile_source(source)

    def test_general_list_count_stays_with_existing_parser(self):
        source = '''Let row be a list of 3, 7 and 9.
Say the number of items in row.
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["3"])

    def test_patch_conflict_is_recoverable(self):
        source = '''Use structured English.
A dial has a reading (number).
Only calibrate may change a dial's reading after creation.
There is a dial called Gauge whose reading is 0.
To calibrate a dial:
  This verb changes only each dial's reading.
  Let saved be a snapshot of the world.
  Set the dial's reading to 1.
  Let patch be the differences from saved to the world.
  Restore the world to saved.
  Set the dial's reading to 2.
  Apply patch to the world.
Calibrate Gauge.
'''
        program = compile_source(source)
        with self.assertRaises(EnglishError) as raised:
            program.run(lambda text: None)
        self.assertTrue(raised.exception.recoverable)
        self.assertIn("changed since this patch was made", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
