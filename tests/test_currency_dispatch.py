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


class GenericMoneyVectorSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not CLANG.is_file():
            raise unittest.SkipTest(f"clang not found at {CLANG}")
        cls.temp = tempfile.TemporaryDirectory(prefix="es_money_select_")
        cls.libs = []
        for label, flags in (("native", []), ("scalar", ["-U__ARM_NEON", "-U__ARM_NEON__", "-U__AVX2__"])):
            library_path = Path(cls.temp.name) / f"es_money_{label}.dll"
            subprocess.run(
                [str(CLANG), "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2", "-shared", "-Wl,-export-all-symbols", *flags, str(ROOT / "runtime" / "es_money.c"), str(ROOT / "runtime" / "es_rat.c"), "-o", str(library_path)],
                check=True,
                capture_output=True,
                text=True,
            )
            lib = ctypes.CDLL(str(library_path))
            ptr = ctypes.c_void_p
            outptr = ctypes.POINTER(ptr)
            i64 = ctypes.c_int64
            for name in ("add", "subtract"):
                function = getattr(lib, "es_money_" + name)
                function.argtypes = [ptr, ptr, outptr]
                function.restype = ctypes.c_bool
            for name in ("add_many", "subtract_many"):
                function = getattr(lib, "es_money_" + name)
                function.argtypes = [ctypes.POINTER(ptr), ctypes.POINTER(ptr), ctypes.c_size_t, outptr]
                function.restype = ctypes.c_bool
            lib.es_money_create_cents.argtypes = [i64, outptr]
            lib.es_money_create_cents.restype = ctypes.c_bool
            lib.es_money_format.argtypes = [ptr, ctypes.c_char_p, i64, ctypes.POINTER(i64)]
            lib.es_money_format.restype = ctypes.c_bool
            lib.es_money_destroy.argtypes = [ptr]
            lib.es_money_destroy.restype = None
            cls.libs.append((lib, ptr, outptr, i64))

    @classmethod
    def tearDownClass(cls):
        if os.name == "nt":
            for lib, _, _, _ in getattr(cls, "libs", []):
                _ctypes.FreeLibrary(lib._handle)
        cls.libs = []
        gc.collect()
        if hasattr(cls, "temp"):
            cls.temp.cleanup()

    def create_values(self, api, cents):
        lib, _, outptr, i64 = api
        values = (ctypes.c_void_p * len(cents))()
        for index, value in enumerate(cents):
            self.assertTrue(lib.es_money_create_cents(i64(value), ctypes.cast(ctypes.byref(values, index * ctypes.sizeof(ctypes.c_void_p)), outptr)))
        return values

    def read_value(self, api, value):
        lib, _, _, i64 = api
        required = i64()
        self.assertFalse(lib.es_money_format(value, None, 0, ctypes.byref(required)))
        buffer = ctypes.create_string_buffer(required.value)
        self.assertTrue(lib.es_money_format(value, buffer, required.value, ctypes.byref(required)))
        return buffer.value.decode("ascii")

    def release(self, api, *collections):
        lib = api[0]
        for values in collections:
            for value in values:
                if value:
                    lib.es_money_destroy(value)

    def test_generic_batches_match_scalar_operations_with_native_and_scalar_builds(self):
        left_cents = [I64_MAX, I64_MIN, I64_MIN, I64_MAX, 10, -99, 0, 100]
        right_cents = [1, -1, 1, -1, 2, 100, 0, -100]
        for api in self.libs:
            lib, ptr, outptr, _ = api
            left = self.create_values(api, left_cents)
            right = self.create_values(api, right_cents)
            outputs = []
            references = []
            try:
                for name in ("add", "subtract"):
                    batch = (ptr * len(left_cents))()
                    self.assertTrue(getattr(lib, "es_money_" + name + "_many")(left, right, len(left_cents), batch))
                    outputs.append(batch)
                    scalar = (ptr * len(left_cents))()
                    for index in range(len(left_cents)):
                        self.assertTrue(getattr(lib, "es_money_" + name)(left[index], right[index], ctypes.cast(ctypes.byref(scalar, index * ctypes.sizeof(ptr)), outptr)))
                    references.append(scalar)
                    self.assertEqual([self.read_value(api, value) for value in batch], [self.read_value(api, value) for value in scalar])
            finally:
                self.release(api, left, right, *outputs, *references)

    def test_spilled_money_uses_exact_generic_fallback(self):
        for api in self.libs:
            lib, ptr, _, _ = api
            left = self.create_values(api, [125, -200])
            right = self.create_values(api, [25, 50])
            spilled = ptr()
            result = (ptr * 2)()
            try:
                self.assertTrue(lib.es_money_create_ratio(1, 3, ctypes.byref(spilled)))
                mixed = (ptr * 2)(spilled, left[0])
                other = (ptr * 2)(right[0], right[1])
                self.assertTrue(lib.es_money_add_many(mixed, other, 2, result))
                self.assertEqual([self.read_value(api, value) for value in result], ["$0.58", "$1.75"])
            finally:
                self.release(api, left, right, result)
                if spilled:
                    lib.es_money_destroy(spilled)

    def test_invalid_generic_batch_is_rejected_without_touching_outputs(self):
        for api in self.libs:
            lib, ptr, _, _ = api
            left = (ptr * 2)(None, None)
            right = (ptr * 2)(None, None)
            output = (ptr * 2)(ptr(0x1234), ptr(0x5678))
            self.assertFalse(lib.es_money_add_many(left, right, 2, output))
            self.assertEqual([value for value in output], [0x1234, 0x5678])


if __name__ == "__main__":
    unittest.main()
