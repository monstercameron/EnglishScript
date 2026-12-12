import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_file, compile_source


BASE = '''A catalog is a kind of thing.
A catalog lives on the server for a transfer plan.
'''


class ResidencyTests(unittest.TestCase):
    def test_a_deferred_plan_keeps_its_chapter_scope(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "records.english"
            path.write_text("""This chapter shares only ping.
A report is a kind of thing.
A report lives on the server for a transfer plan.
A report may travel from the server to the archive in a transfer plan.
There is a report called Summary.
The transfer plan for Summary from the server to the archive is permitted.
To ping:
  Say "ok".
""", encoding="utf-8")
            program = compile_source("Use the Records chapter.\nPing.", folder=Path(folder), name="main.english")
            output = []
            program.run(out=output.append)
            self.assertEqual(output, ["ok"])

    def compile_english(self, source):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "transfer.english"
            path.write_text(source, encoding="utf-8")
            return compile_file(path)

    def test_explicit_typed_transfer_permission_compiles_from_english_file(self):
        source = BASE + '''The transfer plan for Main from the server to the warehouse is permitted.
A catalog may travel from the server to the warehouse in a transfer plan.
There is a catalog called Main.
'''
        self.compile_english(source)

    def test_transfer_without_explicit_permission_fails_closed_from_english_file(self):
        source = BASE + '''The transfer plan for Main from the server to the warehouse is permitted.
There is a catalog called Main.
'''
        with self.assertRaises(EnglishError) as caught:
            self.compile_english(source)
        self.assertIn("No explicit transfer-plan permission", caught.exception.message)

    def test_no_leave_cannot_be_overridden_by_permission(self):
        source = '''A credential is a kind of thing.
A credential lives on the payment service for a transfer plan.
A credential may travel from the payment service to the server in a transfer plan.
A credential may never leave the payment service in a transfer plan.
There is a credential called Card.
The transfer plan for Card from the payment service to the server is permitted.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("conflicts with a transfer-plan permission", caught.exception.message)

    def test_no_leave_rejects_transfer(self):
        source = '''A credential is a kind of thing.
A credential lives on the payment service for a transfer plan.
A credential may never leave the payment service in a transfer plan.
There is a credential called Card.
The transfer plan for Card from the payment service to the server is permitted.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("may never leave", caught.exception.message)

    def test_source_location_must_be_current_residence(self):
        source = BASE + '''The transfer plan for Main from the warehouse to the server is permitted.
A catalog may travel from the server to the warehouse in a transfer plan.
There is a catalog called Main.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("lives on server, not warehouse", caught.exception.message)

    def test_permission_must_start_at_residence(self):
        source = BASE + '''A catalog may travel from the warehouse to the server in a transfer plan.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("must start where", caught.exception.message)

    def test_undeclared_kind_is_rejected_when_residency_is_opted_in(self):
        source = '''A catalog is a kind of thing.
A catalog lives on the server for a transfer plan.
A shipment is a kind of thing.
There is a shipment called Package.
The transfer plan for Package from the server to the warehouse is permitted.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("needs its own transfer-plan residency declaration", caught.exception.message)

    def test_private_field_nested_in_a_transferred_thing_is_rejected(self):
        source = '''A catalog has a private secret (text).
A catalog lives on the server for a transfer plan.
A catalog may travel from the server to the warehouse in a transfer plan.
There is a catalog called Main whose secret is "hidden".
The transfer plan for Main from the server to the warehouse is permitted.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("cannot export protected data", caught.exception.message)

    def test_nested_kind_residency_cannot_be_bypassed(self):
        source = '''A credential is a kind of thing.
A parcel has a credential (credential, if any).
A credential lives on the payment service for a transfer plan.
A credential may never leave the payment service in a transfer plan.
A parcel lives on the server for a transfer plan.
A parcel may travel from the server to the warehouse in a transfer plan.
There is a parcel called Package.
The transfer plan for Package from the server to the warehouse is permitted.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("lives on payment service, not server", caught.exception.message)

    def test_child_kind_cannot_override_ancestor_no_leave(self):
        source = '''A credential is a kind of thing.
A token is a kind of credential.
A credential lives on the payment service for a transfer plan.
A credential may never leave the payment service in a transfer plan.
A token lives on the payment service for a transfer plan.
A token may travel from the payment service to the server in a transfer plan.
There is a token called Access.
The transfer plan for Access from the payment service to the server is permitted.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("may never leave", caught.exception.message)

    def test_no_leave_after_permission_is_rejected(self):
        source = '''A credential is a kind of thing.
A credential lives on the payment service for a transfer plan.
A credential may travel from the payment service to the server in a transfer plan.
A credential may never leave the payment service in a transfer plan.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("conflicts with a transfer-plan permission", caught.exception.message)

    def test_declaration_lookahead_does_not_capture_ordinary_predicates(self):
        for sentence in (
            "A member lives on site when the member is active.",
            "A member is a resident when its credential lives on the payment service.",
        ):
            with self.subTest(sentence=sentence):
                with self.assertRaises(EnglishError) as caught:
                    compile_source("A member is a kind of thing.\n" + sentence + "\n")
                self.assertNotIn("transfer plan", caught.exception.message.casefold())

    def test_plan_is_rechecked_against_later_no_leave_rule(self):
        source = '''A credential is a kind of thing.
A credential lives on the payment service for a transfer plan.
There is a credential called Card.
The transfer plan for Card from the payment service to the server is permitted.
A credential may never leave the payment service in a transfer plan.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("may never leave", caught.exception.message)

    def test_plan_is_rechecked_against_later_private_field(self):
        source = '''A catalog is a kind of thing.
A catalog lives on the server for a transfer plan.
A catalog may travel from the server to the warehouse in a transfer plan.
The transfer plan for Main from the server to the warehouse is permitted.
A catalog has a private secret (text).
There is a catalog called Main whose secret is "hidden".
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("cannot export protected data", caught.exception.message)

    def test_parent_typed_field_cannot_hide_protected_child_kind(self):
        source = '''The transfer plan for Package from the server to the warehouse is permitted.
A credential is a kind of thing.
A token is a kind of credential.
A token has a private secret (text).
A parcel has a credential (credential, if any).
A credential lives on the server for a transfer plan.
A credential may travel from the server to the warehouse in a transfer plan.
A token lives on the server for a transfer plan.
A token may travel from the server to the warehouse in a transfer plan.
A parcel lives on the server for a transfer plan.
A parcel may travel from the server to the warehouse in a transfer plan.
There is a parcel called Package.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("cannot export protected data", caught.exception.message)

    def test_parent_typed_field_cannot_hide_never_leave_child(self):
        source = '''The transfer plan for Package from the server to the warehouse is permitted.
A credential is a kind of thing.
A token is a kind of credential.
A parcel has a credential (credential, if any).
A credential lives on the server for a transfer plan.
A credential may travel from the server to the warehouse in a transfer plan.
A token lives on the server for a transfer plan.
A token may never leave the server in a transfer plan.
A parcel lives on the server for a transfer plan.
A parcel may travel from the server to the warehouse in a transfer plan.
There is a parcel called Package.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("may never leave", caught.exception.message)

    def test_parent_typed_field_with_fully_declared_children_is_allowed(self):
        source = '''A credential is a kind of thing.
A token is a kind of credential.
A parcel has a credential (credential, if any).
A credential lives on the server for a transfer plan.
A credential may travel from the server to the warehouse in a transfer plan.
A token lives on the server for a transfer plan.
A token may travel from the server to the warehouse in a transfer plan.
A parcel lives on the server for a transfer plan.
A parcel may travel from the server to the warehouse in a transfer plan.
There is a parcel called Package.
The transfer plan for Package from the server to the warehouse is permitted.
'''
        compile_source(source)

    def test_generic_thing_field_is_closed_as_unmodeled_polymorphism(self):
        source = '''A catalog is a kind of thing.
A parcel is a kind of thing.
A parcel has a payload (thing).
A parcel lives on the server for a transfer plan.
A parcel may travel from the server to the warehouse in a transfer plan.
There is a catalog called Item.
There is a parcel called Package whose payload is Item.
The transfer plan for Package from the server to the warehouse is permitted.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("exact kind", caught.exception.message)

    def test_generic_thing_field_is_rejected_as_open_polymorphism(self):
        source = '''A shipment is a kind of thing.
A shipment has a paper (thing, if any).
A shipment lives on the server for a transfer plan.
A shipment may travel from the server to the warehouse in a transfer plan.
There is a shipment called Box.
The transfer plan for Box from the server to the warehouse is permitted.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("exact kind", caught.exception.message)

    def test_recursive_record_field_does_not_skip_subtype_restrictions(self):
        source = '''A shipment is a kind of thing.
A shipment has a paper (shipment, if any).
A sealed shipment is a kind of shipment.
A shipment lives on the server for a transfer plan.
A shipment may travel from the server to the warehouse in a transfer plan.
A sealed shipment lives on the server for a transfer plan.
A sealed shipment may never leave the server in a transfer plan.
There is a shipment called Box.
The transfer plan for Box from the server to the warehouse is permitted.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("may never leave", caught.exception.message)

    def test_nested_subtypes_need_explicit_transfer_authority(self):
        source = '''A credential is a kind of thing.
A token is a kind of credential.
A parcel has a credential (credential, if any).
A credential lives on the server for a transfer plan.
A credential may travel from the server to the warehouse in a transfer plan.
A parcel lives on the server for a transfer plan.
A parcel may travel from the server to the warehouse in a transfer plan.
There is a parcel called Package.
The transfer plan for Package from the server to the warehouse is permitted.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("exact kind", caught.exception.message)

    def test_plan_before_type_and_object_declarations_is_checked_at_end(self):
        source = '''The transfer plan for Package from the server to the warehouse is permitted.
A parcel is a kind of thing.
A parcel lives on the server for a transfer plan.
A parcel may travel from the server to the warehouse in a transfer plan.
There is a parcel called Package.
'''
        compile_source(source)

    def test_plan_before_later_child_never_leave_is_rejected(self):
        source = '''The transfer plan for Package from the server to the warehouse is permitted.
A credential is a kind of thing.
A token is a kind of credential.
A parcel has a credential (credential, if any).
A credential lives on the server for a transfer plan.
A token lives on the server for a transfer plan.
A token may travel from the server to the warehouse in a transfer plan.
A parcel lives on the server for a transfer plan.
A parcel may travel from the server to the warehouse in a transfer plan.
There is a parcel called Package.
A credential may never leave the server in a transfer plan.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("may never leave", caught.exception.message)

    def test_control_flow_transfer_is_refused(self):
        source = BASE + '''A catalog may travel from the server to the warehouse in a transfer plan.
If 1 is 1:
  The transfer plan for Main from the server to the warehouse is permitted.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("does not model branches or user verbs", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
