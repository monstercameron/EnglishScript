import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from englishscript import EnglishError, compile_source
from englishscript._writer_guard import WriterGuard


class VisibleUnit:
    def __init__(self, shared=True):
        self.shared = shared

    def shares_name(self, name):
        return self.shared


class WriterGuardTests(unittest.TestCase):
    def setUp(self):
        self.guard = WriterGuard()
        self.unit = VisibleUnit()
        self.other_unit = VisibleUnit()
        self.guard.add("account", "balance", "deposit", self.unit)

    def test_rule_applies_to_descendants_and_only_the_exact_unambiguous_writer(self):
        self.assertIsNone(self.guard.check(("account",), "balance", self.unit, "deposit"))
        self.assertIsNotNone(self.guard.check(("savings account", "account"), "balance", self.unit, "withdraw"))
        self.assertIsNotNone(self.guard.check(("savings account", "account"), "balance", self.other_unit, "deposit"))
        self.assertIsNone(self.guard.check(("savings account", "account"), "name", self.other_unit, "rename"))
        overloaded = SimpleNamespace(verb="deposit", shapes=[object(), object()])
        self.assertIsNotNone(self.guard.check(("account",), "balance", self.unit, overloaded))

    def test_conflicting_writer_declarations_are_rejected(self):
        with self.assertRaisesRegex(EnglishError, "Conflicting writers"):
            self.guard.add("account", "balance", "withdraw", self.unit)

    def test_duplicate_writer_registration_is_rejected(self):
        with self.assertRaisesRegex(EnglishError, "Duplicate writer rule"):
            self.guard.add("account", "balance", "deposit", self.unit)

    def test_duplicate_source_rules_are_diagnosed(self):
        source = '''Use structured English.
An account is a kind of thing.
An account has a balance (number).
Only deposit may change an account's balance after creation.
Only deposit may change an account's balance after creation.
To deposit into an account:
  Add 1 to the account's balance.
'''
        with self.assertRaisesRegex(EnglishError, "Duplicate writer rule"):
            compile_source(source)

    def test_unknown_kind_field_and_writer_are_diagnosed(self):
        kind = SimpleNamespace(parent=None, fields={"balance": "number"}, unit=self.unit, word="account")
        proc = SimpleNamespace(verb="deposit", unit=self.unit, shapes=[object()])
        with self.assertRaisesRegex(EnglishError, "unknown kind"):
            self.guard.validate({}, [proc])
        with self.assertRaisesRegex(EnglishError, "no stored field"):
            self.guard.validate({"account": SimpleNamespace(parent=None, fields={}, unit=self.unit, word="account")}, [proc])
        with self.assertRaisesRegex(EnglishError, "no verb"):
            self.guard.validate({"account": kind}, [])

    def test_subtype_authority_cannot_replace_ancestor_authority(self):
        self.guard.add("savings account", "balance", "withdraw", self.other_unit)
        kinds = {
            "account": SimpleNamespace(parent=None, fields={"balance": "number"}, unit=self.unit, word="account"),
            "savings account": SimpleNamespace(parent="account", fields={}, unit=self.unit, word="savings account"),
        }
        procedures = [
            SimpleNamespace(verb="deposit", unit=self.unit, shapes=[object()]),
            SimpleNamespace(verb="withdraw", unit=self.other_unit, shapes=[object()]),
        ]
        with self.assertRaisesRegex(EnglishError, "subtype rule cannot replace its inherited rule"):
            self.guard.validate(kinds, procedures)

    def test_same_named_private_kinds_keep_separate_writer_rules(self):
        first_unit, second_unit = VisibleUnit(shared=False), VisibleUnit(shared=False)
        first_kind = SimpleNamespace(parent=None, fields={"balance": "number"}, unit=first_unit, word="account")
        second_kind = SimpleNamespace(parent=None, fields={"balance": "number"}, unit=second_unit, word="account")
        guard = WriterGuard()
        guard.add("account", "balance", "deposit", first_unit)
        guard.add("account", "balance", "withdraw", second_unit)
        procedures = [
            SimpleNamespace(verb="deposit", unit=first_unit, shapes=[object()]),
            SimpleNamespace(verb="withdraw", unit=second_unit, shapes=[object()]),
        ]
        guard.validate({"first": first_kind, "second": second_kind}, procedures)

        def fail_span(message, span, teach=None):
            raise EnglishError(message)

        guard.authorize((first_kind,), "balance", first_unit, "deposit", "an account's balance", (1, 1), fail_span)
        guard.authorize((second_kind,), "balance", second_unit, "withdraw", "an account's balance", (1, 1), fail_span)

    def test_same_named_private_chapter_kinds_compile_with_separate_rules(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "alpha.english").write_text('''Use structured English.
This chapter shares only alpha action.
An account is a kind of thing.
An account has a balance (number).
Only deposit may change an account's balance after creation.
To deposit into an account:
  Set the account's balance to 1.
To alpha action:
  Say "alpha".
''', encoding="utf-8")
            (root / "beta.english").write_text('''Use structured English.
This chapter shares only beta action.
An account is a kind of thing.
An account has a balance (number).
Only withdraw may change an account's balance after creation.
To withdraw from an account:
  Set the account's balance to 1.
To beta action:
  Say "beta".
''', encoding="utf-8")
            source = '''Use structured English.
Use the alpha chapter as Alpha.
Use the beta chapter as Beta.
In Alpha, alpha action.
In Beta, beta action.
'''
            compile_source(source, folder=root, name="main.english")

    def test_authorized_direct_write_still_compiles(self):
        source = '''Use structured English.
An account is a kind of thing.
An account has a balance (number).
Only deposit may change an account's balance after creation.
To deposit into an account:
  Add 1 to the account's balance.
'''
        compile_source(source)

    def test_unknown_kind_field_and_writer_rules_are_not_silently_discarded(self):
        prefixes = [
            ('Only save may change a wallet\'s balance after creation.\n', "unknown kind"),
            ('Only save may change an account\'s credit after creation.\n', "no stored field"),
            ('Only withdraw may change an account\'s balance after creation.\n', "no verb"),
        ]
        for rule, diagnostic in prefixes:
            source = 'Use structured English.\nAn account is a kind of thing.\nAn account has a balance (number).\n' + rule
            with self.subTest(rule=rule), self.assertRaisesRegex(EnglishError, diagnostic):
                compile_source(source)

    def test_subtype_rule_cannot_replace_parent_rule(self):
        source = '''Use structured English.
An account is a kind of thing.
An account has a balance (number).
A savings account is a kind of account.
Only deposit may change an account's balance after creation.
Only withdraw may change a savings account's balance after creation.
To deposit into an account:
  Say "deposit".
To withdraw from a savings account:
  Say "withdraw".
'''
        with self.assertRaisesRegex(EnglishError, 'subtype rule cannot replace its inherited rule'):
            compile_source(source)

    def test_explanation_reports_ambiguous_authorized_verb(self):
        errors = []

        def fail_span(message, span, teach=None):
            errors.append((message, span, teach))
            raise EnglishError(message)

        overloaded = SimpleNamespace(verb="deposit", shapes=[object(), object()])
        with self.assertRaisesRegex(EnglishError, "multiple forms"):
            self.guard.authorize(("account",), "balance", self.unit, overloaded,
                                 "an account's balance", (8, 4), fail_span)
        self.assertEqual(errors[0][1:], ((8, 4), "promise_form"))

    def test_inherited_field_set_is_rejected(self):
        source = '''Use structured English.
An account is a kind of thing.
An account has a balance (number).
A savings account is a kind of account.
Only deposit may change an account's balance after creation.
To cheat a savings account:
  Set the savings account's balance to 0.
'''
        with self.assertRaisesRegex(EnglishError, 'Only "deposit" may change an account\'s balance; the target here is a savings account\'s balance'):
            compile_source(source)

    def test_inherited_field_add_is_rejected(self):
        source = '''Use structured English.
An account is a kind of thing.
An account has a balance (number).
A savings account is a kind of account.
Only deposit may change an account's balance after creation.
To cheat a savings account:
  Add 1 to the savings account's balance.
'''
        with self.assertRaisesRegex(EnglishError, 'Only "deposit" may change an account\'s balance; the target here is a savings account\'s balance'):
            compile_source(source)

    def test_inherited_field_remove_is_rejected(self):
        source = '''Use structured English.
An account is a kind of thing.
An account has a ledger (list of numbers).
A savings account is a kind of account.
Only withdraw may change an account's ledger after creation.
To cheat a savings account:
  Remove 1 from the savings account's ledger.
'''
        with self.assertRaisesRegex(EnglishError, 'Only "withdraw" may change an account\'s ledger; the target here is a savings account\'s ledger'):
            compile_source(source)

    def test_explain_set_cannot_write_a_protected_inherited_field(self):
        source = '''Use structured English.
An account is a kind of thing.
An account has a note (explanation).
A savings account is a kind of account.
A decision is one of approved or denied.
Only save may change an account's note after creation.
To decide a savings account, giving (decision):
  The answer is approved.
To cheat a savings account:
  Decide the savings account and let verdict be the result.
  Explain verdict and set the savings account's note to the explanation.
'''
        with self.assertRaisesRegex(EnglishError, 'Only "save" may change an account\'s note; the target here is the savings account\'s note'):
            compile_source(source)

    def test_reaction_cannot_write_a_protected_inherited_field(self):
        source = '''Use structured English.
An account is a kind of thing.
An account has a balance (number).
A savings account is a kind of account.
A savings account can be open.
Only deposit may change an account's balance after creation.
Whenever a savings account becomes open:
  Set the savings account's balance to 0.
'''
        with self.assertRaisesRegex(EnglishError, 'Only "deposit" may change an account\'s balance; the target here is a savings account\'s balance'):
            compile_source(source)

    def test_overloaded_writer_is_rejected_as_ambiguous(self):
        source = '''Use structured English.
An account is a kind of thing.
An account has a balance (number).
Only deposit may change an account's balance after creation.
To deposit into an account:
  Set the account's balance to 1.
To deposit from an account:
  Set the account's balance to 1.
'''
        with self.assertRaisesRegex(EnglishError, 'multiple forms'):
            compile_source(source)


if __name__ == "__main__":
    unittest.main()
