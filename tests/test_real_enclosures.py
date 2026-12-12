import math
import sys
import unittest
from fractions import Fraction

from englishscript import EnglishError, prove_source
from englishscript._real import RealEnclosure


class RealEnclosureTests(unittest.TestCase):
    def test_language_promise_uses_conservative_real_addition_bounds(self):
        source = '''EnglishScript 1.24.
Let left value (real) always be 0.1.
Let right value (real) always be 0.2.
Let limit (real) always be 0.2.
In every case, left value plus right value is more than limit.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds"])
        self.assertTrue(results[0].uses_real)

    def test_language_promise_stays_unknown_at_a_roundoff_boundary(self):
        source = '''EnglishScript 1.24.
Let amount (real) always be 9007199254740992.
Let increment (real) always be 1.
Let limit (real) always be 9007199254740992.
In every case, amount plus increment is at most limit.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["unknown"])
        self.assertIn("conservative approximate bounds", results[0].message)
        self.assertTrue(results[0].uses_real)

    def test_addition_encloses_exact_decimal_sum_at_roundoff_boundary(self):
        result = RealEnclosure.point(0.1) + RealEnclosure.point(0.2)
        exact = Fraction(3, 10)
        self.assertLessEqual(Fraction.from_float(result.low), exact)
        self.assertGreaterEqual(Fraction.from_float(result.high), exact)

    def test_addition_encloses_exact_sum_when_binary64_discards_one(self):
        result = RealEnclosure.point(9007199254740992.0) + 1.0
        exact = Fraction(9007199254740993)
        self.assertEqual(result.low, 9007199254740992.0)
        self.assertEqual(result.high, math.nextafter(result.low, math.inf))
        self.assertLessEqual(Fraction.from_float(result.low), exact)
        self.assertGreaterEqual(Fraction.from_float(result.high), exact)

    def test_addition_refuses_when_finite_endpoints_cannot_enclose_sum(self):
        with self.assertRaisesRegex(EnglishError, "outside finite binary64 numbers"):
            RealEnclosure.point(sys.float_info.max) + 1e308

    def test_reversed_bounds_are_refused(self):
        with self.assertRaisesRegex(EnglishError, "lower end cannot be above"):
            RealEnclosure(2.0, 1.0)


if __name__ == "__main__":
    unittest.main()
