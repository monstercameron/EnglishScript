import unittest

from englishscript import EnglishError, compile_source
from englishscript._group_loops import lower


class AggregationTests(unittest.TestCase):
    def test_group_counts_and_numeric_aggregates_keep_first_seen_order(self):
        source = '''Use structured English.
An employee has a location (text) and a salary (money).
There is an employee called Alice whose location is "north" and whose salary is $10.
There is an employee called Bob whose location is "north" and whose salary is $20.
There is an employee called Cathy whose location is "south" and whose salary is $30.
For each group of employees grouped by location:
  Say "{the group's key}: {the number of items in the group's items}, total {the total salary of the group's items}, average {the average salary of the group's items or else $0}, high {the largest salary of the group's items or else $0}, low {the smallest salary of the group's items or else $0}.".
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, [
            "north: 2, total $30, average $15, high $20, low $10.",
            "south: 1, total $30, average $30, high $30, low $30.",
        ])

    def test_numeric_keys_and_named_group_alias(self):
        source = '''An employee has a grade (number) and a salary (number).
There is an employee called Alice whose grade is 2 and whose salary is 10.
There is an employee called Bob whose grade is 2 and whose salary is 20.
There is an employee called Cathy whose grade is 1 and whose salary is 30.
For each department of employees grouped by grade:
  Say "{department's key}:{the number of items in department's items}:{the total salary of department's items}".
'''
        lowered = lower(source)
        self.assertIn("an empty map from number to number", lowered)
        output = []
        compile_source(lowered).run(output.append)
        self.assertEqual(output, ["2:2:30", "1:1:30"])

    def test_list_source_preserves_source_item_order_and_supports_aggregates(self):
        source = '''A visit is a record with a place (text), a cost (money).
Let logbook be an empty list of visits.
Let first visit be a visit whose place is "North" and whose cost is $4.
Let second visit be a visit whose place is "South" and whose cost is $8.
Let third visit be a visit whose place is "North" and whose cost is $6.
Add first visit to logbook.
Add second visit to logbook.
Add third visit to logbook.
For each group of logbook grouped by place:
  Say "{the group's key}:{the total cost of the group's items}:{the average cost of the group's items or else $0}".
'''
        output = []
        compile_source(lower(source)).run(output.append)
        self.assertEqual(output, ["North:$10:$5", "South:$8:$8"])

    def test_empty_input_creates_no_groups(self):
        source = '''An employee has a location (text) and a salary (number).
For each group of employees grouped by location:
  Say "{the group's key}:{the number of items in the group's items}:{the total salary of the group's items}".
Say "done".
'''
        output = []
        compile_source(lower(source)).run(output.append)
        self.assertEqual(output, ["done"])

    def test_non_hashable_optional_group_key_is_refused(self):
        source = '''An employee has a location (text, if any) and a salary (number).
For each group of employees grouped by location:
  Say group's key.
'''
        with self.assertRaisesRegex(EnglishError, "cannot be used as a group key"):
            lower(source)

    def test_private_aggregate_cannot_reach_model_sink(self):
        source = '''An employee has a location (text) and a private salary (money).
There is an employee called Alice whose location is "north" and whose salary is $10.
For each group of employees grouped by location:
  Ask the model "Summarize this pay" about the average salary of the group's items or else $0 and let answer (text) be the reply.
'''
        with self.assertRaisesRegex(EnglishError, "private"):
            compile_source(lower(source))

    def test_private_group_key_cannot_control_a_model_sink(self):
        source = '''An employee has a private location (text) and a salary (money).
There is an employee called Alice whose location is "north" and whose salary is $10.
For each group of employees grouped by location:
  Ask the model "Counts?" about the number of items in the group's items and let answer (text) be the reply.
'''
        with self.assertRaisesRegex(EnglishError, "private"):
            compile_source(lower(source))


if __name__ == "__main__":
    unittest.main()
