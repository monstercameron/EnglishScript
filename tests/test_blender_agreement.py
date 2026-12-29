"""Faults found by running every example in each way a program can run (whole, recorded, as a page, renamed)."""
from contextlib import redirect_stdout
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from englishscript import EnglishError, compile_source, names
from englishscript._run_record import main as record_run
from englishscript.models import Canned, Transcript
from englishscript.rename import RenameRefused, rename
from englishscript.web_targets import build_hybrid_site, build_web_app


class Renaming(unittest.TestCase):
    def test_a_verb_after_the_comma_of_a_one_line_block(self):
        source = ("Let n be 0.\nTo bump some coins (number):\n  Add the coins to n.\nTry, bump 1.\nIf that fails, say n.\nRepeat 2 times, bump 2.\n"
                  "If n is 5, bump 3.\nFor each step among 1 and 2, bump the step.\nSay n.\n")
        changed = rename(source, "bump", "nudge")
        self.assertNotIn("bump", changed)
        said = []
        compile_source(changed).run(out=said.append)
        self.assertEqual(said, ["11"])

    def test_a_kind_described_over_several_lines_in_structured_english(self):
        source = ("Use structured English.\n\nA customer has:\n  An email (text).\n  A balance (money).\n"
                  "There is a customer called Ann whose email is \"a\" and whose balance is $3.\nSay Ann's balance.\n")
        for old, new in (("customer", "buyer"), ("email", "address"), ("balance", "debt")):
            with self.subTest(old):
                self.assertNotIn(old, rename(source, old, new))
        found = {each["name"]: each["line"] for each in names(source)["names"]}
        self.assertEqual([found[name] for name in ("customer", "email", "balance", "Ann")], [3, 4, 5, 6])

    def test_choices_written_under_each_other(self):
        source = "A mood is one of:\n  calm.\n  cross.\nLet x (mood) be calm.\nSay x.\n"
        self.assertNotIn("calm", rename(source, "calm", "quiet"))

    def test_a_thing_that_is_looked_up_by_a_text_keeps_its_name(self):
        source = ('A lot has a price (number).\nThere is a lot called Tin Whale whose price is 3.\nTo sell a title (text):\n'
                  '  Say the price of the lot called the title.\nSell "Tin Whale".\n')
        with self.assertRaisesRegex(RenameRefused, "^Line 5 has the name in quotes, and line 4 looks for a thing by a text"):
            rename(source, "Tin Whale", "Kite")
        self.assertIn("called Kite", rename(source.replace('Sell "Tin Whale".', 'Sell "Kite".'), "Tin Whale", "Kite"))


class Recording(unittest.TestCase):
    def test_a_recording_made_on_a_simulated_clock(self):
        source = ('Wait for 0.5 seconds.\nAsk the model "Which?" and let word (text) be the reply.\nWait for 1 second.\n'
                  'Ask the model "And then?" and let word two (text) be the reply.\nSay "{word}, {word two}".\n')
        with TemporaryDirectory() as folder:
            path = Path(folder, "answers.jsonl")
            keeping, said, again = Transcript(path, (Canned(["one", "two"]).model, None)), [], []
            compile_source(source).run(out=said.append, model=keeping.model, simulated=True)
            compile_source(source).run(out=again.append, model=Transcript(path).model, simulated=True)
        self.assertEqual((said, again), (["one, two"], ["one, two"]))

    def test_a_run_record_says_that_private_programs_leave_words_out(self):
        public = "A door has a pin (number).\nThere is a door called Front whose pin is 7.\nTo knock:\n  Say \"Hello\".\nKnock.\n"
        with TemporaryDirectory() as folder:
            for source, told in ((public, False), (public.replace("a pin (", "a private pin ("), True)):
                path, printed = Path(folder, "door.english"), io.StringIO()
                path.write_text(source, encoding="utf-8")
                with redirect_stdout(printed):
                    self.assertEqual(record_run([str(path), str(Path(folder, "run.json"))]), 0)
                self.assertEqual("inside a verb, a reaction or a block is left out" in printed.getvalue(), told)


class Pages(unittest.TestCase):
    def test_a_kind_of_ones_own_may_have_a_row_that_is_a_number(self):
        files = build_web_app("A cell has a row (number).\nThere is a cell called First whose row is 2.\nSay First's row.\n").files
        self.assertIn(b">2<", files["index.html"])

    def test_a_page_that_stays_as_built_holds_no_made_up_answer(self):
        question = 'Judge "Is it urgent?" about "a letter" and let the sureness (percent) be the chance.\n'
        guarded = f"Try:\n  {question}  Say \"Sure: {{the sureness}}\".\nIf that fails because of no model:\n  Say \"Nobody judged it\".\n"
        page = build_hybrid_site(guarded).files["index.html"]
        self.assertIn(b"Nobody judged it", page)
        self.assertNotIn(b"50%", page)
        with self.assertRaisesRegex(EnglishError, "would need a model's answer while it is built"):
            build_hybrid_site(question + "Say the sureness.\n")


if __name__ == "__main__":
    unittest.main()
