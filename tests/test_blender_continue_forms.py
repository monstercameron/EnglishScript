import re
import unittest
from pathlib import Path

from englishscript._completion import _CERTAIN, _Position, _Search, complete, context, with_sentence
from englishscript._trials import Recompile
from englishscript.compiler import compile_source

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"
STANDALONE = re.compile(r"^```englishscript-standalone\n(.*?)^```", re.M | re.S)
EVERY = 16

WORLD = ('A dragon has an age (number) and a gold (number).\n'
         'A dragon can be ancient.\n'
         'There is a dragon called Smaug whose age is 9 and whose gold is 3.\n'
         'Let the score be 1.\n'
         'Let the hoard be a list of 1, 2 and 3.\n'
         'Let the waiting be a list of 4 and 5.\n')
AT = len(WORLD.split("\n"))
NEXT_WORDS = (
    ("Say the number of dragons that ", "are"),
    ("Remove each ", "of"),
    ("Take the first of the waiting ", "as"),
    ("Say a ", "blank"),
    ("Add ", "each"),
    ("Say the dragon with the ", "largest"),
    ("Say the total of the gold of ", "each"),
    ("Say the only one of the ", "hoard"),
    ('Ask "Hi?" and ', "let"),
    ("Repeat 2 times, ", "say"),
    ("If the score is 1, ", "add"),
    ("Try, ", "say"),
    ("For each dragon, ", "say"),
)


def beginnings():
    text = (ROOT / "docs" / "SYNTAX.md").read_text(encoding="utf-8")
    for block in STANDALONE.findall(text):
        rows = block.split("\n")
        for number, row in enumerate(rows, 1):
            for word in re.finditer(r"[^\s#]+", row):
                written = row[:word.end()]
                if context(written.lstrip()) == "code":
                    yield "\n".join(rows[:number - 1] + [written] + rows[number:]), number, written


class NeverInvalid(unittest.TestCase):
    def test_no_beginning_of_a_syntax_example_is_called_invalid(self):
        every = list(beginnings())
        self.assertGreater(len(every), 2000)
        for source, line, written in every[::EVERY]:
            at = _Position(source, line, None)
            if at.settle(EXAMPLES, None, None) is not None:
                continue
            search = _Search(at, 600, 100, None)
            search.oracle = Recompile(at.source, line, EXAMPLES, None, None, at.skipped)
            whole = search.join(at.base.rstrip(), at.partial)
            if not whole:
                continue
            for refusal in (search.misfit(whole), search.refused(whole)):
                said = "" if refusal is None else refusal["message"] + " " + refusal["hint"]
                self.assertIsNone(_CERTAIN.search(said), (written, said))


class FinishedSentence(unittest.TestCase):
    def test_a_finished_sentence_is_called_complete_and_offers_what_fits_before_its_period(self):
        source = WORLD + "Say the score."
        found = complete(source, AT, seconds=600, compiles=300)
        self.assertEqual(found["status"], "complete")
        self.assertIn("This sentence is complete", found["explanation"])
        entry = next(entry for entry in found["suggestions"] if entry["text"] == "plus")
        self.assertEqual(entry["replace"]["start"], len("Say the score") + 1)
        compile_source(with_sentence(source, AT, entry["lines"], found["skipped_lines"]))


class NextWord(unittest.TestCase):
    def test_the_forms_read_by_looking_ahead_offer_their_next_word(self):
        for written, wanted in NEXT_WORDS:
            with self.subTest(written=written):
                source = WORLD + written + wanted[0]
                found = complete(source, AT, seconds=600, compiles=1500)
                entry = next((entry for entry in found["suggestions"] if entry["text"] == wanted), None)
                self.assertIsNotNone(entry, (found["status"], found["explanation"]))
                compile_source(with_sentence(source, AT, entry["lines"], found["skipped_lines"]))


if __name__ == "__main__":
    unittest.main()
