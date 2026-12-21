from __future__ import annotations

import ctypes
import math
import multiprocessing
import os
import warnings
from fractions import Fraction

from .ir import Literal, Module, Value, verify_module
from .llvm import emit_llvm


class JITError(RuntimeError):
    pass


class JITUnavailableError(JITError):
    pass


class JITUnsupportedError(JITError):
    pass


_RAT_SYMBOLS = {
    "es_rat_create",
    "es_rat_retain",
    "es_rat_add",
    "es_rat_subtract",
    "es_rat_multiply",
    "es_rat_divide",
    "es_rat_compare",
    "es_rat_format",
    "es_rat_destroy",
}
_HOST_SYMBOLS = _RAT_SYMBOLS | {"puts", "fflush", "exit", "malloc", "free"}
_INTRINSICS = {"llvm.trap", "llvm.assume"}
_OPS = {"const", "copy", "phi", "add", "sub", "mul", "div", "mod", "neg", "abs", "eq", "ne", "lt", "le", "gt", "ge", "and", "or", "not", "output", "jump", "branch", "return"}


def _walk(function):
    for block in function.blocks:
        yield from block.instructions
        yield block.terminator


def _validate_module(module: Module) -> str:
    if not isinstance(module, Module):
        raise JITUnsupportedError("JIT accepts only verified ES-IR Module values.")
    try:
        verify_module(module)
    except Exception as error:
        raise JITUnsupportedError(f"Invalid ES-IR module: {error}") from error
    if len(module.functions) != 1:
        raise JITUnsupportedError("JIT supports one entry function only.")
    function = module.functions[0]
    if function.id != "main" or function.params or function.return_type != "nothing":
        raise JITUnsupportedError("JIT supports only the parameterless void main entry point.")
    if set(function.effects) - {"io", "may_fail"}:
        raise JITUnsupportedError("JIT refuses functions with unrecognized effects.")
    for instruction in _walk(function):
        if instruction.opcode not in _OPS:
            raise JITUnsupportedError(f"JIT does not support opcode {instruction.opcode!r}.")
        if instruction.opcode == "mod":
            raise JITUnsupportedError("JIT refuses remainder until its exact runtime operation exists.")
        if instruction.opcode == "output":
            if instruction.effects != ("io",):
                raise JITUnsupportedError("JIT output must carry exactly the controlled io effect.")
        elif instruction.effects and not set(instruction.effects).issubset({"may_fail"}):
            raise JITUnsupportedError("JIT refuses instructions with uncontrolled effects.")
        values = ([instruction.result] if instruction.result is not None else []) + [operand for operand in instruction.operands if isinstance(operand, Value)]
        values.extend(value for _, value in instruction.incoming)
        unsupported = next((value.type for value in values if value.type not in {"number", "yes or no", "text"}), None)
        if unsupported is not None:
            raise JITUnsupportedError(f"JIT does not support the {unsupported!r} type.")
        for operand in instruction.operands:
            if isinstance(operand, Literal) and operand.type not in {"number", "yes or no", "text", "block"}:
                raise JITUnsupportedError(f"JIT does not support literal type {operand.type!r}.")
    llvm_ir = emit_llvm(module)
    if len(llvm_ir.encode("utf-8")) > 4_194_304:
        raise JITUnsupportedError("JIT refuses generated IR larger than four MiB.")
    return llvm_ir


