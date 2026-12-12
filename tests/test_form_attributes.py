import unittest

from englishscript import compile_source
from englishscript.libraries import page


class FormAttributeTests(unittest.TestCase):
    def test_refined_fields_render_range_pattern_and_length_attributes(self):
        source = '''Use the page library.
A quantity is a whole number between 1 and 99.
An email pattern looks like some letters or digits, "@", some letters or digits, ".", and at least 2 letters.
An email address is text matching an email pattern.
A credential is text whose length is between 8 and 20.
A biography is text whose length is between 4 and 100.
There is a field called Quantity whose label is "Quantity", expecting a quantity.
There is a field called Mailbox whose label is "Email", expecting an email address.
There is a field called Secret whose label is "Password", expecting a credential.
There is an editor called Biography whose label is "Biography", expecting a biography.
'''
        program = compile_source(source)
        world = program.run(out=lambda *_: None)

        quantity = page.element(world, "Quantity").node.attributes
        self.assertEqual(quantity.get("type"), "number")
        self.assertEqual(quantity.get("min"), "1")
        self.assertEqual(quantity.get("max"), "99")
        self.assertEqual(quantity.get("step"), "1")

        email = page.element(world, "Mailbox").node.attributes
        self.assertEqual(email.get("type"), "text")
        self.assertIn("@", email.get("pattern", ""))
        self.assertIn("\\p{L}", email.get("pattern", ""))
        self.assertNotIn("minlength", email)

        password = page.element(world, "Secret").node.attributes
        self.assertEqual(password.get("minlength"), "8")
        self.assertEqual(password.get("maxlength"), "20")

        biography = page.element(world, "Biography").node.attributes
        self.assertEqual(biography.get("minlength"), "4")
        self.assertEqual(biography.get("maxlength"), "100")

    def test_whole_number_bounds_and_text_lengths_are_rendered(self):
        source = '''Use the page library.
A small quantity is a whole number between 1 and 9.
A token is text whose length is between 3 and 7.
There is a field called Quantity whose label is "Quantity", expecting a small quantity.
There is a field called Token whose label is "Token", expecting a token.
'''
        world = compile_source(source).run(out=lambda *_: None)
        quantity = page.element(world, "Quantity").node.attributes
        self.assertEqual(quantity.get("min"), "1")
        self.assertEqual(quantity.get("max"), "9")
        token = page.element(world, "Token").node.attributes
        self.assertEqual(token.get("minlength"), "3")
        self.assertEqual(token.get("maxlength"), "7")

    def test_pattern_literals_are_written_as_attributes_not_markup(self):
        source = '''Use the page library.
A marker pattern looks like "<img src=x onerror=alert(1)>".
A marker is text matching a marker pattern.
There is a field called Marker whose label is "Marker", expecting a marker.
'''
        world = compile_source(source).run(out=lambda *_: None)
        node = page.element(world, "Marker").node
        self.assertIn("pattern", node.attributes)
        self.assertIn("img", node.attributes.get("pattern"))
        self.assertEqual(len(node.children), 0)

    def test_live_field_validation_still_uses_the_domain_reader(self):
        source = '''Use the page library.
A quantity is a whole number between 1 and 99.
There is a field called Quantity whose label is "Quantity", expecting a quantity.
'''
        program = compile_source(source)
        world = program.run(out=lambda *_: None)
        thing = page.element(world, "Quantity").thing
        valid = program.compiler.kinds[thing.kind].adjectives["valid"]

        page.type_in(world, "Quantity", "100")
        self.assertFalse(valid.fn(world, thing))
        self.assertEqual(page.element(world, "Quantity").node.attributes.get("aria-invalid"), "true")
        page.type_in(world, "Quantity", "17")
        self.assertTrue(valid.fn(world, thing))
        self.assertNotIn("aria-invalid", page.element(world, "Quantity").node.attributes)


if __name__ == "__main__":
    unittest.main()
