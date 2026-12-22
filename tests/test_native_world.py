import ctypes
import gc
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CLANG = Path(shutil.which("clang") or r"C:\Program Files\LLVM\bin\clang.exe")


class TestNativeWorld(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        temp = Path(cls.temp.name)
        world_object = temp / "libesrt.obj"
        rat_object = temp / "es_rat.obj"
        values_object = temp / "es_values.obj"
        cls.library_path = temp / "libesrt.dll"
        subprocess.run(
            [str(CLANG), "-std=c11", "-Wall", "-Wextra", "-Werror", "-pedantic", "-c", str(ROOT / "runtime" / "libesrt.c"), "-o", str(world_object)],
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            [str(CLANG), "-std=c11", "-Wall", "-Wextra", "-Werror", "-pedantic", "-c", str(ROOT / "runtime" / "es_rat.c"), "-o", str(rat_object)],
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            [str(CLANG), "-std=c11", "-Wall", "-Wextra", "-Werror", "-pedantic", "-c", str(ROOT / "runtime" / "es_values.c"), "-o", str(values_object)],
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            [str(CLANG), "-shared", str(world_object), str(rat_object), str(values_object), "-o", str(cls.library_path)],
            check=True,
            capture_output=True,
            text=True,
        )
        cls.lib = ctypes.CDLL(str(cls.library_path))
        cls._bind()

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "lib", None) is not None:
            library = cls.lib
            if os.name == "nt" and getattr(library, "_handle", None):
                free_library = ctypes.windll.kernel32.FreeLibrary
                free_library.argtypes = [ctypes.c_void_p]
                free_library.restype = ctypes.c_int
                free_library(library._handle)
                library._handle = 0
            cls.lib = None
            gc.collect()
        cls.temp.cleanup()

    @classmethod
    def _bind(cls):
        lib = cls.lib
        ptr = ctypes.c_void_p
        i64 = ctypes.c_int64
        u64 = ctypes.c_uint64
        boolean = ctypes.c_bool
        lib.es_world_create.argtypes = []
        lib.es_world_create.restype = ptr
        lib.es_world_destroy.argtypes = [ptr]
        lib.es_world_destroy.restype = None
        lib.es_world_define_table.argtypes = [ptr, i64, i64]
        lib.es_world_define_table.restype = boolean
        lib.es_world_create_thing.argtypes = [ptr, i64, ctypes.POINTER(i64)]
        lib.es_world_create_thing.restype = boolean
        lib.es_world_remove_thing.argtypes = [ptr, i64]
        lib.es_world_remove_thing.restype = boolean
        lib.es_world_has_thing.argtypes = [ptr, i64, ctypes.POINTER(boolean)]
        lib.es_world_has_thing.restype = boolean
        lib.es_world_get_u64.argtypes = [ptr, i64, i64, ctypes.POINTER(u64)]
        lib.es_world_get_u64.restype = boolean
        lib.es_world_set_u64.argtypes = [ptr, i64, i64, u64]
        lib.es_world_set_u64.restype = boolean
        lib.es_world_define_adjective.argtypes = [ptr, i64, i64]
        lib.es_world_define_adjective.restype = boolean
        lib.es_world_has_adjective.argtypes = [ptr, i64, i64, ctypes.POINTER(boolean)]
        lib.es_world_has_adjective.restype = boolean
        lib.es_world_set_adjective.argtypes = [ptr, i64, i64, boolean]
        lib.es_world_set_adjective.restype = boolean
        lib.es_world_begin.argtypes = [ptr, ctypes.POINTER(i64)]
        lib.es_world_begin.restype = boolean
        lib.es_world_commit.argtypes = [ptr, i64]
        lib.es_world_commit.restype = boolean
        lib.es_world_rollback.argtypes = [ptr, i64]
        lib.es_world_rollback.restype = boolean
        lib.es_world_fork.argtypes = [ptr, ctypes.POINTER(ptr)]
        lib.es_world_fork.restype = boolean
        lib.es_world_restore.argtypes = [ptr, ptr]
        lib.es_world_restore.restype = boolean

    def make_world(self):
        world = self.lib.es_world_create()
        self.assertTrue(world)
        self.assertTrue(self.lib.es_world_define_table(world, 7, 2))
        handle = ctypes.c_int64()
        self.assertTrue(self.lib.es_world_create_thing(world, 7, ctypes.byref(handle)))
        return world, handle.value

    def get(self, world, handle, column=0):
        value = ctypes.c_uint64()
        self.assertTrue(self.lib.es_world_get_u64(world, handle, column, ctypes.byref(value)))
        return value.value

    def has_adjective(self, world, handle, adjective_id):
        value = ctypes.c_bool()
        self.assertTrue(self.lib.es_world_has_adjective(world, handle, adjective_id, ctypes.byref(value)))
        return value.value

    def test_nested_transactions_commit_and_rollback_in_lifo_order(self):
        world, handle = self.make_world()
        try:
            self.assertTrue(self.lib.es_world_set_u64(world, handle, 0, 10))
            outer = ctypes.c_int64()
            inner = ctypes.c_int64()
            self.assertTrue(self.lib.es_world_begin(world, ctypes.byref(outer)))
            self.assertTrue(self.lib.es_world_set_u64(world, handle, 0, 20))
            self.assertTrue(self.lib.es_world_begin(world, ctypes.byref(inner)))
            self.assertTrue(self.lib.es_world_set_u64(world, handle, 0, 30))
            self.assertFalse(self.lib.es_world_commit(world, outer.value))
            self.assertTrue(self.lib.es_world_rollback(world, inner.value))
            self.assertEqual(self.get(world, handle), 20)
            self.assertTrue(self.lib.es_world_commit(world, outer.value))
            self.assertEqual(self.get(world, handle), 20)
            self.assertTrue(self.lib.es_world_begin(world, ctypes.byref(outer)))
            self.assertTrue(self.lib.es_world_set_u64(world, handle, 0, 40))
            self.assertTrue(self.lib.es_world_begin(world, ctypes.byref(inner)))
            self.assertTrue(self.lib.es_world_set_u64(world, handle, 0, 50))
            self.assertTrue(self.lib.es_world_commit(world, inner.value))
            self.assertTrue(self.lib.es_world_rollback(world, outer.value))
            self.assertEqual(self.get(world, handle), 20)
        finally:
            self.lib.es_world_destroy(world)

    def test_rollback_restores_removal_and_invalidates_created_handle(self):
        world, original = self.make_world()
        try:
            transaction = ctypes.c_int64()
            self.assertTrue(self.lib.es_world_begin(world, ctypes.byref(transaction)))
            self.assertTrue(self.lib.es_world_remove_thing(world, original))
            created = ctypes.c_int64()
            self.assertTrue(self.lib.es_world_create_thing(world, 7, ctypes.byref(created)))
            self.assertTrue(self.lib.es_world_rollback(world, transaction.value))
            exists = ctypes.c_bool()
            self.assertTrue(self.lib.es_world_has_thing(world, original, ctypes.byref(exists)))
            self.assertTrue(exists.value)
            self.assertTrue(self.lib.es_world_has_thing(world, created.value, ctypes.byref(exists)))
            self.assertFalse(exists.value)
            self.assertFalse(self.lib.es_world_get_u64(world, created.value, 0, ctypes.pointer(ctypes.c_uint64())))
        finally:
            self.lib.es_world_destroy(world)

    def test_removed_handle_cannot_alias_reused_row(self):
        world, original = self.make_world()
        try:
            self.assertTrue(self.lib.es_world_remove_thing(world, original))
            replacement = ctypes.c_int64()
            self.assertTrue(self.lib.es_world_create_thing(world, 7, ctypes.byref(replacement)))
            self.assertNotEqual(original, replacement.value)
            output = ctypes.c_uint64()
            self.assertFalse(self.lib.es_world_get_u64(world, original, 0, ctypes.byref(output)))
            self.assertTrue(self.lib.es_world_get_u64(world, replacement.value, 0, ctypes.byref(output)))
        finally:
            self.lib.es_world_destroy(world)

    def test_fork_is_copy_on_write_and_restore_selects_snapshot(self):
        world, handle = self.make_world()
        snapshot = ctypes.c_void_p()
        try:
            self.assertTrue(self.lib.es_world_set_u64(world, handle, 0, 11))
            self.assertTrue(self.lib.es_world_fork(world, ctypes.byref(snapshot)))
            self.assertTrue(self.lib.es_world_set_u64(world, handle, 0, 22))
            self.assertEqual(self.get(snapshot, handle), 11)
            self.assertTrue(self.lib.es_world_set_u64(snapshot, handle, 0, 33))
            self.assertEqual(self.get(world, handle), 22)
            self.assertTrue(self.lib.es_world_restore(world, snapshot))
            self.assertEqual(self.get(world, handle), 33)
            self.assertFalse(self.lib.es_world_restore(world, world))
        finally:
            if snapshot.value:
                self.lib.es_world_destroy(snapshot)
            self.lib.es_world_destroy(world)

    def test_cow_branch_can_be_rolled_back_without_touching_snapshot(self):
        world, handle = self.make_world()
        snapshot = ctypes.c_void_p()
        try:
            self.assertTrue(self.lib.es_world_set_u64(world, handle, 1, 100))
            self.assertTrue(self.lib.es_world_fork(world, ctypes.byref(snapshot)))
            transaction = ctypes.c_int64()
            self.assertTrue(self.lib.es_world_begin(world, ctypes.byref(transaction)))
            self.assertTrue(self.lib.es_world_set_u64(world, handle, 1, 200))
            self.assertTrue(self.lib.es_world_rollback(world, transaction.value))
            self.assertEqual(self.get(world, handle, 1), 100)
            self.assertEqual(self.get(snapshot, handle, 1), 100)
        finally:
            if snapshot.value:
                self.lib.es_world_destroy(snapshot)
            self.lib.es_world_destroy(world)

    def test_cow_detaches_only_when_mutating_a_shared_row_chunk(self):
        world = self.lib.es_world_create()
        snapshot = ctypes.c_void_p()
        handles = []
        self.assertTrue(self.lib.es_world_define_table(world, 65535, 1))
        try:
            for _ in range(1030):
                handle = ctypes.c_int64()
                self.assertTrue(self.lib.es_world_create_thing(world, 65535, ctypes.byref(handle)))
                handles.append(handle.value)
            self.assertLess(handles[0], 0)
            self.assertTrue(self.lib.es_world_set_u64(world, handles[0], 0, 1))
            self.assertTrue(self.lib.es_world_set_u64(world, handles[1024], 0, 2))
            self.assertTrue(self.lib.es_world_fork(world, ctypes.byref(snapshot)))
            self.assertTrue(self.lib.es_world_set_u64(world, handles[0], 0, 3))
            self.assertTrue(self.lib.es_world_set_u64(snapshot, handles[1024], 0, 4))
            self.assertEqual(self.get(world, handles[0]), 3)
            self.assertEqual(self.get(snapshot, handles[0]), 1)
            self.assertEqual(self.get(world, handles[1024]), 2)
            self.assertEqual(self.get(snapshot, handles[1024]), 4)
        finally:
            if snapshot.value:
                self.lib.es_world_destroy(snapshot)
            self.lib.es_world_destroy(world)

    def test_world_rat_and_value_objects_link_from_separate_translation_units(self):
        world, handle = self.make_world()
        try:
            self.assertTrue(self.lib.es_world_set_u64(world, handle, 0, 314))
            self.assertEqual(self.get(world, handle), 314)
        finally:
            self.lib.es_world_destroy(world)

    def test_adjective_bits_cross_chunk_boundaries_and_are_independent(self):
        world = self.lib.es_world_create()
        handles = []
        self.assertTrue(self.lib.es_world_define_table(world, 41, 1))
        self.assertTrue(self.lib.es_world_define_adjective(world, 41, 5))
        self.assertTrue(self.lib.es_world_define_adjective(world, 41, 9))
        try:
            for _ in range(1025):
                handle = ctypes.c_int64()
                self.assertTrue(self.lib.es_world_create_thing(world, 41, ctypes.byref(handle)))
                handles.append(handle.value)
            self.assertTrue(self.lib.es_world_set_adjective(world, handles[63], 5, True))
            self.assertTrue(self.lib.es_world_set_adjective(world, handles[64], 9, True))
            self.assertTrue(self.lib.es_world_set_adjective(world, handles[1023], 5, True))
            self.assertTrue(self.lib.es_world_set_adjective(world, handles[1024], 9, True))
            self.assertTrue(self.has_adjective(world, handles[63], 5))
            self.assertFalse(self.has_adjective(world, handles[63], 9))
            self.assertTrue(self.has_adjective(world, handles[64], 9))
            self.assertFalse(self.has_adjective(world, handles[64], 5))
            self.assertTrue(self.has_adjective(world, handles[1023], 5))
            self.assertTrue(self.has_adjective(world, handles[1024], 9))
            self.assertFalse(self.has_adjective(world, handles[1024], 5))
        finally:
            self.lib.es_world_destroy(world)

    def test_adjective_changes_commit_and_rollback_with_nested_transactions(self):
        world, handle = self.make_world()
        self.assertTrue(self.lib.es_world_define_adjective(world, 7, 12))
        try:
            outer = ctypes.c_int64()
            inner = ctypes.c_int64()
            self.assertTrue(self.lib.es_world_begin(world, ctypes.byref(outer)))
            self.assertTrue(self.lib.es_world_set_adjective(world, handle, 12, True))
            self.assertTrue(self.lib.es_world_begin(world, ctypes.byref(inner)))
            self.assertTrue(self.lib.es_world_set_adjective(world, handle, 12, False))
            self.assertTrue(self.lib.es_world_rollback(world, inner.value))
            self.assertTrue(self.has_adjective(world, handle, 12))
            self.assertTrue(self.lib.es_world_commit(world, outer.value))
            self.assertTrue(self.has_adjective(world, handle, 12))
            self.assertTrue(self.lib.es_world_begin(world, ctypes.byref(outer)))
            self.assertTrue(self.lib.es_world_set_adjective(world, handle, 12, False))
            self.assertTrue(self.lib.es_world_begin(world, ctypes.byref(inner)))
            self.assertTrue(self.lib.es_world_set_adjective(world, handle, 12, True))
            self.assertTrue(self.lib.es_world_commit(world, inner.value))
            self.assertTrue(self.lib.es_world_rollback(world, outer.value))
            self.assertTrue(self.has_adjective(world, handle, 12))
        finally:
            self.lib.es_world_destroy(world)

    def test_adjective_bits_are_snapshot_isolated_and_removed_marks_restore(self):
        world = self.lib.es_world_create()
        self.assertTrue(self.lib.es_world_define_table(world, 88, 1))
        self.assertTrue(self.lib.es_world_define_adjective(world, 88, 3))
        handle = ctypes.c_int64()
        self.assertTrue(self.lib.es_world_create_thing(world, 88, ctypes.byref(handle)))
        snapshot = ctypes.c_void_p()
        try:
            self.assertTrue(self.lib.es_world_set_adjective(world, handle.value, 3, True))
            self.assertTrue(self.lib.es_world_fork(world, ctypes.byref(snapshot)))
            transaction = ctypes.c_int64()
            self.assertTrue(self.lib.es_world_begin(world, ctypes.byref(transaction)))
            self.assertTrue(self.lib.es_world_remove_thing(world, handle.value))
            replacement = ctypes.c_int64()
            self.assertTrue(self.lib.es_world_create_thing(world, 88, ctypes.byref(replacement)))
            self.assertFalse(self.has_adjective(world, replacement.value, 3))
            self.assertTrue(self.lib.es_world_rollback(world, transaction.value))
            self.assertTrue(self.has_adjective(world, handle.value, 3))
            self.assertTrue(self.has_adjective(snapshot, handle.value, 3))
            self.assertFalse(self.lib.es_world_has_adjective(world, replacement.value, 3, ctypes.byref(ctypes.c_bool())))
            self.assertTrue(self.lib.es_world_set_adjective(world, handle.value, 3, False))
            self.assertFalse(self.has_adjective(world, handle.value, 3))
            self.assertTrue(self.has_adjective(snapshot, handle.value, 3))
        finally:
            if snapshot.value:
                self.lib.es_world_destroy(snapshot)
            self.lib.es_world_destroy(world)


if __name__ == "__main__":
    unittest.main()
