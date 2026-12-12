from __future__ import annotations

import unittest

from englishscript.compiler import compile_source
from englishscript.native.ir import lower_program
from englishscript.native.llvm import emit_llvm


class NativeBoundedArithmeticTests(unittest.TestCase):
    def llvm(self, source):
        return emit_llvm(lower_program(compile_source(source, name="bounded-arithmetic.english"), fold_constants=True))

    def test_bounded_whole_add_and_subtract_fold_within_signed_i64(self):
        source = (
            "Let count be 2.\n"
            "Let increased be count + 3.\n"
            "Let decreased be increased - 4.\n"
            "Say decreased."
        )
        llvm = self.llvm(source)

        self.assertIn("i64 5, i64 1", llvm)
        self.assertIn("i64 1, i64 1", llvm)
        self.assertNotIn("call i1 @es_rat_add", llvm)
        self.assertNotIn("call i1 @es_rat_subtract", llvm)
        self.assertNotRegex(llvm, r"\b(?:nsw|nuw)\b")

    def test_overflowing_or_nonwhole_operands_keep_exact_checked_runtime_path(self):
        largest = (1 << 63) - 1
        overflow = self.llvm(f"Say {largest} + 1.")
        underflow = self.llvm("Let smallest be -9223372036854775807 - 1.\nSay smallest - 1.")
        fractional = self.llvm("Let amount be 2.5.\nSay amount + 1.")

        self.assertIn("call i1 @es_rat_add(ptr", overflow)
        self.assertIn("call i1 @es_rat_subtract(ptr", underflow)
        self.assertIn("call i1 @es_rat_add(ptr", fractional)
        for llvm in (overflow, underflow, fractional):
            self.assertNotRegex(llvm, r"\b(?:nsw|nuw)\b")


if __name__ == "__main__":
    unittest.main()
