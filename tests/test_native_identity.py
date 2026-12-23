import ctypes
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript.native._world_storage import KindColumns, NativeWorldStorage, WorldStorageError
from englishscript.runtime import Thing, World


ROOT = Path(__file__).resolve().parents[1]
CLANG = Path(shutil.which("clang") or r"C:\Program Files\LLVM\bin\clang.exe")


class NativeIdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.library_path = Path(cls.temp.name) / "libesrt.dll"
        subprocess.run(
            [str(CLANG), "-std=c11", "-Wall", "-Wextra", "-Werror", "-pedantic", "-shared",
             str(ROOT / "runtime" / "libesrt.c"), str(ROOT / "runtime" / "es_rat.c"), "-o", str(cls.library_path)],
            check=True,
            capture_output=True,
            text=True,
        )
        cls.lib = ctypes.CDLL(str(cls.library_path))
        cls.lib.es_world_create.argtypes = []
        cls.lib.es_world_create.restype = ctypes.c_void_p
        cls.lib.es_world_remove_thing.argtypes = [ctypes.c_void_p, ctypes.c_int64]
        cls.lib.es_world_remove_thing.restype = ctypes.c_bool
        cls.lib.es_world_set_u64.argtypes = [ctypes.c_void_p, ctypes.c_int64, ctypes.c_int64, ctypes.c_uint64]
        cls.lib.es_world_set_u64.restype = ctypes.c_bool
        cls.lib.es_world_set_adjective.argtypes = [ctypes.c_void_p, ctypes.c_int64, ctypes.c_int64, ctypes.c_bool]
        cls.lib.es_world_set_adjective.restype = ctypes.c_bool

    @classmethod
    def tearDownClass(cls):
        if os.name == "nt":
            free_library = ctypes.windll.kernel32.FreeLibrary
            free_library.argtypes = [ctypes.c_void_p]
            free_library.restype = ctypes.c_int
            free_library(cls.lib._handle)
            cls.lib._handle = 0
        cls.temp.cleanup()

    def make_fixture(self):
        world = World(testing=True)
        first = Thing("creature", "first", {"health": 10, "level": 2}, {"active"}, 1)
        middle = Thing("creature", "middle", {"health": 20, "level": 3}, set(), 2)
        last = Thing("creature", "last", {"health": 30, "level": 4}, {"active"}, 3)
        world.things["creature"] = [first, middle, last]
        world.named = {thing.name: thing for thing in (first, middle, last)}
        storage = NativeWorldStorage(self.lib, {
            "creature": KindColumns(7, {"health": 0, "level": 1}, {"active": 5}, frozenset({"health", "level"})),
        })
        self.addCleanup(storage.close)
        return world, storage, first, middle, last

    def test_checked_transfer_round_trips_columns_and_native_deletion_by_identity(self):
        world, storage, first, middle, last = self.make_fixture()
        storage.push(world)
        middle_handle = storage.handle_for(middle)
        first_handle = storage.handle_for(first)
        last_handle = storage.handle_for(last)
        self.assertEqual(len({first_handle, middle_handle, last_handle}), 3)

        self.assertTrue(self.lib.es_world_set_u64(storage.native_world, first_handle, 0, 91))
        self.assertTrue(self.lib.es_world_set_u64(storage.native_world, last_handle, 1, 44))
        self.assertTrue(self.lib.es_world_set_adjective(storage.native_world, first_handle, 5, False))
        self.assertTrue(self.lib.es_world_remove_thing(storage.native_world, middle_handle))
        storage.pull(world)

        self.assertEqual(first.fields["health"], 91)
        self.assertEqual(last.fields["level"], 44)
        self.assertNotIn("active", first.marks)
        self.assertTrue(middle.removed)
        self.assertNotIn("middle", world.named)
        with self.assertRaises(WorldStorageError):
            storage.handle_for(middle)

        replacement = Thing("creature", "replacement", {"health": 7, "level": 1}, set(), 4)
        world.things["creature"].append(replacement)
        world.named[replacement.name] = replacement
        storage.push(world)
        replacement_handle = storage.handle_for(replacement)
        self.assertNotEqual(middle_handle, replacement_handle)
        storage.pull(world)
        self.assertEqual(replacement.fields, {"health": 7, "level": 1})
        self.assertFalse(replacement.removed)

    def test_invalid_sparse_column_value_is_rejected_before_any_transfer(self):
        world, storage, first, _, _ = self.make_fixture()
        first.fields["health"] = -1
        with self.assertRaisesRegex(WorldStorageError, r"0 through 2\^64-1"):
            storage.push(world)
        self.assertEqual(storage.handle_count, 0)
        first.fields["health"] = 10
        storage.push(world)
        self.assertEqual(storage.handle_count, 3)

    def test_non_dense_column_mapping_is_rejected(self):
        with self.assertRaisesRegex(WorldStorageError, "dense from zero"):
            NativeWorldStorage(self.lib, {
                "creature": KindColumns(19, {"health": 2}, {}, frozenset({"health"})),
            })

    def test_pull_rejects_a_different_world_instance(self):
        world, storage, _, _, _ = self.make_fixture()
        storage.push(world)
        other_world = World(testing=True)
        other_world.things["creature"] = list(world.things["creature"])
        other_world.named = dict(world.named)
        with self.assertRaisesRegex(WorldStorageError, "exact World instance"):
            storage.pull(other_world)

    def test_pull_rejects_python_changes_after_push_without_overwriting_them(self):
        world, storage, first, _, _ = self.make_fixture()
        storage.push(world)
        handle = storage.handle_for(first)
        self.assertTrue(self.lib.es_world_set_u64(storage.native_world, handle, 0, 99))
        first.fields["health"] = 77
        with self.assertRaisesRegex(WorldStorageError, "changed in Python after transfer"):
            storage.pull(world)
        self.assertEqual(first.fields["health"], 77)

    def test_pull_rejects_worlds_with_authority_or_rule_state(self):
        world, storage, _, _, _ = self.make_fixture()
        storage.push(world)
        world.authorizations.append(object())
        with self.assertRaisesRegex(WorldStorageError, "without rules, authority"):
            storage.pull(world)

    def test_protected_fields_need_an_explicit_unprotected_schema_allowlist(self):
        with self.assertRaisesRegex(WorldStorageError, "mark every mapped field unprotected"):
            NativeWorldStorage(self.lib, {
                "creature": KindColumns(19, {"secret": 0}, {}),
            })


if __name__ == "__main__":
    unittest.main()