class _Runtime:
    def __init__(self):
        self.values: dict[int, list] = {}
        self.output: list[str] = []
        self.output_bytes = 0
        self.buffers: dict[int, ctypes.Array] = {}
        self.callbacks = []
        self.errors: list[str] = []
        self.error_details: list[str] = []

    def _callback(self, signature, function):
        def guarded(*args):
            try:
                return function(*args)
            except BaseException as error:
                self.errors.append(type(error).__name__)
                self.error_details.append(f"{getattr(function, '__name__', 'callback')}({args!r}): {str(error) or type(error).__name__}")
                result_type = signature._restype_
                if result_type is None or result_type is ctypes.c_void_p:
                    return None
                return 0

        callback = signature(guarded)
        self.callbacks.append(callback)
        return callback

    def _get(self, address):
        if not address or address not in self.values:
            raise ValueError("Unknown exact-number handle")
        return self.values[address][0]

    def _new(self, value, out):
        if not out:
            return False
        value = Fraction(value)
        if value.numerator.bit_length() > 16384 or value.denominator.bit_length() > 16384:
            return False
        token = ctypes.create_string_buffer(1)
        address = ctypes.addressof(token)
        self.values[address] = [value, 1, token]
        ctypes.cast(out, ctypes.POINTER(ctypes.c_void_p))[0] = address
        return True

    def _release(self, address):
        if not address:
            return
        item = self.values.get(address)
        if item is None:
            raise ValueError(f"Unknown exact-number handle {address}; live handles: {tuple(self.values)}")
        item[1] -= 1
        if item[1] == 0:
            del self.values[address]

    def symbols(self):
        ptr = ctypes.c_void_p
        i64 = ctypes.c_int64
        boolean = ctypes.c_bool
        void = None
        binary = {
            "es_rat_add": lambda a, b: a + b,
            "es_rat_subtract": lambda a, b: a - b,
            "es_rat_multiply": lambda a, b: a * b,
            "es_rat_divide": lambda a, b: a / b,
        }
        symbols = {}
        symbols["es_rat_create"] = self._callback(ctypes.CFUNCTYPE(boolean, i64, i64, ptr), lambda n, d, out: False if d == 0 else self._new(Fraction(n, d), out))
        symbols["es_rat_retain"] = self._callback(ctypes.CFUNCTYPE(boolean, ptr, ptr), self._retain)
        for name, operation in binary.items():
            symbols[name] = self._callback(ctypes.CFUNCTYPE(boolean, ptr, ptr, ptr), lambda a, b, out, operation=operation: self._new(operation(self._get(a), self._get(b)), out))
        symbols["es_rat_compare"] = self._callback(ctypes.CFUNCTYPE(boolean, ptr, ptr, ptr), self._compare)
        symbols["es_rat_format"] = self._callback(ctypes.CFUNCTYPE(boolean, ptr, ptr, i64, ptr), self._format)
        symbols["es_rat_destroy"] = self._callback(ctypes.CFUNCTYPE(void, ptr), self._destroy)
        symbols["puts"] = self._callback(ctypes.CFUNCTYPE(ctypes.c_int, ptr), self._puts)
        symbols["fflush"] = self._callback(ctypes.CFUNCTYPE(ctypes.c_int, ptr), lambda _: 0)
        symbols["exit"] = self._callback(ctypes.CFUNCTYPE(void, ctypes.c_int), self._exit)
        symbols["malloc"] = self._callback(ctypes.CFUNCTYPE(ptr, ctypes.c_uint64), self._malloc)
        symbols["free"] = self._callback(ctypes.CFUNCTYPE(void, ptr), self._free)
        return symbols

    def _retain(self, address, out):
        if not address or address not in self.values or not out:
            return False
        self.values[address][1] += 1
        ctypes.cast(out, ctypes.POINTER(ctypes.c_void_p))[0] = address
        return True

    def _destroy(self, address):
        self._release(address)

    def _compare(self, left, right, out):
        if not out:
            return False
        a, b = self._get(left), self._get(right)
        ctypes.cast(out, ctypes.POINTER(ctypes.c_int64))[0] = (a > b) - (a < b)
        return True

    def _format(self, address, buffer, capacity, required):
        if not required:
            return False
        from ..runtime import fmt

        text = fmt(self._get(address), "number")
        encoded = text.encode("ascii") + b"\0"
        ctypes.cast(required, ctypes.POINTER(ctypes.c_int64))[0] = len(encoded)
        if capacity < len(encoded) or not buffer:
            return False
        ctypes.memmove(buffer, encoded, len(encoded))
        return True

    def _puts(self, address):
        if not address:
            return -1
        line = ctypes.string_at(address).decode("utf-8", "strict")
        size = len(line.encode("utf-8"))
        if size > 1_048_576 or self.output_bytes + size > 4_194_304:
            return -1
        self.output.append(line)
        self.output_bytes += size
        return 0

    def _exit(self, code):
        os._exit(int(code) or 1)

    def _malloc(self, size):
        if size <= 0 or size > 1_048_576:
            return None
        buffer = ctypes.create_string_buffer(size)
        address = ctypes.addressof(buffer)
        self.buffers[address] = buffer
        return address

    def _free(self, address):
        if address:
            self.buffers.pop(address, None)


