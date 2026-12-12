import unittest

from englishscript import EnglishError, compile_source
from englishscript.runtime import RecordValue


class TestRoleProjectedViews(unittest.TestCase):
    def test_projection_contains_only_shown_properties(self):
        source = (
            "EnglishScript 1.16.\n"
            "An order has a code (text), a total (money) and a private cost (money).\n"
            "The profit of an order is its total - its cost.\n"
            "A customer view of an order shows:\n"
            "  Its code.\n"
            "  Its total.\n"
            'There is an order called First whose code is "ORD-1", whose total is $80 and whose cost is $50.\n'
            "Let public order be the customer view of First.\n"
            "Say public order's total.\n"
        )
        output = []
        program = compile_source(source)
        world = program.run(output.append)
        slot = program.compiler.globals.names["public order"].slot
        projected = world.globals.get(slot)
        self.assertEqual(output, ["$80"])
        self.assertIsInstance(projected, RecordValue)
        self.assertEqual(tuple(name for name, _ in projected.fields), ("code", "total"))
        self.assertNotIn("cost", dict(projected.fields))

    def test_unprojected_property_is_not_a_member(self):
        source = (
            "An order has a code (text), a total (money) and a private cost (money).\n"
            "A customer view of an order shows:\n"
            "  Its code.\n"
            "  Its total.\n"
            'There is an order called First whose code is "ORD-1", whose total is $80 and whose cost is $50.\n'
            "Let public order be the customer view of First.\n"
            "Say public order's cost.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn('customer view of order has no "cost"', caught.exception.message.lower())

    def test_non_disclosure_rejects_derived_property(self):
        source = (
            "An order has a total (money) and a private cost (money).\n"
            "The profit of an order is its total - its cost.\n"
            "A customer view of an order shows:\n"
            "  Its profit.\n"
            'A customer view of an order may never reveal its cost.\n'
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn('may never reveal its "cost"', caught.exception.message.lower())
        self.assertIn('"profit" depends on "cost"', caught.exception.message.lower())

    def test_private_property_cannot_be_projected(self):
        source = (
            "An order has a private cost (money).\n"
            "A customer view of an order shows:\n"
            "  Its cost.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("private", caught.exception.message.lower())

    def test_duplicate_view_definition_is_rejected(self):
        source = (
            "An order has a code (text).\n"
            "A customer view of an order shows:\n"
            "  Its code.\n"
            "A customer view of an order shows:\n"
            "  Its code.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("already described", caught.exception.message.lower())

    def test_nested_private_kind_cannot_be_projected(self):
        source = (
            "A secret has a confidential token (text).\n"
            "An order has a secret (secret).\n"
            "A customer view of an order shows:\n"
            "  Its secret.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn('cannot show its private "secret"', caught.exception.message.lower())

    def test_view_declaration_is_top_level_only(self):
        source = (
            "An order has a code (text).\n"
            "To greet:\n"
            "  A customer view of an order shows:\n"
            "    Its code.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("top level", caught.exception.message.lower())

    def test_overlapping_role_names_have_one_reading(self):
        source = (
            "An order has a code (text).\n"
            "A support view of an order shows:\n"
            "  Its code.\n"
            "A sales support view of an order shows:\n"
            "  Its code.\n"
            'There is an order called First whose code is "ORD-1".\n'
            "Let short view be the support view of First.\n"
            "Let long view be the sales support view of First.\n"
            "Say short view's code.\n"
            "Say long view's code.\n"
        )
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["ORD-1", "ORD-1"])


if __name__ == "__main__":
    unittest.main()
