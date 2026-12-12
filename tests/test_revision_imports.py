from fractions import Fraction
from pathlib import Path
import tempfile
import unittest

from englishscript import compile_source
from englishscript._revision import offer_revision, restore_revision
from englishscript.lexer import EnglishError
from englishscript.runtime import Env


HELPER = '''This chapter shares only compute fee.
Let audit note be "private internal note".
To compute fee for a purchase (money), giving (money):
  This verb may be rewritten.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least the purchase or the answer is at most the purchase.
  The answer is 10% of the purchase.
'''

ENTRY = '''Use the helper chapter.
Let operation (verb taking (money), giving (money)) be the verb compute fee.
'''


class ImportedRevisionTests(unittest.TestCase):
    def compile_entry(self, folder, source=ENTRY):
        (folder / "helper.english").write_text(HELPER, encoding="utf-8")
        return compile_source(source, folder=folder)

    def test_captured_imported_verb_observes_installed_and_restored_revision(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            output = []
            world = self.compile_entry(folder).run(out=output.append)
            captured = world.globals.vars["operation"]

            def call_captured():
                return captured.fn(Env(world.globals), [Fraction(100)])

            self.assertEqual(call_captured(), Fraction(10))
            offered = offer_revision(world, "compute fee", "The answer is 5% of the purchase.")
            self.assertIsNone(offered.error)
            self.assertEqual(offered.revision, 2)
            self.assertIsNone(world.settle())
            self.assertEqual(call_captured(), Fraction(5))
            self.assertEqual(world.revisions["compute fee"].active_rev, 2)

            self.assertIsNone(restore_revision(world, "compute fee", 1))
            self.assertIsNone(world.settle())
            self.assertEqual(call_captured(), Fraction(10))
            self.assertEqual(world.revisions["compute fee"].active_rev, 1)
            self.assertEqual(output, [])

    def test_entry_cannot_read_imported_private_value_or_rewrite_its_verb(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            source = ENTRY + "Say the audit note.\n"
            with self.assertRaises(EnglishError):
                self.compile_entry(folder, source)

        blocked_sources = (
            "Use the helper chapter.\nRestore compute fee to revision 1.\n",
            "Use the helper chapter.\nVerify a revision called lower fee for compute fee:\n  The answer is 5% of the purchase.\n",
        )
        for source in blocked_sources:
            with tempfile.TemporaryDirectory() as directory:
                folder = Path(directory)
                with self.subTest(source=source), self.assertRaisesRegex(EnglishError, "entry-program"):
                    self.compile_entry(folder, source)

    def test_revision_candidate_cannot_capture_imported_private_value(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            world = self.compile_entry(folder).run(out=lambda _text: None)
            offered = offer_revision(world, "compute fee", "The answer is the audit note.")
            self.assertIsNotNone(offered.error)
            self.assertEqual(world.revisions["compute fee"].active_rev, 1)
            self.assertEqual(tuple(world.revisions["compute fee"].revisions), (1,))


if __name__ == "__main__":
    unittest.main()
