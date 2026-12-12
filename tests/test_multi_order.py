import asyncio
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
    def test_mixed_directions_and_stable_ties(self):
        source = DATA + '''Let candidates be a list of Alpha, Gamma, Beta and Delta.
Let results be candidates in order of cost ascending then rating descending.
For each supplier in results:
  Say the supplier's name.
'''
        self.assertEqual(names(source), ['Gamma', 'Beta', 'Delta', 'Alpha'])
        self.assertEqual(names(source.replace('Alpha, Gamma, Beta and Delta', 'Alpha, Beta, Gamma and Delta')),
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

    def test_order_proof_is_not_claimed(self):
        source = DATA + ("Let candidates be a list of Alpha, Beta and Gamma.\n"
                         "Let results be candidates in order of cost ascending then rating descending.\n"
                         "In every case, the number of items in results is 3.\n")
        results = prove_source(source)[0]
        self.assertEqual([result.status for result in results], ['unknown'])

    def test_original_order_syntax_unchanged(self):
        source = DATA + '''Let candidates be a list of Alpha, Beta and Gamma.
Let results be candidates in order of cost.
For each supplier in results:
  Say the supplier's name.
'''
        self.assertEqual(names(source), ['Beta', 'Gamma', 'Alpha'])


if __name__ == '__main__':
    unittest.main()
