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


if __name__ == '__main__':
    unittest.main()
