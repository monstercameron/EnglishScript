import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from englishscript import compile_source
from englishscript.__main__ import main
from englishscript._coverage import semantic_coverage
from englishscript._gaps import missing_guarantees, suggest_invariants, unprotected_state
from englishscript._proof_cache import Memory, remembered_proofs
from englishscript._reprove import prove_changes_only

BANK = """An account has a balance (money).
An account can be frozen.

To withdraw an amount (money) from an account:
  Subtract the amount from the account's balance.

Let spare be a new account whose balance is $10.
Withdraw $5 from spare.
"""


def categories(report):
    return [item["category"] for item in report["questions"]]


def sentences(answer):
    return [add["sentence"] for add in answer["add"]]


class MissingGuaranteeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = missing_guarantees(BANK)

    def item(self, category):
        return next(item for item in self.report["questions"] if item["category"] == category)

    def test_names_what_has_not_been_said_about_a_withdrawal(self):
        self.assertEqual(categories(self.report), [
            "may_be_negative", "may_go_below_zero", "used_in_any_state", "nothing_records_it", "anyone_may_do_it"])

    def test_prints_the_sentence_that_settles_each_one_and_has_tried_it(self):
        expected = {
            "may_be_negative": "This verb works only when the amount is more than $0.",
            "may_go_below_zero": "An account's balance is never less than $0.",
            "used_in_any_state": "This verb works only when the account is not frozen.",
            "nothing_records_it": "This verb changes only the account's balance.",
        }
        for category, sentence in expected.items():
            answer = self.item(category)["answers"][0]
            self.assertEqual(sentences(answer), [sentence])
            self.assertTrue(answer["compiles"] and answer["settles"], category)

    def test_a_rule_that_would_break_says_so_and_offers_the_guard_that_proves_it(self):
        answer = self.item("may_go_below_zero")["answers"][0]
        self.assertEqual(answer["proof"], "broken")
        self.assertEqual([add["sentence"] for add in answer["to_prove_it_also_add"]],
                         ["This verb works only when the account's balance is at least the amount."])

    def test_keeping_a_record_adds_the_property_and_the_sentence(self):
        answer = self.item("nothing_records_it")["answers"][1]
        self.assertEqual(sentences(answer), ["An account also has a log (list of money).",
                                             "Add the amount to the account's log."])
        self.assertTrue(answer["compiles"] and answer["settles"])

    def test_who_may_is_not_reported_as_compiling_while_a_call_has_no_actor(self):
        answer = self.item("anyone_may_do_it")["answers"][0]
        self.assertFalse(answer["compiles"])
        self.assertIn("Acting as", answer["note"])
        self.assertEqual(answer["also_needed"]["these_calls"], ["Withdraw $5 from spare."])

    def test_the_stand_in_actor_and_the_wrapped_call_really_compile(self):
        also = self.item("anyone_may_do_it")["answers"][0]["also_needed"]
        source = "A supervisor has a badge (text).\n" + BANK.replace(
            "\nLet spare", "Only a supervisor may withdraw.\n\nLet spare").replace(
            "Withdraw $5 from spare.\n",
            "\n".join(also["add_first"]) + "\n" + also["put_inside"] + "\n  Withdraw $5 from spare.\n")
        compile_source(source)

    def test_a_verb_with_everything_said_is_not_asked_about(self):
        source = BANK.replace(
            "  Subtract",
            "  This verb works only when the amount is more than $0.\n"
            "  This verb works only when the account's balance is at least the amount.\n"
            "  This verb works only when the account is not frozen.\n"
            "  This verb changes only the account's balance.\n"
            "  Subtract").replace("\nTo withdraw", "An account's balance is never less than $0.\n\nTo withdraw")
        self.assertEqual(categories(missing_guarantees(source)), ["anyone_may_do_it"])

    def test_a_rule_that_is_written_but_broken_is_listed_as_not_proved(self):
        source = BANK.replace("\nTo withdraw", "An account's balance is never less than $0.\n\nTo withdraw")
        said = missing_guarantees(source)["said_but_not_proved"]
        self.assertEqual([(e["claim"], e["status"]) for e in said],
                         [("An account's balance is never less than $0.", "broken")])

    def test_a_verb_in_a_chapter_gets_its_sentences_tried_in_the_chapter(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "money.english").write_text(
                "An account has a balance (money).\n\nTo withdraw an amount (money) from an account:\n"
                "  Subtract the amount from the account's balance.\n", encoding="utf-8")
            report = missing_guarantees("Use the money chapter.\n", folder=folder)
        answers = [item["answers"][0] for item in report["questions"]
                   if item["category"] in ("may_be_negative", "may_go_below_zero")]
        self.assertEqual(len(answers), 2)
        self.assertTrue(all(answer["compiles"] and answer["settles"] for answer in answers))

    def test_sentences_beyond_the_limit_are_marked_as_not_tried(self):
        report = missing_guarantees(BANK, limit=1)
        answers = [answer for item in report["questions"] for answer in item["answers"]]
        self.assertTrue(answers[0]["checked"])
        self.assertTrue(all(not a["checked"] and a["compiles"] is None for a in answers[1:]))


