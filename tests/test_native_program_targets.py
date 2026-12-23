from __future__ import annotations

import importlib.util
import platform
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_file, compile_source
from englishscript.native.c_program import build_c_program

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES_DIR = ROOT / "examples"
TARGETS = (
    ("aarch64-linux-musl", "ELF", "aarch64", True),
    ("aarch64-linux-gnu", "ELF", "aarch64", False),
    ("x86_64-linux-musl", "ELF", "x86_64", True),
    ("aarch64-windows-gnu", "PE", "aarch64", None),
    ("x86_64-windows-gnu", "PE", "x86_64", None),
)
HOST_IS_LINUX_AARCH64 = sys.platform.startswith("linux") and platform.machine().lower() in {"aarch64", "arm64"}
ZIG_AVAILABLE = importlib.util.find_spec("ziglang") is not None

ACCEPTED_EXAMPLES = (
    "collatz.english",
    "dragons.english",
    "euclid.english",
    "fizzbuzz.english",
    "hanoi.english",
    "hello.english",
    "helloworld.english",
    "life.english",
    "primes.english",
    "triangle.english",
)

CUSTOM_PROGRAMS = {
    "things_and_rules": (
        "A crate has a weight (number).\n"
        "A crate can be sealed.\n"
        "A crate is heavy when its weight is at least 10.\n"
        "A crate's weight is never less than 0.\n"
        "There is a crate called Alpha whose weight is 5.\n"
        "There is a sealed crate called Beta whose weight is 12.\n"
        'Say "{Alpha} ({Alpha\'s weight}) heavy={whether Alpha is heavy} sealed={whether Alpha is sealed}".\n'
        "Set Alpha's weight to 15.\n"
        "Now Alpha is sealed.\n"
        'Say "{Alpha} now ({Alpha\'s weight}) heavy={whether Alpha is heavy} sealed={whether Alpha is sealed}".\n'
        "Remove Beta.\n"
        'Say "Crates left: {the number of crates}".\n'
    ),
    "try_and_undo": (
        "A vault has a balance (number).\n"
        "A vault's balance is never less than 0.\n"
        "There is a vault called Main whose balance is 100.\n"
        'Let note be "start".\n'
        "Try:\n"
        "  Set Main's balance to 40.\n"
        '  Set note to "changed".\n'
        "  Set Main's balance to -5.\n"
        "If that fails:\n"
        '  Say "Caught a failure.".\n'
        'Say "Balance: {Main\'s balance}, note: {note}".\n'
        'Let log be a list of "start".\n'
        "Try:\n"
        '  Add "inside" to log.\n'
        '  Fail because "boom".\n'
        "If that fails:\n"
        '  Add "caught" to log.\n'
        "Either way:\n"
        '  Add "always" to log.\n'
        'Say log joined with ", ".\n'
    ),
    "lists_sets_maps": (
        "Let nums be a list of 3, 1, 4, 1, 5 and 9.\n"
        'Say "Count: {the number of items in nums}".\n'
        'Say "Sum: {the total of nums}".\n'
        'Say "Min: {the smallest of nums}".\n'
        'Say "Max: {the largest of nums}".\n'
        'Say "Avg: {the average of nums}".\n'
        "Add 2 to nums.\n"
        "Set item 2 of nums to 7.\n"
        "Remove item 1 from nums.\n"
        'Say nums joined with ", ".\n'
        'Let tags be a set of "red", "blue" and "red".\n'
        'Add "green" to tags.\n'
        'Remove "blue" from tags.\n'
        'Say "Tags count: {the number of items in tags}".\n'
        'Let has_red be whether "red" is in tags.\n'
        'Say "Has red: {has_red}".\n'
        "Let scores be an empty map from text to number.\n"
        'Set the entry for "Ada" in scores to 10.\n'
        'Set the entry for "Bob" in scores to 7.\n'
        'Let ada be the entry for "Ada" in scores or else 0.\n'
        'Let eve be the entry for "Eve" in scores or else 0.\n'
        'Say "Ada: {ada}, Missing: {eve}".\n'
        'Remove the entry for "Bob" from scores.\n'
        'Say "Map count: {the number of entries in scores}".\n'
    ),
    "records": (
        "A point is a record with an x (number) and a y (number).\n"
        "Let origin be a point whose x is 0 and whose y is 0.\n"
        "Let moved be a copy of origin whose x is 3 and whose y is 4.\n"
        'Say "Origin: {origin\'s x}, {origin\'s y}".\n'
        'Say "Moved: {moved\'s x}, {moved\'s y}".\n'
        'Say "Same: {whether origin is moved}".\n'
    ),
    "text_ops": (
        'Let greeting be "  Bonjour, café et résumé  ".\n'
        "Let clean be greeting trimmed.\n"
        'Say "Clean: [{clean}]".\n'
        'Say "Length: {the length of clean}".\n'
        'Say "Words: {the number of words in clean}".\n'
        'Let starts be whether clean starts with "Bonjour".\n'
        'Let ends be whether clean ends with "résumé".\n'
        'Let has_cafe be whether clean contains "café".\n'
        'Say "Starts: {starts}, Ends: {ends}, Contains: {has_cafe}".\n'
        'Say "First 7: [{the first 7 letters of clean}]".\n'
        'Say "Last 6: [{the last 6 letters of clean}]".\n'
    ),
    "problem_divide_by_zero": (
        "Let x be 10.\n"
        "Let y be 0.\n"
        "Say x / y.\n"
    ),
    "problem_exit_status": (
        'Say "leaving now".\n'
        'Say "on stderr" to the error stream.\n'
        "End the program with status 7.\n"
    ),
    "big_numbers": (
        "Let big be 1000000000.\n"
        "Let huge be big * big.\n"
        "Let huger be huge * big.\n"
        'Say "huge: {huge}".\n'
        'Say "huger: {huger}".\n'
        "Let third be 1 / 3.\n"
        "Let sixth be 1 / 6.\n"
        'Say "sum: {third + sixth}".\n'
        'Say "check: {whether third * 3 is 1}".\n'
    ),
}


