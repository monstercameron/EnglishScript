import unittest
import shutil
import subprocess
import tempfile
import os
from dataclasses import replace
from pathlib import Path
from fractions import Fraction

from englishscript.compiler import compile_file, compile_source
from englishscript.native.ir import (
    Block,
    Function,
    IRValidationError,
    Instruction,
    Literal,
    Module,
    Span,
    UnsupportedSemanticsError,
    Value,
    lower_program,
    verify_module,
)
from englishscript.native.build import build_native
from englishscript.native.llvm import emit_llvm


ROOT = Path(__file__).resolve().parents[1]
CLANG = shutil.which("clang") or str(Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "LLVM" / "bin" / "clang.exe")


class NativeIRTests(unittest.TestCase):
    def test_lowers_compiled_scalar_program_and_output(self):
        program = compile_source(
            "Let bonus be 107.\n"
            "Let score be 1.\n"
            "Add bonus to score.\n"
            "Multiply score by 2.\n"
            "Say score.\n"
        )
        module = lower_program(program, source_name="scalar.english")
        instructions = module.functions[0].blocks[0].instructions
        self.assertEqual([ins.opcode for ins in instructions], ["const", "const", "add", "const", "mul", "output"])
        self.assertEqual(instructions[0].operands[0].value, Fraction(107))
        self.assertEqual(instructions[3].operands[0].value, Fraction(2))
        self.assertEqual(instructions[-1].effects, ("io",))
        self.assertEqual(module.functions[0].effects, ("io",))
        self.assertEqual(module.to_dict(), lower_program(program, source_name="scalar.english").to_dict())

    def test_lowers_real_englishscript_fixture(self):
        program = compile_file(ROOT / "examples" / "helloworld.english")
        module = lower_program(program)
        instructions = module.functions[0].blocks[0].instructions
        self.assertEqual([ins.opcode for ins in instructions], ["const", "output"])
        self.assertEqual(instructions[0].result.type, "text")
        self.assertEqual(instructions[0].operands[0].value, "Hello, world!")

    def test_lowers_exact_arithmetic_and_boolean_output(self):
        program = compile_source("Let ratio be 1 / 3.\nSay ratio.\nSay yes.\n")
        module = lower_program(program, source_name="exact.english")
        instructions = module.functions[0].blocks[0].instructions
        self.assertEqual([ins.opcode for ins in instructions], ["const", "const", "div", "output", "const", "output"])
        self.assertEqual(instructions[2].effects, ("may_fail",))
        self.assertEqual(instructions[4].result.type, "yes or no")
        self.assertEqual(module.functions[0].effects, ("io", "may_fail"))

    def test_lowers_usd_literals_add_sub_compare_and_scaling(self):
        program = compile_source(
            "Let subtotal be $1.25 + $2.75.\n"
            "Set subtotal to subtotal - $1.00.\n"
            "If subtotal is more than $2.00:\n"
            "  Say subtotal.\n"
            "Otherwise:\n"
            "  Say $0.\n"
            "Say $1.25 * 2.\n"
            "Say 2 * $1.25.\n"
            "Say $1.25 / 2.\n"
            "Say 10% of $5.\n"
        )
        module = lower_program(program, source_name="money.english")
        instructions = [ins for block in module.functions[0].blocks for ins in block.instructions]
        money_values = [ins.result for ins in instructions if ins.result is not None and ins.result.type == "money"]
        self.assertGreaterEqual(len(money_values), 12)
        self.assertIn("gt", [ins.opcode for ins in instructions] + [block.terminator.opcode for block in module.functions[0].blocks])
        money_binary = [ins for ins in instructions if ins.opcode in {"add", "sub", "mul", "div"} and ins.result and ins.result.type == "money"]
        self.assertEqual([ins.opcode for ins in money_binary], ["add", "sub", "mul", "mul", "div", "mul"])
        for ins in money_binary:
            self.assertIn("money", [operand.type for operand in ins.operands])
        self.assertEqual(money_binary[-2].effects, ("may_fail",))

    def test_rejects_non_usd_currency_and_unsupported_money_shapes(self):
        euro = compile_source("Say €1.25 + €2.00.\n")
        with self.assertRaisesRegex(UnsupportedSemanticsError, "Unsupported constant type 'EUR'"):
            lower_program(euro, source_name="euro.english")
        span = Span("money-product.english", 1, 0, 1)
        left = Value("left", "money")
        right = Value("right", "money")
        result = Value("result", "money")
        block = Block(
            "entry",
            (
                Instruction("const", left, (Literal("money", Fraction(1)),), span),
                Instruction("const", right, (Literal("money", Fraction(2)),), span),
                Instruction("mul", result, (left, right), span),
            ),
            Instruction("return", None, (), span),
        )
        with self.assertRaisesRegex(IRValidationError, "Money mul has an unsupported operand shape"):
            verify_module(Module("money_product", (Function("main", "main", (), "nothing", (block,)),)))

    def test_attaches_only_verified_matching_proof_facts(self):
        program = compile_source(
            "Let count be 3.\n"
            "In every case, count is more than 0.\n"
            "If count is more than 0:\n"
            "  Say count.\n"
            "Otherwise:\n"
            "  Say 0.\n",
            name="verified-fact.english",
        )
        module = lower_program(program)
        branches = [block.terminator for block in module.functions[0].blocks if block.terminator.opcode == "branch"]
        self.assertEqual(len(branches), 1)
        fact, = branches[0].proof_facts
        self.assertEqual(fact["status"], "holds")
        self.assertEqual(fact["scope"], "main")
        self.assertEqual(fact["assumptions"], ())
        self.assertEqual(fact["subjects"], ("count",))
        self.assertEqual(fact["predicate"]["cmp"], "gt")
        self.assertEqual(module.to_dict()["functions"][0]["blocks"][0]["terminator"]["proof_facts"][0]["line"], 2)

    def test_proof_fact_is_not_trusted_after_same_id_definition_mutation(self):
        program = compile_source(
            "Let count be 3.\n"
            "In every case, count is more than 0.\n"
            "If count is more than 0:\n"
            "  Say count.\n"
            "Otherwise:\n"
            "  Say 0.",
            name="mutated-proof.english",
        )
        module = lower_program(program)
        function = module.functions[0]
        branch = next(block.terminator for block in function.blocks if block.terminator.opcode == "branch")
        fact = branch.proof_facts[0]
        value_id = fact["value_ids"]["count"]
        blocks = []
        changed = False
        for block in function.blocks:
            instructions = []
            for instruction in block.instructions:
                if instruction.result is not None and instruction.result.id == value_id:
                    self.assertEqual(instruction.opcode, "const")
                    instruction = replace(instruction, operands=(Literal("number", Fraction(-1)),))
                    changed = True
                instructions.append(instruction)
            blocks.append(replace(block, instructions=tuple(instructions)))
        self.assertTrue(changed)
        mutated = replace(module, functions=(replace(function, blocks=tuple(blocks)),))
        llvm = emit_llvm(mutated)
        self.assertNotIn("llvm.assume", llvm)

    def test_proof_facts_do_not_cross_writes_conditionals_or_loops(self):
        programs = (
            "Let count be 3.\n"
            "In every case, count is more than 0.\n"
            "Set count to count + 1.\n"
            "If count is more than 0:\n  Say count.\nOtherwise:\n  Say 0.\n",
            "Let count be 3.\n"
            "In every case, count is more than 0.\n"
            "If count is more than 2:\n  Say 1.\nOtherwise:\n  Say 0.\n"
            "If count is more than 0:\n  Say count.\nOtherwise:\n  Say 0.\n",
            "Let count be 3.\n"
            "In every case, count is more than 0.\n"
            "Repeat 1 times:\n  Say count.\n"
            "If count is more than 0:\n  Say count.\nOtherwise:\n  Say 0.\n",
            "Let count be 3.\n"
            "In every case, count is more than 0.\n"
            "If count is more than 1:\n  Say count.\nOtherwise:\n  Say 0.\n",
        )
        for index, source in enumerate(programs):
            with self.subTest(index=index):
                program = compile_source(source, name=f"fact-boundary-{index}.english")
                module = lower_program(program)
                branches = [block.terminator for block in module.functions[0].blocks if block.terminator.opcode == "branch"]
                self.assertTrue(branches)
                self.assertFalse(any(term.proof_facts for term in branches))

    @unittest.skipUnless(shutil.which("clang") or Path(CLANG).is_file(), "A local Clang compiler is required")
    def test_money_native_outputs_match_interpreter_in_c11_and_llvm(self):
        program = compile_source(
            "Say $1.25 + $2.75.\n"
            "Say $1.25 - $2.75.\n"
            "Say $1.25 * 3.\n"
            "Say 3 * $1.25.\n"
            "Say $1.25 / 2.\n"
            "Say 10% of $5.\n"
            "If $2.00 is more than $1.00:\n  Say \"larger\".\nOtherwise:\n  Say \"smaller\".\n"
            "Say -$1.25.\n"
            "Say $1 / 3.\n",
            name="money.english",
        )
        expected = []
        program.run(out=expected.append, testing=True)
        module = lower_program(program)
        with tempfile.TemporaryDirectory(prefix="englishscript-native-money-") as temporary:
            for backend in ("c11", "llvm"):
                with self.subTest(backend=backend):
                    executable = Path(temporary) / f"money-{backend}.exe"
                    build_native(module, executable, backend=backend, compiler=CLANG, optimize="O0")
                    actual = subprocess.run([str(executable)], capture_output=True, text=True, check=True)
                    self.assertEqual(actual.stdout.splitlines(), expected)

    def test_lowers_if_else_changed_variable_to_phi(self):
        program = compile_source(
            "Let count be 2.\n"
            "If count is more than 1:\n"
            "  Set count to count + 1.\n"
            "Otherwise:\n"
            "  Set count to 0.\n"
            "Say count.\n"
        )
        module = lower_program(program, source_name="branch.english")
        blocks = module.functions[0].blocks
        self.assertTrue(any(block.terminator.opcode == "branch" for block in blocks))
        phis = [ins for block in blocks for ins in block.instructions if ins.opcode == "phi"]
        self.assertEqual(len(phis), 1)
        self.assertEqual(phis[0].result.type, "number")
        self.assertEqual(len(phis[0].incoming), 2)
        self.assertEqual(blocks[-1].instructions[-1].opcode, "output")
        self.assertEqual(module.to_dict(), lower_program(program, source_name="branch.english").to_dict())

    def test_lowers_repeat_to_loop_cfg_with_carried_phi(self):
        program = compile_source(
            "Let total be 0.\n"
            "Repeat 5 times:\n"
            "  Add 2 to total.\n"
            "Say total.\n"
        )
        module = lower_program(program, source_name="repeat.english")
        blocks = module.functions[0].blocks
        self.assertEqual([block.terminator.opcode for block in blocks], ["jump", "branch", "jump", "return"])
        phis = [ins for block in blocks for ins in block.instructions if ins.opcode == "phi"]
        self.assertEqual(len(phis), 2)
        self.assertEqual({len(phi.incoming) for phi in phis}, {2})
        self.assertTrue(any(value.id == "v0" for _, value in phis[1].incoming))
        self.assertEqual(blocks[-1].instructions[-1].opcode, "output")
        self.assertEqual(module.to_dict(), lower_program(program, source_name="repeat.english").to_dict())

    @unittest.skipUnless(shutil.which("clang") or Path(CLANG).is_file(), "A local Clang compiler is required")
    def test_repeat_native_outputs_match_interpreter_in_c11_and_llvm(self):
        program = compile_source(
            "Let total be 0.\n"
            "Repeat 5 times:\n"
            "  Add 2 to total.\n"
            "Say total.\n",
            name="repeat.english",
        )
        expected = []
        program.run(out=expected.append, testing=True)
        module = lower_program(program)
        with tempfile.TemporaryDirectory(prefix="englishscript-native-ir-") as temporary:
            for backend in ("c11", "llvm"):
                with self.subTest(backend=backend):
                    executable = Path(temporary) / f"repeat-{backend}.exe"
                    build_native(module, executable, backend=backend, compiler=CLANG, optimize="O0")
                    actual = subprocess.run([str(executable)], capture_output=True, text=True, check=True)
                    self.assertEqual(actual.stdout.splitlines(), expected)

    def test_rejects_dynamic_repeat_count(self):
        program = compile_source("Let cycles be 3.\nRepeat cycles times:\n  Say cycles.\n")
        with self.assertRaisesRegex(UnsupportedSemanticsError, "compiled constant"):
            lower_program(program, source_name="dynamic-repeat.english")

    def test_refuses_blank_line_instead_of_dropping_output(self):
        program = compile_source('Say "a".\nSay a blank line.\nSay "b".\n')
        expected = []
        program.run(out=expected.append, testing=True)
        self.assertEqual(expected, ["a", "", "b"])
        with self.assertRaisesRegex(UnsupportedSemanticsError, "unclassified compiler no-op.*:2"):
            lower_program(program, source_name="blank-line.english")

    def test_refuses_generated_examples_and_rules(self):
        examples = compile_source(
            "For 1 generated case with an n (number):\n"
            "  For example, n + 0 is n.\n"
        )
        with self.assertRaisesRegex(UnsupportedSemanticsError, "unclassified compiler no-op.*:1"):
            lower_program(examples, source_name="generated-example.english")
        rules = compile_source(
            "A widget has a value (number).\n"
            "A widget's value is never less than 0.\n"
        )
        with self.assertRaisesRegex(UnsupportedSemanticsError, "unclassified compiler no-op.*:2"):
            lower_program(rules, source_name="rule.english")

    def test_refuses_random_seed_effect(self):
        program = compile_source("Use the random library.\nSeed randomness with 42.\n")
        with self.assertRaisesRegex(UnsupportedSemanticsError, "unclassified compiler no-op"):
            lower_program(program, source_name="seed.english")
        program.steps = program.steps[1:]
        with self.assertRaisesRegex(UnsupportedSemanticsError, "Random seed mutation.*:2"):
            lower_program(program, source_name="seed.english")

    def test_rejects_interpolated_output_without_guessing(self):
        program = compile_file(ROOT / "examples" / "hello.english")
        with self.assertRaisesRegex(UnsupportedSemanticsError, "Unsupported compiled expression SStrConcat"):
            lower_program(program)

    def test_reports_unsupported_effectful_control_flow(self):
        program = compile_file(ROOT / "examples" / "fizzbuzz.english")
        with self.assertRaises(UnsupportedSemanticsError):
            lower_program(program)

    def test_validates_phi_inputs_and_dominance(self):
        span = Span("test.english", 1, 0, 1)
        cond = Value("v0", "yes or no")
        left_value = Value("v1", "number")
        right_value = Value("v2", "number")
        merged = Value("v3", "number")
        entry = Block(
            "b0",
            (Instruction("const", cond, (Literal("yes or no", True),), span),),
            Instruction("branch", None,
                        (cond, Literal("block", "b1"), Literal("block", "b2")), span),
        )
        left = Block("b1", (Instruction("const", left_value, (Literal("number", Fraction(2)),), span),),
                     Instruction("jump", None, (Literal("block", "b3"),), span))
        right = Block("b2", (Instruction("const", right_value, (Literal("number", Fraction(3)),), span),),
                      Instruction("jump", None, (Literal("block", "b3"),), span))
        merge = Block("b3", (Instruction("phi", merged, (), span,
                                          incoming=(("b1", left_value), ("b2", right_value))),),
                      Instruction("return", None, (), span))
        module = Module("phi", (Function("main", "main", (), "nothing",
                                          (entry, left, right, merge), span=span),))
        self.assertIsNone(verify_module(module))
        invalid_phi = Block("b3", (Instruction("phi", merged, (), span,
                                                incoming=(("b1", left_value),)),),
                            Instruction("return", None, (), span))
        with self.assertRaisesRegex(IRValidationError, "one input from each predecessor"):
            verify_module(Module("bad_phi", (Function("main", "main", (), "nothing",
                                                       (entry, left, right, invalid_phi), span=span),)))

    def test_rejects_non_dominating_ssa_use(self):
        span = Span("test.english", 1, 0, 1)
        cond = Value("v0", "yes or no")
        branch_value = Value("v1", "number")
        entry = Block("b0", (Instruction("const", cond, (Literal("yes or no", True),), span),),
                      Instruction("branch", None,
                                  (cond, Literal("block", "b1"), Literal("block", "b2")), span))
        left = Block("b1", (Instruction("const", branch_value, (Literal("number", Fraction(1)),), span),),
                     Instruction("jump", None, (Literal("block", "b3"),), span))
        right = Block("b2", (), Instruction("jump", None, (Literal("block", "b3"),), span))
        merge = Block("b3", (Instruction("output", None, (branch_value,), span, ("io",)),),
                      Instruction("return", None, (), span))
        fn = Function("main", "main", (), "nothing", (entry, left, right, merge), ("io",), span)
        with self.assertRaisesRegex(IRValidationError, "does not dominate"):
            verify_module(Module("bad_dominance", (fn,)))

    def test_rejects_type_mismatch_and_bad_targets(self):
        span = Span("test.english", 1, 0, 1)
        wrong_add = Instruction("add", Value("v0", "yes or no"),
                                (Value("v1", "number"), Value("v2", "number")), span)
        block = Block("b0", (wrong_add,), Instruction("return", None, (), span))
        with self.assertRaisesRegex(IRValidationError, "requires two number operands"):
            verify_module(Module("bad_type", (Function("main", "main", (), "nothing", (block,)),)))
        jump = Block("b0", (), Instruction("jump", None, (Literal("block", "missing"),), span))
        with self.assertRaises(IRValidationError):
            verify_module(Module("bad_target", (Function("main", "main", (), "nothing", (jump,)),)))


if __name__ == "__main__":
    unittest.main()
