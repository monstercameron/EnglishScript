import unittest

from englishscript import compile_source
from englishscript._form_validation import FormValue, attach, is_valid, value_for
from englishscript.runtime import Thing, read_reply
from fractions import Fraction
from types import SimpleNamespace


class DomainToFormValidationTests(unittest.TestCase):
    def test_the_server_reader_and_real_refinement_are_the_same_check(self):
        compiler = compile_source("A quantity is a whole number between 1 and 99.\n").compiler
        quantity = FormValue("quantity", read_reply_number, compiler.refinements["quantity"].check)
        self.assertEqual(quantity.read("17"), Fraction(17))
        self.assertIsNone(quantity.read("0"))
        self.assertIsNone(quantity.read("1.5"))
        self.assertIsNone(quantity.read("not a number"))

    def test_invalid_input_never_becomes_an_authoritative_value_or_a_stored_mark(self):
        compiler = compile_source("A quantity is a whole number between 1 and 99.\n").compiler
        quantity = FormValue("quantity", read_reply_number, compiler.refinements["quantity"].check)
        field = Thing("field", "Quantity", {"wording": "0"})
        world = SimpleNamespace()
        attach(world, field, quantity)
        self.assertFalse(is_valid(world, field))
        self.assertIsNone(value_for(world, field))
        field.fields["wording"] = "25"
        self.assertTrue(is_valid(world, field))
        self.assertEqual(value_for(world, field), Fraction(25))
        field.fields["wording"] = "100"
        self.assertFalse(is_valid(world, field))
        self.assertIsNone(value_for(world, field))
        self.assertNotIn("valid", field.marks)

    def test_required_text_refinement_is_enforced_at_the_server_boundary(self):
        nonempty = FormValue("nonempty text", lambda raw: raw, lambda value: bool(value.strip()))
        self.assertIsNone(nonempty.read("   "))
        self.assertEqual(nonempty.read("Ada"), "Ada")

    def test_public_typed_field_uses_refinement_for_valid_and_value(self):
        from englishscript.libraries import page

        shown = []
        source = '''Use the page library.
A quantity is a whole number between 1 and 99.
There is a field called Quantity whose label is "Quantity", expecting a quantity.
There is a button called Submit whose label is "Order".
Keep Submit disabled when Quantity is not valid.
Whenever Quantity becomes changed:
  If Quantity is valid:
    Say "valid".
  Otherwise:
    Say "not valid".
Whenever Submit becomes pressed:
  Let amount be Quantity's value or else fail because "Enter a quantity from 1 to 99.".
  Say "Ordered {amount}."
'''
        program = compile_source(source)
        world = program.run(out=lambda text="": shown.append(str(text)))
        field = world.named[program.compiler.names["quantity"].slot]
        valid = program.compiler.kinds[field.kind].adjectives["valid"]
        self.assertFalse(valid.fn(world, field))
        self.assertIn("disabled", world.named[program.compiler.names["submit"].slot].marks)
        input_node = page.element(world, "Quantity").node
        self.assertEqual(input_node.attributes.get("type"), "number")
        page.type_in(world, "Quantity", "0")
        self.assertFalse(valid.fn(world, field))
        self.assertEqual(input_node.attributes.get("aria-invalid"), "true")
        self.assertIn("not valid", shown)
        page.press(world, "Submit")
        self.assertFalse(any("Ordered" in line for line in shown))
        self.assertTrue(any("Enter a quantity from 1 to 99." in line for line in shown))
        page.type_in(world, "Quantity", "17")
        self.assertTrue(valid.fn(world, field))
        self.assertNotIn("aria-invalid", input_node.attributes)
        self.assertIn("valid", shown)
        page.press(world, "Submit")
        self.assertIn("Ordered 17.", shown)
        self.assertNotIn("valid", field.marks)

    def test_direct_wording_set_recomputes_validity(self):
        source = '''Use the page library.
A quantity is a whole number between 1 and 99.
There is a field called Quantity whose label is "Quantity", expecting a quantity.
Set Quantity's wording to "17".
'''
        program = compile_source(source)
        world = program.run(out=lambda *_: None)
        field = world.named[program.compiler.names["quantity"].slot]
        valid = program.compiler.kinds[field.kind].adjectives["valid"]
        self.assertTrue(valid.fn(world, field))
        field.fields["wording"] = "100"
        self.assertFalse(valid.fn(world, field))

    def test_value_is_not_writable(self):
        from englishscript.lexer import EnglishError

        source = '''Use the page library.
A quantity is a whole number between 1 and 99.
There is a field called Quantity expecting a quantity.
Set Quantity's value to 17.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_valid_is_derived_and_cannot_be_set(self):
        from englishscript.lexer import EnglishError

        source = '''Use the page library.
A quantity is a whole number between 1 and 99.
There is a field called Quantity expecting a quantity.
Now Quantity is valid.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_non_page_kind_named_field_keeps_its_own_value_property(self):
        source = '''A field has a value (text).
There is a field called Sample Field whose value is "kept".
Say Sample Field's value.
'''
        program = compile_source(source)
        shown = []
        program.run(out=lambda text="": shown.append(str(text)))
        self.assertIn("kept", shown)

    def test_page_field_subtype_keeps_its_own_value_property(self):
        source = '''Use the page library.
A tally field is a kind of field.
A tally field has a value (number).
There is a tally field called Count whose value is 17.
Say "{Count's value}".
'''
        program = compile_source(source)
        shown = []
        program.run(out=lambda text="": shown.append(str(text)))
        self.assertIn("17", shown)

    def test_expecting_is_refused_when_a_page_subtype_owns_value(self):
        from englishscript.lexer import EnglishError

        source = '''Use the page library.
A tally field is a kind of field.
A tally field has a value (number).
A quantity is a whole number between 1 and 99.
There is a tally field called Count whose value is 17, expecting a quantity.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("value", caught.exception.message.lower())


def read_reply_number(raw):
    return read_reply(raw, "number")


if __name__ == "__main__":
    unittest.main()
