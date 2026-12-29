"""A chapter writes revisions of its own verbs, and only the program decides when they are used."""
import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source

VERB = '''To count the tokens for a price (number), giving (number):
  This verb may be rewritten.
  This verb works only when the price is at least 0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least 2 * the price.
  By the end, the answer is at most 3 * the price.
  The answer is 2 * the price.
'''
LATE = "A revision called late prices for count the tokens:\n  The answer is 3 * the price.\n"
USE = "Use the tills chapter.\n"
COUNT = "Count the tokens for 12 and let %s be the result.\nSay %s.\n"


def count(name):
    return COUNT % (name, name)


class ChapterRevisions(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def said(self, chapter, source, **others):
        for name, text in {"tills": chapter, **others}.items():
            (self.folder / f"{name}.english").write_text(text, encoding="utf-8")
        out = []
        compile_source(source, folder=self.folder).run(out=out.append, simulated=True)
        return out

    def refused(self, chapter, source, pattern, **others):
        with self.assertRaisesRegex(EnglishError, pattern):
            self.said(chapter, source, **others)

    def test_the_program_installs_and_restores_a_chapters_revision(self):
        self.assertEqual(self.said(VERB + LATE, USE + count("early") + "Install late prices.\n" + count("dear")
                                   + "Let the version be the active revision of count the tokens.\nSay the version.\n"
                                   + "Restore count the tokens to the original.\n" + count("cheap")),
                         ["24", "36", "2", "24"])

    def test_it_is_seen_by_the_chapters_own_calls(self):
        chapter = VERB + LATE + "To quote:\n" + "".join(f"  {line}\n" for line in count("quoted").splitlines())
        self.assertEqual(self.said(chapter, USE + "Quote.\nInstall late prices.\nQuote.\n"), ["24", "36"])

    def test_a_trial_and_a_wait(self):
        self.assertEqual(self.said(VERB + LATE, USE + count("early") + "Install late prices for 99% of calls with seed 1.\n"
                                   + "Wait for 1 second.\n" + "Restore count the tokens to the original.\n" + count("cheap")),
                         ["24", "24"])

    def test_a_program_that_reaches_the_verb_through_another_chapter(self):
        desk = USE + "To quote:\n" + "".join(f"  {line}\n" for line in count("quoted").splitlines())
        self.assertEqual(self.said(VERB + LATE, "Use the desk chapter.\nQuote.\n", desk=desk), ["24"])
        self.refused(VERB + LATE, "Use the desk chapter.\nInstall late prices.\n", "can't say that verb", desk=desk)

    def test_a_revision_that_breaks_the_promises_is_refused_at_its_own_line(self):
        self.refused(VERB + LATE.replace("3 *", "4 *"), USE, "(?i)promise|prove|hold|at most")

    def test_only_the_program_installs(self):
        for action in ("Install late prices.\n", "Restore count the tokens to the original.\n"):
            with self.subTest(action):
                self.refused(VERB + LATE + action, USE, "top level of the entry program")

    def test_no_other_file_can_rewrite_a_chapters_verb(self):
        self.refused(VERB, USE + LATE, "No directly visible entry-program verb")
        self.refused(VERB, USE + "Restore count the tokens to the original.\n", "No directly visible entry-program verb")
        self.refused(VERB, "Use the thief chapter.\n" + USE, "teaches no verb", thief=USE + LATE)
        self.refused(VERB + LATE, USE + LATE.replace("late prices", "night prices"), "No directly visible|entry-program")

    def test_a_verb_the_program_cannot_say_cannot_be_revised_by_it(self):
        self.refused("This chapter shares only opening.\nLet the opening be 5.\n" + VERB + LATE,
                     USE + "Install late prices.\n", "can't say that verb")


if __name__ == "__main__":
    unittest.main()
