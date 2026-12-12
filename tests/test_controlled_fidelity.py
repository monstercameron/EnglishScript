import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from englishscript._controlled_language import (
    Arithmetic,
    ControlledLanguageError,
    Integer,
    WorkOut,
    compile_controlled,
    lower,
    parse,
    render,
)

GLOSSARY = {"double": {"en": "double", "es": "doble"}}
ENGLISH = """To work out the double (number) of a n (number): The answer is n times 2.
Say the double of 3 plus 1.
Say the double of (3 plus 1).
Say 2 times the double of 3 plus 1.
"""
SPANISH = """Para calcular el doble (número) de un n (número): La respuesta es n por 2.
Diga el doble de 3 más 1.
Diga el doble de (3 más 1).
Diga 2 por el doble de 3 más 1.
"""


class ControlledFidelityTests(unittest.TestCase):
    def test_text_rejects_every_core_line_splitter_and_quote_normalization_character(self):
        for language, prefix in (("en", "Say "), ("es", "Diga ")):
            for char in "\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029\x00“”":
                with self.subTest(language=language, codepoint=f"U+{ord(char):04X}"), self.assertRaises(ControlledLanguageError) as caught:
                    parse(prefix + json.dumps("left" + char + "right", ensure_ascii=False) + ".", language)
                self.assertIn("separadores" if language == "es" else "line separator", str(caught.exception))

    def test_curly_apostrophes_are_preserved_as_text(self):
        source = 'Say "the king’s name".'
        program = parse(source)
        self.assertIn("king’s", lower(program))
        output = []
        compile_controlled(source).run(out=output.append)
        self.assertEqual(output, ["the king’s name"])

    def test_worked_out_calls_consume_one_primary_and_parenthesized_arguments(self):
        english = parse(ENGLISH, "en", GLOSSARY)
        spanish = parse(SPANISH, "es", GLOSSARY)
        self.assertEqual(english, spanish)
        self.assertEqual(english.statements[1].value, Arithmetic("+", WorkOut("double", Integer(3)), Integer(1)))
        self.assertEqual(english.statements[2].value, WorkOut("double", Arithmetic("+", Integer(3), Integer(1))))
        self.assertEqual(lower(english), lower(spanish))
        for source, language in ((ENGLISH, "en"), (SPANISH, "es")):
            with self.subTest(language=language):
                output = []
                compile_controlled(source, language, GLOSSARY).run(out=output.append)
                self.assertEqual(output, ["7", "8", "13"])

    def test_rendering_preserves_call_and_arithmetic_grouping(self):
        program = parse(ENGLISH, "en", GLOSSARY)
        for language in ("en", "es"):
            translated = render(program, language, GLOSSARY)
            self.assertEqual(parse(translated, language, GLOSSARY), program)
            self.assertIn("double of (3 plus 1)" if language == "en" else "doble de (3 más 1)", translated)

    def test_cli_executes_both_languages_and_translation_keeps_the_same_grouping(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            glossary_path = folder / "glossary.json"
            glossary_path.write_text(json.dumps(GLOSSARY, ensure_ascii=False), encoding="utf-8")
            english_path = folder / "example.english"
            english_path.write_text(ENGLISH, encoding="utf-8")
            command = [sys.executable, "-m", "englishscript", "--language", "en", "--glossary", str(glossary_path)]
            run_en = subprocess.run([*command, str(english_path)], cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=30)
            self.assertEqual(run_en.returncode, 0, run_en.stderr)
            self.assertEqual(run_en.stdout, "7\n8\n13\n")
            translate = subprocess.run([*command, "--translate-to", "es", str(english_path)], cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=30)
            self.assertEqual(translate.returncode, 0, translate.stderr)
            self.assertEqual(parse(translate.stdout, "es", GLOSSARY), parse(ENGLISH, "en", GLOSSARY))
            spanish_path = folder / "ejemplo.english"
            spanish_path.write_text(translate.stdout, encoding="utf-8")
            translate_back = subprocess.run([sys.executable, "-m", "englishscript", "--language", "es", "--glossary", str(glossary_path), "--translate-to", "en", str(spanish_path)], cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=30)
            self.assertEqual(translate_back.returncode, 0, translate_back.stderr)
            self.assertEqual(parse(translate_back.stdout, "en", GLOSSARY), parse(ENGLISH, "en", GLOSSARY))
            run_es = subprocess.run([sys.executable, "-m", "englishscript", "--language", "es", "--glossary", str(glossary_path), str(spanish_path)], cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=30)
            self.assertEqual(run_es.returncode, 0, run_es.stderr)
            self.assertEqual(run_es.stdout, "7\n8\n13\n")


if __name__ == "__main__":
    unittest.main()
