import unittest
from types import SimpleNamespace
from unittest.mock import patch

from englishscript._controlled_diagnostics import (
    ControlledDiagnostic,
    ControlledDiagnosticError,
    compile_controlled_with_diagnostics,
    format_diagnostic,
)
from englishscript._controlled_language import parse, parse_with_offsets
from englishscript.compiler import EnglishError


class ControlledDiagnosticTests(unittest.TestCase):
    def test_helper_returns_the_standard_program_on_success(self):
        program = compile_controlled_with_diagnostics("Diga 3.", "es")
        output = []
        program.run(out=output.append)
        self.assertEqual(output, ["3"])

    def test_native_error_in_expanded_multiline_program_maps_to_original_statement(self):
        source = """Let amount (number) be 2.
To work out the double (number) of a value (number): The answer is value * 2.
Say amount.
"""
        native_error = EnglishError("internal compiler wording", line=SimpleNamespace(number=4), col=0)
        native_error.key = "unknown_variable"
        with patch("englishscript._controlled_diagnostics.compile_source", side_effect=native_error):
            with self.assertRaises(ControlledDiagnosticError) as caught:
                compile_controlled_with_diagnostics(source)
        self.assertEqual(caught.exception.line, 3)
        self.assertEqual(caught.exception.column, 0)
        self.assertNotIn("internal compiler wording", str(caught.exception))
        self.assertEqual(caught.exception.original_error.message, "internal compiler wording")
        self.assertIn("Line 3, column 1", str(caught.exception))
        self.assertIn("Introduce it with a 'Let' sentence", str(caught.exception))

    def test_spanish_diagnostic_uses_original_multiline_location_and_plain_words(self):
        source = "Sea total (número) igual a 3.\nDiga total más ."
        with self.assertRaises(ControlledDiagnosticError) as caught:
            compile_controlled_with_diagnostics(source, "es")
        self.assertEqual(caught.exception.line, 2)
        self.assertGreater(caught.exception.column, 0)
        self.assertIn("Línea 2, columna", str(caught.exception))
        self.assertIn("entero", str(caught.exception))

    def test_spanish_compiler_diagnostic_explains_a_type_mismatch(self):
        source = "Diga 3."
        program = parse(source, "es")
        native_error = EnglishError("underlying type failure", line=SimpleNamespace(number=1), col=0)
        native_error.key = "types"
        from englishscript._controlled_diagnostics import remap_compiler_error

        diagnostic = remap_compiler_error(native_error, source, program, "es")
        self.assertIn("no corresponde al tipo", diagnostic.message)
        self.assertIn("Comprueba que el valor", diagnostic.hint)
        self.assertEqual(diagnostic.original_error.message, "underlying type failure")

    def test_parser_offsets_handle_text_and_money_decimal_periods(self):
        source = 'A product has a price (money).\nThere is a product called Widget whose price is $19.99.\nSay 4.'
        program, offsets = parse_with_offsets(source)
        self.assertEqual(parse(source), program)
        self.assertEqual(len(program.statements), 3)
        self.assertTrue(source[offsets[2]:].startswith("Say"))
        native_error = EnglishError("opaque compiler detail", line=SimpleNamespace(number=3), col=0)
        from englishscript._controlled_diagnostics import remap_compiler_error

        error = remap_compiler_error(native_error, source, program)
        self.assertEqual(error.line, 3)
        self.assertEqual(error.column, 0)
        self.assertEqual(error.original_error.message, "opaque compiler detail")

    def test_multiline_diagnostic_uses_glossary_names_and_keeps_unknown_reason(self):
        source = "Sea cantidad (número) igual a 2.\nDiga cantidad."
        glossary = {"amount": {"es": "cantidad"}}
        program, offsets = parse_with_offsets(source, "es", glossary)
        native_error = EnglishError("An unrecognized compiler condition occurred.", line=SimpleNamespace(number=2), col=0)
        native_error.key = "unlisted_diagnostic_key"
        from englishscript._controlled_diagnostics import remap_compiler_error

        diagnostic = remap_compiler_error(native_error, source, program, "es", glossary)
        self.assertEqual(diagnostic.line, 2)
        self.assertEqual(source[offsets[1]:], "Diga cantidad.")
        self.assertIn(native_error.message, diagnostic.hint)
        self.assertIs(diagnostic.original_error, native_error)

    def test_formatter_localizes_zero_jargon_fallback(self):
        self.assertEqual(
            format_diagnostic(ControlledDiagnostic("es", 2, 3, 1, "No pude revisar esta oración.", "Revisa la línea.")),
            "Línea 2, columna 4: No pude revisar esta oración. Revisa la línea.",
        )


if __name__ == "__main__":
    unittest.main()
