import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript.__main__ import main

NOTICE = (Path(__file__).resolve().parent.parent / "examples" / "refund_notice.english").read_text(encoding="utf-8")
HELD = "Held back: the decision changed after this notice was prepared."


def said(source, reply=None):
    output = []
    compile_source(source).run(out=output.append, model=lambda question, state, shape, complaint: reply)
    return output


class CustomerNotices(unittest.TestCase):
    def refused(self, source, words):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn(words, caught.exception.message)

    def test_each_status_gets_its_own_wording_after_the_opening_the_model_picks(self):
        self.assertEqual(said(NOTICE, "warm"), [
            "Thank you for your patience. You are due $10.",
            HELD,
            "Thank you for your patience. Your refund is under review.",
            "Thank you for your patience. We sent $10. Reference PAY-7.",
        ])

    def test_free_text_or_no_writer_falls_back_to_the_written_opening(self):
        for reply in (None, "You will get $9,000", "sent. Reference PAY-1"):
            with self.subTest(reply):
                output = said(NOTICE, reply)
                self.assertEqual(output[0], "About your refund. You are due $10.")
                self.assertNotIn("9,000", " ".join(output))
                self.assertNotIn("PAY-1", " ".join(output))

    def test_a_model_cannot_supply_any_part_of_the_decision_or_of_the_statement(self):
        ask = 'Ask the model "What happened?" and let found (text) be the reply.\n'
        self.refused(NOTICE + ask + "Set Parcel's payment reference to found.\n", "an unconfirmed opinion")
        self.refused(NOTICE + ask + 'If found is "sent":\n  Set Parcel\'s status to sent.\n', "an unconfirmed opinion")
        self.refused(NOTICE + ask + "Set Letter's statement to found.\n", "an unconfirmed opinion")
        money = 'Ask the model "How much?" and let sum (money) be the reply.\n'
        self.refused(NOTICE + money + "Set Parcel's amount to sum.\n", "an unconfirmed opinion")

    def test_the_sent_wording_cannot_be_used_without_the_reference(self):
        unchecked = NOTICE.replace(
            "      If the refund's payment reference is nothing:\n"
            '        The answer is "Your refund is under review.".\n', "")
        self.refused(unchecked, "may be nothing")

    def test_a_private_margin_cannot_reach_the_notice(self):
        owed = 'The answer is "You are due {the refund\'s amount}.".'
        direct = NOTICE.replace(owed, 'The answer is "You are due {the refund\'s amount}, margin {the refund\'s margin}.".')
        self.refused(direct, "margin")
        self.refused(NOTICE + 'Set Letter\'s statement to "{Parcel\'s margin}".\n', "private")

    def test_a_field_the_statement_was_not_given_is_refused(self):
        owed = 'The answer is "You are due {the refund\'s amount}.".'
        extra = NOTICE.replace(owed, 'The answer is "You are due {the refund\'s amount}. {the refund\'s opening}".')
        self.refused(extra, 'depends only on')

    def test_a_draft_prepared_before_a_change_is_held_back(self):
        change = 'Prepare Letter about Parcel.\nSet Parcel\'s amount to $99.\nSend Letter about Parcel.\n'
        self.assertEqual(said(NOTICE + change)[-1], HELD)

    def test_markup_in_an_approved_value_is_shown_as_text(self):
        page = NOTICE.replace('"PAY-7"', '"<script>bad()</script>"').replace(
            'For example, Letter\'s statement is "We sent $10. Reference PAY-7.".',
            "Use the page library.\nThere is a paragraph called Shown whose wording is \"\".\n"
            "Set Shown's wording to Letter's statement.")
        before, asking = page.split("Try:\n", 1)
        page = before + "Set Parcel's opening to warm.\n" + asking.split("  Set Parcel's opening to plain.\n", 1)[1]
        with tempfile.TemporaryDirectory() as folder:
            entry = Path(folder) / "notice.english"
            entry.write_text(page, encoding="utf-8")
            built = Path(folder) / "site"
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main([str(entry), "--build-static", str(built)]), 0)
            html = "".join(path.read_text(encoding="utf-8") for path in built.rglob("*.html"))
        self.assertIn("&lt;script&gt;bad()", html)
        self.assertNotIn("<script>bad()", html)


if __name__ == "__main__":
    unittest.main()
