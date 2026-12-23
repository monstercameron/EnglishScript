import unittest

from englishscript import compile_source, prove_source
from englishscript._form_validation import ensure_email_type, is_email_text
from englishscript.libraries import page


class FormEmailTypeAndProofTests(unittest.TestCase):
    def test_builtin_email_type_sets_email_input_type_without_explicit_format(self):
        source = '''Use the page library.
There is a field called Contact whose label is "Email address", expecting an email.
There is a field called Backup whose label is "Backup email", expecting an email address.
'''
        program = compile_source(source)
        world = program.run(out=lambda *_: None)
        contact = page.element(world, "Contact").node.attributes
        backup = page.element(world, "Backup").node.attributes
        self.assertEqual(contact.get("type"), "email")
        self.assertEqual(contact.get("inputmode"), "email")
        self.assertEqual(backup.get("type"), "email")
        self.assertEqual(backup.get("inputmode"), "email")

    def test_builtin_email_validation_accepts_and_rejects_addresses(self):
        self.assertTrue(is_email_text("alice@example.com"))
        self.assertTrue(is_email_text("alice.smith+news@sub.example.co.uk"))
        for bad in ("", "not-an-email", "alice@example", "alice@example.c", "alice..bob@example.com", ".alice@example.com", "alice @example.com"):
            self.assertFalse(is_email_text(bad), bad)

        shown = []
        source = '''Use the page library.
There is a field called Email Input whose label is "Email address", expecting an email.
There is a button called Submit whose label is "Subscribe".
Keep Submit disabled when Email Input is not valid.
Whenever Submit becomes pressed:
  Let clean email be Email Input's value or else fail because "Invalid email.".
  Say "Subscribed {clean email}."
'''
        program = compile_source(source)
        world = program.run(out=lambda text="": shown.append(str(text)))
        field = world.named[program.compiler.names["email input"].slot]
        valid = program.compiler.kinds[field.kind].adjectives["valid"]
        input_node = page.element(world, "Email Input").node
        self.assertEqual(input_node.attributes.get("type"), "email")
        self.assertFalse(valid.fn(world, field))
        page.type_in(world, "Email Input", "bad@example")
        self.assertFalse(valid.fn(world, field))
        self.assertEqual(input_node.attributes.get("aria-invalid"), "true")
        page.type_in(world, "Email Input", "alice@example.com")
        self.assertTrue(valid.fn(world, field))
        self.assertNotIn("aria-invalid", input_node.attributes)
        page.press(world, "Submit")
        self.assertIn("Subscribed alice@example.com.", shown)

    def test_subrefinement_of_builtin_email_keeps_email_type_and_length_bounds(self):
        source = '''Use the page library.
There is a field called Primary whose label is "Primary", expecting an email.
A short email is an email whose length is at most 20.
There is a field called Short Mail whose label is "Short email", expecting a short email.
'''
        program = compile_source(source)
        world = program.run(out=lambda *_: None)
        short_node = page.element(world, "Short Mail").node
        self.assertEqual(short_node.attributes.get("type"), "email")
        self.assertEqual(short_node.attributes.get("inputmode"), "email")
        self.assertEqual(short_node.attributes.get("maxlength"), "20")
        thing = page.element(world, "Short Mail").thing
        valid = program.compiler.kinds[thing.kind].adjectives["valid"]
        page.type_in(world, "Short Mail", "a@b.co")
        self.assertTrue(valid.fn(world, thing))
        page.type_in(world, "Short Mail", "very-long-address@example.com")
        self.assertFalse(valid.fn(world, thing))

    def test_builtin_email_provably_disables_button_when_value_is_nothing(self):
        source = '''Use the page library.
There is a field called Email Input whose label is "Email address", expecting an email.
There is a button called Submit whose label is "Subscribe".
Keep Submit disabled when Email Input is not valid.
Submit is provably disabled when Email Input's value is nothing.
'''
        program = compile_source(source)
        results = [r for r in program.compiler.proof_results if r.line.text.startswith("Submit is provably")]
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "holds")

    FORM = '''EnglishScript 1.41.
Use the page library.
A quantity is a whole number between 1 and 99.
There is a field called Count whose label is "Count", expecting a quantity.
There is a button called Submit whose label is "Order".
Keep Submit disabled when Count is not valid.
'''

    def statuses(self, rest):
        return [result.status for result in prove_source(self.FORM + rest)[0]]

    def test_a_submitted_value_fits_its_type(self):
        self.assertEqual(self.statuses('''Submit is provably disabled when Count's value is nothing.
Whenever Submit becomes pressed:
  Let amount be Count's value or else fail because "Enter a quantity.".
  In every case, amount is at least 1.
  In every case, amount is at most 99.
'''), ["holds"] * 3)

    def test_a_value_is_forgotten_when_the_wording_changes(self):
        for change in ('Set Count\'s wording to "".', "Clear the form."):
            with self.subTest(change=change):
                self.assertEqual(self.statuses(f'''To clear the form:
  Set Count's wording to "".
Whenever Submit becomes pressed:
  If Count's value is not nothing:
    In every case, Count's value is not nothing.
    {change}
    In every case, Count's value is not nothing.
''')[0], "holds")
                self.assertNotIn(self.statuses(f'''To clear the form:
  Set Count's wording to "".
Whenever Submit becomes pressed:
  If Count's value is not nothing:
    {change}
    In every case, Count's value is not nothing.
'''), (["holds"],))

    def test_an_email_can_be_used_before_any_field_expects_one(self):
        said = []
        compile_source('''Use the page library.
A person has a contact (email, if any).
There is a person called Ada whose contact is "ada@example.com".
Say Ada's contact.
''').run(said.append)
        self.assertIn("ada@example.com", said)

    def test_ensure_email_type_is_idempotent(self):
        program = compile_source("Use the page library.\n")
        first = ensure_email_type(program.compiler)
        second = ensure_email_type(program.compiler)
        self.assertEqual(first, "email")
        self.assertEqual(second, "email")


if __name__ == "__main__":
    unittest.main()
