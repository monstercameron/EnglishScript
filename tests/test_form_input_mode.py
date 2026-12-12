import unittest

from englishscript import compile_source
from englishscript.libraries import page


class ExpectedFormMetadataTests(unittest.TestCase):
    def test_known_numeric_value_types_supply_native_input_mode_and_bounds(self):
        source = '''Use the page library.
A quantity is a whole number between 1 and 99.
A rate is a number between 0 and 1.
There is a field called Quantity whose label is "Quantity", expecting a quantity.
There is a field called Rate whose label is "Rate", expecting a rate.
'''
        world = compile_source(source).run(out=lambda *_: None)
        quantity = page.element(world, "Quantity").node.attributes
        rate = page.element(world, "Rate").node.attributes
        self.assertEqual(quantity.get("type"), "number")
        self.assertEqual(quantity.get("inputmode"), "numeric")
        self.assertEqual(quantity.get("min"), "1")
        self.assertEqual(quantity.get("max"), "99")
        self.assertEqual(rate.get("inputmode"), "decimal")

    def test_explicit_email_format_survives_a_text_pattern_expectation(self):
        source = '''Use the page library.
An email pattern looks like some letters or digits, "@", some letters or digits, ".", and at least 2 letters.
An email address is text matching an email pattern.
There is a field called Contact whose label is "Contact" and whose format is email, expecting an email address.
'''
        world = compile_source(source).run(out=lambda *_: None)
        attrs = page.element(world, "Contact").node.attributes
        self.assertEqual(attrs.get("type"), "email")
        self.assertIn("pattern", attrs)

    def test_arbitrary_text_pattern_does_not_guess_an_email_input_mode(self):
        source = '''Use the page library.
An email pattern looks like some letters or digits, "@", some letters or digits, ".", and at least 2 letters.
An email address is text matching an email pattern.
There is a field called Contact whose label is "Contact", expecting an email address.
'''
        world = compile_source(source).run(out=lambda *_: None)
        attrs = page.element(world, "Contact").node.attributes
        self.assertEqual(attrs.get("type"), "text")
        self.assertNotIn("inputmode", attrs)


if __name__ == "__main__":
    unittest.main()
