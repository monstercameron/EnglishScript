from __future__ import annotations

import importlib.util
import builtins
import ctypes
import multiprocessing
import unittest
from dataclasses import replace
from unittest.mock import patch

from englishscript.compiler import compile_source
from englishscript.native.ir import lower_program
from englishscript.native.jit import JITError, JITUnsupportedError, _Runtime, _validate_module, _worker, run_jit


class NativeJITTests(unittest.TestCase):
    def test_refuses_arbitrary_llvm_strings(self):
        with self.assertRaisesRegex(JITUnsupportedError, "Module"):
            run_jit("define void @main() { ret void }")

    def test_refuses_money_abi(self):
        module = lower_program(compile_source("Say $1.25.", name="money.english"))
        with self.assertRaisesRegex(JITUnsupportedError, "money"):
            _validate_module(module)

    def test_refuses_module_with_extra_entry_functions(self):
        module = lower_program(compile_source("Say 1.", name="entry.english"))
        altered = type(module)(module.name, (module.functions[0], replace(module.functions[0], id="side", name="Side")))
        with self.assertRaisesRegex(JITUnsupportedError, "one entry"):
            _validate_module(altered)

    @unittest.skipUnless(importlib.util.find_spec("llvmlite"), "llvmlite is not installed")
    def test_orc_executes_emitted_module_in_isolated_process_and_matches_reference(self):
        sources = (
            'Say 2 + 3 * 4.\nSay "safe JIT output."\nSay 1 / 3.',
            "Say -0.00001.\nSay 9,223,372,036,854,775,807.",
            "Let score be 1.\nIf 1 is more than 0:\n  Set score to 2.\nOtherwise:\n  Set score to 3.\nSay score.",
            "Let total be 0.\nRepeat 5 times:\n  Add 2 to total.\nSay total.",
        )
        for source in sources:
            with self.subTest(source=source):
                program = compile_source(source, name="jit-parity.english")
                expected: list[str] = []
                program.run(out=expected.append, testing=True)
                module = lower_program(program)
                self.assertEqual(run_jit(module), tuple(expected))

    @unittest.skipUnless(importlib.util.find_spec("llvmlite"), "llvmlite is not installed")
    def test_native_trap_is_confined_to_child_process(self):
        source = "Let divisor be 0.\nSay 1 / divisor."
        module = lower_program(compile_source(source, name="jit-trap.english"))
        with self.assertRaises(JITError):
            run_jit(module)
        self.assertEqual(run_jit(lower_program(compile_source("Say 2.", name="jit-after-trap.english"))), ("2",))

    def test_missing_optional_binding_has_a_clear_error(self):
        module = lower_program(compile_source("Say 1.", name="jit-minimal.english"))
        receiver, sender = multiprocessing.Pipe(duplex=False)
        original_import = builtins.__import__

        def without_llvmlite(name, *args, **kwargs):
            if name == "llvmlite.binding" or name.startswith("llvmlite."):
                raise ImportError("llvmlite hidden for test")
            return original_import(name, *args, **kwargs)

        try:
            with patch("builtins.__import__", side_effect=without_llvmlite):
                _worker(module, sender)
            result = receiver.recv()
            self.assertEqual(result[1], "JITUnavailableError")
            self.assertIn("optional llvmlite", result[2])
        finally:
            receiver.close()
            sender.close()

    @unittest.skipUnless(importlib.util.find_spec("llvmlite"), "llvmlite is not installed")
    def test_orc_refuses_unresolved_symbols_before_linking(self):
        module = lower_program(compile_source("Say 1.", name="unresolved.english"))
        from englishscript.native.llvm import emit_llvm

        emitted = emit_llvm(module) + "\ndeclare void @untrusted_external()\n"
        receiver, sender = multiprocessing.Pipe(duplex=False)
        try:
            with patch("englishscript.native.jit.emit_llvm", return_value=emitted):
                _worker(module, sender)
            result = receiver.recv()
            self.assertEqual(result[1], "JITUnsupportedError")
            self.assertIn("unresolved external", result[2])
        finally:
            receiver.close()
            sender.close()

    def test_runtime_format_matches_language_formatter(self):
        runtime = _Runtime()
        symbols = runtime.symbols()
        cases = ((-1, 100000, "0"), (9223372036854775807, 1, "9,223,372,036,854,775,807"))
        for numerator, denominator, expected in cases:
            with self.subTest(value=(numerator, denominator)):
                handle = ctypes.c_void_p()
                self.assertTrue(symbols["es_rat_create"](numerator, denominator, ctypes.byref(handle)))
                buffer = ctypes.create_string_buffer(64)
                required = ctypes.c_int64()
                self.assertTrue(symbols["es_rat_format"](handle, buffer, len(buffer), ctypes.byref(required)))
                self.assertEqual(buffer.value.decode("ascii"), expected)
                self.assertEqual(required.value, len(expected) + 1)
                symbols["es_rat_destroy"](handle)

    def test_callback_exception_returns_primitive_failure_values(self):
        runtime = _Runtime()

        def fail():
            raise RuntimeError("callback fault")

        integer = runtime._callback(ctypes.CFUNCTYPE(ctypes.c_int), fail)
        void = runtime._callback(ctypes.CFUNCTYPE(None), fail)
        self.assertEqual(integer(), 0)
        self.assertIsNone(void())
        self.assertEqual(runtime.errors, ["RuntimeError", "RuntimeError"])

    def test_oversized_output_fails_without_appending_truncated_text(self):
        runtime = _Runtime()
        buffer = ctypes.create_string_buffer(b"x" * (1_048_577) + b"\0")
        status = runtime.symbols()["puts"](ctypes.addressof(buffer))
        self.assertEqual(status, -1)
        self.assertEqual(runtime.output, [])
        self.assertEqual(runtime.output_bytes, 0)

    def test_invalid_timeouts_are_rejected_before_worker_creation(self):
        module = lower_program(compile_source("Say 1.", name="timeout.english"))
        for timeout in (True, 0, -1, float("nan"), float("inf"), float("-inf"), 10 ** 1000):
            with self.subTest(timeout=timeout):
                with self.assertRaises(ValueError):
                    run_jit(module, timeout=timeout)

    def test_worker_start_and_eof_paths_close_both_pipe_ends(self):
        module = lower_program(compile_source("Say 1.", name="pipe-close.english"))

        for fail_start in (True, False):
            with self.subTest(fail_start=fail_start):
                receiver, sender = multiprocessing.Pipe(duplex=False)

                class FakeProcess:
                    pid = 1
                    exitcode = 7

                    def start(self):
                        if fail_start:
                            raise OSError("worker start failed")
                        sender.close()

                    def is_alive(self):
                        return False

                    def join(self, timeout=None):
                        return None

                    def kill(self):
                        return None

                class FakeContext:
                    def Process(self, target, args):
                        return FakeProcess()

                with patch("englishscript.native.jit.multiprocessing.Pipe", return_value=(receiver, sender)):
                    with patch("englishscript.native.jit.multiprocessing.get_context", return_value=FakeContext()):
                        expected_error = OSError if fail_start else JITError
                        with self.assertRaises(expected_error):
                            run_jit(module)
                self.assertTrue(receiver.closed)
                self.assertTrue(sender.closed)


if __name__ == "__main__":
    unittest.main()