def inspect_binary(path: Path) -> tuple[str, str, bool | None]:
    data = path.read_bytes()
    if data[:4] == b"\x7fELF":
        machine = struct.unpack_from("<H", data, 18)[0]
        arch = {0x3E: "x86_64", 0xB7: "aarch64"}.get(machine, f"0x{machine:x}")
        e_phoff = struct.unpack_from("<Q", data, 32)[0]
        e_phentsize, e_phnum = struct.unpack_from("<HH", data, 54)
        has_interp = any(
            struct.unpack_from("<I", data, e_phoff + index * e_phentsize)[0] == 3
            for index in range(e_phnum)
        )
        return "ELF", arch, not has_interp
    if data[:2] == b"MZ":
        pe_offset = struct.unpack_from("<I", data, 0x3C)[0]
        if data[pe_offset:pe_offset + 4] == b"PE\x00\x00":
            machine = struct.unpack_from("<H", data, pe_offset + 4)[0]
            arch = {0x8664: "x86_64", 0xAA64: "aarch64"}.get(machine, f"0x{machine:x}")
            return "PE", arch, None
    return "unknown", "unknown", None


@unittest.skipUnless(ZIG_AVAILABLE, "The ziglang Python package is required for cross-target native builds")
class NativeProgramTargetTests(unittest.TestCase):
    def run_and_compare(self, source_path: Path, binary_path: Path) -> None:
        expected = subprocess.run(
            [sys.executable, "-m", "englishscript", str(source_path)],
            capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30, check=False,
        )
        actual = subprocess.run(
            [str(binary_path)],
            capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30, check=False,
        )
        self.assertEqual(actual.returncode, expected.returncode)
        self.assertEqual(actual.stdout, expected.stdout)
        self.assertEqual(actual.stderr, expected.stderr)

    def test_cross_target_builds_match_format_and_interpreter(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            sources: list[tuple[str, Path]] = [(Path(name).stem, EXAMPLES_DIR / name) for name in ACCEPTED_EXAMPLES]
            for name, body in CUSTOM_PROGRAMS.items():
                path = root / f"{name}.english"
                path.write_text(body, encoding="utf-8")
                sources.append((name, path))
            self.assertGreaterEqual(len(sources), 15)

            for target, expected_format, expected_arch, expected_static in TARGETS:
                target_dir = root / target
                extension = ".exe" if "windows" in target else ""
                for name, source_path in sources:
                    with self.subTest(target=target, program=name):
                        program = compile_file(source_path)
                        output = target_dir / f"{name}{extension}"
                        build_c_program(
                            program,
                            output,
                            source_name=str(source_path),
                            compiler="python -m ziglang cc",
                            target=target,
                        )
                        self.assertTrue(output.is_file())
                        self.assertGreater(output.stat().st_size, 0)
                        fmt, arch, is_static = inspect_binary(output)
                        self.assertEqual(fmt, expected_format)
                        self.assertEqual(arch, expected_arch)
                        self.assertEqual(is_static, expected_static)
                        if HOST_IS_LINUX_AARCH64 and target in {"aarch64-linux-musl", "aarch64-linux-gnu"}:
                            self.run_and_compare(source_path, output)

    def test_chapters_and_books_match_interpreter(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            book = root / "ledger"
            book.mkdir()
            (book / "rates.english").write_text(
                "This chapter shares only base rate.\nLet the base rate be 15.\n",
                encoding="utf-8",
            )
            (book / "labels.english").write_text(
                'This chapter shares only greeting.\nLet the greeting be "Almanac ready".\n',
                encoding="utf-8",
            )
            main_path = root / "main.english"
            main_path.write_text(
                'Use the rates and labels chapters of the ledger book.\n'
                'Say "{the greeting}: {the base rate * 2}".\n',
                encoding="utf-8",
            )
            output = root / "chapters_bin"
            build_c_program(
                compile_file(main_path),
                output,
                source_name=str(main_path),
                compiler="python -m ziglang cc",
                target="aarch64-linux-musl" if HOST_IS_LINUX_AARCH64 else None,
            )
            if HOST_IS_LINUX_AARCH64:
                self.run_and_compare(main_path, output)

    def test_paths_with_spaces_accents_and_existing_output(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary) / "café résumé"
            folder.mkdir()
            source = folder / "mon programme.english"
            source.write_text('Say "Héllo from café résumé.".\n', encoding="utf-8")
            output = folder / "sortie exécutable"
            output.write_bytes(b"old content")
            emitted = folder / "source générée.c"
            build_c_program(
                compile_file(source),
                output,
                source_name=str(source),
                compiler="python -m ziglang cc",
                target="aarch64-linux-musl" if HOST_IS_LINUX_AARCH64 else None,
                source_output=emitted,
            )
            self.assertTrue(emitted.is_file())
            if HOST_IS_LINUX_AARCH64:
                self.run_and_compare(source, output)

            failing = folder / "problème d'exécution.english"
            failing.write_text("Let x be 1 / 0.\n", encoding="utf-8")
            failing_out = folder / "échec exécutable"
            build_c_program(
                compile_file(failing),
                failing_out,
                source_name=str(failing),
                compiler="python -m ziglang cc",
                target="aarch64-linux-musl" if HOST_IS_LINUX_AARCH64 else None,
            )
            if HOST_IS_LINUX_AARCH64:
                self.run_and_compare(failing, failing_out)

    def test_compile_source_does_not_require_disk_file(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "from_text"
            program = compile_source('Say "hello".\n', name="inline.english")
            build_c_program(
                program,
                output,
                source_name="inline.english",
                compiler="python -m ziglang cc",
                target="aarch64-linux-musl" if HOST_IS_LINUX_AARCH64 else None,
            )
            self.assertTrue(output.is_file())
            if HOST_IS_LINUX_AARCH64:
                result = subprocess.run([str(output)], capture_output=True, text=True, check=True)
                self.assertEqual(result.stdout, "hello\n")


if __name__ == "__main__":
    unittest.main()
