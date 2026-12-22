import asyncio
import itertools
import unittest

from englishscript import EnglishError, compile_source, prove_source


DATA = '''A supplier has a cost (number), a rating (number) and a label (text).
There is a supplier called Alpha whose cost is 2 and whose rating is 5 and whose label is "z".
There is a supplier called Beta whose cost is 1 and whose rating is 8 and whose label is "b".
There is a supplier called Gamma whose cost is 1 and whose rating is 8 and whose label is "a".
There is a supplier called Delta whose cost is 1 and whose rating is 2 and whose label is "a".
'''


def names(source, judge=None):
    output = []
    compile_source(source).run(out=output.append, judge=judge)
    return output


class MultiOrderTests(unittest.TestCase):
    def test_mixed_directions_and_ties_do_not_depend_on_the_list_order(self):
        source = DATA + '''Let candidates be a list of Alpha, Gamma, Beta and Delta.
Let results be candidates in order of cost ascending then rating descending.
For each supplier in results:
  Say the supplier's name.
'''
        for order in itertools.permutations(('Alpha', 'Beta', 'Gamma', 'Delta')):
            listed = f'{order[0]}, {order[1]}, {order[2]} and {order[3]}'
            with self.subTest(order=order):
                self.assertEqual(names(source.replace('Alpha, Gamma, Beta and Delta', listed)),
                                 ['Beta', 'Gamma', 'Delta', 'Alpha'])

    def test_three_keys(self):
        source = DATA + '''Let candidates be a list of Alpha, Beta, Gamma and Delta.
Let results be candidates in order of cost ascending then rating descending then label ascending.
For each supplier in results:
  Say the supplier's name.
'''
        self.assertEqual(names(source), ['Gamma', 'Beta', 'Delta', 'Alpha'])

    def test_cached_judgement_and_missing_without_extra_calls(self):
        source = '''A message has a body (text), a cost (number), a judged suspicion (percent, if any).
A message is suspicious according to a judge when:
  "It asks for a password."
There is a message called Alpha whose body is "one" and whose cost is 1.
There is a message called Beta whose body is "two" and whose cost is 1.
There is a message called Gamma whose body is "three" and whose cost is 1.
Judge whether Alpha is suspicious and set Alpha's judged suspicion to the assessment.
Judge whether Beta is suspicious and set Beta's judged suspicion to the assessment.
Let candidates be a list of Alpha, Beta and Gamma.
Let results be candidates in order of cost ascending then judged suspicion descending.
For each message in results:
  Say the message's name.
'''
        calls = []
        def judge(question, state, choices, meanings):
            calls.append(state)
            return .25 if 'one' in state else .75
        self.assertEqual(names(source, judge), ['Gamma', 'Beta', 'Alpha'])
        self.assertEqual(len(calls), 2)
        program = compile_source(source)
        binding = next(b for b in program.compiler.globals.names.values() if b.name == 'results')
        self.assertEqual(binding.integrity, 'opinion')

    def test_each_stored_key_is_read_once_per_item(self):
        source = DATA + ("Let candidates be a list of Alpha, Beta and Gamma.\n"
                         "Say \"ready\".\n"
                         "Let results be candidates in order of cost ascending then rating descending.\n")
        counts = {'cost': 0, 'rating': 0}
        worlds = []

        class Fields(dict):
            def __getitem__(self, key):
                if key in counts:
                    counts[key] += 1
                return super().__getitem__(key)

        def output(value):
            if value == 'ready':
                for item in worlds[0].things['supplier']:
                    item.fields = Fields(item.fields)

        asyncio.run(compile_source(source).run_async(out=output, on_world=worlds.append))
        self.assertEqual(counts, {'cost': 3, 'rating': 3})

    def test_existing_computed_key_is_evaluated_once_per_item(self):
        source = DATA + ("The doubled of a supplier is its cost * 2.\n"
                         "Let candidates be a list of Alpha, Beta and Gamma.\n"
                         "Let results be candidates in order of doubled descending.\n")
        program = compile_source(source)
        prop = program.compiler.kinds['supplier'].props['doubled']
        original = prop.fn
        calls = []

        def counted(*args):
            calls.append(1)
            return original(*args)

        prop.fn = counted
        program.run()
        self.assertEqual(len(calls), 3)

    def test_invalid_forms_refused(self):
        base = DATA + 'Let candidates be a list of Alpha, Beta and Gamma.\n'
        forms = ['cost ascending then cost descending', 'cost ascending then unknown descending',
                 'cost ascending then label']
        for form in forms:
            with self.subTest(form=form), self.assertRaises(EnglishError):
                compile_source(base + f'Let results be candidates in order of {form}.\n')

    def test_explicit_single_direction_and_enclosing_commas(self):
        prefix = DATA + 'Let candidates be a list of Alpha, Beta and Gamma.\nLet ascending be candidates.\n'
        for order in ('cost', 'cost ascending'):
            source = prefix + f'Let groups be a list of candidates in order of {order}, ascending and candidates.\nSay the number of items in groups.\n'
            self.assertEqual(names(source), ['3'])
        source = prefix + "Let results be candidates in order of cost descending.\nFor each supplier in results:\n  Say the supplier's name.\n"
        self.assertEqual(names(source), ['Alpha', 'Beta', 'Gamma'])

    def test_records_and_non_list_refusal(self):
        source = ("A point is a record with a tag (text), a weight (number) and a grade (number).\n"
                  "Let first point be a point whose tag is \"A\" and whose weight is 1 and whose grade is 2.\n"
                  "Let second point be a point whose tag is \"B\" and whose weight is 1 and whose grade is 4.\n"
                  "Let pts be a list of first point and second point.\n"
                  "Let results be pts in order of weight ascending then grade descending.\n"
                  "Say ((the tag of each point in results) joined with \",\").\n")
        self.assertEqual(names(source), ['B,A'])
        with self.assertRaises(EnglishError):
            compile_source('Let total be 3 in order of cost ascending.\n')

    def statuses(self, *lines, setup=''):
        source = DATA + setup + ("Let candidates be a list of Alpha, Beta and Gamma.\n"
                                 "Let results be candidates in order of cost ascending then rating descending.\n")
        return [result.status for result in prove_source(source + "\n".join(lines) + "\n")[0]]

    def test_the_length_members_and_order_are_proved(self):
        self.assertEqual(self.statuses(
            "In every case, the number of items in results is 3.",
            "In every case, Beta is in results.",
            "In every case, Delta is not in results.",
            "In every case, results is in order of cost ascending then rating descending.",
            "In every case, results is in order of cost.",
        ), ["holds"] * 5)

    def test_only_the_proved_order_is_claimed(self):
        for order in ("rating descending", "cost descending", "cost ascending then rating ascending"):
            with self.subTest(order=order):
                self.assertEqual(self.statuses(f"In every case, results is in order of {order}."), ["unknown"])
        self.assertEqual(self.statuses("In every case, candidates is in order of cost."), ["unknown"])

    def test_a_change_ends_the_proved_order(self):
        claim = "In every case, results is in order of cost."
        self.assertEqual(self.statuses("Set Alpha's cost to 0.", claim), ["unknown"])
        self.assertEqual(self.statuses("Add Delta to results.", claim), ["unknown"])
        self.assertEqual(self.statuses("Let spare be 1.", claim), ["holds"])

    def test_plain_values_can_be_checked_for_order(self):
        source = '''Let scores be a list of 3, 1 and 2.
Let sorted scores be scores in reverse order.
If sorted scores is in reverse order:
  Say "sorted".
If scores is in order:
  Say "wrong".
'''
        self.assertEqual(names(source), ["sorted"])
        claim = source.split("If")[0] + "In every case, sorted scores is in reverse order.\n"
        self.assertEqual([result.status for result in prove_source(claim)[0]], ["holds"])

    def test_order_is_checked_when_the_program_runs(self):
        source = DATA + '''Let candidates be a list of Alpha, Beta, Gamma and Delta.
If candidates is in order of cost descending then rating descending:
  Say "by cost".
If candidates is in order of cost descending then rating ascending:
  Say "wrong".
'''
        self.assertEqual(names(source), ["by cost"])

    def test_a_worked_out_key_that_divides_can_fail(self):
        source = DATA + '''The share of a supplier is 10 / its rating.
To arrange a pool (list of suppliers):
  This verb never fails.
  Let results be pool in order of share ascending.
Let candidates be a list of Alpha and Beta.
Arrange candidates.
'''
        self.assertNotIn("holds", [result.status for result in prove_source(source)[0]])

    def test_things_in_a_set_have_one_order(self):
        source = DATA + '''Let candidates be a set of Gamma, Beta and Alpha.
Let results be candidates in order of cost ascending then rating descending.
For each supplier in results:
  Say the supplier's name.
'''
        self.assertEqual(names(source), ["Beta", "Gamma", "Alpha"])

    def test_original_order_syntax_unchanged(self):
        source = DATA + '''Let candidates be a list of Alpha, Beta and Gamma.
Let results be candidates in order of cost.
For each supplier in results:
  Say the supplier's name.
'''
        self.assertEqual(names(source), ['Beta', 'Gamma', 'Alpha'])


if __name__ == '__main__':
    unittest.main()
