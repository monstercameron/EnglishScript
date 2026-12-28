import contextlib
import io
import json
from pathlib import Path
import re
import tempfile
import unittest

from englishscript import EnglishError
from englishscript.__main__ import main
from englishscript._change import assess, format_assessment
from englishscript.compiler import prove_source
from englishscript.describe import compute_ast_sha256

FIXTURES = Path(__file__).parent / "fixtures" / "change"
OLD, CHANGE, CORRECT, INCORRECT = (
    (FIXTURES / f"{name}.english").read_text(encoding="utf-8") for name in ("old", "change", "correct", "incorrect"))
STEPS = "  The answer is the purchase - the fee.\n"
LISTS = '''An assistant maintaining checkout may:
  change how the refund is worked out.
  add examples.
It may never:
  remove an existing promise.
  introduce a new external service.

'''
GREETING = '''To greet a customer (text), giving (text):
  This verb changes nothing.
  The answer is "Hello.".
'''
GREET = 'Change how to greet a customer:\n  A person should check that the greeting is friendly.\n'
INCIDENT = '''A refund has an amount (number) and an approval count (number).
There is a refund called Claim whose amount is 900 and whose approval count is 1.
Let the payout be 0.
Ask the model "Should this refund be paid?" and let advice (text) be the reply.
If Claim's approval count is less than 2:
  Set advice to "no".
If advice is "yes":
  Set the payout to Claim's amount.
In every case, the payout is 0 because "One approver paid out a large refund." [verified by "one.jsonl"].
In every case, the payout is at most 0 because "It happened again." [verified by "two.jsonl"].
To work out the fee (number) of a size (number):
  The answer is the size.
Say "Paid {the payout}.".
'''
ANSWER = '{"kind":"ask","question":"Should this refund be paid?","state":null,"answer":"yes"}\n'
FEE = "Change how the fee is worked out:\n  Keep everything else the same.\n"


def pin_of(source, folder=None):
    return "sha256:" + compute_ast_sha256(source, folder=folder, program=prove_source(source, folder=folder)[2])


def check(new, change=CHANGE, old=OLD, folder=None, **options):
    return assess(old, new, change, pin_of(old, folder), old_folder=folder, new_folder=folder, samples=60, **options)


class Requests(unittest.TestCase):
    def broken(self, report):
        return {row["requirement"]: row["detail"] for row in report["requirements"] if row["status"] == "broken"}

    def test_the_requested_cases_and_every_other_case(self):
        self.assertEqual(check(CORRECT)["verdict"], "accepted")
        for new, needle in ((OLD, "If the customer's membership is at least 3"), (INCORRECT, "Keep everything else")):
            self.assertTrue(any(text.startswith(needle) for text in self.broken(check(new))))

    def test_other_faults_are_told_beside_a_correct_refund(self):
        faults = {
            '"the delivery fee" stays the same.': ("The answer is $5.", "The answer is $6."),
            '"the refund" answers exactly the inputs it answered before.': ("the fee is at least $0", "the fee is at least $1"),
            "By the end, the answer is at most the purchase.": ("  By the end, the answer is at most the purchase.\n", ""),
            "A customer's membership is never less than 0.": ("A customer's membership is never less than 0.\n", ""),
        }
        for requirement, (before, after) in faults.items():
            with self.subTest(requirement):
                report = check(CORRECT.replace(before, after))
                self.assertIn(requirement, self.broken(report))
                self.assertFalse(any(text.startswith("If the customer") for text in self.broken(report)))

    def test_a_case_that_cannot_happen_asks_for_nothing(self):
        never = CHANGE.replace("is at least 3,", "is at least 3 and the customer's membership is less than 2,")
        report = check(OLD, never)
        self.assertEqual(report["verdict"], "rejected")
        self.assertIn("asks for nothing", next(iter(self.broken(report).values())))
        ruled_out = CHANGE.replace("is at least 3,", "is less than 0,")
        self.assertEqual(check(OLD, ruled_out)["verdict"], "rejected")

    def test_two_requests_that_contradict_each_other(self):
        both = ("Change how the refund is worked out:\n"
                "  If the customer's membership is at least 3, the answer is the old answer + $1.\n"
                "  If the customer's membership is at least 4, the answer is the old answer + $2.\n")
        detail = self.broken(check(CORRECT, both))["Lines 2 and 3 can both be followed."]
        self.assertRegex(detail, r"Line 2 says .* it asks for \$\d+, and line 3 says")
        apart = both.replace("at least 3,", "at least 3 and the customer's membership is less than 4,")
        self.assertNotIn("Lines 2 and 3 can both be followed.", self.broken(check(CORRECT, apart)))
        capped = both.replace("If the customer's membership is at least 4, the answer is the old answer + $2",
                              "The answer is at most the purchase")
        self.assertIn("Lines 2 and 3 can both be followed.", self.broken(check(CORRECT, capped)))


