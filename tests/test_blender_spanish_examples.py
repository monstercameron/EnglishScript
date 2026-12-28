import unittest

from englishscript import compile_source
from englishscript._languages import ControlledLanguageError, format_source, parse, render


HEADER = "Este programa está escrito en español.\n\n"
GLOSSARY = {
    "product": {"en": "product", "es": "producto", "gender": "m"},
    "price": {"en": "price", "es": "precio", "gender": "m"},
    "coins": {"en": "coins", "es": "monedas", "gender": "f", "number": "p"},
    "check": {"en": "check", "es": "validar"},
    "amount": {"en": "amount", "es": "monto", "gender": "m"},
}
SPANISH = HEADER + '''Un producto tiene un precio (dinero) y unas monedas (número).
Hay un producto llamado Alpha cuyo precio es $6.00 y cuyas monedas son 3.
Para validar un monto (dinero):
  Si monto es menor que $1.00:
    Falle porque "poco".
  Diga "bien".
Ejemplo "El mínimo":
  Validar $1.00.
  Espere que lo dicho sea "bien".
  Espere que lo dicho no sea "mal".
  Espere que lo dicho contenga "bi".
  Espere que lo dicho no contenga "mal".
  Validar $0.99.
  Espere que eso falle.
  Validar $0.99.
  Espere que eso falle porque "poco".
  Fije el precio de Alpha a $0.00.
  Espere que el precio de Alpha sea $0.00.
  Espere que el precio de Alpha no sea $6.00.
  Espere que las monedas de Alpha sean 3.
  Por ejemplo, el precio de Alpha es $0.00.
'''
ENGLISH = '''Example "El mínimo":
  Check $1.00.
  Expect what is said to be "bien".
  Expect what is said not to be "mal".
  Expect what is said to contain "bi".
  Expect what is said not to contain "mal".
  Check $0.99.
  Expect that to fail.
  Check $0.99.
  Expect that to fail because "poco".
  Set Alpha's price to $0.00.
  Expect Alpha's price to be $0.00.
  Expect Alpha's price not to be $6.00.
  Expect Alpha's coins to be 3.
  For example, Alpha's price is $0.00.
'''


def outcomes(source):
    return [example.held for group in compile_source(source).test_examples().values() for example in group]


class SpanishExamples(unittest.TestCase):
    def test_every_expectation_has_a_twin_in_the_other_language(self):
        tree = parse(SPANISH, "es", GLOSSARY)
        english = render(tree, "en", GLOSSARY, header=True)
        self.assertTrue(english.endswith(ENGLISH), english)
        self.assertEqual(parse(english, "en", GLOSSARY), tree)
        self.assertEqual(parse(render(tree, "es", GLOSSARY, header=True), "es", GLOSSARY), tree)

    def test_the_formatter_keeps_a_named_example(self):
        formatted = format_source(SPANISH, glossary=GLOSSARY)
        self.assertEqual(parse(formatted, "es", GLOSSARY), parse(SPANISH, "es", GLOSSARY))
        self.assertIn('Ejemplo "El mínimo":\n  Validar $1.00.\n', formatted)

    def test_a_named_example_runs_and_a_false_expectation_does_not_hold(self):
        self.assertEqual(outcomes(SPANISH), [True] * 10)
        for old, new in (
            ('lo dicho sea "bien"', 'lo dicho sea "mal"'),
            ('lo dicho no contenga "mal"', 'lo dicho no contenga "bien"'),
            ('eso falle porque "poco"', 'eso falle porque "mucho"'),
            ("sean 3", "sean 4"),
            ("no sea $6.00", "no sea $0.00"),
        ):
            with self.subTest(new=new):
                self.assertIn(old, SPANISH)
                self.assertIn(False, outcomes(SPANISH.replace(old, new)))

    def test_a_named_example_is_left_out_of_a_plain_run(self):
        said = []
        compile_source(SPANISH + 'Diga "fin".\n').run(out=said.append)
        self.assertEqual(said, ["fin"])

    def test_a_mistake_is_refused_in_spanish(self):
        for body, message in (
            ('Espere que lo dicho sea "a".', "va dentro de un bloque"),
            ("Espere que eso falle.", "va dentro de un bloque"),
            ('Ejemplo "x":\n  Espere que eso falle.', "falta la oración que debe fallar"),
            ('Ejemplo "x":\n  Espere que 1 sea "a".', "mismo tipo"),
            ('Ejemplo "x":\n  Espere que lo dicho sea 3.', "se esperaba texto"),
            ('Ejemplo "x":\n  Espere que lo dicho es "a".', "'sea' o 'contenga'"),
            ('Ejemplo "x":\n  Espere 1 sea 1.', "se esperaba 'que'"),
            ('Ejemplo "{1}":\n  Diga 1.', "texto simple"),
            ('Ejemplo ":\n  Diga 1.', ""),
            ("Ejemplo:\n  Diga 1.", "entre comillas"),
            ('Ejemplo "x"\n  Diga 1.', "se esperaba ':'"),
            ('Si 1 es 1:\n  Ejemplo "x":\n    Diga 1.', "nivel superior"),
        ):
            with self.subTest(body=body), self.assertRaises(ControlledLanguageError) as caught:
                parse(HEADER + body + "\n", "es")
            self.assertIn(message, str(caught.exception))

    def test_a_verb_named_example_or_expect_keeps_its_own_sentences(self):
        for verb in ("ejemplo", "espere"):
            with self.subTest(verb=verb):
                said = []
                source = f'{HEADER}Para {verb} un monto (número):\n  Diga monto.\n{verb.capitalize()} 3.\n'
                compile_source(source).run(out=said.append)
                self.assertEqual(said, ["3"])


if __name__ == "__main__":
    unittest.main()
