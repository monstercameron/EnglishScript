import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from englishscript.__main__ import main
from englishscript.describe import semantic_diff

OLD = '''To work out the discount (USD) of a price (USD):
  This value works only when the price is at least $0.
  By the end, the answer is at most the price.
  The answer is the price * 0.1.
'''
NEW = OLD.replace("  The answer is the price * 0.1.\n",
                  "  If the price is more than $100:\n    The answer is the price * 0.15.\n  The answer is $0.\n")
ROUND = '''To round up a price (number), giving (number):
  This verb changes nothing.
  If the price is more than 100:
    The answer is the price * 0.9.
  The answer is the price.
'''


def compared(old, new):
    return semantic_diff(old, new)["compared"][0]


class RegionTests(unittest.TestCase):
    def test_every_region_that_changed_has_its_own_example(self):
        found = compared(OLD, NEW)
        self.assertEqual((found["status"], found["method"], found["direction"]), ("changed", "symbolic", "mixed"))
        self.assertEqual({case["direction"] for case in found["cases"]}, {"higher", "lower"})
        self.assertIn({"inputs": {"price": "$1"}, "old_value": "$0.1", "new_value": "$0", "direction": "lower"},
                      found["cases"])

    def test_a_change_in_one_direction_is_said_so(self):
        self.assertEqual(compared(OLD, OLD.replace("0.1.", "0.2."))["direction"], "higher")

    def test_verbs_that_only_answer_are_compared(self):
        self.assertEqual(compared(ROUND, ROUND)["status"], "equivalent")
        found = compared(ROUND, ROUND.replace("0.9", "0.8"))
        self.assertEqual((found["kind"], found["status"], found["direction"]), ("verb", "changed", "lower"))

    def test_verbs_that_change_things_are_not(self):
        source = "A cup has a level (number).\nTo fill a cup, giving (number):\n  Set the cup's level to 3.\n  The answer is 3.\n"
        self.assertEqual(compared(source, source)["status"], "skipped")

    def test_a_property_that_was_added_or_retyped_is_reported(self):
        source = "An order has a total (number) and a code (text).\n"
        report = semantic_diff(source, "An order has a total (USD) and a coupon (text).\n")
        self.assertEqual([(item["property"], item["old_type"], item["new_type"]) for item in report["description_changes"]],
                         [("code", "text", None), ("coupon", None, "text"), ("total", "number", "money")])
        self.assertEqual(semantic_diff(source, source)["description_changes"], [])

    def test_a_value_that_asks_another_value_is_not_called_changed_without_evidence(self):
        source = '''To work out the base part (number) of a price (number):
  Let x be 0.
  Repeat 3 times:
    Add the price to x.
  The answer is x.
To work out the fee (number) of a price (number):
  The answer is the base part of the price + 1.
'''
        self.assertEqual({item["status"] for item in semantic_diff(source, source)["compared"]}, {"no_difference_found"})


class PromiseTests(unittest.TestCase):
    promise = "  By the end, the answer is at most the price.\n"

    def test_a_promise_that_was_deleted_is_checked_on_the_new_steps(self):
        still = semantic_diff(OLD, NEW.replace(self.promise, ""))
        self.assertEqual((still["broken_promises"], still["unstated_promises"]), ([], [self.promise.strip()]))
        broken = semantic_diff(OLD, OLD.replace(self.promise, "").replace("0.1.", "2."))
        self.assertEqual(broken["unstated_promises"], [])
        self.assertEqual(broken["broken_promises"][0]["new_status"], "fails")
        self.assertIn("When", broken["broken_promises"][0]["message"])

    def test_a_role_may_be_renamed(self):
        renamed = OLD.replace(self.promise, "").replace("a price (USD)", "an amount (USD)").replace("the price", "the amount")
        self.assertEqual(semantic_diff(OLD, renamed)["unstated_promises"], [self.promise.strip()])

    def test_the_command_prints_the_table_and_reports_the_change(self):
        with tempfile.TemporaryDirectory() as folder:
            old, new = Path(folder, "old.english"), Path(folder, "new.english")
            old.write_text(OLD, encoding="utf-8")
            new.write_text(NEW.replace(self.promise, ""), encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(main(["--diff", str(old), str(new)]), 1)
        self.assertIn("  when price is $1: $0.1 → $0", out.getvalue())
        self.assertIn("no longer written, but it still holds", out.getvalue())


if __name__ == "__main__":
    unittest.main()
