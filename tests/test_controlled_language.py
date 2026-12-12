import unittest

from englishscript._controlled_language import (
    Arithmetic,
    AssertEqual,
    ControlledLanguageError,
    Integer,
    Let,
    Name,
    Program,
    Say,
    compile_controlled,
    lower,
    parse,
    prove_controlled,
    render,
)


ENGLISH = """Let total (number) be 2 plus 3 times 4.
Say total.
In every case, total is 14.
"""

SPANISH = """Sea total (número) igual a 2 más 3 por 4.
Diga total.
En todos los casos, total es 14.
"""


class ControlledLanguageTests(unittest.TestCase):
    def test_english_and_spanish_map_to_same_typed_ast(self):
        english = parse(ENGLISH, "en")
        spanish = parse(SPANISH, "es")
        self.assertEqual(english, spanish)
        self.assertEqual(english.statements[0], Let("total", Arithmetic("+", Integer(2), Arithmetic("*", Integer(3), Integer(4)))))
        self.assertEqual(english.statements[1], Say(Name("total")))
        self.assertEqual(english.statements[2], AssertEqual(Name("total"), Integer(14)))

    def test_render_round_trips_in_both_languages(self):
        program = parse(ENGLISH)
        self.assertEqual(parse(render(program, "en"), "en"), program)
        self.assertEqual(parse(render(program, "es"), "es"), program)

    def test_both_frontends_compile_to_same_native_program_and_output(self):
        self.assertEqual(lower(parse(ENGLISH)), lower(parse(SPANISH, "es")))
        for source, language in ((ENGLISH, "en"), (SPANISH, "es")):
            output = []
            compile_controlled(source, language).run(out=output.append)
            self.assertEqual(output, ["14"])

    def test_both_frontends_use_shared_prover(self):
        for source, language in ((ENGLISH, "en"), (SPANISH, "es")):
            results, _proved_rules, _compiler = prove_controlled(source, language)
            self.assertEqual([result.status for result in results], ["holds"])

    def test_reserved_words_cannot_be_variable_names(self):
        for source, language, expected in (
            ("Let plus (number) be 1.", "en", "reserved words"),
            ("Sea más (número) igual a 1.", "es", "reservadas"),
        ):
            with self.assertRaises(ControlledLanguageError) as caught:
                parse(source, language)
            self.assertIn(expected, str(caught.exception))

    def test_unknown_syntax_is_rejected_without_guessing(self):
        with self.assertRaisesRegex(ControlledLanguageError, "expected Let, Say, or an assertion"):
            parse("Assign total to 2.")
        with self.assertRaisesRegex(ControlledLanguageError, "se esperaba Sea, Diga o una afirmación"):
            parse("Asignar total a 2.", "es")

    def test_malformed_expression_has_localized_position(self):
        with self.assertRaises(ControlledLanguageError) as caught:
            parse("Sea total (número) igual a 2 más .", "es")
        self.assertEqual(caught.exception.language, "es")
        self.assertGreater(caught.exception.position, 0)
        self.assertIn("entero", str(caught.exception))

    def test_direct_integer_say_and_assertion_lower_without_articles(self):
        cases = (
            ("Diga 3.", "es", ["3"]),
            ("En todos los casos, 1 es 1.", "es", []),
            ("Diga (1 más 2) por 4.", "es", ["12"]),
            ("Say 2 divided by 3.", "en", ["0.6667"]),
        )
        for source, language, expected in cases:
            program = compile_controlled(source, language)
            output = []
            program.run(out=output.append)
            self.assertEqual(output, expected)

    def test_names_are_reserved_across_frontends_and_definitions_precede_use(self):
        for source, language in (
            ("Let sea (number) be 3.", "en"),
            ("Sea say (número) igual a 4.", "es"),
        ):
            with self.assertRaises(ControlledLanguageError):
                parse(source, language)
        with self.assertRaisesRegex(ControlledLanguageError, "used before it is defined"):
            parse("Say total.", "en")
        with self.assertRaisesRegex(ControlledLanguageError, "se usa antes de definirse"):
            parse("Diga total.", "es")

    def test_invalid_unicode_numeric_glyph_is_a_localized_frontend_error(self):
        for language, source, localized in (
            ("en", "Say ².", "character"),
            ("es", "Diga ².", "carácter"),
        ):
            with self.assertRaises(ControlledLanguageError) as caught:
                parse(source, language)
            self.assertIn("en el carácter" if language == "es" else "at character", str(caught.exception))
            self.assertIn(localized, str(caught.exception))

    def test_input_size_integer_and_nesting_are_bounded(self):
        cases = (
            ("Say " + "1" * 129 + ".", "integer"),
            ("Say " + "(" * 65 + "1" + ")" * 65 + ".", "nesting"),
            (" " * 4097, "4096-character"),
        )
        for source, expected in cases:
            with self.assertRaises(ControlledLanguageError) as caught:
                parse(source)
            self.assertIn(expected, str(caught.exception))

    def test_left_associated_operation_chain_is_bounded_before_ast_recursion(self):
        source = "Say " + "+".join(["1"] * 1010) + "."
        with self.assertRaises(ControlledLanguageError) as caught:
            parse(source)
        self.assertIn("256-arithmetic-operation", str(caught.exception))
        self.assertLess(caught.exception.position, len(source))

    def test_spanish_alphabetic_identifiers_round_trip_and_run(self):
        source = "Sea año (número) igual a 3.\nDiga año.\n"
        program = parse(source, "es")
        self.assertEqual(parse(render(program, "es"), "es"), program)
        output = []
        compile_controlled(source, "es").run(out=output.append)
        self.assertEqual(output, ["3"])

    def test_semicolon_is_rejected_instead_of_discarded(self):
        with self.assertRaises(ControlledLanguageError) as caught:
            parse("Say 1; Say 2.")
        self.assertIn("character", str(caught.exception))

    def test_language_is_explicit(self):
        with self.assertRaisesRegex(ValueError, "language must be"):
            parse(ENGLISH, "auto")


if __name__ == "__main__":
    unittest.main()
