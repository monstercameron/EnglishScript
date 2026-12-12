from dataclasses import dataclass
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source, prove_source
from englishscript.compiler import Compiler, Program, read_source
from englishscript.lexer import EnglishError


ROOT = Path(__file__).resolve().parents[1]
LEAN_SOURCE = ROOT / "lean" / "Core.lean"


class UnsupportedFragment(ValueError):
    pass


@dataclass(frozen=True)
class DifferentialCase:
    name: str
    commands: tuple
    count: int
    total: int
    should_hold: bool


def make_case(initial, threshold, early_failure=False):
    for value in (initial, threshold):
        if type(value) is not int:
            raise UnsupportedFragment("the model accepts integer values only")
        if value not in range(5):
            raise UnsupportedFragment("generated values must be between 0 and 4")
    if early_failure:
        commands = (
            ("let", "count", 2),
            ("let", "total", 4),
            ("promise", "count", 3),
            ("set", "count", 3),
            ("promise", "count", 3),
            ("add", "total", ("variable", "count")),
            ("say", "count"),
            ("say", "total"),
        )
        return DifferentialCase("early_failure_then_repair", commands, 3, 7, False)
    takes_then = initial < threshold
    count = initial + 1 if takes_then else initial - 1
    total = threshold + (2 if takes_then else 1) + count
    should_hold = (initial + threshold) % 2 == 0
    promised_count = count if should_hold else count + 1
    commands = (
        ("let", "count", initial),
        ("let", "total", threshold),
        ("promise", "count", initial),
        ("if_less", "count", threshold,
         (("add", "count", 1), ("add", "total", 2)),
         (("subtract", "count", 1), ("add", "total", 1))),
        ("add", "total", ("variable", "count")),
        ("promise", "count", promised_count),
        ("promise", "total", total),
        ("say", "count"),
        ("say", "total"),
    )
    return DifferentialCase(f"generated_{initial}_{threshold}", commands, count, total,
                            should_hold)


def source_for(commands):
    lines = ["Use structured English."]

    def emit(command_list, indent):
        for command in command_list:
            kind = command[0]
            pad = " " * indent
            if kind in ("let", "set"):
                _, name, value = command
                lines.append(f"{pad}Let {name} be {value}." if kind == "let" else f"{pad}Set the {name} to {value}.")
            elif kind == "add":
                _, name, value = command
                operand = value[1] if isinstance(value, tuple) else value
                lines.append(f"{pad}Add {operand} to {name}.")
            elif kind == "subtract":
                _, name, value = command
                lines.append(f"{pad}Subtract {value} from {name}.")
            elif kind == "promise":
                _, name, value = command
                lines.append(f"{pad}In every case, {name} is {value}.")
            elif kind == "if_less":
                _, name, threshold, yes, no = command
                lines.append(f"{pad}If {name} is less than {threshold}:")
                emit(yes, indent + 2)
                lines.append(f"{pad}Otherwise:")
                emit(no, indent + 2)
            elif kind == "say":
                lines.append(f"{pad}Say {command[1]}.")
            else:
                raise UnsupportedFragment(f"unsupported command {kind}")

    emit(commands, 0)
    return "\n".join(lines) + "\n"


def lean_expression(value):
    if type(value) is int:
        return f"(.integer ({value} : Int))"
    if not isinstance(value, tuple):
        raise UnsupportedFragment("the Lean model accepts integer literals and arithmetic expressions")
    if value[0] == "variable" and len(value) == 2:
        return f'(.variable "{value[1]}")'
    constructors = {"add": ".add", "subtract": ".subtract", "multiply": ".multiply"}
    if value[0] in constructors and len(value) == 3:
        return f"({constructors[value[0]]} {lean_expression(value[1])} {lean_expression(value[2])})"
    raise UnsupportedFragment("the arithmetic operation is outside the Lean model")


