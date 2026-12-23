import unittest

from englishscript import EnglishError, compile_source, prove_source


SHOP = '''A customer has a balance (money).
There is a customer called Ada whose balance is $10.
There is a customer called Bob whose balance is $3.
A customer is wealthy when its balance is more than $4.
Let pool be a list of Ada and Bob.
Let rich be pool where each p's balance is more than $5.
'''


def statuses(source):
    return [result.status for result in prove_source(source)[0]]


def check_verb(body):
    return f'''To check a samples (list of numbers):
  This verb never fails.
  {body}

Let pool be a list of 0 and 1.
Check pool.
'''


class FilterItemFactTests(unittest.TestCase):
    def test_a_fact_about_a_property_ends_when_the_property_changes(self):
        promise = "In every case, every p in rich is wealthy.\n"
        self.assertEqual(statuses(SHOP + promise), ["holds"])
        self.assertEqual(statuses(SHOP + "Let spare be 4.\n" + promise), ["holds"])
        self.assertEqual(statuses(SHOP + "Set Ada's balance to $0.\n" + promise), ["unknown"])

    def test_a_property_change_inside_a_verb_ends_the_fact(self):
        source = SHOP + '''
To drain a customer:
  Set the customer's balance to $0.

Drain Ada.
In every case, every p in rich is wealthy.
'''
        self.assertEqual(statuses(source), ["unknown"])

    def test_a_property_change_inside_a_loop_ends_the_fact(self):
        loop = "For each buyer in pool:\n  Set the buyer's balance to $0.\n"
        self.assertEqual(statuses(SHOP + loop + "In every case, every p in rich is wealthy.\n"), ["unknown"])

    def test_a_loop_over_a_filter_knows_what_each_item_passed(self):
        loop = "For each buyer in rich:\n  In every case, {}.\n{}"
        self.assertEqual(statuses(SHOP + loop.format("the buyer's balance is more than $5", "")), ["holds"])
        self.assertEqual(statuses(SHOP + loop.format("the buyer is wealthy", "")), ["holds"])
        self.assertEqual(statuses(SHOP + loop.format("the buyer's balance is more than $7", "")), ["unknown"])
        drained = loop.format("the buyer's balance is more than $5", "  Set Ada's balance to $0.\n")
        self.assertEqual(statuses(SHOP + drained), ["unknown"])

    def test_a_loop_over_a_filter_with_a_running_total(self):
        source = '''Let pool be a list of 1 and 7.
Let big be pool where each p is more than 2.
Let count be 0.
For each found in big:
  Each time round, count is at least 0.
  In every case, found is more than 2.
  Set count to count + found.
In every case, count is at least 0.
'''
        self.assertEqual(set(statuses(source)), {"holds"})

    def test_a_fact_keeps_the_values_its_condition_used(self):
        source = '''Let limit be 5.
Let pool be a list of 1 and 7.
Let big be pool where each p is more than limit.
Set limit to 100.
In every case, every p in big is more than {}.
'''
        self.assertEqual(statuses(source.format(5)), ["holds"])
        self.assertEqual(statuses(source.format("limit")), ["unknown"])

    def test_a_filter_of_a_filter_keeps_both_facts(self):
        source = '''Let pool be a list of 1 and 7.
Let big be pool where each p is more than 2.
Let middle be big where each q is less than 6.
In every case, every p in middle is between 2 and 6.
'''
        self.assertEqual(statuses(source), ["holds"])

    def test_a_condition_that_can_divide_by_zero_can_fail(self):
        self.assertEqual(statuses(check_verb("Let kept be samples where each x is more than 10 / x.")), ["fails"])

    def test_a_condition_guarded_by_an_earlier_filter_cannot_fail(self):
        body = '''Let positive be samples where each x is more than 0.
  Let kept be positive where each y is more than 10 / y.'''
        self.assertEqual(statuses(check_verb(body)), ["holds"])

    def test_a_worked_out_value_in_a_condition_can_fail(self):
        source = '''To work out the share (number) for a root (number):
  The answer is 10 / root.

''' + check_verb("Let kept be samples where each x is more than the share for x.")
        self.assertIn("fails", statuses(source))

    def test_a_promise_elsewhere_does_not_forbid_leaving_a_loop_early(self):
        source = """A box has a size (number) and some parts (list of numbers).
There is a box called Crate whose size is 3.
To shrink a box:
  By the end, the box's size is at least 0.
  Set the box's size to 0.
To seek a part (number):
  For each candidate in Crate's parts:
    If the candidate is the part:
      Say "found".
      Stop.
  Say "missing".
Seek 3.
"""
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["missing"])
        with self.assertRaisesRegex(EnglishError, "This fails when Crate's size is 0"):
            compile_source(source.replace("To seek a part (number):", "To seek a part (number):\n  By the end, Crate's size is 3."))


if __name__ == "__main__":
    unittest.main()
