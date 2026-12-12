import unittest
import tempfile
from pathlib import Path

from englishscript import EnglishError, compile_source, _constitution


class ConstitutionTests(unittest.TestCase):
    def test_pin_uses_the_canonical_source_tree(self):
        source = "This chapter shares nothing.\n"
        same_tree = "\nThis   chapter shares nothing.\n"
        digest = _constitution.canonical_sha256(source)
        self.assertTrue(_constitution.pin_matches(same_tree, digest))
        self.assertFalse(_constitution.pin_matches(source + "\n", "sha256:bad"))

    def test_program_loads_only_the_first_pinned_root_chapter(self):
        root_source = "This chapter is a constitution.\n"
        pin = _constitution.canonical_sha256(root_source)
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "constitution.english").write_text(root_source, encoding="utf-8")
            program_source = (
                f'Use the constitution chapter as the constitution pinned to "{pin}".\n'
                'Say "Ready".\n'
            )
            program = compile_source(program_source, folder=folder, name="main.english")
            self.assertEqual(len(program.compiler.constitutions), 1)
            self.assertTrue(program.compiler.constitutions[0].is_constitution)

    def test_program_refuses_changed_pinned_root_content(self):
        root_source = "This chapter is a constitution.\n"
        pin = _constitution.canonical_sha256(root_source)
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "constitution.english").write_text(
                root_source + "This chapter shares nothing.\n", encoding="utf-8"
            )
            source = f'Use the constitution chapter as the constitution pinned to "{pin}".\n'
            with self.assertRaises(EnglishError) as err:
                compile_source(source, folder=folder, name="main.english")
            self.assertIn("does not match its pinned content hash", err.exception.message)

    def test_constitution_must_be_the_first_chapter_used(self):
        root_source = "This chapter is a constitution.\n"
        pin = _constitution.canonical_sha256(root_source)
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "base.english").write_text("", encoding="utf-8")
            Path(folder, "constitution.english").write_text(root_source, encoding="utf-8")
            source = (
                "Use the base chapter.\n"
                f'Use the constitution chapter as the constitution pinned to "{pin}".\n'
            )
            with self.assertRaises(EnglishError) as err:
                compile_source(source, folder=folder, name="main.english")
            self.assertIn("first chapter used", err.exception.message)

    def test_ordinary_chapter_cannot_declare_itself_the_constitution(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "ordinary.english").write_text(
                "This chapter is a constitution.\n", encoding="utf-8"
            )
            source = "Use the ordinary chapter.\n"
            with self.assertRaises(EnglishError) as err:
                compile_source(source, folder=folder, name="main.english")
            self.assertIn("Only a chapter imported as the pinned constitution", err.exception.message)

    def test_chapter_cannot_add_positive_authority_beyond_the_constitution(self):
        root_source = (
            "This chapter is a constitution.\n"
            "To purchase:\n"
            "    Stop.\n"
            "Nobody may purchase.\n"
        )
        pin = _constitution.canonical_sha256(root_source)
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "constitution.english").write_text(root_source, encoding="utf-8")
            source = (
                f'Use the constitution chapter as the constitution pinned to "{pin}".\n'
                "A person is a kind of thing.\n"
                "A person may purchase.\n"
            )
            with self.assertRaises(EnglishError) as err:
                compile_source(source, folder=folder, name="main.english")
            self.assertIn("additional authority outside the constitution", err.exception.message)

    def test_constitution_leaves_pure_calculations_but_blocks_unruled_writes(self):
        root_source = "This chapter is a constitution.\n"
        pin = _constitution.canonical_sha256(root_source)
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "constitution.english").write_text(root_source, encoding="utf-8")
            pure_source = (
                f'Use the constitution chapter as the constitution pinned to "{pin}".\n'
                "To work out the doubled (number) of a n (number):\n"
                "    Let result be n * 2.\n"
                "    The answer is result.\n"
            )
            compile_source(pure_source, folder=folder, name="pure.english")
            writing_source = (
                f'Use the constitution chapter as the constitution pinned to "{pin}".\n'
                "Let balance be 0.\n"
                "To increase:\n"
                "    Add 1 to balance.\n"
            )
            with self.assertRaises(EnglishError) as err:
                compile_source(writing_source, folder=folder, name="writing.english")
            self.assertIn("no authority rule in the constitution", err.exception.message)
            external_source = (
                f'Use the constitution chapter as the constitution pinned to "{pin}".\n'
                "To announce:\n"
                "    This verb may talk to the user.\n"
                '    Say "Ready".\n'
            )
            with self.assertRaises(EnglishError) as err:
                compile_source(external_source, folder=folder, name="external.english")
            self.assertIn("no authority rule in the constitution", err.exception.message)

    def test_constitution_amendments_must_preserve_existing_laws(self):
        original = "To purchase:\n    Stop.\nNobody may purchase.\n"
        stronger = (
            "To purchase:\n    Stop.\n"
            "To transfer:\n    Stop.\n"
            "Nobody may purchase.\nNobody may transfer.\n"
        )
        weaker = ""

        accepted, reasons = _constitution.check_constitution_non_weakening(original, stronger)
        self.assertTrue(accepted, reasons)

        accepted, reasons = _constitution.check_constitution_non_weakening(original, weaker)
        self.assertFalse(accepted)
        self.assertTrue(any("Nobody may purchase" in reason for reason in reasons), reasons)

    def test_uncheckable_amendment_fails_closed(self):
        accepted, reasons = _constitution.check_constitution_non_weakening(
            "This sentence is not a supported constitutional law.\n",
            "This sentence is not a supported constitutional law.\n",
        )
        self.assertFalse(accepted)
        self.assertTrue(reasons)

    def test_only_authority_amendment_rejects_union_widening(self):
        old = (
            "A manager is a kind of thing.\n"
            "A staff member is a kind of thing.\n"
            "To sign:\n"
            "    Stop.\n"
            "Only a manager may sign.\n"
        )
        new = old.replace(
            "Only a manager may sign.\n",
            "Only a manager may sign.\nOnly a staff member may sign.\n",
        )
        accepted, reasons = _constitution.check_constitution_non_weakening(old, new)
        self.assertFalse(accepted)
        self.assertTrue(any('"staff member" may now sign' in reason for reason in reasons), reasons)

    def test_only_authority_amendment_accepts_a_subkind_attenuation(self):
        old = (
            "A manager is a kind of thing.\n"
            "A staff member is a kind of manager.\n"
            "To sign:\n"
            "    Stop.\n"
            "Only a manager may sign.\n"
        )
        new = old.replace("Only a manager may sign.", "Only a staff member may sign.")
        accepted, reasons = _constitution.check_constitution_non_weakening(old, new)
        self.assertTrue(accepted, reasons)

    def test_authority_amendment_rejects_a_wider_allow_rule(self):
        old = (
            "A manager is a kind of thing.\n"
            "A staff member is a kind of thing.\n"
            "To sign:\n"
            "    Stop.\n"
            "A manager may sign.\n"
        )
        new = old.replace("A manager may sign.\n", "A manager may sign.\nA staff member may sign.\n")
        accepted, reasons = _constitution.check_constitution_non_weakening(old, new)
        self.assertFalse(accepted)
        self.assertTrue(any("authority ceiling" in reason for reason in reasons), reasons)

    def test_authority_amendment_fails_closed_when_actor_hierarchy_changes(self):
        old = (
            "A manager is a kind of thing.\n"
            "A person is a kind of thing.\n"
            "To sign:\n"
            "    Stop.\n"
            "Only a manager may sign.\n"
        )
        new = old.replace("A manager is a kind of thing.", "A manager is a kind of person.")
        accepted, reasons = _constitution.check_constitution_non_weakening(old, new)
        self.assertFalse(accepted)
        self.assertTrue(any("actor hierarchy" in reason for reason in reasons), reasons)


if __name__ == "__main__":
    unittest.main()
