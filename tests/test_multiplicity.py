import unittest

from englishscript import EnglishError, compile_source, prove_source


class MultiplicityTests(unittest.TestCase):
    def proof(self, declaration, body, kind='list of numbers'):
        source = f'To find values, giving ({kind}):\n  {declaration}\n  {body}\n'
        return [result.status for result in prove_source(source)[0]]

    def test_nonempty_is_proved_and_empty_fails(self):
        declaration = 'This verb gives at least one answer.'
        self.assertEqual(self.proof(declaration, 'The answer is a list of 1 and 2.'), ['holds', 'holds'])
        self.assertEqual(self.proof(declaration, 'The answer is an empty list of numbers.'), ['holds', 'fails'])

    def test_failure_is_not_confused_with_absence(self):
        statuses = self.proof('This verb gives at least one answer.', 'Fail because "oops".\n  The answer is a list of 1 and 2.')
        self.assertIn('fails', statuses)
        optional = 'To look up, giving (number, if any):\n  This verb gives at most one answer.\n  The answer is nothing.\n'
        self.assertEqual([r.status for r in prove_source(optional)[0]], ['holds'])

    def test_type_mismatches_and_duplicate_promises(self):
        for kind, statement in [
            ('number', 'This verb gives at most one answer.'),
            ('number, if any', 'This verb always gives one answer.'),
            ('number', 'This verb gives at least one answer.'),
            ('list of numbers', 'This verb always gives one answer.'),
        ]:
            with self.subTest(kind=kind, statement=statement), self.assertRaises(EnglishError):
                compile_source(f'To test, giving ({kind}):\n  {statement}\n  The answer is 1.\n')
        with self.assertRaises(EnglishError):
            compile_source('To test, giving (number):\n  This verb always gives one answer.\n  This verb never fails.\n  The answer is 1.\n')

    def test_trailing_words_and_never_fails_before_declaration(self):
        with self.assertRaises(EnglishError):
            compile_source('To test, giving (number):\n  This verb always gives one answer extra words.\n  The answer is 1.\n')
        with self.assertRaises(EnglishError):
            compile_source('To test, giving (number):\n  This verb never fails.\n  This verb always gives one answer.\n  The answer is 1.\n')

    def test_worked_out_value(self):
        source = 'To work out the fixed result (number):\n  This value always gives one answer.\n  The answer is 7.\n'
        self.assertEqual([r.status for r in prove_source(source)[0]], ['holds'])

    def test_a_known_item_needs_no_stand_in(self):
        finder = '''To find values, giving (list of numbers):
  This verb gives at least one answer.
  The answer is a list of 4 and 9.

'''
        cases = (
            'Let ns be a list of 3 and 8.\nLet x be the first of ns.',
            'Let ns be a list of 3 and 8.\nLet ms be ns.\nLet x be the last of ms.',
            'Let ns be a list of 3 and 8.\nLet x be the largest of ns.',
            'Let ns be a list of 3 and 8.\nLet x be the average of ns.',
            'Let ns be an empty list of numbers.\nAdd 3 to ns.\nLet x be the first of ns.',
            finder + 'Find values and let ns be the result.\nLet x be the first of ns.',
            finder + 'Let ns be an empty list of numbers.\nFind values and set ns to the result.\nLet x be the first of ns.',
        )
        for source in cases:
            with self.subTest(source=source):
                compile_source(source + '\nSay x + 1.\n').run(lambda _: None)

    def test_a_checked_count_needs_no_stand_in(self):
        source = '''To show a samples (list of numbers):
  If {}:
    Say {} + 1.
  Otherwise:
    Say {} + 1.
'''
        first = 'the first of samples'
        count = 'the number of items in samples'
        for condition in (f'{count} is at least 1', f'{count} is more than 0', f'{count} is 2', f'0 is less than {count}',
                          f'{count} is not 0'):
            with self.subTest(condition=condition):
                compile_source(source.format(condition, first, 0))
                with self.assertRaisesRegex(EnglishError, 'may be nothing'):
                    compile_source(source.format(condition, 0, first))
        for condition in (f'{count} is 0', f'{count} is less than 1', f'{count} is at most 3'):
            with self.subTest(condition=condition):
                compile_source(source.format(condition, 0, first))
                with self.assertRaisesRegex(EnglishError, 'may be nothing'):
                    compile_source(source.format(condition, first, 0))

    def test_a_guard_that_leaves_proves_the_rest(self):
        compile_source('''To work out the lead (number) for a samples (list of numbers):
  If the number of items in samples is 0:
    The answer is 0.
  The answer is the first of samples.
''')

    def test_a_change_ends_what_was_known(self):
        start = 'Let ns be a list of 3 and 8.\n'
        changes = (
            'Remove 3 from ns.', 'Remove the first item from ns.', 'Set ns to an empty list of numbers.',
            'To clear:\n  Set ns to an empty list of numbers.\n\nClear.',
            'Repeat 2 times:\n  Remove the first item from ns.',
            'If 1 is 1:\n  Remove the first item from ns.',
        )
        for change in changes:
            with self.subTest(change=change), self.assertRaisesRegex(EnglishError, 'may be nothing'):
                compile_source(f'{start}{change}\nSay (the first of ns) + 1.\n')

    def test_a_loop_that_empties_a_list_is_noticed_in_every_round(self):
        with self.assertRaisesRegex(EnglishError, 'may be nothing'):
            compile_source('''Let ns be a list of 3 and 8.
Repeat 3 times:
  Say (the first of ns) + 1.
  Remove the first item from ns.
''')

    def test_a_stand_in_is_still_accepted_when_the_list_is_known_to_have_items(self):
        output = []
        compile_source('''Let marks (list of numbers) be a list of 4 and 6.
Say the first of marks or else 0.
Say the average of marks or else 0.
''').run(output.append)
        self.assertEqual(output, ['4', '5'])


if __name__ == '__main__':
    unittest.main()
