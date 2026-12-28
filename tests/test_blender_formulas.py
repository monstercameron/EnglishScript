import unittest

from englishscript import EnglishError, compile_source, prove_source


ORDER = """EnglishScript 1.25.
A order is a record with a total (money).
The shipping cost of an order is:
  $0 when its total ≥ $50.
  $5 when its total < $50.
"""

RANK = """EnglishScript 1.25.
A box is a record with a size (number).
The rank of a box is:
  1 when its size < 10.
  2 when its size < 20.
  3 otherwise.
"""


def statuses(source):
    results, _, _ = prove_source(source)
    return [result.status for result in results]


class TableOfCasesProofTests(unittest.TestCase):
    def test_a_claim_about_each_side_of_a_table_is_proved(self):
        source = ORDER + """To check an order (order):
  If the order's total is at least $50:
    In every case, the shipping cost of the order is $0.
  Otherwise:
    In every case, the shipping cost of the order is $5.
"""
        self.assertEqual(statuses(source), ["holds", "holds"])

    def test_the_first_matching_row_is_the_one_proved(self):
        source = RANK + """To check a box (box):
  In every case, the rank of the box is between 1 and 3.
  If the box's size is less than 5:
    In every case, the rank of the box is 1.
  If the box's size is more than 25:
    In every case, the rank of the box is 3.
"""
        self.assertEqual(statuses(source), ["holds", "holds", "holds"])

    def test_a_promise_on_a_value_that_uses_a_table_is_proved(self):
        source = ORDER + """To work out the charged (money) of an order (order):
  By the end, the answer is at most $5.
  The answer is the shipping cost of the order.
"""
        self.assertEqual(statuses(source), ["holds"])

    def test_a_false_claim_is_refused_with_a_total_that_breaks_it(self):
        source = ORDER + """To check an order (order):
  In every case, the shipping cost of the order is $0.
"""
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["fails"])
        self.assertEqual(results[0].counterexample, {"the order's total": "$0"})


class EquationProofTests(unittest.TestCase):
    def test_a_true_claim_about_an_equation_is_proved(self):
        source = """EnglishScript 1.25.
f(x) = 2x + 1.
To check a x (number):
  In every case, f(x) is 2 * x + 1.
In every case, f(3) is 7.
"""
        self.assertEqual(statuses(source), ["holds", "holds"])

    def test_a_false_claim_about_an_equation_is_refused(self):
        source = """EnglishScript 1.25.
f(x) = 2x + 1.
In every case, f(3) is 8.
"""
        self.assertEqual(statuses(source), ["fails"])

    def test_a_worked_out_value_written_in_sentences_is_seen_by_its_promises_only(self):
        source = """To work out the fee (money) of a total (money):
  The answer is $5.
In every case, the fee of $3 is $5.
"""
        self.assertEqual(statuses(source), ["unknown"])
        self.assertEqual(statuses(source.replace("$3 is $5", "$3 is $6")), ["fails"])


PURCHASE = """A purchase has a refunded (number) and a note (text).
A purchase's refunded may provably never decrease.
There is a purchase called Kettle whose refunded is 0 and whose note is "".
"""

UNDO = """Do as a step called "s":
  Mark Kettle.
Undo the step called "s".
"""


class UndoAndHistoryPromiseTests(unittest.TestCase):
    def test_a_step_that_cannot_change_the_property_keeps_the_promise(self):
        source = PURCHASE + """To refund a p (purchase):
  Add 1 to the p's refunded.
To mark a p (purchase):
  Set the p's note to "seen".
Refund Kettle.
""" + UNDO + 'Say Kettle\'s refunded.\nSay "[{Kettle\'s note}]".\n'
        program = compile_source(source)
        self.assertIn("A purchase's refunded may provably never decrease.", program.compiler.proved_rules)
        output = []
        program.run(output.append)
        self.assertEqual(output, ["1", "[]"])

    def refused(self, source):
        with self.assertRaisesRegex(EnglishError, "across undoing a step"):
            compile_source(source)

    def test_a_step_that_changes_it_through_a_verb_is_refused(self):
        self.refused(PURCHASE + "To mark a p (purchase):\n  Add 1 to the p's refunded.\n" + UNDO)

    def test_a_step_that_changes_it_through_a_reaction_is_refused(self):
        self.refused(PURCHASE + """To mark a p (purchase):
  Set the p's note to "seen".
Whenever a purchase's note changes:
  Add 1 to the purchase's refunded.
""" + UNDO)

    def test_a_step_that_changes_it_through_a_kept_value_is_refused(self):
        self.refused(PURCHASE + """To mark a p (purchase):
  Set the p's note to "seen".
Keep Kettle's refunded as the length of Kettle's note.
""" + UNDO)

    def test_a_step_that_changes_it_through_a_verb_passed_as_a_value_is_refused(self):
        self.refused(PURCHASE + """To bump:
  Add 1 to Kettle's refunded.
Let act (verb taking nothing with no external effects) be the verb bump.
Do as a step called "s":
  Perform act.
Undo the step called "s".
""")


if __name__ == "__main__":
    unittest.main()