def lean_command(command):
    kind = command[0]
    if kind in ("let", "set"):
        _, name, value = command
        return f'(.assign "{name}" {lean_expression(value)})'
    if kind == "add":
        _, name, value = command
        return f'(.assign "{name}" (.add (.variable "{name}") {lean_expression(value)}))'
    if kind == "subtract":
        _, name, value = command
        return f'(.assign "{name}" (.subtract (.variable "{name}") {lean_expression(value)}))'
    if kind == "promise":
        _, name, value = command
        return f'(.promise (.equal (.variable "{name}") {lean_expression(value)}))'
    if kind == "if_less":
        _, name, threshold, yes, no = command
        return (f'(.conditional (.less (.variable "{name}") {lean_expression(threshold)}) '
                f'{lean_commands(yes)} {lean_commands(no)})')
    if kind == "say":
        return ".skip"
    raise UnsupportedFragment(f"unsupported command {kind}")


def lean_commands(commands):
    result = ".skip"
    for command in reversed(commands):
        result = f"(.sequence {lean_command(command)} {result})"
    return result


def model_source(cases):
    entries = ",\n".join(
        f'    ("{case.name}", {lean_commands(case.commands)})' for case in cases
    )
    return f'''{LEAN_SOURCE.read_text(encoding="utf-8")}

open EnglishScriptCore

def main : IO Unit := do
  let cases : List (String × Command) := [
{entries}
  ]
  for (name, command) in cases do
    let result := execute command State.empty
    IO.println s!"{{name}}|{{result.state "count"}}|{{result.state "total"}}|{{verify command State.empty}}"
'''


def compile_runtime_program_without_promise_gate(source):
    compiler = Compiler()
    lines = read_source(compiler.prepare_source(source, compiler.main), unit=compiler.main,
                        source_map=compiler.main.source_map)
    steps = compiler.program(lines)
    compiler.check_conflicts()
    compiler.main.source = source
    return Program(steps, compiler.notes, compiler)


class LeanCoreTests(unittest.TestCase):
    def test_python_runtime_and_prover_without_lean(self):
        cases = [make_case(initial, threshold)
                 for initial in range(5) for threshold in range(5)]
        cases.append(make_case(2, 4, early_failure=True))
        for case in cases:
            with self.subTest(name=case.name):
                source = source_for(case.commands)
                results, _, _ = prove_source(source)
                if case.should_hold:
                    self.assertTrue(results)
                    self.assertTrue(all(result.status == "holds" for result in results))
                    output = []
                    compile_source(source).run(out=output.append)
                    self.assertEqual(output, [str(case.count), str(case.total)])
                else:
                    self.assertTrue(results)
                    self.assertTrue(any(result.status == "fails" for result in results))
                    compile_output = []
                    with self.assertRaises(EnglishError):
                        compile_source(source).run(out=compile_output.append)
                    self.assertEqual(compile_output, [])
                    runtime_output = []
                    compile_runtime_program_without_promise_gate(source).run(out=runtime_output.append)
                    self.assertEqual(runtime_output, [str(case.count), str(case.total)])

    def test_generated_fragment_matches_lean_kernel(self):
        lean = shutil.which("lean")
        if lean is None:
            self.skipTest("Lean 4 is not installed")
        cases = [make_case(initial, threshold)
                 for initial in range(5) for threshold in range(5)]
        cases.append(make_case(2, 4, early_failure=True))
        with tempfile.TemporaryDirectory() as folder:
            harness = Path(folder) / "Differential.lean"
            harness.write_text(model_source(cases), encoding="utf-8")
            completed = subprocess.run(
                [lean, "--run", str(harness)], cwd=ROOT, check=True,
                capture_output=True, text=True,
            )
        lean_rows = {}
        for line in completed.stdout.splitlines():
            name, count, total, verified = line.split("|")
            lean_rows[name] = (count, total, verified == "true")
        self.assertEqual(set(lean_rows), {case.name for case in cases})
        for case in cases:
            with self.subTest(name=case.name):
                self.assertEqual(lean_rows[case.name],
                                 (str(case.count), str(case.total), case.should_hold))

    def test_unsupported_inputs_fail_closed(self):
        with self.assertRaises(UnsupportedFragment):
            make_case(2.5, 3)
        with self.assertRaises(UnsupportedFragment):
            make_case(5, 3)
        self.assertEqual(lean_expression(("multiply", 2, 3)),
                         "(.multiply (.integer (2 : Int)) (.integer (3 : Int)))")
        with self.assertRaises(UnsupportedFragment):
            lean_command(("divide", "count", 2))


if __name__ == "__main__":
    unittest.main()
