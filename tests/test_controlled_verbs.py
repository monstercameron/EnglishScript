import unittest
from englishscript._controlled_language import ControlledLanguageError, compile_controlled, parse, render


GLOSSARY = {
    "value": {"en": "value", "es": "valor"},
    "show": {"en": "show", "es": "mostrar"},
    "double": {"en": "double", "es": "doble"},
    "total": {"en": "total", "es": "total"},
    "result": {"en": "result", "es": "resultado"},
}

ENGLISH_VERB = '''A value is a kind of thing.
To show a total (number): Say total.
Say "before".
Show 7.
Say "after".
'''
SPANISH_VERB = '''Un valor es un tipo de cosa.
Para mostrar un total (número): Diga total.
Diga "before".
Mostrar 7.
Diga "after".
'''

ENGLISH_CALC = '''To work out the double (number) of a value (number): The answer is value * 2.
Let result (number) be the double of 6.
Say result.
'''
SPANISH_CALC = '''Para calcular el doble (número) de un valor (número): La respuesta es valor por 2.
Sea resultado (número) igual al doble de 6.
Diga resultado.
'''


class ControlledVerbsTests(unittest.TestCase):
    def test_typed_verb_and_kind_round_trip_execute_in_source_order(self):
        for source, language in ((ENGLISH_VERB, "en"), (SPANISH_VERB, "es")):
            program = parse(source, language, GLOSSARY)
            rendered = render(program, language, GLOSSARY)
            self.assertEqual(parse(rendered, language, GLOSSARY), program)
            output = []
            compile_controlled(rendered, language, GLOSSARY).run(out=output.append)
            self.assertEqual(output, ["before", "7", "after"])

    def test_worked_out_numeric_value_round_trip_and_execute(self):
        for source, language in ((ENGLISH_CALC, "en"), (SPANISH_CALC, "es")):
            program = parse(source, language, GLOSSARY)
            rendered = render(program, language, GLOSSARY)
            self.assertEqual(parse(rendered, language, GLOSSARY), program)
            output = []
            compile_controlled(rendered, language, GLOSSARY).run(out=output.append)
            self.assertEqual(output, ["12"])

    def test_glossary_is_optional_and_only_maps_supplied_names(self):
        source = '''Un valor es un tipo de cosa.
Para mostrar un total (número): Diga total.
Mostrar 5.
'''
        program = parse(source, "es", GLOSSARY)
        self.assertEqual(program.statements[0].name, "value")
        self.assertEqual(program.statements[1].name, "show")
        self.assertEqual(parse(render(program, "es", GLOSSARY), "es", GLOSSARY), program)
        self.assertIn("valor", render(program, "es", GLOSSARY))
        self.assertIn("value", render(program, "en", GLOSSARY))

    def test_native_text_escaping_preserves_quotes_and_braces(self):
        source = r'''Say "literal {a name} and } plus \"quoted\"".'''
        program = parse(source)
        rendered = render(program)
        self.assertEqual(parse(rendered), program)
        output = []
        compile_controlled(rendered).run(out=output.append)
        self.assertEqual(output, ['literal {a name} and } plus "quoted"'])

    def test_text_with_newlines_is_rejected_before_lowering(self):
        with self.assertRaisesRegex(ControlledLanguageError, "newline"):
            parse(r'''Say "line one\nline two".''')

    def test_glossary_rejects_canonical_and_fallback_collisions(self):
        for glossary in (
            {"value": {"en": "value"}, "Value": {"es": "valor"}},
            {"value": {"es": "valor"}, "other": {"en": "value"}},
            {"value": {"en": "label"}, "label": {"es": "etiqueta"}},
        ):
            with self.subTest(glossary=glossary), self.assertRaisesRegex(ValueError, "unique"):
                parse("Say 1.", glossary=glossary)

    def test_unknown_calls_wrong_types_trailing_input_and_bad_body_are_rejected(self):
        cases = (
            ("Unknown \"x\".", "declared verb"),
            ("To show a label (text): Say label.\nShow 3.", "wrong type"),
            ("Say 1 trailing.", "period between instructions"),
            ("To show a label (text): Say \"other\".", "actual parameter"),
            ("A customer is a kind of thing trailing.", "period between instructions"),
        )
        for source, message in cases:
            with self.subTest(source=source), self.assertRaises(ControlledLanguageError) as caught:
                parse(source)
            self.assertIn(message, str(caught.exception))


if __name__ == "__main__":
    unittest.main()
