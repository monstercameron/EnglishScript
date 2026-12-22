import _ctypes
import ctypes
import gc
import os
import random
import shutil
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]
CLANG = Path(shutil.which("clang") or r"C:\Program Files\LLVM\bin\clang.exe")
I64_MIN = -(1 << 63)
I64_MAX = (1 << 63) - 1


def _format(value):
    scaled = abs(value.numerator) * 100
    quotient, remainder = divmod(scaled, value.denominator)
    if remainder * 2 >= value.denominator:
        quotient += 1
    whole, fraction = divmod(quotient, 100)
    sign = "-" if value < 0 and quotient else ""
    return sign + "$" + f"{whole:,}" + (f".{fraction:02d}" if fraction else "")


class NativeMoneyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not CLANG.is_file():
            raise unittest.SkipTest(f"clang not found at {CLANG}")
        cls.temp = tempfile.TemporaryDirectory(prefix="es_money_")
        cls.library_path = Path(cls.temp.name) / "es_money.dll"
        subprocess.run(
            [str(CLANG), "-std=c11", "-Wall", "-Wextra", "-Werror", "-shared", "-O2", "-Wl,-export-all-symbols", str(ROOT / "runtime" / "es_money.c"), str(ROOT / "runtime" / "es_rat.c"), "-o", str(cls.library_path)],
            check=True,
            capture_output=True,
            text=True,
        )
        cls.lib = ctypes.CDLL(str(cls.library_path))
        cls.ptr = ctypes.c_void_p
        cls.outptr = ctypes.POINTER(cls.ptr)
        cls.i64 = ctypes.c_int64
        cls.create_cents = cls.lib.es_money_create_cents
        cls.create_cents.argtypes = [cls.i64, cls.outptr]
        cls.create_cents.restype = ctypes.c_bool
        cls.create_ratio = cls.lib.es_money_create_ratio
        cls.create_ratio.argtypes = [cls.i64, cls.i64, cls.outptr]
        cls.create_ratio.restype = ctypes.c_bool
        cls.retain = cls.lib.es_money_retain
        cls.retain.argtypes = [cls.ptr, cls.outptr]
        cls.retain.restype = ctypes.c_bool
        cls.ops = {}
        for name in ("add", "subtract"):
            function = getattr(cls.lib, "es_money_" + name)
            function.argtypes = [cls.ptr, cls.ptr, cls.outptr]
            function.restype = ctypes.c_bool
            cls.ops[name] = function
        cls.scale = cls.lib.es_money_scale
        cls.scale.argtypes = [cls.ptr, cls.i64, cls.i64, cls.outptr]
        cls.scale.restype = ctypes.c_bool
        cls.scale_rat = cls.lib.es_money_scale_rational
        cls.scale_rat.argtypes = [cls.ptr, cls.ptr, cls.outptr]
        cls.scale_rat.restype = ctypes.c_bool
        cls.divide_rat = cls.lib.es_money_divide_rational
        cls.divide_rat.argtypes = [cls.ptr, cls.ptr, cls.outptr]
        cls.divide_rat.restype = ctypes.c_bool
        cls.rat_create = cls.lib.es_rat_create
        cls.rat_create.argtypes = [cls.i64, cls.i64, cls.outptr]
        cls.rat_create.restype = ctypes.c_bool
        cls.compare = cls.lib.es_money_compare
        cls.compare.argtypes = [cls.ptr, cls.ptr, ctypes.POINTER(cls.i64)]
        cls.compare.restype = ctypes.c_bool
        cls.round_cents = cls.lib.es_money_round_cents
        cls.round_cents.argtypes = [cls.ptr, ctypes.POINTER(cls.i64)]
        cls.round_cents.restype = ctypes.c_bool
        cls.format = cls.lib.es_money_format
        cls.format.argtypes = [cls.ptr, ctypes.c_char_p, cls.i64, ctypes.POINTER(cls.i64)]
        cls.format.restype = ctypes.c_bool
        cls.destroy = cls.lib.es_money_destroy
        cls.destroy.argtypes = [cls.ptr]
        cls.destroy.restype = None
        cls.rat_destroy = cls.lib.es_rat_destroy
        cls.rat_destroy.argtypes = [cls.ptr]
        cls.rat_destroy.restype = None

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "lib", None) is not None and os.name == "nt":
            _ctypes.FreeLibrary(cls.lib._handle)
        cls.lib = None
        gc.collect()
        if hasattr(cls, "temp"):
            cls.temp.cleanup()

    def create_cents_value(self, cents):
        result = self.ptr()
        self.assertTrue(self.create_cents(cents, ctypes.byref(result)))
        return result

    def create_dollars(self, numerator, denominator=1):
        result = self.ptr()
        self.assertTrue(self.create_ratio(numerator, denominator, ctypes.byref(result)))
        return result

    def destroy_values(self, *values):
        for value in values:
            if value and value.value:
                self.destroy(value)

    def read_format(self, value):
        required = self.i64()
        self.assertFalse(self.format(value, None, 0, ctypes.byref(required)))
        buffer = ctypes.create_string_buffer(required.value)
        self.assertTrue(self.format(value, buffer, required.value, ctypes.byref(required)))
        return buffer.value.decode("ascii")

    def apply(self, operation, a, b):
        result = self.ptr()
        self.assertTrue(self.ops[operation](a[0], b[0], ctypes.byref(result)))
        expected = a[1] + b[1] if operation == "add" else a[1] - b[1]
        return result, expected

    def test_exact_cents_fast_path_and_subcent_spill(self):
        cases = [(0, 1), (1, 100), (-1, 100), (3, 200), (1, 3), (1005, 1000), (-1005, 1000), (1, 20000), (I64_MIN, 100), (I64_MAX, 100)]
        for numerator, denominator in cases:
            value = self.create_dollars(numerator, denominator)
            try:
                expected = Fraction(numerator, denominator)
                self.assertEqual(self.read_format(value), _format(expected))
            finally:
                self.destroy(value)

    def test_arithmetic_spills_losslessly_and_scales_dynamic_fractions(self):
        one_third = self.create_dollars(1, 3)
        three = self.create_dollars(3)
        factor = self.ptr()
        doubled = self.ptr()
        restored = self.ptr()
        try:
            self.assertTrue(self.rat_create(3, 1, ctypes.byref(factor)))
            self.assertTrue(self.scale_rat(one_third, factor, ctypes.byref(doubled)))
            self.assertEqual(self.read_format(doubled), "$1")
            self.assertTrue(self.divide_rat(three, factor, ctypes.byref(restored)))
            self.assertEqual(self.read_format(restored), "$1")
            comparison = self.i64()
            self.assertTrue(self.compare(restored, doubled, ctypes.byref(comparison)))
            self.assertEqual(comparison.value, 0)
        finally:
            self.destroy_values(one_third, three, doubled, restored)
            self.rat_destroy(factor)

    def test_half_away_rounding_subcents_and_boundary_overflow(self):
        cases = [
            (Fraction(1235, 1000), 124),
            (Fraction(-1235, 1000), -124),
            (Fraction(1, 200), 1),
            (Fraction(-1, 200), -1),
            (Fraction(1, 300), 0),
            (Fraction(-1, 300), 0),
        ]
        for amount, expected in cases:
            value = self.create_dollars(amount.numerator, amount.denominator)
            try:
                actual = self.i64(-987)
                self.assertTrue(self.round_cents(value, ctypes.byref(actual)))
                self.assertEqual(actual.value, expected)
            finally:
                self.destroy(value)
        max_value = self.create_cents_value(I64_MAX)
        half_cent = self.create_dollars(1, 200)
        low_value = self.create_cents_value(I64_MIN)
        negative_half_cent = self.create_dollars(-1, 200)
        spill = self.ptr()
        lower = self.ptr()
        try:
            self.assertTrue(self.ops["add"](max_value, half_cent, ctypes.byref(spill)))
            untouched = self.i64(777)
            self.assertFalse(self.round_cents(spill, ctypes.byref(untouched)))
            self.assertEqual(untouched.value, 777)
            self.assertEqual(self.read_format(spill), "$92,233,720,368,547,758.08")
            self.assertTrue(self.ops["add"](low_value, negative_half_cent, ctypes.byref(lower)))
            self.assertFalse(self.round_cents(lower, ctypes.byref(untouched)))
            self.assertEqual(untouched.value, 777)
            self.assertEqual(self.read_format(lower), "-$92,233,720,368,547,758.09")
        finally:
            self.destroy_values(max_value, half_cent, low_value, negative_half_cent, spill, lower)

    def test_fraction_differential(self):
        rng = random.Random(126)
        for _ in range(100):
            an = rng.randint(-10**10, 10**10)
            ad = rng.randint(1, 10**6)
            bn = rng.randint(-10**10, 10**10)
            bd = rng.randint(1, 10**6)
            a = self.create_dollars(an, ad)
            b = self.create_dollars(bn, bd)
            outputs = [a, b]
            try:
                av, bv = Fraction(an, ad), Fraction(bn, bd)
                for operation in ("add", "subtract"):
                    value, expected = self.apply(operation, (a, av), (b, bv))
                    outputs.append(value)
                    self.assertEqual(self.read_format(value), _format(expected))
                ratio = self.ptr()
                scaled = self.ptr()
                outputs.append(scaled)
                try:
                    rn, rd = rng.randint(-1000, 1000), rng.randint(1, 1000)
                    self.assertTrue(self.rat_create(rn, rd, ctypes.byref(ratio)))
                    self.assertTrue(self.scale_rat(a, ratio, ctypes.byref(scaled)))
                    self.assertEqual(self.read_format(scaled), _format(av * Fraction(rn, rd)))
                finally:
                    self.rat_destroy(ratio)
            finally:
                self.destroy_values(*outputs)

    def test_failures_leave_outputs_untouched(self):
        value = self.create_cents_value(125)
        untouched = self.ptr(0x1234)
        try:
            self.assertFalse(self.create_ratio(1, 0, ctypes.byref(untouched)))
            self.assertEqual(untouched.value, 0x1234)
            self.assertFalse(self.scale(value, 1, 0, ctypes.byref(untouched)))
            self.assertEqual(untouched.value, 0x1234)
            zero = self.create_dollars(0)
            try:
                self.assertFalse(self.divide_rat(value, zero, ctypes.byref(untouched)))
                self.assertEqual(untouched.value, 0x1234)
            finally:
                self.destroy(zero)
        finally:
            self.destroy(value)


if __name__ == "__main__":
    unittest.main()
