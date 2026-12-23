import unittest

from englishscript import EnglishError, compile_source, prove_source

SORTED_ANSWER = """EnglishScript 1.41.
To work out the sorted version (list of numbers) of a collection (list of numbers):
  By the end, ∀ i ∈ [1, |the answer|):
    the answer[i] ≤ the answer[i + 1].
  By the end, the answer is a permutation of the collection.
  The answer is {answer}.
"""

GROWING = """EnglishScript 1.41.
To grow a batch (list of numbers) by an extra (number):
  This verb works only when ∀ x, y ∈ the batch, x + y ≤ 10.
{guards}  Let longer be the batch.
  Add the extra to longer.
  In every case, ∀ x, y ∈ longer, x + y ≤ 10.
"""

COUNTING = """EnglishScript 1.41.
A size is a whole number between 0 and 100.
To count up to a limit (size):
  Let steps be an empty list of numbers.
  Let n be 0.
  While n is less than the limit:
    Each time round, the number of items in steps is n.
    Each time round, n is a whole number.
    Each time round, ∀ i ∈ [1, |steps|], steps[i] is i.
    Add 1 to n.
    Add {added} to steps.
"""


def statuses(source):
    return [result.status for result in prove_source(source)[0]]


def output(source):
    lines = []
    compile_source(source).run(lines.append)
    return lines


class ListPositionTests(unittest.TestCase):
    def test_putting_a_list_in_order_is_proved_sorted_and_a_permutation(self):
        self.assertEqual(statuses(SORTED_ANSWER.format(answer="the collection in order")), ["holds", "holds"])

    def test_other_answers_are_not_proved_sorted(self):
        for answer in ("the collection", "the collection in reverse order"):
            with self.subTest(answer=answer):
                sorted_status, permutation = statuses(SORTED_ANSWER.format(answer=answer))
                self.assertNotEqual(sorted_status, "holds")
                self.assertEqual(permutation, "holds")

    def test_a_written_list_is_checked_position_by_position(self):
        source = """EnglishScript 1.41.
Let marks be a list of {marks}.
In every case, ∀ i ∈ [1, |marks|), marks[i] ≤ marks[i + 1].
"""
        self.assertEqual(statuses(source.format(marks="1, 3 and 5")), ["holds"])
        self.assertEqual(statuses(source.format(marks="1, 7 and 5")), ["fails"])

    def test_a_range_that_reaches_past_the_list_is_not_proved(self):
        source = """EnglishScript 1.41.
To check a batch (list of numbers):
  In every case, ∀ i ∈ [1, |the batch|], the batch[i] ≤ the batch[i + 1].
"""
        self.assertNotEqual(statuses(source), ["holds"])

    def test_a_loop_keeps_a_condition_about_every_position(self):
        self.assertEqual(set(statuses(COUNTING.format(added="n"))), {"holds"})
        self.assertNotEqual(set(statuses(COUNTING.format(added="n + 1"))), {"holds"})

    def test_positions_work_when_the_program_runs(self):
        source = """EnglishScript 1.41.
Let marks be a list of 2, 4 and 6.
Say marks[2].
If ∀ i ∈ [1, |marks|), marks[i] < marks[i + 1]:
  Say "rising".
If for every i from 1 to 3, i is at most 2:
  Say "small".
Otherwise:
  Say "not all small".
"""
        self.assertEqual(output(source), ["4", "rising", "not all small"])

    def test_a_missing_position_is_a_problem_when_the_program_runs(self):
        with self.assertRaisesRegex(EnglishError, "There is no item 4 in a list of 3"):
            output("EnglishScript 1.41.\nLet marks be a list of 2, 4 and 6.\nSay marks[4].\n")

    def test_a_permutation_counts_repeated_items(self):
        source = """EnglishScript 1.41.
Let first be a list of 1, 1 and 2.
Let second be a list of {second}.
If second is a permutation of first:
  Say "same".
Otherwise:
  Say "different".
"""
        self.assertEqual(output(source.format(second="2, 1 and 1")), ["same"])
        self.assertEqual(output(source.format(second="2, 2 and 1")), ["different"])


class UnknownPairTests(unittest.TestCase):
    def check(self, *promises):
        lines = "".join(f"  In every case, {promise}.\n" for promise in promises)
        return statuses(
            "EnglishScript 1.41.\nTo check a batch (list of numbers):\n"
            "  This verb works only when ∀ x, y ∈ the batch, x + y ≤ 10.\n" + lines
        )

    def test_a_known_pair_condition_covers_an_item_with_itself(self):
        self.assertEqual(self.check("∀ x, y ∈ the batch, y + x ≤ 11", "∀ x ∈ the batch, x ≤ 5"), ["holds", "holds"])

    def test_a_stronger_condition_is_not_proved(self):
        self.assertNotIn("holds", self.check("∀ x, y ∈ the batch, x + y ≤ 9"))
        self.assertNotIn("holds", self.check("∀ x ∈ the batch, x ≤ 4"))

    def test_adding_an_item_needs_a_check_against_every_other_item(self):
        with_others = "  This verb works only when ∀ x ∈ the batch, x + the extra ≤ 10.\n"
        with_itself = "  This verb works only when the extra ≤ 5.\n"
        self.assertEqual(statuses(GROWING.format(guards=with_others + with_itself)), ["holds"])
        for guards in ("", with_others, with_itself):
            with self.subTest(guards=guards):
                self.assertNotIn("holds", statuses(GROWING.format(guards=guards)))


if __name__ == "__main__":
    unittest.main()