def _worker(module: Module, connection):
    runtime = None
    try:
        llvm_ir = _validate_module(module)
        try:
            import llvmlite.binding as llvm
        except ImportError as error:
            raise JITUnavailableError("Install the optional llvmlite package to use the ORC JIT.") from error
        llvm.initialize_native_target()
        llvm.initialize_native_asmprinter()
        parsed = llvm.parse_assembly(llvm_ir)
        parsed.verify()
        declarations = {function.name for function in parsed.functions if function.is_declaration}
        invalid = declarations - _HOST_SYMBOLS - _INTRINSICS
        if invalid:
            raise JITUnsupportedError("JIT IR contains unresolved external symbols: " + ", ".join(sorted(invalid)))
        runtime = _Runtime()
        symbols = runtime.symbols()
        target = llvm.Target.from_default_triple()
        target_machine = target.create_target_machine()
        llvm.check_jit_execution()
        with llvm.create_lljit_compiler(target_machine, use_jit_link=False) as jit:
            builder = llvm.JITLibraryBuilder().add_ir(llvm_ir).export_symbol("es_main")
            for name in sorted(declarations & _HOST_SYMBOLS):
                builder.import_symbol(name, ctypes.cast(symbols[name], ctypes.c_void_p).value)
            tracker = builder.link(jit, "englishscript")
            address = tracker["es_main"]
            if not address:
                raise JITError("ORC did not export es_main.")
            ctypes.CFUNCTYPE(None)(address)()
        if runtime.errors:
            raise JITError("A controlled JIT runtime callback failed: " + "; ".join(runtime.error_details))
        connection.send((True, tuple(runtime.output)))
    except BaseException as error:
        connection.send((False, type(error).__name__, str(error)))
    finally:
        connection.close()


def run_jit(module: Module, *, timeout: float = 30.0) -> tuple[str, ...]:
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
        raise ValueError("timeout must be a positive number")
    try:
        timeout = float(timeout)
    except (OverflowError, ValueError) as error:
        raise ValueError("timeout must be finite and positive") from error
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and positive")
    _validate_module(module)
    parent, child = multiprocessing.Pipe(duplex=False)
    process = multiprocessing.get_context("spawn").Process(target=_worker, args=(module, child))
    started = False
    try:
        process.start()
        started = True
        child.close()
        if not parent.poll(timeout):
            process.kill()
            process.join()
            raise JITError("ORC JIT execution timed out in its isolated worker process.")
        result = parent.recv()
        process.join(timeout=1)
        if process.is_alive():
            process.kill()
            process.join()
            raise JITError("ORC JIT worker did not exit after returning.")
        if process.exitcode != 0:
            raise JITError(f"ORC JIT worker exited with code {process.exitcode}.")
        if not result[0]:
            error_type, message = result[1], result[2]
            error = JITUnavailableError if error_type == "JITUnavailableError" else JITUnsupportedError if error_type == "JITUnsupportedError" else JITError
            raise error(message)
        return result[1]
    except (EOFError, OSError) as error:
        if not started:
            raise
        process.join(timeout=1)
        raise JITError(f"ORC JIT worker exited without a result (code {process.exitcode}).") from error
    finally:
        if started and process.is_alive():
            process.kill()
            process.join()
        child.close()
        parent.close()