class StateAndInvariantTests(unittest.TestCase):
    def test_state_with_no_rule_is_listed_with_who_changes_it(self):
        entry = unprotected_state(BANK)["unprotected"][0]
        self.assertEqual((entry["state"], entry["changed_by"], entry["open_to_anyone"]),
                         ("an account's balance", ["withdraw"], ["withdraw"]))
        self.assertEqual(entry["add"]["proof"], "broken")

    def test_state_with_a_rule_is_not_listed(self):
        source = BANK.replace("\nTo withdraw", "An account's balance is never more than $100.\n\nTo withdraw")
        self.assertEqual(unprotected_state(source)["unprotected"], [])

    def test_only_what_the_prover_proves_is_reported_as_holding(self):
        report = suggest_invariants(BANK)
        self.assertEqual(report["proved"], [])
        self.assertIn("An account's balance is never less than $0.",
                      [e["sentence"] for e in report["not_proved"]])
        guarded = BANK.replace("  Subtract", "  This verb works only when the amount is more than $0 and the "
                                             "account's balance is at least the amount.\n  Subtract")
        proved = [e["sentence"] for e in suggest_invariants(guarded)["proved"]]
        self.assertIn("An account's balance is never less than $0.", proved)
        self.assertIn("An account's balance may provably never increase.", proved)
        self.assertNotIn("An account's balance may provably never decrease.", proved)

    def test_every_proved_suggestion_passes_the_prover_when_written_into_the_program(self):
        from englishscript import prove_source
        source = BANK.replace("  Subtract", "  This verb works only when the amount is more than $0 and the "
                                            "account's balance is at least the amount.\n  Subtract")
        for entry in suggest_invariants(source)["proved"]:
            lines = source.split("\n")
            lines.insert(entry["line"], entry["sentence"])
            results, proved, _ = prove_source("\n".join(lines))
            self.assertIn(entry["sentence"].rstrip("."), [text.rstrip(".") for text in proved])
            self.assertEqual([r.message for r in results if r.status != "holds"], [])

    def test_coverage_counts_what_was_said_and_what_was_proved(self):
        report = semantic_coverage(BANK)
        self.assertEqual(report["totals"]["changing_actions_with_nothing_said"], 1)
        self.assertEqual(report["totals"]["state_with_no_rule"], 1)
        source = BANK.replace("  Subtract", "  This verb works only when the amount is more than $0.\n"
                                            "  By the end, the amount is more than $0.\n  Subtract")
        action = semantic_coverage(source)["actions"][0]
        self.assertEqual([g["evidence"] for g in action["guarantees"]], ["checked while running", "proved"])
        self.assertTrue(action["has_proved_promise"])


class ProveChangesOnlyTests(unittest.TestCase):
    OLD = """An account has a balance (money).
A dog has an age (number).
An account's balance is never more than $100.
A dog's age is never less than 0.

To withdraw an amount (money) from an account:
  This verb works only when the amount is more than $0.
  Subtract the amount from the account's balance.

To age a dog:
  Add 1 to the dog's age.
"""

    def test_every_guarantee_is_proved_again_and_the_reason_is_given(self):
        new = self.OLD.replace("Subtract the amount from", "Add the amount to")
        report = prove_changes_only(self.OLD, new)
        entries = {e["claim"]: e for e in report["guarantees"]}
        account = entries["An account's balance is never more than $100."]
        self.assertEqual((account["before"], account["now"], account["affected_by_change"]), ("holds", "fails", True))
        self.assertIn("shares the name", account["why"])
        dog = entries["A dog's age is never less than 0."]
        self.assertEqual((dog["now"], dog["affected_by_change"]), ("holds", False))
        self.assertEqual(report["totals"]["proved_again"], 2)
        self.assertEqual(report["totals"]["taken_from_an_earlier_proof"], 0)
        self.assertEqual(report["totals"]["got_worse"], 1)

    def test_nothing_is_taken_from_kept_proofs_while_the_report_says_proved_again(self):
        memory = Memory()
        with remembered_proofs(memory) as kept:
            report = prove_changes_only(self.OLD, self.OLD)
        self.assertEqual((report["totals"]["proved_again"], kept.reports, memory.entries), (2, [], {}))

    def test_a_removed_rule_is_reported(self):
        new = self.OLD.replace("A dog's age is never less than 0.\n", "")
        report = prove_changes_only(self.OLD, new)
        self.assertEqual([e["claim"] for e in report["no_longer_stated"]], ["A dog's age is never less than 0."])

    def test_command_line_gives_the_same_json_twice_and_fails_when_something_breaks(self):
        with tempfile.TemporaryDirectory() as folder:
            old, new = Path(folder, "old.english"), Path(folder, "new.english")
            old.write_text(self.OLD, encoding="utf-8")
            new.write_text(self.OLD.replace("Subtract the amount from", "Add the amount to"), encoding="utf-8")
            outputs = []
            for _ in range(2):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.assertEqual(main([str(new), "--prove-changes-only", str(old), "--json"]), 1)
                outputs.append(out.getvalue())
            self.assertEqual(*outputs)
            self.assertEqual(json.loads(outputs[0])["report"], "prove-changes-only")

    def test_each_report_prints_for_people_and_as_json(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "bank.english")
            path.write_text(BANK, encoding="utf-8")
            for option in ("--missing-guarantees", "--unprotected-state", "--suggest-invariants",
                           "--semantic-coverage"):
                text, data = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(text):
                    self.assertEqual(main([str(path), option]), 0)
                with contextlib.redirect_stdout(data):
                    self.assertEqual(main([str(path), option, "--json"]), 0)
                self.assertIn("bank.english", text.getvalue())
                self.assertEqual(json.loads(data.getvalue())["report"], option[2:])


if __name__ == "__main__":
    unittest.main()
