"""Changing only one input may never change what is named (issue 150)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from englishscript import _paired, compile_source, compiler, lint, prove_source
from englishscript._cases import collect, recheck
from englishscript.describe import build_certificate
from englishscript.lexer import EnglishError

CUSTOMER = """A customer has:
  a nickname (text).
  a total (number).

"""

RULE = "Changing only the customer's nickname may never change the answer."

NOTICES = """A customer has:
  a nickname (text).
  a total (money).
A customer can be flagged.
A notice has:
  a message (text).

Whenever a customer becomes flagged:
  There is a new notice whose message is "flagged".

To quote a customer, giving (money):
  Changing only the customer's nickname may never change the answer or the number of notices.
  If the customer's nickname is "watch":
    Now the customer is flagged.
  The answer is the customer's total.
"""

RECORDS = """A customer has:
  a nickname (text).
  a total (money).
A customer can be flagged.
A notice has:
  a message (text).

Whenever a customer becomes flagged:
  There is a new notice whose message is "flagged".
"""


def price(*body, rule=RULE):
    lines = "".join(f"  {line}\n" for line in body)
    return f"{CUSTOMER}To work out the price (number) of a customer:\n  {rule}\n{lines}"


class Paired(unittest.TestCase):
    def one(self, source, folder=None):
        results, _, c = prove_source(source, folder=folder)
        found = [r for r in results if r.paired is not None]
        self.assertEqual(len(found), 1, [r.message for r in results])
        return found[0], results, c

    def status(self, source, wanted, *says):
        result, _, _ = self.one(source)
        self.assertEqual(result.status, wanted, result.message)
        for words in says:
            self.assertIn(words, result.message)
        return result

    def test_a_flat_price_holds(self):
        source = CUSTOMER + "To work out the fee (number) of a customer:\n  The answer is 5.\n\n" + \
            f"To work out the price (number) of a customer:\n  {RULE}\n  The answer is the fee of the customer.\n"
        self.status(source, "holds")

    def test_a_price_chosen_by_a_helper_gives_a_pair_alike_in_all_else(self):
        source = CUSTOMER + 'To work out the fee (number) of a customer:\n' \
            '  If the customer\'s nickname is "vip", the answer is 1.\n  Otherwise, the answer is 5.\n\n' \
            f"To work out the price (number) of a customer:\n  {RULE}\n  The answer is the fee of the customer.\n"
        result = self.status(source, "fails", "changes the answer", '"vip" gives 1', "gives 5")
        pair = result.witness
        first, second = pair.inputs["customer"]["fields"], pair.other["customer"]["fields"]
        self.assertEqual(first["total"], second["total"])
        self.assertNotEqual(first["nickname"], second["nickname"])
        self.assertIn('the answer of "fee"', result.hint)
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_a_redundant_branch_holds_path_by_path(self):
        source = price('If the customer\'s nickname is "vip", the answer is the customer\'s total.',
                       "Otherwise, the answer is the customer's total.")
        self.assertEqual(self.status(source, "holds").paired["method"], "every pair of paths was compared")

    def test_a_restricted_read_rule_still_applies_to_it(self):
        source = price("The answer may never depend on the customer's nickname.",
                       'If the customer\'s nickname is "vip", the answer is the customer\'s total.',
                       "Otherwise, the answer is the customer's total.")
        with self.assertRaisesRegex(EnglishError, "may never depend on"):
            compile_source(source)

    def test_equal_prices_with_different_notice_counts_fail(self):
        result = self.status(NOTICES, "fails", "changes the number of notices", '"watch" gives 1', "gives 0")
        self.assertIn("is flagged", result.hint)

    def test_the_same_through_a_chapter_alias(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "records.english").write_text(RECORDS, encoding="utf-8")
            source = "Use the records chapter as Records.\n\n" \
                "To quote a customer (Records's customer), giving (money):\n%s" \
                '  If the customer\'s nickname is "watch":\n    Now the customer is flagged.\n' \
                "%s  The answer is the customer's total.\n"
            paired = "  Changing only the customer's nickname may never change the number of notices.\n"
            result, _, _ = self.one(source % (paired, ""), folder)
            self.assertEqual(result.status, "fails", result.message)
            self.assertIn("number of notices", result.message)
            report = "A report has:\n  a sent (number).\n\n"
            leak = source % ("  The report's sent may never depend on the customer's nickname.\n",
                             "  Set the report's sent to the number of notices.\n")
            leak = leak.replace("To quote a customer (Records's customer),", report +
                                "To quote a customer (Records's customer) on a report,")
            with self.assertRaisesRegex(EnglishError, "may never depend on"):
                compile_source(leak, folder=folder)

    def test_no_two_allowed_values_is_not_a_success(self):
        source = price('This value works only when the customer\'s nickname is "x".',
                       "The answer is the customer's total.")
        self.status(source, "unknown", "no two allowed inputs")

    def test_a_model_answer_that_cannot_be_lined_up_is_not_a_success(self):
        source = CUSTOMER + f"To quote a customer, giving (number):\n  {RULE}\n" \
            '  Ask the model "Is {the customer\'s nickname} a rude name?" and let rude (yes or no) be the reply.\n' \
            "  If rude is yes:\n    The answer is 0.\n  The answer is the customer's total.\n"
        self.status(source, "unknown", "it asks")

    def test_random_draws_that_cannot_be_lined_up_are_not_a_success(self):
        source = "Use the random library.\n\n" + CUSTOMER + \
            f"To quote a customer, giving (number):\n  {RULE}\n" \
            '  If the customer\'s nickname is "vip":\n' \
            "    Draw a whole number from 1 to 1000000 and let spare be the result.\n" \
            "  Draw a whole number from 1 to 1000000 and let roll be the result.\n  The answer is roll.\n"
        self.status(source, "unknown", "loads a library")

    def test_running_out_of_cases_is_not_a_success(self):
        source = CUSTOMER + f"To quote a customer, giving (number):\n  {RULE}\n  Let sum be 0.\n" \
            "  Repeat 3 times:\n    Add the customer's total to sum.\n" \
            "  If the number of letters in the customer's nickname is more than 9000:\n    Add 1 to sum.\n" \
            "  The answer is sum.\n"
        self.status(source, "unknown", "150 pairs", "loops")

    def test_ending_the_program_on_the_changed_value_is_not_a_success(self):
        long = "If the number of letters in the customer's nickname is more than 9000:\n    End the program."
        inline = CUSTOMER + f"To quote a customer, giving (number):\n  {RULE}\n  {long}\n" \
            "  The answer is the customer's total.\n"
        self.status(inline, "unknown")
        helper = CUSTOMER + f"To check a customer:\n  {long}\n\nTo quote a customer, giving (number):\n  {RULE}\n" \
            "  Check the customer.\n  The answer is the customer's total.\n"
        self.status(helper, "unknown")

    def test_ending_in_a_helper_counts_for_may_never_depend_on(self):
        source = CUSTOMER + "A report has:\n  a sent (number).\n\n" \
            "To check a customer:\n  If the customer's total is more than 5:\n    End the program.\n\n" \
            "To quote a customer on a report:\n  The report's sent may never depend on the customer's total.\n" \
            "  Try:\n    Check the customer.\n  If that fails:\n    Say \"no\".\n  Set the report's sent to 1.\n"
        with self.assertRaisesRegex(EnglishError, "ends the program"):
            compile_source(source)

    def test_what_is_said_is_judged_for_the_verb_that_says_it(self):
        greet = CUSTOMER + "To greet a customer:\n" \
            "  Changing only the customer's nickname may never change what is said.\n" \
            '  Say "Hello {the customer\'s nickname}".\n\n' \
            "To bill a customer:\n  Changing only the customer's nickname may never change what is said.\n" \
            '  Say "You owe {the customer\'s total}".\n'
        results, _, _ = prove_source(greet)
        self.assertEqual([r.status for r in results if r.paired], ["fails", "holds"])

    def test_a_failure_on_one_side_is_a_difference(self):
        source = CUSTOMER + f"To quote a customer, giving (number):\n  {RULE}\n" \
            '  If the customer\'s nickname is "Q":\n    Fail because "no".\n  The answer is 1.\n'
        self.status(source, "fails", "goes through", 'it fails ("no")')

    def test_a_protected_value_is_compared_but_never_shown(self):
        source = "A customer has:\n  a private secret (text).\n\nTo quote a customer, giving (number):\n" \
            "  Changing only the customer's secret may never change the answer.\n" \
            '  If the customer\'s secret is "gold":\n    The answer is 1.\n  The answer is 2.\n'
        result, results, c = self.one(source)
        self.assertEqual(result.status, "fails")
        self.assertIn("withheld", result.message)
        self.assertNotIn("gives", result.message)
        self.assertIsNone(result.counterexample)
        case = collect(source, results, c)["cases"][0]
        self.assertEqual((case["status"], case["inputs"], case["other"], case["shown"]), ("private", {}, {}, {}))

    def test_an_equal_answer_releases_nothing(self):
        source = "A customer has:\n  a private secret (text).\n\nTo greet a customer:\n" \
            "  Changing only the customer's secret may never change what is said.\n" \
            "  Say the customer's secret.\n"
        with self.assertRaisesRegex(EnglishError, "private"):
            compile_source(source)

    def test_the_saved_pair_runs_again(self):
        results, _, c = prove_source(NOTICES)
        data = json.loads(json.dumps(collect(NOTICES, results, c)))
        case = data["cases"][0]
        self.assertEqual((case["status"], case["obligation"]["shape"]), ("reproduced", "paired"))
        self.assertEqual(case["varied"], ["customer's nickname"])
        self.assertEqual(recheck(NOTICES, data)["results"][0]["status"], "still fails")
        fixed = NOTICES.replace("    Now the customer is flagged.\n", "    Say \"seen\".\n")
        self.assertEqual(recheck(fixed, data)["results"][0]["status"], "holds")

    def test_the_certificate_names_what_was_compared(self):
        source = price("The answer is the customer's total.")
        certificate = build_certificate(source)
        item = next(i for i in certificate.unconditional if i.get("varied"))
        self.assertEqual(item["varied"], ["customer's nickname"])
        self.assertEqual(item["observed"], ["answer"])
        for key in ("domain", "method", "not_compared"):
            self.assertTrue(item[key], key)

    def test_the_block_form_and_marks_and_fields(self):
        source = CUSTOMER.replace("\n\n", "\nA customer can be approved.\n\n", 1) + \
            "To decide on a customer:\n  Changing only the customer's nickname may never change:\n" \
            "    Whether the customer is approved.\n    The customer's total.\n" \
            "  If the customer's total is more than 3:\n    Now the customer is approved.\n"
        self.status(source, "holds")

    def test_the_linter_reads_a_paired_rule_without_the_program_being_read_first(self):
        held = price("The answer is the customer's total.")
        self.assertEqual([p for p in lint(held) if p.kind == "error"], [])
        errors = [p.message for p in lint(NOTICES) if p.kind == "error"]
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("changes the number of notices", errors[0])

    def test_no_pair_is_run_when_the_paths_settle_it(self):
        with mock.patch.object(_paired, "_search", side_effect=AssertionError("ran")):
            self.status(price("The answer is the customer's total."), "holds")

    def test_one_copy_serves_every_rule(self):
        source = CUSTOMER + "".join(
            f"To quote{n} a customer, giving (number):\n  {RULE}\n  Let sum be 0.\n  Repeat 2 times:\n"
            "    Add the customer's total to sum.\n  The answer is sum.\n\n" for n in ("", " twice"))
        with mock.patch("englishscript.compiler.compile_source", wraps=compiler.compile_source) as copies:
            results, _, _ = prove_source(source)
        self.assertEqual([r.status for r in results if r.paired], ["holds", "holds"])
        self.assertLessEqual(copies.call_count, 1)

    def test_a_program_that_cannot_be_run_says_what_was_taken_for_granted(self):
        source = "Use the random library.\n\n" + CUSTOMER + \
            "To work out the price (number) of a customer:\n" \
            f"  {RULE}\n  This value works only when the customer's nickname is not \"x\".\n" \
            "  The answer is the customer's total.\n"
        result, _, _ = self.one(source)
        self.assertEqual(result.status, "holds", result.message)
        self.assertIn("two different allowed values", " ".join(result.assumptions))
        certificate = build_certificate(source)
        self.assertTrue(any(item.get("varied") for item in certificate.conditional))

    def test_a_search_stops_at_a_count_of_sentences(self):
        source = CUSTOMER + f"To quote a customer, giving (number):\n  {RULE}\n  Let sum be 0.\n" \
            "  Repeat 900 times:\n    Add 1 to sum.\n" \
            "  If the number of letters in the customer's nickname is more than 9000:\n    Add 1 to sum.\n" \
            "  The answer is sum.\n"
        first, _, _ = self.one(source)
        again, _, _ = self.one(source)
        self.assertIn("sentences carried out", first.message)
        self.assertEqual((first.status, first.message), ("unknown", again.message))

    def test_wording_and_names_that_are_refused(self):
        for rule, says in (
                ("Changing only the customer's nickname must never change the answer.", "may never change"),
                ("Changing only the customer may never change the answer.", "which property"),
                ("Changing only the customer's age may never change the answer.", "no age"),
                ("Changing only the customer's nickname may never change the colour.", "colour")):
            with self.subTest(rule=rule), self.assertRaisesRegex(EnglishError, says):
                compile_source(price("The answer is 1.", rule=rule))
        with self.assertRaisesRegex(EnglishError, "start of the verb"):
            compile_source(CUSTOMER + "Changing only the customer's nickname may never change what is said.\n")


if __name__ == "__main__":
    unittest.main()
