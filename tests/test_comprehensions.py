import unittest
from fractions import Fraction
from unittest.mock import patch

from englishscript import EnglishError, compile_source
from englishscript._comprehensions import lower
from englishscript._comprehensions import lower_with_map
from englishscript._equations import lower_with_map as lower_equations_with_map
from englishscript._source_map import SourceMap
from englishscript.runtime import ESSet


class ComprehensionLoweringTests(unittest.TestCase):
    def test_set_builder_filters_to_a_deduplicated_set(self):
        source = '''EnglishScript 1.25.
Let numbers (set of numbers) be a set of 1, 2, 2, 3.
Let eligible (set of numbers) be {n ∈ numbers | n is more than 1}.
'''
        lowered = lower(source)
        self.assertIn('the set of n for each n in numbers where n is more than 1', lowered)
        world = compile_source(lowered).run(lambda _: None)
        self.assertEqual(world.globals.vars['eligible'], ESSet((Fraction(2), Fraction(3))))

    def test_set_builder_allows_property_predicates(self):
        source = '''EnglishScript 1.25.
A customer has a balance (number).
There is a customer called Ada whose balance is 2.
There is a customer called Ben whose balance is 1.
Let pool (set of customers) be a set of Ada, Ben.
Let eligible be {c ∈ pool | c.balance is more than 1}.
'''
        world = compile_source(lower(source)).run(lambda _: None)
        self.assertEqual([x.name for x in world.globals.vars['eligible'].items], ['Ada'])

    def test_sum_and_product_are_exact_including_empty_identities(self):
        source = '''EnglishScript 1.25.
Let values (list of numbers) be a list of 1, 2, 3.
Let empty values (list of numbers) be an empty list of numbers.
Let total be Σ (x for x in values).
Let product be ∏ (x for x in values).
Let empty total be Σ (x for x in empty values).
Let empty product be ∏ (x for x in empty values).
'''
        world = compile_source(lower(source)).run(lambda _: None)
        self.assertEqual(world.globals.vars['total'], Fraction(6))
        self.assertEqual(world.globals.vars['product'], Fraction(6))
        self.assertEqual(world.globals.vars['empty total'], Fraction(0))
        self.assertEqual(world.globals.vars['empty product'], Fraction(1))

    def test_identity_comprehension_and_sigma_shorthand(self):
        source = '''EnglishScript 1.25.
Let values (set of numbers) be a set of 1, 2, 3.
Let above one (set of numbers) be {x for x ∈ values if x is more than 1}.
Let numbers (list of numbers) be a list of 1, 2, 3.
Let total be Σ x ∈ numbers.
'''
        lowered = lower(source)
        self.assertIn('the set of x for each x in values where x is more than 1', lowered)
        self.assertIn('the total of x for each x in numbers', lowered)
        world = compile_source(lowered).run(lambda _: None)
        self.assertEqual(world.globals.vars['above one'], ESSet((Fraction(2), Fraction(3))))
        self.assertEqual(world.globals.vars['total'], Fraction(6))

    def test_sigma_can_sum_a_stored_numeric_property(self):
        source = '''EnglishScript 1.25.
A charge has an amount (money).
There is a charge called First whose amount is $1.25.
There is a charge called Second whose amount is $2.75.
Let pool (set of charges) be a set of First, Second.
Let total be Σ (charge.amount for charge in pool).
'''
        world = compile_source(lower(source)).run(lambda _: None)
        self.assertEqual(world.globals.vars['total'], Fraction(4))

    def test_sigma_sums_exact_numbers_from_a_set(self):
        source = '''EnglishScript 1.25.
Let values (set of numbers) be a set of 3, 4, 5.
Let total be Σ (x for x in values).
'''
        world = compile_source(lower(source)).run(lambda _: None)
        self.assertEqual(world.globals.vars['total'], Fraction(12))

    def test_products_reject_money_and_percent_collections(self):
        for declaration in (
            'Let values (list of money) be an empty list of money.',
            'Let values (list of percentages) be an empty list of percentages.',
        ):
            source = f'EnglishScript 1.25.\n{declaration}\nLet result be ∏ (x for x in values).\n'
            with self.subTest(declaration=declaration), self.assertRaisesRegex(EnglishError, 'Only numbers can be multiplied'):
                compile_source(source)

    def test_malformed_and_non_numeric_aggregate_shapes_fail_closed(self):
        for expression, reason in (
            ('Σ (x for x in missing)', 'missing'),
            ('Σ (x)', 'needs a value, an item name and a collection'),
            ('Σ ("one" for x in values)', "can't be added up"),
            ('Σ (x * y for x in values for y in values)', 'brackets of its own'),
            ('{x ∈ values}', 'needs .. condition'),
        ):
            source = 'EnglishScript 1.25.\nLet values (list of numbers) be a list of 1.\nLet result be ' + expression + '.\n'
            with self.subTest(expression=expression), self.assertRaisesRegex(EnglishError, reason):
                compile_source(source)

    def test_values_can_be_worked_out_for_each_item(self):
        cases = {
            '{x * 2 for x ∈ values | x > 1}': ESSet((Fraction(4), Fraction(6))),
            '{x * 2 for x ∈ values}': ESSet((Fraction(2), Fraction(4), Fraction(6))),
            '[x * 2 for x ∈ values | x > 1]': (Fraction(4), Fraction(4), Fraction(6)),
            '[x for x in values if x = 2]': (Fraction(2), Fraction(2)),
            'Σ (x * x for x ∈ values | x > 1)': Fraction(17),
            '∏ (x + 1 for x ∈ values)': Fraction(72),
            'sum (x * x for x in values)': Fraction(18),
            'product (x + 1 for x in values)': Fraction(72),
            'Σ (Σ (x * y for y ∈ values) for x ∈ values)': Fraction(64),
            'Σ (x for x ∈ values) + 1': Fraction(9),
        }
        for notation, expected in cases.items():
            source = f'EnglishScript 1.25.\nLet values be a list of 1, 2, 2 and 3.\nLet result be {notation}.\n'
            with self.subTest(notation=notation):
                world = compile_source(source).run(lambda _: None)
                self.assertEqual(world.globals.vars['result'], expected)

    def test_a_group_of_things_can_be_the_source(self):
        source = '''EnglishScript 1.25.
A customer has a balance (money) and a due day (number).
There is a customer called Ada whose balance is $1,200 and whose due day is 3.
There is a customer called Ben whose balance is $40 and whose due day is 9.
A customer can be late.
Now Ben is late.
Let eligible customers be {c ∈ customers | c.balance ≥ $1,000}.
Let overdue be {c ∈ customers | c.due day < 5}.
Let revenue be Σ (c.balance for c ∈ late customers).
'''
        values = compile_source(source).run(lambda _: None).globals.vars
        self.assertEqual([thing.name for thing in values['eligible customers'].items], ['Ada'])
        self.assertEqual([thing.name for thing in values['overdue'].items], ['Ada'])
        self.assertEqual(values['revenue'], Fraction(40))

    def test_ordinary_words_and_brackets_are_left_alone(self):
        source = 'EnglishScript 1.25.\nLet sum be 2.\nLet result be 3 * (sum + 1).\nLet other be sum (sum).\n'
        self.assertEqual(lower(source), source)

    def test_quoted_text_and_pre_125_sources_are_untouched(self):
        quoted = 'EnglishScript 1.25.\nSay "{x ∈ xs | x > 0}".\n'
        self.assertEqual(lower(quoted), quoted)
        legacy = 'EnglishScript 1.24.\nLet xs (set of numbers) be a set of 1.\nLet x be {x ∈ xs | x > 0}.\n'
        self.assertEqual(lower(legacy), legacy)
        with patch.object(SourceMap, 'identity', wraps=SourceMap.identity) as identity:
            self.assertIsNone(lower_with_map(legacy))
            identity.assert_not_called()

    def test_mapped_lowering_preserves_original_and_later_line_locations(self):
        source = ('EnglishScript 1.25.\n'
                  'Let xs (list of numbers) be a list of 1, 2.\n'
                  'Let p be ∏ (x for x in xs).\n'
                  '# Σ (bad for x in xs) {x ∈ xs | x > 0}\n'
                  'Say "Σ (x for x in xs) {x ∈ xs | true}".\n'
                  'Say unknown.\n')
        prior = SourceMap.identity(source).replace(0, len('EnglishScript 1.25.'),
                                                   'EnglishScript 1.25.', (1, 0, 19))
        mapped = lower_with_map(prior)
        self.assertIsNotNone(mapped)
        self.assertEqual(mapped.original, source)
        offset = mapped.text.index('Say unknown.')
        self.assertEqual(mapped.locate(offset, 3).line, 6)
        self.assertIn('# Σ (bad for x in xs) {x ∈ xs | x > 0}', mapped.text)
        self.assertIn('"Σ (x for x in xs) {x ∈ xs | true}"', mapped.text)
        headerless = 'Let xs (set of numbers) be a set of 1.\nLet chosen be {x ∈ xs | x is more than 0}.\n'
        self.assertIsNone(lower_with_map(SourceMap.identity(headerless), math_symbols=False))

    def test_compile_diagnostic_after_inserted_helper_points_to_original_line(self):
        source = '''EnglishScript 1.25.
Let xs (set of numbers) be a set of 1, 2.
Let chosen be {x ∈ xs | x is more than 1}.
Let product be ∏ (x for x in xs).
Say unknown.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        line = caught.exception.line
        origin = line.original_at(caught.exception.col, 1)
        self.assertEqual(origin.line, 5)
        self.assertEqual(origin.column, 4)
        self.assertEqual(line.source_map.line_text(origin.line), 'Say unknown.')

    def test_comprehensions_continue_an_existing_equation_source_map(self):
        source = '''EnglishScript 1.25.
adjust: number → number.
adjust(x) = x + 1.
Let xs (list of numbers) be a list of 1, 2.
Let p be ∏ (x for x in xs).
Say unknown.
'''
        equation_map = lower_equations_with_map(source)
        combined = lower_with_map(equation_map)
        self.assertEqual(combined.original, source)
        location = combined.locate(combined.text.index('Say unknown.'), len('Say'))
        self.assertEqual((location.line, location.column), (6, 0))

    def test_inherited_math_opt_in_applies_to_headerless_chapters_only(self):
        source = ('Let values (set of numbers) be a set of 1.\n'
                  'Let selected be {x ∈ values | x is more than 0}.\n')
        self.assertEqual(lower_with_map(SourceMap.identity(source)), None)
        mapped = lower_with_map(SourceMap.identity(source), math_symbols=True)
        self.assertIsNotNone(mapped)
        self.assertIn('the set of x for each x in values where x is more than 0', mapped.text)


if __name__ == '__main__':
    unittest.main()
