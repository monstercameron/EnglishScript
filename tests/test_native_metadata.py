from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from englishscript.compiler import compile_source
from englishscript.native.build import build_native
from englishscript.native.ir import Literal, lower_program
from englishscript.native.llvm import emit_llvm


CLANG = Path(shutil.which("clang") or r"C:\Program Files\LLVM\bin\clang.exe")


def branch_with_facts(module, facts):
    function = module.functions[0]
    blocks = list(function.blocks)
    for index, block in enumerate(blocks):
        if block.terminator.opcode == "branch":
            blocks[index] = replace(block, terminator=replace(block.terminator, proof_facts=tuple(facts)))
            break
    else:
        raise AssertionError("module has no branch")
    return replace(module, functions=(replace(function, blocks=tuple(blocks)),))


class NativeMetadataTests(unittest.TestCase):
    def setUp(self):
        if not CLANG.is_file() and not shutil.which("clang"):
            self.skipTest(f"Clang is unavailable at {CLANG}")

    def test_verified_promise_attaches_scoped_assume_and_preserves_output(self):
        source = (
            "Let count be 3.\n"
            "In every case, count is more than 0.\n"
            "If count is more than 0:\n"
            "  Say count.\n"
            "Otherwise:\n"
            "  Say 0."
        )
        program = compile_source(source, name="verified-branch.english")
        self.assertTrue(any(result.status == "holds" and result.line.number == 2 for result in program.compiler.proof_results))
        expected: list[str] = []
        program.run(out=expected.append, testing=True)
        module = lower_program(program)
        llvm = emit_llvm(module)
        self.assertIn("call void @llvm.assume(i1 noundef", llvm)
        self.assertIn("!es.proof !0", llvm)
        self.assertIn("\\22line\\22:2", llvm)

        with tempfile.TemporaryDirectory(prefix="englishscript-native-proof-") as temporary:
            executable = Path(temporary) / "verified-branch.exe"
            build_native(module, executable, backend="llvm", compiler=CLANG, optimize="O0")
            actual = subprocess.run([str(executable)], capture_output=True, text=True, check=True)
        self.assertEqual(actual.stdout.splitlines(), expected)

    def test_mutation_after_proof_omits_stale_assume(self):
        source = (
            "Let count be 3.\n"
            "In every case, count is more than 0.\n"
            "Set count to -1.\n"
            "If count is more than 0:\n"
            "  Say count.\n"
            "Otherwise:\n"
            "  Say 0."
        )
        program = compile_source(source, name="stale-branch.english")
        module = lower_program(program)
        llvm = emit_llvm(module)
        self.assertNotIn("llvm.assume", llvm)
        expected: list[str] = []
        program.run(out=expected.append, testing=True)
        with tempfile.TemporaryDirectory(prefix="englishscript-native-stale-proof-") as temporary:
            executable = Path(temporary) / "stale-branch.exe"
            build_native(module, executable, backend="llvm", compiler=CLANG, optimize="O0")
            actual = subprocess.run([str(executable)], capture_output=True, text=True, check=True)
        self.assertEqual(actual.stdout.splitlines(), expected)

    def test_unknown_or_mismatched_fact_is_omitted(self):
        source = (
            "Let count be 3.\n"
            "In every case, count is more than 0.\n"
            "If count is more than 0:\n"
            "  Say count.\n"
            "Otherwise:\n"
            "  Say 0."
        )
        module = lower_program(compile_source(source, name="invalid-proof.english"))
        branch = next(block.terminator for block in module.functions[0].blocks if block.terminator.opcode == "branch")
        fact = dict(branch.proof_facts[0])
        with self.subTest(case="unknown status"):
            self.assertNotIn("llvm.assume", emit_llvm(branch_with_facts(module, ({**fact, "status": "unknown"},))))
        with self.subTest(case="mismatched predicate"):
            predicate = {**fact["predicate"], "cmp": "lt"}
            self.assertNotIn("llvm.assume", emit_llvm(branch_with_facts(module, ({**fact, "predicate": predicate},))))
        with self.subTest(case="nonempty assumptions"):
            self.assertNotIn("llvm.assume", emit_llvm(branch_with_facts(module, ({**fact, "assumptions": ("unproved",)},))))

    def test_mutated_ssa_definition_invalidates_fingerprint(self):
        source = (
            "Let count be 3.\n"
            "In every case, count is more than 0.\n"
            "If count is more than 0:\n"
            "  Say count.\n"
            "Otherwise:\n"
            "  Say 0."
        )
        module = lower_program(compile_source(source, name="mutated-definition.english"))
        function = module.functions[0]
        branch = next(block.terminator for block in function.blocks if block.terminator.opcode == "branch")
        subject_id = branch.proof_facts[0]["value_ids"]["count"]
        blocks = []
        for block in function.blocks:
            instructions = tuple(
                replace(instruction, operands=(Literal("number", -1),))
                if instruction.result is not None and instruction.result.id == subject_id and instruction.opcode == "const"
                else instruction
                for instruction in block.instructions
            )
            blocks.append(replace(block, instructions=instructions))
        changed = replace(module, functions=(replace(function, blocks=tuple(blocks)),))
        self.assertNotIn("llvm.assume", emit_llvm(changed))


if __name__ == "__main__":
    unittest.main()
