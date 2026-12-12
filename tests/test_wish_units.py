import unittest
from unittest.mock import patch

from englishscript import EnglishError, compile_source
from englishscript import _wishes


class WishUnitTests(unittest.TestCase):
    def test_mixed_units_keep_their_types_and_use_weighted_minimum_changes(self):
        source = '''Let budget be $0.
Let reserve be $0.
Let delay be 0.
Wish for changes:
  Propose adjusted budget for budget with weight 1.
  Propose adjusted reserve for reserve with weight 3.
  Propose adjusted delay for delay with weight 2.
  Require adjusted budget + adjusted reserve is at least $10.
  Require adjusted delay is at least 4.
Say "{adjusted budget}|{adjusted reserve}|{adjusted delay}".
'''
        seen = []
        solve = _wishes.solve

        def capture(knobs, constraints, **options):
            seen.extend(knobs)
            return solve(knobs, constraints, **options)

        lines = []
        with patch('englishscript._wishes.solve', side_effect=capture):
            compile_source(source).run(out=lines.append)
        self.assertEqual([knob.unit for knob in seen], ['money', 'money', 'number'])
        self.assertEqual(lines, ['$10|$0|4'])

    def test_a_cross_unit_requirement_is_refused(self):
        source = '''Let budget be $10.
Let delay be 5.
Wish for changes:
  Propose adjusted budget for budget with weight 1.
  Propose adjusted delay for delay with weight 1.
  Require adjusted budget is at least delay.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_mixed_unit_wishes_still_refuse_nonlinear_requirements(self):
        source = '''Let budget be $10.
Let delay be 5.
Wish for changes:
  Propose adjusted budget for budget with weight 1.
  Propose adjusted delay for delay with weight 1.
  Require adjusted budget * adjusted delay is at least $100.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn('linear', caught.exception.message.lower())


if __name__ == '__main__':
    unittest.main()
