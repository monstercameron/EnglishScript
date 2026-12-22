import _ctypes
import ctypes
import gc
import os
import shutil
import tempfile
import unittest
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]
CLANG = Path(shutil.which("clang") or r"C:\Program Files\LLVM\bin\clang.exe")
I64_MIN = -(1 << 63)
I64_MAX = (1 << 63) - 1


class NativeMoneyVectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not CLANG.is_file():
            raise unittest.SkipTest(f"clang not found at {CLANG}")
        cls.temp = tempfile.TemporaryDirectory(prefix="es_money_vectors_")
        cls.library_path = Path(cls.temp.name) / "es_money_vectors.dll"
        subprocess.run(
            [str(CLANG), "-std=c11", "-Wall", "-Wextra", "-Werror", "-shared", "-O2", "-Wl,-export-all-symbols", str(ROOT / "runtime" / "es_money.c"), str(ROOT / "runtime" / "es_rat.c"), "-o", str(cls.library_path)],
            check=True,
            capture_output=True,
            text=True,
        )
        cls.lib = ctypes.CDLL(str(cls.library_path))
        cls.i64 = ctypes.c_int64
        cls.ptr = ctypes.c_void_p
        cls.outptr = ctypes.POINTER(cls.ptr)
        cls.add_many = cls.lib.es_money_add_cents_many
        cls.sub_many = cls.lib.es_money_subtract_cents_many
        for function in (cls.add_many, cls.sub_many):
            function.argtypes = [ctypes.POINTER(cls.i64), ctypes.POINTER(cls.i64), ctypes.c_size_t, cls.outptr]
            function.restype = ctypes.c_bool
        cls.add_values = cls.lib.es_money_add_many
        cls.add_values.argtypes = [ctypes.POINTER(cls.ptr), ctypes.POINTER(cls.ptr), ctypes.c_size_t, cls.outptr]
        cls.add_values.restype = ctypes.c_bool
        cls.create_ratio = cls.lib.es_money_create_ratio
        cls.create_ratio.argtypes = [cls.i64, cls.i64, cls.outptr]
        cls.create_ratio.restype = ctypes.c_bool
        cls.filter = cls.lib.es_money_filter_cents
        cls.filter.argtypes = [ctypes.POINTER(cls.i64), ctypes.c_size_t, cls.i64, cls.i64, ctypes.POINTER(ctypes.c_size_t), ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
        cls.filter.restype = ctypes.c_bool
        cls.format = cls.lib.es_money_format
        cls.format.argtypes = [cls.ptr, ctypes.c_char_p, cls.i64, ctypes.POINTER(cls.i64)]
        cls.format.restype = ctypes.c_bool
        cls.destroy = cls.lib.es_money_destroy
        cls.destroy.argtypes = [cls.ptr]
        cls.destroy.restype = None

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "lib", None) is not None and os.name == "nt":
            _ctypes.FreeLibrary(cls.lib._handle)
        cls.lib = None
        gc.collect()
        if hasattr(cls, "temp"):
            cls.temp.cleanup()

    def values(self, pointers):
        result = []
        for pointer in pointers:
            required = self.i64()
            self.assertFalse(self.format(pointer, None, 0, ctypes.byref(required)))
            buffer = ctypes.create_string_buffer(required.value)
            self.assertTrue(self.format(pointer, buffer, required.value, ctypes.byref(required)))
            result.append(buffer.value.decode("ascii"))
        return result

    def destroy_many(self, pointers):
        for pointer in pointers:
            if pointer:
                type(self).destroy(pointer)

    def test_bulk_add_and_subtract_preserve_exact_results(self):
        left = (self.i64 * 5)(8, -8, 100, -100, 0)
        right = (self.i64 * 5)(3, -3, -100, 100, 0)
        added = (self.ptr * 5)()
        subtracted = (self.ptr * 5)()
        self.assertTrue(self.add_many(left, right, 5, added))
        self.assertTrue(self.sub_many(left, right, 5, subtracted))
        try:
            self.assertEqual(self.values(added), ["$0.11", "-$0.11", "$0", "$0", "$0"])
            self.assertEqual(self.values(subtracted), ["$0.05", "-$0.05", "$2", "-$2", "$0"])
        finally:
            self.destroy_many(added)
            self.destroy_many(subtracted)

    def test_overflow_uses_lossless_rational_fallback(self):
        left = (self.i64 * 4)(I64_MAX, I64_MIN, I64_MIN, I64_MAX)
        right = (self.i64 * 4)(1, -1, 1, -1)
        added = (self.ptr * 4)()
        subtracted = (self.ptr * 4)()
        self.assertTrue(self.add_many(left, right, 4, added))
        self.assertTrue(self.sub_many(left, right, 4, subtracted))
        try:
            self.assertEqual(self.values(added), ["$92,233,720,368,547,758.08", "-$92,233,720,368,547,758.09", "-$92,233,720,368,547,758.07", "$92,233,720,368,547,758.06"])
            self.assertEqual(self.values(subtracted), ["$92,233,720,368,547,758.06", "-$92,233,720,368,547,758.07", "-$92,233,720,368,547,758.09", "$92,233,720,368,547,758.08"])
        finally:
            self.destroy_many(added)
            self.destroy_many(subtracted)

    def test_filter_is_inclusive_stable_and_transactional_when_capacity_is_short(self):
        values = (self.i64 * 8)(5, -2, 0, 3, 6, 2, 4, -1)
        untouched = (ctypes.c_size_t * 8)(*([77] * 8))
        required = ctypes.c_size_t(999)
        self.assertFalse(self.filter(values, 8, 0, 5, untouched, 3, ctypes.byref(required)))
        self.assertEqual(required.value, 5)
        self.assertEqual(list(untouched), [77] * 8)
        self.assertTrue(self.filter(values, 8, 0, 5, untouched, 8, ctypes.byref(required)))
        self.assertEqual(required.value, 5)
        self.assertEqual(list(untouched)[:5], [0, 2, 3, 5, 6])

    def test_filter_supports_empty_input_and_overlapping_output(self):
        empty_required = ctypes.c_size_t(123)
        self.assertTrue(self.filter(None, 0, -4, 4, None, 0, ctypes.byref(empty_required)))
        self.assertEqual(empty_required.value, 0)
        storage = (self.i64 * 4)(2, -1, 3, 0)
        overlapping_indices = ctypes.cast(storage, ctypes.POINTER(ctypes.c_size_t))
        required = ctypes.c_size_t()
        self.assertTrue(self.filter(storage, 4, 0, 2, overlapping_indices, 4, ctypes.byref(required)))
        self.assertEqual(required.value, 2)
        self.assertEqual(overlapping_indices[:2], [0, 3])

    def test_bulk_add_supports_output_aliasing_input_storage(self):
        left = (self.i64 * 3)(10, 20, 30)
        right = (self.i64 * 3)(1, 2, 3)
        output = ctypes.cast(left, self.outptr)
        self.assertTrue(self.add_many(left, right, 3, output))
        pointers = [output[i] for i in range(3)]
        try:
            self.assertEqual(self.values(pointers), ["$0.11", "$0.22", "$0.33"])
        finally:
            self.destroy_many(pointers)

    def test_bulk_money_arithmetic_keeps_fractional_inputs_exact(self):
        thirds = (self.ptr * 2)()
        sixths = (self.ptr * 2)()
        results = (self.ptr * 2)()
        self.assertTrue(self.create_ratio(1, 3, ctypes.cast(ctypes.byref(thirds, 0), self.outptr)))
        self.assertTrue(self.create_ratio(2, 3, ctypes.cast(ctypes.byref(thirds, ctypes.sizeof(self.ptr)), self.outptr)))
        self.assertTrue(self.create_ratio(1, 6, ctypes.cast(ctypes.byref(sixths, 0), self.outptr)))
        self.assertTrue(self.create_ratio(1, 3, ctypes.cast(ctypes.byref(sixths, ctypes.sizeof(self.ptr)), self.outptr)))
        try:
            self.assertTrue(self.add_values(thirds, sixths, 2, results))
            self.assertEqual(self.values(results), ["$0.50", "$1"])
        finally:
            self.destroy_many(thirds)
            self.destroy_many(sixths)
            self.destroy_many(results)


if __name__ == "__main__":
    unittest.main()
