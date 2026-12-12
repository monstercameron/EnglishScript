import json
import unittest

from englishscript._controlled_language import (
    ControlledLanguageError,
    compile_controlled,
    lower,
    parse,
    prove_controlled,
    render,
)


GLOSSARY = {
    "total": {"en": "total", "es": "suma"},
    "price": {"en": "price", "es": "precio"},
}


def localized_program(expression, expected, language):
    if language == "en":
        return (
            f"Let total (number) be {expression}.\n"
            f"In every case, total is {expected}.\n"
            "Say total.\n"
        )
    return (
        f"Sea suma (número) igual a {expression}.\n"
        f"En todos los casos, suma es {expected}.\n"
        "Diga suma.\n"
    )


def value(expression):
    if isinstance(expression, int):
        return expression
    left, operator, right = expression
    a, b = value(left), value(right)
    return {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b}[operator]()


class ControlledLanguageEquivalenceTests(unittest.TestCase):
    def assert_frontend_equivalence(self, english, spanish):
        en = parse(english, "en", GLOSSARY)
        es = parse(spanish, "es", GLOSSARY)
        self.assertEqual(en, es)
        self.assertEqual(lower(en), lower(es))
        for language in ("en", "es"):
            translated = render(en, language, GLOSSARY)
            self.assertEqual(parse(translated, language, GLOSSARY), en)

    def test_bounded_operator_pairs_keep_precedence_across_frontends(self):
        operators = ("plus", "minus", "times")
        spanish_operators = {"plus": "más", "minus": "menos", "times": "por"}
        for first in operators:
            for second in operators:
                with self.subTest(first=first, second=second):
                    expression = f"8 {first} 3 {second} 2"
                    translated = f"8 {spanish_operators[first]} 3 {spanish_operators[second]} 2"
                    first_op = {"plus": "+", "minus": "-", "times": "*"}[first]
                    second_op = {"plus": "+", "minus": "-", "times": "*"}[second]
                    rank = {"+": 10, "-": 10, "*": 20}
                    en_tree = ((8, first_op, 3), second_op, 2) if rank[first_op] >= rank[second_op] else (8, first_op, (3, second_op, 2))
                    expected = value(en_tree)
                    self.assert_frontend_equivalence(
                        localized_program(expression, expected, "en"),
                        localized_program(translated, expected, "es"),
                    )
                    for source, language in (
                        (localized_program(expression, expected, "en"), "en"),
                        (localized_program(translated, expected, "es"), "es"),
                    ):
                        proof_results, _, _ = prove_controlled(source, language, GLOSSARY)
                        self.assertEqual([result.status for result in proof_results], ["holds"])
                        output = []
                        compile_controlled(source, language, GLOSSARY).run(out=output.append)
                        self.assertEqual(output, [str(expected)])

    def test_parentheses_override_precedence_identically(self):
        for expression, translated, expected in (
            ("(8 plus 3) times 2", "(8 más 3) por 2", 22),
            ("8 minus (3 minus 2)", "8 menos (3 menos 2)", 7),
            ("(8 minus 3) times (2 plus 1)", "(8 menos 3) por (2 más 1)", 15),
        ):
            with self.subTest(expression=expression):
                self.assert_frontend_equivalence(
                    localized_program(expression, expected, "en"),
                    localized_program(translated, expected, "es"),
                )

    def test_wrong_equalities_fail_in_both_frontends_and_mixed_types_reject(self):
        for source, language in (
            ("In every case, 8 plus 3 times 2 is 21.", "en"),
            ("En todos los casos, 8 más 3 por 2 es 21.", "es"),
        ):
            with self.subTest(language=language):
                results, _, _ = prove_controlled(source, language)
                self.assertEqual([result.status for result in results], ["fails"])
        for source, language in (
            ('In every case, 1 is "1".', "en"),
            ('En todos los casos, 1 es "1".', "es"),
        ):
            with self.subTest(language=language):
                with self.assertRaises(ControlledLanguageError):
                    parse(source, language)

    def test_glossary_names_translate_but_lower_to_the_same_canonical_program(self):
        english = "Let price (number) be 5.\nLet total (number) be price plus 2.\nSay total.\n"
        spanish = "Sea precio (número) igual a 5.\nSea suma (número) igual a precio más 2.\nDiga suma.\n"
        self.assert_frontend_equivalence(english, spanish)
        canonical = lower(parse(english, "en", GLOSSARY))
        self.assertIn("Let the total", canonical)
        self.assertIn("price", canonical)

    def test_text_round_trip_preserves_quotes_slashes_braces_unicode_and_tabs(self):
        text = 'literal {name} }} {, quote " and slash \\; café\tend'
        literal = json.dumps(text, ensure_ascii=False)
        english = f"Say {literal}.\n"
        spanish = f"Diga {literal}.\n"
        self.assert_frontend_equivalence(english, spanish)
        for source, language in ((english, "en"), (spanish, "es")):
            program = parse(source, language)
            lowered = lower(program)
            self.assertIn("{{name}}", lowered)
            output = []
            compile_controlled(source, language).run(out=output.append)
            self.assertEqual(output, [text])

    def test_escaped_line_break_and_nul_are_rejected_not_normalized(self):
        for language, keyword in (("en", "Say"), ("es", "Diga")):
            for escaped in ('"line\\nbreak"', '"nul\\u0000byte"'):
                with self.subTest(language=language, escaped=escaped):
                    with self.assertRaises(ControlledLanguageError):
                        parse(f"{keyword} {escaped}.", language)


if __name__ == "__main__":
    unittest.main()