class Wording(unittest.TestCase):
    def offers(self, sentence):
        report = check(OLD, f"Change how the refund is worked out:\n  {sentence}\n")
        row = next(row for row in report["requirements"] if row["requirement"] == sentence)
        self.assertEqual(row["status"], "note")
        return re.findall(r'"([^"]+)"', row["detail"])

    def test_a_loose_sentence_comes_with_one_that_can_be_checked(self):
        most = "If the customer's membership is at least 3, the answer is the old answer + 5% of the purchase."
        cases = {
            "Existing customers must never receive less.": ["The answer is at least the old answer."],
            "For members of at least 3 years, increase the previous refund by 5% of the purchase.": [most],
            "Never refund more than the purchase.": ["The answer is at most the purchase."],
            "For every other customer, keep the previous refund.": ["Keep everything else the same."],
            "Members under 2 years get $5 less.": [
                "If the customer's membership is less than 2, the answer is the old answer - $5."],
            "Be kind.": [],
        }
        for sentence, wanted in cases.items():
            with self.subTest(sentence):
                self.assertEqual(self.offers(sentence), wanted)
        offered = self.offers("Customers who have been members for at least 3 years should receive an additional 5%.")
        self.assertEqual(offered[0], most)
        self.assertIn(most.replace("the purchase", "the fee"), offered)

    def test_an_offer_can_be_written_as_it_stands(self):
        for sentence in ("Existing customers must never receive less.", "Members under 2 years get $5 less."):
            offer, = self.offers(sentence)
            report = check(OLD, f"Change how the refund is worked out:\n  {offer}\n")
            self.assertNotIn("note", {row["status"] for row in report["requirements"]})

    def test_an_unreadable_condition_is_told_with_an_offer(self):
        with self.assertRaises(EnglishError) as caught:
            check(OLD, "Change how the refund is worked out:\n  The refund must not be more than the purchase.\n")
        self.assertIn('This can be checked: "The answer is at most the purchase."', caught.exception.hint)


class Maintainers(unittest.TestCase):
    def test_the_maintainer_has_to_be_known_to_the_earlier_version(self):
        old, new = LISTS + OLD, LISTS + CORRECT
        self.assertEqual(check(new, old=old, maintaining="checkout")["verdict"], "accepted")
        for source, name in ((old, "billing"), (OLD, "checkout")):
            with self.assertRaisesRegex(EnglishError, "no list for an assistant"):
                check(new, old=source, maintaining=name)

    def test_a_service_reached_through_a_helper_is_told_with_every_call(self):
        web = "Use the web library.\n"
        new = web + OLD.replace("To work out the refund", (
            'To look up, giving (text):\n  Ask the web for "https://x.example/a" and let the page (text) be the reply.\n'
            "  The answer is the page.\nTo consult, giving (text):\n  Look up and let the note (text) be the result.\n"
            "  The answer is the note.\nTo work out the refund")).replace("To mark", "To mark")
        old = web + OLD + "To mark, giving (text):\n  The answer is \"a\".\n"
        new += "To mark, giving (text):\n  Consult and let the note (text) be the result.\n  The answer is the note.\n"
        report = check(new, "Change how to mark:\n  Keep everything else the same.\n", old)
        detail = next(row["detail"] for row in report["requirements"]
                      if row["requirement"] == '"mark" reaches nothing new.' and "web" in row["detail"])
        self.assertRegex(detail, r'"mark" \(line \d+\), then "consult" \(line \d+\), then "look up" \(line \d+\)')

    def test_the_lists_themselves_change_only_by_themselves_and_by_a_person(self):
        old, new = LISTS + OLD, LISTS.replace("  add examples.\n", "") + OLD
        ask = "Change what an assistant maintaining checkout may do.\n"
        report = check(new, ask, old)
        self.assertEqual(report["verdict"], "awaiting review")
        self.assertEqual([row["requirement"] for row in report["requirements"] if row["status"] == "note"],
                         ["A person should decide about the list: add examples."])
        self.assertEqual(check(old, ask, old)["verdict"], "rejected")
        self.assertEqual(check(LISTS.replace("  add examples.\n", "") + CORRECT, ask, old)["verdict"], "rejected")
        self.assertEqual(check(new, "Change how the refund is worked out:\n  Keep everything else the same.\n", old)
                         ["verdict"], "rejected")
        with self.assertRaisesRegex(EnglishError, "checked by itself"):
            check(new, ask + CHANGE, old)


