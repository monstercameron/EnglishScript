import os
import importlib.util
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from englishscript import compile_source
from englishscript.native.build import NativeBuildError, build_native
from englishscript.native.build import _find_compiler
from englishscript.native.c11 import C11EmissionError, emit_c11
from englishscript.native.ir import UnsupportedSemanticsError, lower_program


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CLANG = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "LLVM" / "bin" / "clang.exe"
CLANG = shutil.which("clang") or (str(DEFAULT_CLANG) if DEFAULT_CLANG.is_file() else None)
ZIG_AVAILABLE = bool(shutil.which("zig") or importlib.util.find_spec("ziglang"))


def module_for(source):
    return lower_program(compile_source(source, name="native-check.english"))


class NativeC11(unittest.TestCase):
    def build_and_run(self, source, backend="c11"):
        module = module_for(source)
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "program.exe"
            build_native(module, output, backend=backend, compiler=CLANG)
            self.assertTrue(output.is_file())
            result = subprocess.run([str(output)], capture_output=True, text=True, check=False)
            return result

    @unittest.skipUnless(CLANG, "A local Clang compiler is required for native integration checks")
    def test_c11_binary_matches_scalar_output(self):
        result = self.build_and_run('Say 2 + 3 * 4.\nSay 1 / 8.\nSay "hello".\nSay yes.')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "14\n0.125\nhello\nyes\n")

    @unittest.skipUnless(CLANG, "A local Clang compiler is required for native integration checks")
    def test_c11_binary_reports_exact_arithmetic_failure(self):
        result = self.build_and_run("Say 8 divided by 0.")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")

    @unittest.skipUnless(CLANG, "A local Clang compiler is required for native integration checks")
    def test_counted_loop_swap_merges_all_phi_values_together(self):
        source = (
            "Let first be 1.\n"
            "Let second be 2.\n"
            "Repeat 3 times:\n"
            "  Let temporary be first.\n"
            "  Set first to second.\n"
            "  Set second to temporary.\n"
            "Say first.\n"
            "Say second."
        )
        expected = []
        compile_source(source).run(out=expected.append)
        module = module_for(source)
        for backend in ("c11", "llvm"):
            with self.subTest(backend=backend), tempfile.TemporaryDirectory() as folder:
                output = Path(folder) / "swap.exe"
                build_native(module, output, backend=backend, compiler=CLANG)
                result = subprocess.run([str(output)], capture_output=True, text=True, check=False)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.splitlines(), expected)

    @unittest.skipUnless(CLANG, "A local Clang compiler is required for native integration checks")
    def test_loop_releases_values_that_are_overwritten(self):
        source = "Let total be 0.\nRepeat 100000 times:\n  Set total to total + 1.\nSay total."
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "loop.exe"
            build_native(module_for(source), output, compiler=CLANG, optimize="O2")
            result = subprocess.run([str(output)], capture_output=True, text=True, check=False, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "100,000\n")

    @unittest.skipUnless(CLANG, "A local Clang compiler is required for native integration checks")
    def test_c11_binary_reports_a_failed_stdout_flush(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "io.exe"
            build_native(module_for('Say "buffered".'), output, compiler=CLANG)
            process = subprocess.Popen([str(output)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertIsNotNone(process.stdout)
            process.stdout.close()
            returncode = process.wait(timeout=10)
            if process.stderr is not None:
                process.stderr.close()
            self.assertNotEqual(returncode, 0)

    @unittest.skipUnless(CLANG, "A local Clang compiler is required for native integration checks")
    def test_llvm_build_uses_the_same_native_entrypoint_contract(self):
        result = self.build_and_run("Say 2 + 3 * 4.", backend="llvm")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "14\n")

    def test_c11_emitter_refuses_unimplemented_modulo(self):
        with self.assertRaises((UnsupportedSemanticsError, C11EmissionError)):
            emit_c11(module_for("Say the remainder of 8 divided by 3."))

    def test_build_rejects_unknown_backend_without_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "program.exe"
            with self.assertRaises(NativeBuildError):
                build_native(module_for("Say yes."), output, backend="interpreter", compiler=CLANG)
            self.assertFalse(output.exists())

    @unittest.skipUnless(CLANG and os.name == "nt", "A Windows host with Clang is required for this check")
    def test_windows_host_build_uses_local_clang_console_target(self):
        with tempfile.TemporaryDirectory() as folder:
            build = build_native(module_for("Say yes."), Path(folder) / "program.exe", compiler=CLANG)
        self.assertIn("-Wl,/subsystem:console", build.command)
        self.assertEqual(build.compiler, str(Path(CLANG).resolve()))

    def test_linux_cross_target_does_not_use_windows_subsystem(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "program"

            def fake_compiler(command, **kwargs):
                Path(command[command.index("-o") + 1]).write_bytes(b"native")
                return subprocess.CompletedProcess(command, 0, "", "")

            fake_clang = Path(folder) / "clang.exe"
            fake_clang.touch()
            with patch("englishscript.native.build.subprocess.run", side_effect=fake_compiler):
                build = build_native(module_for("Say yes."), output, compiler=fake_clang, target="aarch64-linux-musl")
            self.assertIn("--target=aarch64-linux-musl", build.command)
            self.assertNotIn("-Wl,/subsystem:console", build.command)
            self.assertTrue(output.is_file())

    def test_zig_linux_cross_uses_zig_target_argv_without_windows_linker_flags(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "program"
            fake_zig = str(Path(folder) / "zig.exe")

            def fake_compiler(command, **kwargs):
                Path(command[command.index("-o") + 1]).write_bytes(b"native")
                return subprocess.CompletedProcess(command, 0, "", "")

            with patch("englishscript.native.build.shutil.which", return_value=fake_zig), \
                 patch("englishscript.native.build.subprocess.run", side_effect=fake_compiler):
                build = build_native(module_for("Say yes."), output, compiler="zig cc", target="aarch64-linux-musl")
            self.assertEqual(build.command[:3], (fake_zig, "cc", "-O0"))
            self.assertIn(("-target", "aarch64-linux-musl"), tuple(zip(build.command, build.command[1:])))
            self.assertNotIn("-Wl,/subsystem:console", build.command)

    def test_zig_compiler_uses_cc_without_a_shell(self):
        with patch("englishscript.native.build.shutil.which", return_value="C:/tools/zig.exe"):
            self.assertEqual(_find_compiler("zig cc"), ("C:/tools/zig.exe", "cc"))
        with patch("englishscript.native.build.shutil.which", return_value="C:/tools/zig.exe"):
            self.assertEqual(_find_compiler("zig"), ("C:/tools/zig.exe", "cc"))

    def test_ziglang_module_compiler_uses_current_python(self):
        with patch("englishscript.native.build._zig_module_available", return_value=True):
            invocation = _find_compiler("python -m ziglang cc")
        self.assertEqual(invocation, (sys.executable, "-m", "ziglang", "cc"))

    def test_missing_zig_toolchain_fails_without_download(self):
        with patch("englishscript.native.build.shutil.which", return_value=None):
            with self.assertRaisesRegex(NativeBuildError, "local Zig compiler was not found"):
                _find_compiler("zig cc")
        with patch("englishscript.native.build._zig_module_available", return_value=False):
            with self.assertRaisesRegex(NativeBuildError, "ziglang Python package is not installed"):
                _find_compiler("ziglang")

    @unittest.skipUnless(ZIG_AVAILABLE, "A local Zig compiler or ziglang package is required for the cross-build check")
    def test_local_zig_can_build_linux_arm64_without_downloads(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "program"
            compiler = "zig cc" if shutil.which("zig") else "python -m ziglang cc"
            build = build_native(module_for("Say yes."), output, compiler=compiler, target="aarch64-linux-musl")
            self.assertTrue(output.is_file())
            self.assertIn("aarch64-linux-musl", build.command)
            self.assertNotIn("-Wl,/subsystem:console", build.command)

    def test_generated_source_cannot_overwrite_executable(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "program.c"
            fake_clang = Path(folder) / "clang.exe"
            fake_clang.touch()
            with self.assertRaisesRegex(NativeBuildError, "cannot use the same output path"):
                build_native(module_for("Say yes."), output, compiler=fake_clang, source_output=output)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
