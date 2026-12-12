import unittest

from englishscript._return_checks import lower
from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError


class TestReturnChecks(unittest.TestCase):
    def test_unchanged_except_for_covers_new_fields_and_early_returns(self):
        source = '''Use structured English.
A ledger has a balance (number) and a notice (text).
A ledger also has a revision (number).
There is a ledger called Central whose balance is 3 and whose notice is "" and whose revision is 1.
To notify a ledger:
  On return:
    Expect the ledger to be unchanged except for its notice.
  Set the ledger's notice to "ready".
  Stop.
Notify Central.
'''
        compile_source(source).run()
        with self.assertRaisesRegex(EnglishError, "expectation was not met"):
            compile_source(source.replace("  Stop.", "  Add 1 to the ledger's revision.\n  Stop.")).run()
        with self.assertRaisesRegex(EnglishError, "Unknown field"):
            compile_source(source.replace("its notice.", "its colour."))

    def test_scalar_contracts_compile_at_stops_and_fallthrough(self):
        source = '''
A ledger has a balance (number).
There is a ledger called Central Ledger whose balance is 5.

To credit a ledger by an amount (number):
  On return:
    If the amount is more than 0:
      Expect the ledger's balance to have increased by the amount.
    Otherwise:
      Expect the ledger's balance to be unchanged.
  If the amount is more than 0:
    Add the amount to the ledger's balance.
    Stop.
Credit Central Ledger by 2.
Credit Central Ledger by 0.
'''

        lowered = lower(source)

        self.assertIn("Let the earlier alpha value be the ledger's balance.", lowered)
        self.assertIn("the ledger's balance is the earlier alpha value + (the amount)", lowered)
        self.assertIn("the ledger's balance is the earlier alpha value", lowered)
        self.assertIn("If the amount is more than 0:", lowered)
        self.assertIn("If not (the amount is more than 0):", lowered)
        self.assertNotIn("On return:", lowered)
        compile_source(lowered).run(lambda _: None)

    def test_direct_and_identity_expectations_compile(self):
        source = '''
A ledger has a balance (number).
There is a ledger called Central Ledger whose balance is 5.

To reset a ledger:
  On return:
    Expect the ledger's balance to be 5.
  Set the ledger's balance to 5.
'''

        compile_source(lower(source))

    def test_reference_identity_is_lowered_generically(self):
        source = '''
A ledger has a balance (number).
There is a ledger called Central Ledger whose balance is 5.
There is a ledger called Reserve Ledger whose balance is 5.

To confirm the ledger:
  On return:
    Expect Central Ledger not to be the same ledger as Reserve Ledger.
Confirm the ledger.
'''

        lowered = lower(source)
        self.assertIn("Central Ledger is not the same thing as Reserve Ledger", lowered)
        self.assertNotIn("same ledger as", lowered)
        compile_source(lowered).run(lambda _: None)

    def test_failed_postcondition_raises(self):
        source = '''
A ledger has a balance (number).
There is a ledger called Central Ledger whose balance is 5.

To reset a ledger:
  On return:
    Expect the ledger's balance to be 6.
  Set the ledger's balance to 5.
Reset Central Ledger.
'''

        with self.assertRaisesRegex(EnglishError, "expectation was not met"):
            compile_source(lower(source)).run(lambda _: None)

    def test_rejects_partial_record_snapshot(self):
        source = '''
To change a record:
  On return:
    Expect the record to be unchanged except for its notice.
'''

        with self.assertRaisesRegex(ValueError, "list its scalar fields"):
            lower(source)


if __name__ == "__main__":
    unittest.main()