def _revision_ir(contract, implementation, type_prelude: str) -> str:
    from .._revision import _format_type, _format_verb_param, _indent_body
    from ..compiler import compile_source
    from ..native.ir import Block, Function, Instruction, Span, Value, _Lowerer, verify_module
    from ..prover import SReturn

    if contract.return_type != "number" or any(kind != "number" for _, _, kind in contract.params):
        raise JITUnsupportedError("The revision JIT currently supports number inputs and results only.")
    params = [_format_verb_param(prep, name, kind) for prep, name, kind in contract.params]
    heading = " ".join([f"To {contract.verb_id}", *params])
    heading += f", giving ({_format_type(contract.return_type)}):"
    lines = [type_prelude.strip(), "", heading] if type_prelude.strip() else [heading]
    lines.extend(_indent_body(implementation.source, 2))
    program = compile_source("\n".join(lines) + "\n")
    procedure = program.compiler.procs.get(contract.verb_id.lower())
    if procedure is None or len(procedure.body) != 1:
        raise JITUnsupportedError("The revision is outside the supported pure expression subset.")
    step = procedure.body[0]
    symbolic = getattr(step, "sym", None)
    if not isinstance(symbolic, SReturn):
        raise JITUnsupportedError("The revision is outside the supported pure expression subset.")
    source = getattr(getattr(step, "line", None), "source", None) or "<revision>"
    line = getattr(step, "line", None)
    span = Span(source, getattr(line, "number", 1), 0, 0)
    lowerer = _Lowerer(source)
    params_ir = tuple(Value(f"p{index}", "number") for index, _ in enumerate(contract.params))
    lowerer.values = {name: value for value, (_, name, _) in zip(params_ir, contract.params)}
    result = lowerer.expression(symbolic.expr, span)
    if result.type != "number":
        raise JITUnsupportedError("The revision expression does not return a number.")
    block = Block("b0", tuple(lowerer.instructions), Instruction("return", None, (result,), span))
    function = Function("main", "main", params_ir, "number", (block,), tuple(sorted(lowerer.effects)), span)
    module = Module("verified_revision", (function,))
    verify_module(module)
    return emit_llvm(module)


def _revision_worker(llvm_ir: str, arguments: tuple[Fraction, ...], connection):
    runtime = None
    try:
        import llvmlite.binding as llvm

        llvm.initialize_native_target()
        llvm.initialize_native_asmprinter()
        parsed = llvm.parse_assembly(llvm_ir)
        parsed.verify()
        declarations = {function.name for function in parsed.functions if function.is_declaration}
        invalid = declarations - _HOST_SYMBOLS - _INTRINSICS
        if invalid:
            raise JITUnsupportedError("JIT IR contains unresolved external symbols: " + ", ".join(sorted(invalid)))
        runtime = _Runtime()
        symbols = runtime.symbols()
        target = llvm.Target.from_default_triple()
        target_machine = target.create_target_machine()
        llvm.check_jit_execution()
        with llvm.create_lljit_compiler(target_machine, use_jit_link=False) as jit:
            builder = llvm.JITLibraryBuilder().add_ir(llvm_ir).export_symbol("es_main")
            for name in sorted(declarations & _HOST_SYMBOLS):
                builder.import_symbol(name, ctypes.cast(symbols[name], ctypes.c_void_p).value)
            tracker = builder.link(jit, "englishscript_revision")
            address = tracker["es_main"]
            if not address:
                raise JITError("ORC did not export the verified revision.")
            native = ctypes.CFUNCTYPE(ctypes.c_void_p, *([ctypes.c_void_p] * len(arguments)))(address)
            handles = []
            for value in arguments:
                handle = ctypes.c_void_p()
                if not runtime._new(value, ctypes.byref(handle)):
                    raise JITError("A revision input exceeds the exact-number runtime limit.")
                handles.append(handle.value)
            result = native(*handles)
            if runtime.errors or not result or result not in runtime.values:
                raise JITError("The verified revision failed in its controlled native runtime.")
            exact = runtime._get(result)
            connection.send((True, exact.numerator, exact.denominator))
    except BaseException as error:
        connection.send((False, type(error).__name__, str(error)))
    finally:
        if runtime is not None:
            runtime.values.clear()
        connection.close()


