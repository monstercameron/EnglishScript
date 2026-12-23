import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from englishscript import EnglishError, __version__, compile_file
from englishscript import _chapter_pin
from englishscript.__main__ import main
from englishscript.describe import compute_ast_sha256


class ChapterPinTests(unittest.TestCase):
    def test_canonical_hash_ignores_comments_spacing_and_indent_width(self):
        original = 'Chapter Rules.\n\nTo decide:\n  If 1 is 1:\n    Say "approved".\n'
        reformatted = '# Header comment\nChapter Rules.\n\nTo decide:\n    If 1 is 1: # unchanged rule\n        Say "approved".\n'
        self.assertEqual(_chapter_pin.canonical_chapter_pin(original),
                         _chapter_pin.canonical_chapter_pin(reformatted))

    def test_literals_and_block_nesting_change_the_hash(self):
        source = 'To decide:\n  If 1 is 1:\n    Say "approved".\n'
        changed_string = source.replace("approved", "declined")
        changed_number = source.replace("1 is 1", "1 is 2")
        source_with_next_step = 'To decide:\n  If 1 is 1:\n    Say "approved".\n  Say "done".\n'
        nested_next_step = 'To decide:\n  If 1 is 1:\n    Say "approved".\n    Say "done".\n'
        digest = _chapter_pin.canonical_chapter_pin(source)
        self.assertNotEqual(digest, _chapter_pin.canonical_chapter_pin(changed_string))
        self.assertNotEqual(digest, _chapter_pin.canonical_chapter_pin(changed_number))
        self.assertNotEqual(_chapter_pin.canonical_chapter_pin(source_with_next_step),
                            _chapter_pin.canonical_chapter_pin(nested_next_step))

    def test_compiler_version_is_part_of_the_pin(self):
        source = "To decide:\n  Say \"approved\".\n"
        self.assertNotEqual(_chapter_pin.canonical_chapter_pin(source, __version__),
                            _chapter_pin.canonical_chapter_pin(source, "future-version"))
        prior_digest = "sha256:" + compute_ast_sha256(source)
        self.assertFalse(_chapter_pin.matches_chapter_pin(source, prior_digest))

    def test_pin_format_is_strict_and_case_normalized(self):
        pin = "sha256:" + "A" * 64
        self.assertEqual(_chapter_pin.parse_pin(pin), "sha256:" + "a" * 64)
        for invalid in ("sha256:bad", "sha256:" + "a" * 63, "SHA256:" + "a" * 64,
                        "sha256:" + "a" * 65, "sha256:" + "g" * 64):
            with self.subTest(pin=invalid):
                self.assertIsNone(_chapter_pin.parse_pin(invalid))

    def test_pre_discovery_removes_well_formed_and_malformed_pin_suffixes(self):
        self.assertEqual(_chapter_pin.strip_pin_clause(
            'Use the rules chapter (pinned "sha256:bad").'), "Use the rules chapter.")
        self.assertEqual(_chapter_pin.strip_pin_clause(
            'Use the rules chapter (pinned "sha256:bad"'), "Use the rules chapter")

    def test_pinned_chapter_import_validates_loaded_source(self):
        chapter = 'This chapter shares only respond.\n\nTo respond:\n  Say "approved".\n'
        pin = _chapter_pin.canonical_chapter_pin(chapter)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            reformatted = '# reviewed\nThis chapter shares only respond.\n\nTo respond:\n    Say "approved".\n'
            (root / "rules.english").write_text(reformatted, encoding="utf-8")
            (root / "app.english").write_text(
                f'Use the rules chapter (pinned "{pin}").\n', encoding="utf-8")
            program = compile_file(root / "app.english")
            unit = next(unit for unit in program.compiler.chapters.values() if unit.name == "rules")
            self.assertEqual(unit.chapter_pin, pin)
            self.assertEqual(unit.source, reformatted)

            (root / "rules.english").write_text(reformatted.replace("approved", "declined"), encoding="utf-8")
            with self.assertRaisesRegex(EnglishError, "does not match its pinned content hash"):
                compile_file(root / "app.english")

    def test_the_command_line_prints_a_pin_that_works_and_a_mismatch_names_the_new_one(self):
        chapter = 'This chapter shares only respond.\n\nTo respond:\n  Say "approved".\n'
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "rules.english").write_text(chapter, encoding="utf-8")
            printed = io.StringIO()
            with redirect_stdout(printed):
                self.assertEqual(main([str(root / "rules.english"), "--pin"]), 0)
            pin = printed.getvalue().strip()
            (root / "app.english").write_text(
                f'Use the rules chapter (pinned "{pin}").\nRespond.\n', encoding="utf-8")
            output = []
            compile_file(root / "app.english").run(out=output.append)
            self.assertEqual(output, ["approved"])

            changed = chapter.replace("approved", "declined")
            (root / "rules.english").write_text(changed, encoding="utf-8")
            with self.assertRaises(EnglishError) as caught:
                compile_file(root / "app.english")
            self.assertIn(_chapter_pin.canonical_chapter_pin(changed), str(caught.exception))

    def test_pinned_structured_chapter_is_discovered_and_checked(self):
        chapter = 'Use structured English.\nChapter Rules.\nThis chapter shares only respond.\nTo respond:\n  Say "approved".\n'
        pin = _chapter_pin.canonical_chapter_pin(chapter)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "rules.english").write_text(chapter, encoding="utf-8")
            (root / "app.english").write_text(
                f'Use structured English.\nChapter App.\nUse the rules chapter (pinned "{pin}").\n',
                encoding="utf-8",
            )
            program = compile_file(root / "app.english")
            self.assertTrue(any(getattr(unit, "chapter_pin", None) == pin
                                for unit in program.compiler.chapters.values()))

    def test_pinned_book_chapter_can_have_an_alias(self):
        chapter = 'This chapter shares nothing.\n'
        pin = _chapter_pin.canonical_chapter_pin(chapter)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            clinic = root / "clinic"
            clinic.mkdir()
            (clinic / "dosing.english").write_text(chapter, encoding="utf-8")
            (root / "app.english").write_text(
                f'Use the dosing chapter of the clinic book (pinned "{pin}") as Dose.\n',
                encoding="utf-8",
            )
            program = compile_file(root / "app.english")
            self.assertEqual(program.compiler.main.aliases["dose"].chapter_pin, pin)

    def test_imported_program_ast_hash_changes_with_a_dependency(self):
        from englishscript.describe import compute_ast_sha256

        main = 'Use the rules chapter.\nSay "ready".\n'
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            dependency = root / "rules.english"
            dependency.write_text('This chapter shares nothing.\nSay "approved".\n', encoding="utf-8")
            entry = root / "app.english"
            entry.write_text(main, encoding="utf-8")
            first = compile_file(entry)
            first_hash = compute_ast_sha256(main, program=first.compiler)
            dependency.write_text('This chapter shares nothing.\nSay "declined".\n', encoding="utf-8")
            second = compile_file(entry)
            second_hash = compute_ast_sha256(main, program=second.compiler)
            self.assertNotEqual(first_hash, second_hash)

    def test_malformed_parenthetical_pin_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "rules.english").write_text("To answer:\n  Say \"approved\".\n", encoding="utf-8")
            (root / "app.english").write_text(
                'Use the rules chapter (pinned "sha256:bad").\n', encoding="utf-8")
            with self.assertRaisesRegex(EnglishError, "exactly 64 hexadecimal digits"):
                compile_file(root / "app.english")


if __name__ == "__main__":
    unittest.main()
