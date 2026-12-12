import unittest
from englishscript._controlled_language import ControlledLanguageError, FieldRead, InstanceDecl, KindDecl, Money, Property, compile_controlled, lower, parse, prove_controlled, render

GLOSSARY = {
    "product": {"en": "product", "es": "producto"},
    "price": {"en": "price", "es": "precio"},
    "widget": {"en": "Widget", "es": "Widget"},
}
ENGLISH = """A product has a price (money).
There is a product called Widget whose price is $19.
Say the price of Widget.
In every case, the price of Widget is $19.
"""
SPANISH = """Un producto tiene un precio (dinero).
Hay un producto llamado Widget cuyo precio es $19.
Diga el precio de Widget.
En todos los casos, el precio de Widget es $19.
"""


class ControlledFieldsTests(unittest.TestCase):
    def test_bilingual_fields_instances_and_reads_share_canonical_ir(self):
        english = parse(ENGLISH, "en", GLOSSARY)
        spanish = parse(SPANISH, "es", GLOSSARY)
        self.assertEqual(english, spanish)
        self.assertEqual(english.statements[0], KindDecl("product", ( Property("price", "money"),)))
        self.assertEqual(english.statements[1], InstanceDecl("product", "widget", (("price", Money(1900)),)))
        self.assertEqual(english.statements[2].value, FieldRead("widget", "price"))

    def test_rendering_round_trips_and_uses_local_types(self):
        program = parse(ENGLISH, "en", GLOSSARY)
        english = render(program, "en", GLOSSARY)
        spanish = render(program, "es", GLOSSARY)
        self.assertIn("A product has a price (money).", english)
        self.assertIn("Un producto tiene un precio (dinero).", spanish)
        self.assertEqual(parse(english, "en", GLOSSARY), program)
        self.assertEqual(parse(spanish, "es", GLOSSARY), program)

    def test_both_languages_lower_compile_run_and_use_shared_prover(self):
        self.assertEqual(lower(parse(ENGLISH, "en", GLOSSARY)), lower(parse(SPANISH, "es", GLOSSARY)))
        for source, language in ((ENGLISH, "en"), (SPANISH, "es")):
            with self.subTest(language=language):
                output = []
                compile_controlled(source, language, GLOSSARY).run(out=output.append)
                self.assertEqual(output, ["$19"])
                results, _, _ = prove_controlled(source, language, GLOSSARY)
                self.assertTrue(any(result.status == "holds" for result in results))

    def test_unknown_instance_field_and_wrong_value_type_are_rejected(self):
        cases = (
            ("A product has a price (money).\nSay the price of Widget.", "is not defined"),
            ("A product has a price (money).\nThere is a product called Widget whose label is $19.", "no field 'label'"),
            ("A product has a price (money).\nThere is a product called Widget whose price is 19.", "requires money"),
            ("A product has a price (money).\nThere is a product called Widget.", "missing field 'price'"),
        )
        for source, message in cases:
            with self.subTest(source=source), self.assertRaises(ControlledLanguageError) as caught:
                parse(source)
            self.assertIn(message, str(caught.exception))

    def test_money_uses_exact_cents_and_rejects_unrepresentable_or_oversized_amounts(self):
        for source, expected in (("Say $0.05.", Money(5)), ("Say $1.20.", Money(120)), ("Say $19.", Money(1900)), ("Say $1.2.", Money(120))):
            program = parse(source)
            self.assertEqual(program.statements[0].value, expected)
            rendered = render(program)
            self.assertEqual(parse(rendered), program)
        for source, message in (("Say $1.234.", "two decimal places"), ("Say $1234567890123456789.", "18-digit limit"), ("Say $.50.", "dollar amount")):
            with self.subTest(source=source), self.assertRaises(ControlledLanguageError) as caught:
                parse(source)
            self.assertIn(message, str(caught.exception))
        output = []
        compile_controlled("Say $0.05.\nSay $1.20.").run(out=output.append)
        self.assertEqual(output, ["$0.05", "$1.20"])

    def test_type_words_and_quoted_text_have_distinct_tokens(self):
        with self.assertRaisesRegex(ControlledLanguageError, "write a whole number"):
            parse("Say text.")
        with self.assertRaisesRegex(ControlledLanguageError, "expected type"):
            parse('Let total ("text") be 1.')
        output = []
        compile_controlled('Say "text".').run(out=output.append)
        self.assertEqual(output, ["text"])

    def test_kind_and_instance_names_cannot_be_redefined(self):
        sources = (
            "A product has a price (money).\nA product has a price (money).",
            "A product has a price (money).\nThere is a product called Widget whose price is $19.\nThere is a product called Widget whose price is $20.",
        )
        for source in sources:
            with self.subTest(source=source), self.assertRaises(ControlledLanguageError):
                parse(source)


if __name__ == "__main__":
    unittest.main()
