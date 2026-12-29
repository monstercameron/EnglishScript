import unittest

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError


class TestFinishWith(unittest.TestCase):
    def run_source(self, source):
        output = []
        compile_source(source).run(output.append)
        return output

    def test_sets_read_block_entry_values(self):
        output = self.run_source('''Use structured English.
A ledger has a debit (number) and a credit (number).
There is a ledger called Main whose debit is 2 and whose credit is 7.
To swap a ledger:
  Finish with:
    Set the ledger's debit to the ledger's credit.
    Set the ledger's credit to the ledger's debit.
    Expect the ledger's debit to be 7.
    Expect the ledger's credit to be 2.
Swap Main.
Say Main's debit.
Say Main's credit.
''')
        self.assertEqual([str(value) for value in output], ["7", "2"])

    def test_branch_finishes_action_before_next_statement(self):
        output = self.run_source('''Use structured English.
A ledger has a balance (number).
There is a ledger called Main whose balance is 2.
To settle a ledger:
  If the ledger's balance is 2:
    Finish with:
      Set the ledger's balance to 5.
  Set the ledger's balance to 9.
Settle Main.
Say Main's balance.
''')
        self.assertEqual([str(value) for value in output], ["5"])

    def test_add_and_subtract_use_block_entry_values(self):
        output = self.run_source('''Use structured English.
A ledger has a debit (number) and a credit (number).
There is a ledger called Main whose debit is 2 and whose credit is 7.
To adjust a ledger:
  Finish with:
    Add the ledger's credit to the ledger's debit.
    Subtract the ledger's debit from the ledger's credit.
    Expect the ledger's debit to be 9.
    Expect the ledger's credit to be 5.
Adjust Main.
Say Main's debit.
Say Main's credit.
''')
        self.assertEqual([str(value) for value in output], ["9", "5"])

    def test_call_overwriting_written_field_fails_final_check(self):
        source = '''Use structured English.
A ledger has a balance (number).
There is a ledger called Main whose balance is 2.
To reset a ledger:
  Set the ledger's balance to 9.
To settle a ledger:
  Finish with:
    Set the ledger's balance to 5.
    Reset the ledger.
Settle Main.
'''
        with self.assertRaisesRegex(EnglishError, "Finish with check failed for the ledger's balance"):
            self.run_source(source)

    def test_leave_compares_against_action_entry(self):
        source = '''Use structured English.
A ledger has a balance (number).
There is a ledger called Main whose balance is 2.
To settle a ledger:
  Set the ledger's balance to 5.
  Finish with:
    Leave the ledger's balance unchanged.
Settle Main.
'''
        with self.assertRaisesRegex(EnglishError, "Finish with check failed for the ledger's balance"):
            self.run_source(source)

    def test_nested_control_flow_is_rejected(self):
        for statement in ("If the ledger's balance is 2:\n      Set the ledger's balance to 5.", "Stop.", "stop.", "Stop repeating."):
            source = '''Use structured English.
A ledger has a balance (number).
There is a ledger called Main whose balance is 2.
To settle a ledger:
  Finish with:
    %s
Settle Main.
''' % statement
            with self.subTest(statement=statement), self.assertRaisesRegex(EnglishError, "Finish with"):
                compile_source(source)

    def test_duplicate_update_targets_are_rejected(self):
        source = '''Use structured English.
A ledger has a balance (number).
There is a ledger called Main whose balance is 2.
To settle a ledger:
  Finish with:
    Set the ledger's balance to 5.
    Add 1 to the ledger's balance.
Settle Main.
'''
        with self.assertRaisesRegex(EnglishError, "names the ledger's balance twice"):
            compile_source(source)

    def test_independent_bound_can_reject_a_consistent_write(self):
        source = '''Use structured English.
A ledger has a balance (number).
There is a ledger called Main whose balance is 2.
To settle a ledger:
  Finish with:
    Subtract 3 from the ledger's balance.
    Expect the ledger's balance to be at least 0.
Settle Main.
'''
        with self.assertRaisesRegex(EnglishError, "Finish with check failed"):
            self.run_source(source)

    def test_finish_checks_original_return_contract(self):
        source = '''Use structured English.
A ledger has a balance (number).
There is a ledger called Main whose balance is 2.
To settle a ledger:
  On return:
    Expect the ledger's balance to be unchanged.
  Finish with:
    Add 1 to the ledger's balance.
Settle Main.
'''
        with self.assertRaisesRegex(EnglishError, "On return expectation"):
            self.run_source(source)

    def test_finish_with_needs_no_header(self):
        output = self.run_source('''A ledger has a balance (number).
There is a ledger called Main whose balance is 2.
To settle a ledger:
  Finish with:
    Set the ledger's balance to 5.
Settle Main.
Say Main's balance.
''')
        self.assertEqual([str(value) for value in output], ["5"])


if __name__ == "__main__":
    unittest.main()
