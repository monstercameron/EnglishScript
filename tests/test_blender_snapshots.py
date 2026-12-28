import unittest

from englishscript import EnglishError, compile_source


def run_output(source):
    out = []
    compile_source(source).run(out=out.append)
    return out


class BlenderSnapshotTests(unittest.TestCase):
    def test_snapshot_with_builtin_libraries(self):
        for lib in ("random", "calculus", "tensors", "system"):
            source = f'''EnglishScript 1.41.
Use the {lib} library.
Let x be 1.
Let snap be a snapshot of the world.
Set x to 9.
Restore the world to snap.
Say x.
'''
            self.assertEqual(run_output(source), ["1"], lib)

    def test_restore_invalidates_nonempty_list_narrowing(self):
        source = '''EnglishScript 1.41.
Let xs be an empty list of numbers.
Let snap be a snapshot of the world.
Add 42 to xs.
Restore the world to snap.
Say (the first of xs) + 1.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        self.assertIn("may be nothing", ctx.exception.message)

    def test_restore_invalidates_optional_narrowing(self):
        source = '''EnglishScript 1.41.
Let x (number, if any) be nothing.
Let snap be a snapshot of the world.
Set x to 10.
Restore the world to snap.
Say x + 1.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        self.assertIn("may be nothing", ctx.exception.message)

    def test_restore_invalidates_tagged_union_narrowing(self):
        source = '''EnglishScript 1.41.
A boxstate is one of:
  empty.
  full with a count (number).
Let st (boxstate) be empty.
Let snap be a snapshot of the world.
Set st to full whose count is 7.
If st is full:
  Restore the world to snap.
  Say st's count + 1.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        self.assertIn("narrow which variant", ctx.exception.message)

    def test_apply_and_reverse_patch_invalidate_narrowing(self):
        apply_src = '''EnglishScript 1.41.
Let x (number, if any) be nothing.
Let s0 be a snapshot of the world.
Set x to 10.
Let s1 be a snapshot of the world.
Let p be the differences from s1 to s0.
Apply p to the world.
Say x + 1.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(apply_src)
        self.assertIn("may be nothing", ctx.exception.message)

        reverse_src = '''EnglishScript 1.41.
Let x (number, if any) be nothing.
Let s0 be a snapshot of the world.
Set x to 10.
Let p be the differences from s0 to the world.
Reverse p on the world.
Say x + 1.
'''
        with self.assertRaises(EnglishError) as ctx:
            compile_source(reverse_src)
        self.assertIn("may be nothing", ctx.exception.message)

    def test_restore_cannot_get_past_a_monotonic_rule(self):
        source = '''Use structured English.
An order has a total (money).
An order's total may never decrease.
There is an order called First whose total is $20.
Let s1 be a snapshot of the world.
Set First's total to $50.
Try:
  Restore the world to s1.
If that fails:
  Say "refused".
Say First's total.
Set First's total to $30.
'''
        out = []
        with self.assertRaisesRegex(EnglishError, "may never decrease"):
            compile_source(source).run(out=out.append)
        self.assertEqual(out, ["refused", "$50"])


if __name__ == "__main__":
    unittest.main()
