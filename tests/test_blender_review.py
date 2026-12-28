import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from englishscript import _review, compile_source
from englishscript.__main__ import main
from englishscript.lexer import EnglishError

BANK = """An account has a balance (money).
To withdraw an amount (money) from an account:
    Subtract the amount from the account's balance.
Let mine be a new account whose balance is $30.
"""
FLOOR = "may_go_below_zero:withdraw:account.balance"
SIGN = "may_be_negative:withdraw:amount"
WHO = "anyone_may_do_it:withdraw:who"
KEEPS = "nothing_records_it:withdraw:record"
RULE = "An account's balance is never less than $0."


class Review(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.program = self.folder / "bank.english"
        self.program.write_text(BANK, encoding="utf-8")
        self.record = self.folder / "bank.decisions.json"

    def cli(self, *flags):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = main(["review", str(self.program), *flags])
            except SystemExit as stopped:
                code = stopped.code
        return code, out.getvalue(), err.getvalue()

    def questions(self):
        code, out, err = self.cli("--json")
        self.assertEqual(err, "")
        return code, {entry["id"]: entry for entry in json.loads(out)["questions"]}

    def statuses(self):
        return {identity: entry["status"] for identity, entry in self.questions()[1].items()}

    def answer(self, given, *flags):
        code, out, err = self.cli("--answer", given, "--json", *flags)
        self.assertEqual((code, err), (0, ""))
        return json.loads(out)

    def write(self, source):
        self.program.write_text(source, encoding="utf-8")

    def test_the_choices_are_shown_to_end_differently(self):
        entry = self.questions()[1][FLOOR]
        self.assertIn("$30", entry["case"])
        self.assertIn("Withdraw $35", entry["case"])
        outcomes = {option["means"]: option.get("outcome") for option in entry["options"]}
        self.assertEqual(outcomes["No, never."], "It is refused; the balance stays $30.")
        self.assertEqual(outcomes["Yes, that is meant."], "It is allowed; the balance becomes -$5.")
        self.assertEqual(entry["options"][1]["needs"], "a limit")
        self.assertTrue(entry["options"][-1]["defers"])
        self.assertFalse(self.record.exists())

    def test_a_question_about_a_state_is_shown_on_a_thing_in_that_state(self):
        self.write(BANK.replace("(money).\n", "(money).\nAn account can be frozen.\n", 1))
        entry = self.questions()[1]["used_in_any_state:withdraw:account.frozen"]
        self.assertIn("The account is frozen.", entry["case"])
        self.assertEqual(entry["as_written"], "It is allowed; the balance becomes $25.")
        self.assertIn("works only when the account is not frozen", entry["options"][0]["outcome"])
        self.assertEqual(entry["options"][1]["outcome"], "It is allowed; the balance becomes $25.")

    def test_refusing_drafts_a_rule_and_a_case_that_checks_refusal_and_state(self):
        made = self.answer(f"{FLOOR}=A")
        self.assertEqual((made["status"], made["add"]), ("draft", [RULE]))
        self.assertIn("Expect refused to be yes.", made["example"])
        self.assertIn("Expect sample's balance to be $30.", made["example"])
        self.assertTrue(made["candidate_meets_example"])
        self.assertEqual(self.program.read_text(encoding="utf-8"), BANK)
        kept = compile_source(BANK + RULE + "\n" + made["example"], folder=str(self.folder)).test_report()
        self.assertEqual(kept.failed, 0)

    def test_doing_nothing_and_reporting_success_does_not_pass(self):
        example = self.answer(f"{FLOOR}=A")["example"]
        idle = BANK.replace("Subtract the amount from the account's balance.", 'Say "Done.".') + RULE + "\n"
        report = compile_source(idle + example, folder=str(self.folder)).test_report()
        self.assertEqual(report.failed, 1)

    def test_an_overdraft_needs_its_limit(self):
        code, _, err = self.cli("--answer", f"{FLOOR}=B")
        self.assertEqual(code, 1)
        self.assertIn("needs a limit", err)
        made = self.answer(f"{FLOOR}=B:100")
        self.assertEqual(made["add"], ["An account's balance is never less than -$100."])
        self.assertEqual(made["outcome"], "It is allowed; the balance becomes -$5.")
        self.assertTrue(made["candidate_meets_example"])

    def test_an_answer_survives_comments_and_unrelated_changes(self):
        self.answer(f"{FLOOR}=A", "--because", "No overdrafts.")
        self.answer(f"{SIGN}=open")
        before = self.statuses()
        self.write("# A comment.\n\n" + BANK.replace("account:\n", "account:  # still the same\n")
                   + 'To greet:\n    Say "hi".\n')
        after = self.statuses()
        self.assertEqual({identity: after[identity] for identity in before}, before)
        self.assertEqual((before[FLOOR], before[SIGN], before[WHO]), ("draft", "deferred", "open"))

    def test_a_relevant_change_reopens_with_its_reason(self):
        other = "A box has a count (number).\nTo empty a box:\n    Set the box's count to 0.\n"
        self.write(BANK + other)
        elsewhere = "anyone_may_do_it:empty:who"
        self.answer(f"{elsewhere}=dismiss")
        self.answer(f"{FLOOR}=A")
        self.answer(f"{SIGN}=open")
        self.write(self.program.read_text(encoding="utf-8").replace(
            "    Subtract", "    Subtract $1 from the account's balance.\n    Subtract"))
        code, found = self.questions()
        self.assertEqual(code, 1)
        self.assertEqual(found[FLOOR]["status"], "reopened")
        self.assertIn('the sentences of "withdraw" changed', found[FLOOR]["reason"])
        self.assertEqual((found[SIGN]["status"], found[elsewhere]["status"]), ("reopened", "dismissed"))
        self.assertEqual(self.answer(f"{FLOOR}=keep")["status"], "draft")
        self.assertEqual(self.answer(f"{SIGN}=keep")["status"], "deferred")
        self.assertEqual(self.questions()[0], 0)

    def test_a_change_two_verbs_down_reopens_it(self):
        helpers = ('To note a word (text):\n    Say the word.\n'
                   'To log a word (text):\n    Note the word.\n')
        self.write(BANK.replace("To withdraw", helpers + "To withdraw").replace(
            "    Subtract", '    Log "out".\n    Subtract'))
        self.answer(f"{FLOOR}=open")
        self.write(self.program.read_text(encoding="utf-8").replace("    Say the word.", '    Say "{the word}!".'))
        self.assertEqual(self.statuses()[FLOOR], "reopened")

    def test_a_choice_overtaken_by_the_program_can_still_be_settled(self):
        self.answer(f"{FLOOR}=A")
        self.write(BANK + "An account's balance is never less than -$5.\n")
        self.assertEqual(self.statuses()[FLOOR], "reopened")
        code, _, err = self.cli("--answer", f"{FLOOR}=A")
        self.assertEqual(code, 1)
        self.assertIn("=keep", err)
        self.answer(f"{FLOOR}=dismiss")
        self.assertEqual(self.statuses()[FLOOR], "closed")

    def test_the_written_rule_makes_the_answer_accepted_and_taking_it_out_drafts_it_again(self):
        self.answer(f"{FLOOR}=A")
        self.write(BANK + RULE + "\n")
        code, found = self.questions()
        self.assertEqual((code, found[FLOOR]["status"]), (0, "accepted"))
        self.assertNotEqual(found[FLOOR]["proof"][RULE], "proved")
        self.write(BANK)
        self.assertEqual(self.statuses()[FLOOR], "draft")

    def test_the_sentence_has_to_be_in_the_verb_it_was_chosen_for(self):
        other = BANK + "To lend an amount (money) from an account:\n    Add the amount to the account's balance.\n"
        self.write(other)
        added = self.answer(f"{SIGN}=A")["add"][0]
        self.write(other.replace("    Add the amount", f"    {added}\n    Add the amount"))
        self.assertNotEqual(self.statuses()[SIGN], "accepted")
        self.write(other.replace("    Subtract", f"    {added}\n    Subtract"))
        self.assertEqual(self.statuses()[SIGN], "accepted")

    def test_another_rule_about_the_balance_reopens_it(self):
        self.answer(f"{FLOOR}=A")
        self.write(BANK + "An account's balance is never more than $500.\n")
        found = self.questions()[1]
        self.assertEqual(found[FLOOR]["status"], "reopened")
        self.assertIn("the sentences about an account", found[FLOOR]["reason"])

    def test_deferring_and_dismissing_change_nothing(self):
        before = compile_source(BANK, folder=str(self.folder))
        for given in (f"{FLOOR}=open", f"{SIGN}=dismiss", f"{WHO}=C"):
            self.assertEqual(self.answer(given)["add"], [])
        self.assertEqual(self.program.read_text(encoding="utf-8"), BANK)
        self.assertEqual([self.statuses()[i] for i in (FLOOR, SIGN, WHO)], ["deferred", "dismissed", "deferred"])
        found = self.questions()[1]
        self.assertFalse(any("proof" in found[i] for i in (FLOOR, SIGN, WHO)))
        said = []
        before.run(out=said.append)
        self.assertEqual(said, [])

    def test_a_missing_fallback_can_be_put_off_and_closes_when_written(self):
        source = BANK + ("To plan:\n    Find whole numbers x and y at least 0 where:\n        x + y is at most 6.\n"
                         "    Maximize x.\n")
        self.write(source)
        found = [identity for identity in self.statuses() if identity.startswith("missing_fallback:plan:")]
        self.assertEqual(len(found), 1)
        self.assertEqual(self.answer(f"{found[0]}=open")["status"], "deferred")
        self.write("# moved down\n" + source)
        self.assertEqual(self.statuses()[found[0]], "deferred")
        self.write(source + '    If none exists:\n        Say "none".\n')
        self.assertEqual(self.statuses()[found[0]], "closed")

    def test_what_no_case_can_show_is_flagged(self):
        found = self.questions()[1]
        for identity in (WHO, KEEPS):
            self.assertIsNone(found[identity]["case"])
            self.assertIn("No case can be written", found[identity]["unsupported"])
        made = self.answer(f"{KEEPS}=B")
        self.assertNotIn("example", made)
        self.assertIn("No case can be written", made["unresolved"])

    def test_a_choice_refused_when_compiled_has_an_example_of_a_permitted_call(self):
        made = self.answer(f"{SIGN}=A")
        self.assertEqual(made["check"]["call"], "Withdraw -$5 from the sample.")
        self.assertIn("Withdraw $5 from the sample.", made["example"])
        self.assertIn("Expect sample's balance to be $25.", made["example"])
        self.assertTrue(made["candidate_meets_example"])
        accepted = BANK.replace("    Subtract", f"    {made['add'][0]}\n    Subtract")
        self.write(accepted + made["example"])
        self.assertEqual(self.statuses()[SIGN], "accepted")
        report = compile_source(accepted + made["example"], folder=str(self.folder)).test_report()
        self.assertEqual(report.failed, 0)

    def test_a_state_choice_is_checked_again_at_each_review(self):
        frozen = BANK.replace("(money).\n", "(money).\nAn account can be frozen.\n", 1)
        self.write(frozen)
        identity = "used_in_any_state:withdraw:account.frozen"
        made = self.answer(f"{identity}=A")
        self.assertNotIn("Now sample is frozen.", made["example"])
        self.write(frozen.replace("    Subtract", f"    {made['add'][0]}\n    Subtract"))
        self.assertEqual(self.statuses()[identity], "accepted")
        kept = json.loads(self.record.read_text(encoding="utf-8"))
        kept["decisions"][identity]["check"]["setup"].pop()
        self.record.write_text(json.dumps(kept), encoding="utf-8")
        found = self.questions()[1][identity]
        self.assertEqual(found["status"], "reopened")
        self.assertIn("is no longer refused when compiled", found["reason"])

    def test_a_verb_a_chapter_keeps_to_itself_is_tried_in_that_chapter(self):
        money = self.folder / "money.english"
        chapter = ("This chapter shares only account and withdraw.\nAn account has a balance (money).\n"
                   "To withdraw an amount (money) from an account:\n    Charge the amount to the account.\n"
                   "To charge an amount (money) to an account:\n"
                   "    Subtract the amount from the account's balance.\n")
        money.write_text(chapter, encoding="utf-8")
        self.write("Use the money chapter.\nLet mine be a new account whose balance is $30.\nWithdraw $2 from mine.\n")
        identity = "may_go_below_zero:charge:account.balance"
        entry = self.questions()[1][identity]
        self.assertEqual(entry["as_written"], "It is allowed; the balance becomes -$5.")
        self.assertEqual(entry["options"][0]["where"], ["money.english"])
        self.assertEqual(self.questions()[1]["may_go_below_zero:charge:account.balance"]["options"][0]["outcome"],
                         "It is refused; the balance stays $30.")
        made = self.answer(f"{identity}=A")
        self.assertEqual((made["where"], made["example_in"]), (["money.english"], "money.english"))
        money.write_text(chapter + RULE + "\n" + made["example"], encoding="utf-8")
        self.assertEqual(self.statuses()[identity], "accepted")
        self.assertEqual(money.read_text(encoding="utf-8"), chapter + RULE + "\n" + made["example"])

    def test_a_structured_chapter_gets_its_sentences_where_they_belong(self):
        (self.folder / "billing.english").write_text(
            "Use structured English.\n\nChapter Billing.\n\nSection Accounts.\nAn account has a balance (money).\n\n"
            "Section Payments.\nTo settle an account with an amount (money):\n"
            "    Subtract the amount from the account's balance.\n", encoding="utf-8")
        self.write("Use structured English.\n\nChapter Bank.\nUse Billing.\n"
                   "Let mine be a new account whose balance is $30.\nSettle mine with $2.\n")
        found = self.questions()[1]
        floor = found["may_go_below_zero:settle:account.balance"]
        self.assertEqual((floor["file"], floor["line"]), ("billing.english", 9))
        self.assertEqual(floor["options"][0]["outcome"], "It is refused; the balance stays $30.")
        made = self.answer("may_be_negative:settle:amount=C")
        self.assertEqual(made["outcome"], "It is allowed; the balance becomes $35.")
        self.assertTrue(made["candidate_meets_example"])

    def test_the_record_is_read_back_by_a_later_person(self):
        self.answer(f"{FLOOR}=A", "--because", "No overdrafts.")
        code, out, _ = self.cli()
        self.assertEqual(code, 0)
        self.assertIn(f"{FLOOR} — draft", out)
        self.assertIn("Recorded: A (No overdrafts.)", out)
        elsewhere = self.folder / "kept.json"
        self.answer(f"{SIGN}=open", "--record", str(elsewhere))
        self.assertTrue(elsewhere.is_file())

    def test_what_is_refused(self):
        for given, said in ((f"{FLOOR}=Z", "has no choice"), ("nothing=A", "no open question"),
                            (FLOOR, "Answer as ID=A")):
            code, _, err = self.cli("--answer", given)
            self.assertEqual(code, 1, given)
            self.assertIn(said, err)
        self.assertEqual(self.cli("--critic", "--model", "none")[0], 2)
        self.record.write_text("[1]", encoding="utf-8")
        with self.assertRaises(EnglishError):
            _review.read_record(self.record)


if __name__ == "__main__":
    unittest.main()