def _call_revision_jit(llvm_ir: str, arguments: tuple[Fraction, ...], timeout: float = 30.0) -> Fraction:
    parent, child = multiprocessing.Pipe(duplex=False)
    process = multiprocessing.get_context("spawn").Process(
        target=_revision_worker, args=(llvm_ir, arguments, child)
    )
    started = False
    try:
        process.start()
        started = True
        child.close()
        if not parent.poll(timeout):
            process.kill()
            process.join()
            raise JITError("Verified revision JIT execution timed out in its isolated worker process.")
        result = parent.recv()
        process.join(timeout=1)
        if process.is_alive():
            process.kill()
            process.join()
            raise JITError("Verified revision JIT worker did not exit after returning.")
        if process.exitcode != 0:
            raise JITError(f"Verified revision JIT worker exited with code {process.exitcode}.")
        if not result[0]:
            error_type, message = result[1], result[2]
            error = JITUnavailableError if error_type == "JITUnavailableError" else JITUnsupportedError if error_type == "JITUnsupportedError" else JITError
            raise error(message)
        return Fraction(result[1], result[2])
    except (EOFError, OSError) as error:
        if not started:
            raise
        process.join(timeout=1)
        raise JITError(f"Verified revision JIT worker exited without a result (code {process.exitcode}).") from error
    finally:
        if started and process.is_alive():
            process.kill()
            process.join()
        child.close()
        parent.close()


def offer_jit_revision(world, slot_id: str, candidate_source: str, *, type_prelude: str = ""):
    from .._revision import offer_revision, register_verified_revision

    offered = offer_revision(world, slot_id, candidate_source, type_prelude=type_prelude)
    if offered.error is not None or offered.revision is None:
        return offered
    slot = world.revisions[slot_id]
    record = slot.revisions[offered.revision]
    try:
        llvm_ir = _revision_ir(slot.sealed_contract, record["implementation"], type_prelude)
        import llvmlite.binding
    except ImportError:
        warnings.warn(
            "The verified revision remains on the checked interpreter because optional llvmlite is unavailable.",
            RuntimeWarning,
            stacklevel=2,
        )
        return offered
    except (JITUnsupportedError, ValueError) as error:
        warnings.warn(
            f"The verified revision remains on the checked interpreter because native lowering is unsupported: {error}",
            RuntimeWarning,
            stacklevel=2,
        )
        return offered
    checked_invoke = record["invoke"]

    def invoke_shadow_checked(revision_world, arguments, *, nested=False):
        checked_result = checked_invoke(revision_world, arguments, nested=nested)
        normalized = {str(key).strip().lower(): value for key, value in arguments.items()}
        values = tuple(Fraction(normalized[name.lower()]) for _, name, _ in slot.sealed_contract.params)
        native_result = _call_revision_jit(llvm_ir, values)
        if native_result != checked_result:
            raise JITError(
                f'JIT result disagrees with the checked interpreter result for "{slot_id}" '
                f'revision {offered.revision}; refusing the native result.'
            )
        return native_result

    record["invoke"] = invoke_shadow_checked
    if not register_verified_revision(slot, offered.revision, record["implementation"], invoke_shadow_checked, type_prelude=type_prelude):
        record["invoke"] = checked_invoke
        register_verified_revision(slot, offered.revision, record["implementation"], checked_invoke, type_prelude=type_prelude)
    return offered
