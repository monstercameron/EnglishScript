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

    accountant = (
        "An order has a total (money) and a confidential cost (money).\n"
        "The profit of an order is its total - its cost.\n"
        "An accountant view of an order shows:\n"
        "  Its total.\n"
        "  Its cost.\n"
        "  Its profit.\n"
        "There is an order called First whose total is $80 and whose cost is $50.\n"
        "Let books be the accountant view of First.\n"
    )

    def test_a_view_may_show_confidential_and_derived_properties(self):
        output = []
        compile_source(self.accountant + "Say books.\n").run(output.append)
        self.assertEqual(output, ["accountant view of order (total is $80, cost is $50, profit is $30)"])

    def test_confidential_properties_stay_confidential_inside_a_view(self):
        for sent in ("books", "books's cost", "books's profit"):
            for sentence in (f'Write "{{{sent}}}" to the file "out.txt".\n',
                             f'Ask the model "Explain {{{sent}}}" and let opinion (text) be the reply.\n'):
                with self.subTest(sentence=sentence), self.assertRaises(EnglishError) as caught:
                    compile_source(self.accountant + sentence)
                self.assertIn("cannot send private data", caught.exception.message)
        with self.assertRaises(EnglishError) as caught:
            compile_source(self.accountant + "Set First's total to books's cost.\n")
        self.assertIn("cannot store private data", caught.exception.message)

    def test_other_properties_of_the_same_view_can_be_sent(self):
        compile_source(self.accountant + 'Write "{books\'s total}" to the file "out.txt".\n')

    def test_a_disclosure_rule_still_refuses_a_shown_confidential_property(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(self.accountant + "An accountant view of an order may never reveal its cost.\n")
        self.assertIn('may never reveal its "cost"', caught.exception.message)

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

    def test_a_nested_confidential_kind_stays_confidential(self):
        source = (
            "A secret has a confidential token (text).\n"
            "An order has a secret (secret).\n"
            "A customer view of an order shows:\n"
            "  Its secret.\n"
            'There is a secret called Key whose token is "abc".\n'
            "There is an order called First whose secret is Key.\n"
            "Let slip be the customer view of First.\n"
            'Write "{slip}" to the file "out.txt".\n'
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("cannot send private data", caught.exception.message)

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
