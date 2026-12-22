import ctypes
import _ctypes
import gc
import os
import random
import shutil
import subprocess
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CLANG = Path(shutil.which("clang") or r"C:\Program Files\LLVM\bin\clang.exe")
I64_MIN = -(1 << 63)
I64_MAX = (1 << 63) - 1


def _format(value):
    scaled = abs(value.numerator) * 10000
    quotient, remainder = divmod(scaled, value.denominator)
    if remainder * 2 >= value.denominator:
        quotient += 1
    whole, fraction = divmod(quotient, 10000)
    whole_text = f"{whole:,}"
    fraction_text = f"{fraction:04d}".rstrip("0")
    sign = "-" if value < 0 and quotient else ""
    return sign + whole_text + ("." + fraction_text if fraction_text else "")


class NativeRationalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not CLANG.is_file():
            raise unittest.SkipTest(f"clang not found at {CLANG}")
        cls.temp = tempfile.TemporaryDirectory(prefix="es_rat_")
        cls.library_path = Path(cls.temp.name) / "es_rat.dll"
        subprocess.run(
            [str(CLANG), "-std=c11", "-Wall", "-Wextra", "-Werror", "-shared", "-O2", "-Wl,-export-all-symbols", str(ROOT / "runtime" / "es_rat.c"), "-o", str(cls.library_path)],
            check=True,
            capture_output=True,
            text=True,
        )
        cls.lib = ctypes.CDLL(str(cls.library_path))
        cls.ptr = ctypes.c_void_p
        cls.outptr = ctypes.POINTER(cls.ptr)
        cls.i64 = ctypes.c_int64
        cls.create = cls.lib.es_rat_create
        cls.create.argtypes = [cls.i64, cls.i64, cls.outptr]
        cls.create.restype = ctypes.c_bool
        cls.retain = cls.lib.es_rat_retain
        cls.retain.argtypes = [cls.ptr, cls.outptr]
        cls.retain.restype = ctypes.c_bool
        cls.ops = {}
        for name in ("add", "subtract", "multiply", "divide"):
            function = getattr(cls.lib, "es_rat_" + name)
            function.argtypes = [cls.ptr, cls.ptr, cls.outptr]
            function.restype = ctypes.c_bool
            cls.ops[name] = function
        cls.compare = cls.lib.es_rat_compare
        cls.compare.argtypes = [cls.ptr, cls.ptr, ctypes.POINTER(cls.i64)]
        cls.compare.restype = ctypes.c_bool
        cls.format = cls.lib.es_rat_format
        cls.format.argtypes = [cls.ptr, ctypes.c_char_p, cls.i64, ctypes.POINTER(cls.i64)]
        cls.format.restype = ctypes.c_bool
        cls.destroy = cls.lib.es_rat_destroy
        cls.destroy.argtypes = [cls.ptr]
        cls.destroy.restype = None

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "temp"):
            if getattr(cls, "lib", None) is not None and os.name == "nt":
                _ctypes.FreeLibrary(cls.lib._handle)
            cls.lib = None
            gc.collect()
            cls.temp.cleanup()

    def new(self, numerator, denominator=1):
        result = self.ptr()
        self.assertTrue(self.create(numerator, denominator, ctypes.byref(result)))
        self.assertTrue(result.value)
        return result

    def destroy(self, *values):
        for value in values:
            if value and value.value:
                self.destroy_native(value)

    def destroy_native(self, value):
        self.destroy_fn(value)

    @property
    def destroy_fn(self):
        return type(self).destroy

    def read_format(self, value):
        required = self.i64()
        self.assertFalse(self.format(value, None, 0, ctypes.byref(required)))
        self.assertGreater(required.value, 0)
        buffer = ctypes.create_string_buffer(required.value)
        self.assertTrue(self.format(value, buffer, required.value, ctypes.byref(required)))
        return buffer.value.decode("ascii")

    def apply(self, operation, left, right):
        result = self.ptr()
        self.assertTrue(self.ops[operation](left[0], right[0], ctypes.byref(result)))
        return result, {
            "add": left[1] + right[1],
            "subtract": left[1] - right[1],
            "multiply": left[1] * right[1],
            "divide": left[1] / right[1],
        }[operation]

    def test_extreme_construction_normalization_and_format(self):
        cases = [
            (0, I64_MIN),
            (I64_MIN, 1),
            (I64_MIN, I64_MIN),
            (I64_MIN, -1),
            (I64_MAX, I64_MIN),
            (-1, 8),
            (1, 8),
            (99995, 100000),
            (-1, 20000),
        ]
        for numerator, denominator in cases:
            with self.subTest(numerator=numerator, denominator=denominator):
                value = self.new(numerator, denominator)
                try:
                    self.assertEqual(self.read_format(value), _format(Fraction(numerator, denominator)))
                finally:
                    self.destroy(value)

    def test_arbitrary_precision_spill_and_exact_comparison(self):
        a = self.new(I64_MAX)
        b = self.new(I64_MAX - 2)
        pair = None
        values = [a, b]
        try:
            one = self.new(1)
            values.append(one)
            overflow = self.apply("add", (a, Fraction(I64_MAX)), (one, Fraction(1)))
            values.append(overflow[0])
            self.assertEqual(self.read_format(overflow[0]), _format(overflow[1]))
            pair = self.apply("multiply", (a, Fraction(I64_MAX)), (b, Fraction(I64_MAX - 2)))
            values.append(pair[0])
            self.assertEqual(self.read_format(pair[0]), _format(pair[1]))
            ordering = self.i64()
            self.assertTrue(self.compare(pair[0], a, ctypes.byref(ordering)))
            self.assertEqual(ordering.value, 1)
            c = self.new(I64_MIN, I64_MAX)
            values.append(c)
            large = self.apply("multiply", pair, (c, Fraction(I64_MIN, I64_MAX)))
            values.append(large[0])
            self.assertEqual(self.read_format(large[0]), _format(large[1]))
            ordered = self.i64()
            self.assertTrue(self.compare(large[0], pair[0], ctypes.byref(ordered)))
            self.assertEqual(ordered.value, -1)
        finally:
            self.destroy(*values)

    def test_python_fraction_differential(self):
        rng = random.Random(94121)
        for _ in range(120):
            left_n = rng.randint(-10**12, 10**12)
            right_n = rng.randint(-10**12, 10**12)
            left_d = rng.randint(1, 10**12)
            right_d = rng.randint(1, 10**12)
            left = self.new(left_n, left_d)
            right = self.new(right_n, right_d)
            owned = [left, right]
            try:
                left_pair = (left, Fraction(left_n, left_d))
                right_pair = (right, Fraction(right_n, right_d))
                for operation in ("add", "subtract", "multiply"):
                    result, expected = self.apply(operation, left_pair, right_pair)
                    owned.append(result)
                    self.assertEqual(self.read_format(result), _format(expected))
                    order = self.i64()
                    self.assertTrue(self.compare(result, left, ctypes.byref(order)))
                    self.assertEqual(order.value, (expected > left_pair[1]) - (expected < left_pair[1]))
                if right_n:
                    result, expected = self.apply("divide", left_pair, right_pair)
                    owned.append(result)
                    self.assertEqual(self.read_format(result), _format(expected))
            finally:
                self.destroy(*owned)

    def test_zero_denominators_division_and_undersized_buffer(self):
        untouched = self.ptr(0x1234)
        self.assertFalse(self.create(1, 0, ctypes.byref(untouched)))
        self.assertEqual(untouched.value, 0x1234)
        zero = self.new(0)
        one = self.new(1)
        try:
            self.assertFalse(self.ops["divide"](one, zero, ctypes.byref(untouched)))
            self.assertEqual(untouched.value, 0x1234)
            required = self.i64()
            buffer = ctypes.create_string_buffer(b"keep", 5)
            self.assertFalse(self.format(one, buffer, 1, ctypes.byref(required)))
            self.assertEqual(buffer.raw, b"keep\0")
            self.assertEqual(required.value, 2)
            self.assertFalse(self.compare(one, zero, None))
        finally:
            self.destroy(zero, one)

    def test_retain_keeps_shared_immutable_value_alive(self):
        left = self.new(I64_MAX)
        right = self.new(I64_MAX)
        result = self.ptr()
        self.assertTrue(self.ops["multiply"](left, right, ctypes.byref(result)))
        retained = self.ptr()
        try:
            self.assertTrue(self.retain(result, ctypes.byref(retained)))
            self.assertEqual(retained.value, result.value)
            self.destroy(result)
            result = self.ptr()
            self.assertEqual(self.read_format(retained), _format(Fraction(I64_MAX * I64_MAX)))
        finally:
            self.destroy(result, retained, left, right)


if __name__ == "__main__":
    unittest.main()