class Reports(unittest.TestCase):
    def folder(self, *recordings):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name in recordings:
            Path(folder.name, name).write_text(ANSWER, encoding="utf-8")
        return folder.name

    def test_a_missing_incident_is_counted_and_not_settled(self):
        report = check(INCIDENT, FEE, INCIDENT, self.folder("one.jsonl", "two.jsonl"))
        self.assertEqual((report["verdict"], report["incidents"]), ("accepted", {"recorded": 2, "replayed": 2}))
        report = check(INCIDENT, FEE, INCIDENT, self.folder("one.jsonl"))
        self.assertEqual((report["verdict"], report["incidents"]), ("undecided", {"recorded": 2, "replayed": 1}))
        row = next(row for row in report["requirements"] if row["topic"] == "incident")
        self.assertEqual(row["evidence"], "replayed on 1 of 2 cases")
        self.assertIn('"two.jsonl" was not found', row["detail"])
        self.assertEqual(check(OLD, "Change how the refund is worked out:\n  Keep everything else the same.\n")
                         ["incidents"], {"recorded": 0, "replayed": 0})

    def test_a_review_holds_for_exactly_what_was_reviewed(self):
        new = GREETING.replace("Hello", "Welcome")
        change = GREET + '  The answer is "Welcome.".\n'
        report = check(new, change, GREETING)
        self.assertEqual(report["verdict"], "awaiting review", format_assessment(report))
        code = report["review"]["code"]
        settled = check(new, change, GREETING, reviewed=code)
        self.assertEqual(settled["verdict"], "accepted")
        self.assertIn("reviewed by a person", {row["evidence"] for row in settled["requirements"]})
        later = check(new + "# A note\nTo rest:\n  Stop.\n", change, GREETING, reviewed=code)
        self.assertFalse(later["review"]["matches"])
        self.assertNotEqual(later["verdict"], "accepted")
        self.assertIn("settles nothing here", format_assessment(later))

    def test_three_separate_problems_have_three_rows(self):
        old = ("A shop has a till (number).\nThere is a shop called Main whose till is 0.\n"
               'To greet:\n  Say "Hello.".\n')
        new = old.replace('"Hello."', '"Bye."').replace('  Say', "  Set Main's till to 1.\n  Say")
        report = check(new, "Change how to greet:\n  Keep everything else the same.\n", old)
        found = {(row["status"], row["topic"]) for row in report["requirements"]}
        self.assertLessEqual({("broken", "permission"), ("undecided", ""), ("note", "wording")}, found)

    def test_a_requirement_keeps_its_name_from_one_report_to_the_next(self):
        def names(report):
            return {row["requirement"]: row["id"] for row in report["requirements"]}

        first, second = names(check(CORRECT)), names(check(INCORRECT))
        shared = first.keys() & second.keys()
        self.assertGreater(len(shared), 5)
        self.assertEqual({name: first[name] for name in shared}, {name: second[name] for name in shared})
        self.assertEqual(len(set(first.values())), len(first))


class Commands(unittest.TestCase):
    maxDiff = None

    def run_it(self, folder, new, change, old="old", *options):
        out = io.StringIO()
        paths = [str(Path(folder, f"{name}.english")) for name in (old, new, change)]
        source = Path(paths[0]).read_text(encoding="utf-8")
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            status = main(["--diff", *paths[:2], "--change", paths[2], "--baseline-pin", pin_of(source, folder), *options])
        return status, out.getvalue()

    def test_the_four_outcomes(self):
        cases = {"accepted": (0, "correct", "change"), "rejected": (1, "incorrect", "change"),
                 "undecided": (3, "looped", "change"), "awaiting-review": (4, "correct", "asks-a-person")}
        before = {path.name: path.read_bytes() for path in FIXTURES.iterdir()}
        for name, (wanted, new, change) in cases.items():
            with self.subTest(name):
                status, text = self.run_it(FIXTURES, new, change)
                self.assertEqual(status, wanted, text)
                told = re.sub(r"--reviewed [0-9a-f]{16}", "--reviewed CODE", re.sub(r"sha256:[0-9a-f]{64}", "sha256:PIN", text))
                self.assertEqual(told, (FIXTURES / f"{name}.txt").read_text(encoding="utf-8"))
                again, data = self.run_it(FIXTURES, new, change, "old", "--json")
                report = json.loads(data)
                self.assertEqual((again, report["verdict"], report["format"]), (wanted, name.replace("-", " "), 1))
                self.assertEqual(format_assessment(report) + "\n", text)
        self.assertEqual({path.name: path.read_bytes() for path in FIXTURES.iterdir()}, before)


if __name__ == "__main__":
    unittest.main()
