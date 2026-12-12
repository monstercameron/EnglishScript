import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from englishscript.__main__ import main


class ControlledLanguageCLITests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / "program.english"
        self.stdout = io.StringIO()
        self.stderr = io.StringIO()

    def invoke(self, *arguments):
        self.stdout.seek(0)
        self.stdout.truncate(0)
        self.stderr.seek(0)
        self.stderr.truncate(0)
        with contextlib.redirect_stdout(self.stdout), contextlib.redirect_stderr(self.stderr):
            code = main([str(self.source), *arguments])
        return code, self.stdout.getvalue(), self.stderr.getvalue()

    def test_english_and_spanish_run_through_cli(self):
        cases = (
            ("Let total (number) be 2 plus 3 times 4.\nSay total.\n", "en", "14\n"),
            ("Sea total (número) igual a 2 más 3 por 4.\nDiga total.\n", "es", "14\n"),
        )
        for source, language, expected in cases:
            with self.subTest(language=language):
                self.source.write_text(source, encoding="utf-8")
                code, output, error = self.invoke("--language", language)
                self.assertEqual(code, 0, error)
                self.assertEqual(output, expected)

    def test_translation_and_check_use_same_controlled_program(self):
        self.source.write_text("Sea total (número) igual a 2 más 3.\nDiga total.\n", encoding="utf-8")
        code, output, error = self.invoke("--language=es", "--translate-to", "en", "--check")
        self.assertEqual(code, 0, error)
        self.assertEqual(output, "Let total (number) be 2 plus 3.\nSay total.\n")
        translated = self.root / "translated.english"
        translated.write_text(output, encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as checked, contextlib.redirect_stderr(self.stderr):
            self.assertEqual(main([str(translated), "--language", "en", "--check"]), 0)
        self.assertIn("Nothing was run.", checked.getvalue())

    def test_translation_never_runs_say_statements(self):
        self.source.write_text('Diga "visible only when run".\n', encoding="utf-8")
        code, output, error = self.invoke("--language", "es", "--translate-to", "en")
        self.assertEqual(code, 0, error)
        self.assertEqual(output, 'Say "visible only when run".\n')
        self.assertNotIn("visible only when run\n", output)
        self.assertEqual(error, "")

    def test_prove_mode_uses_shared_prover(self):
        self.source.write_text("Sea total (número) igual a 2 más 3.\nEn todos los casos, total es 5.\n", encoding="utf-8")
        code, output, error = self.invoke("--language", "es", "--prove")
        self.assertEqual(code, 0, error)
        self.assertIn("holds", output)
        self.assertIn("En todos los casos, total es 5.", output)

    def test_glossary_is_used_for_parse_and_translation(self):
        self.source.write_text("Sea precio (número) igual a 7.\nDiga precio.\n", encoding="utf-8")
        glossary = self.root / "glossary.json"
        glossary.write_text('{"price":{"en":"price","es":"precio"}}', encoding="utf-8")
        code, output, error = self.invoke("--language", "es", "--translate-to", "en", "--glossary", str(glossary), "--check")
        self.assertEqual(code, 0, error)
        self.assertIn("Let price (number) be 7.", output)

    def test_translation_requires_explicit_source_language(self):
        self.source.write_text("Say 1.\n", encoding="utf-8")
        with self.assertRaises(SystemExit) as caught:
            with contextlib.redirect_stderr(self.stderr):
                main([str(self.source), "--translate-to", "es"])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("requires an explicit --language", self.stderr.getvalue())

    def test_glossary_rejects_duplicate_keys(self):
        self.source.write_text("Sea total (número) igual a 1.\n", encoding="utf-8")
        glossary = self.root / "glossary.json"
        glossary.write_text('{"item":{"en":"one"},"item":{"es":"uno"}}', encoding="utf-8")
        code, output, error = self.invoke("--language", "es", "--glossary", str(glossary))
        self.assertEqual(code, 1)
        self.assertEqual(output, "")
        self.assertIn("valid controlled-language glossary", error)

    def test_unknown_operations_and_unsupported_cli_features_fail_closed(self):
        self.source.write_text("Asignar total a 2.\n", encoding="utf-8")
        code, output, error = self.invoke("--language", "es", "--check")
        self.assertEqual(code, 1)
        self.assertEqual(output, "")
        self.assertIn("se esperaba Sea", error)
        with self.assertRaises(SystemExit) as caught:
            with contextlib.redirect_stderr(self.stderr):
                main([str(self.source), "--language", "es", "--model", "replay:trace"])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("does not support --model", self.stderr.getvalue())

    def test_unicode_frontend_error_is_reported_without_running(self):
        self.source.write_text("Diga ².\n", encoding="utf-8")
        code, output, error = self.invoke("--language", "es")
        self.assertEqual(code, 1)
        self.assertEqual(output, "")
        self.assertIn("carácter", error)
        self.assertNotIn("²", error)

    def test_omitting_language_preserves_the_standard_compiler(self):
        self.source.write_text('Say "ordinary compiler".\n', encoding="utf-8")
        code, output, error = self.invoke()
        self.assertEqual(code, 0, error)
        self.assertEqual(output, "ordinary compiler\n")


if __name__ == "__main__":
    unittest.main()
