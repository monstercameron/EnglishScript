from __future__ import annotations

import ctypes
import hashlib
import math
import multiprocessing
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import warnings
import weakref
from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from .ir import (
    Function,
    Literal,
    Module,
    StepBudgetInfo,
    UnsupportedSemanticsError,
    Value,
    _I64_MAX,
    _I64_MIN,
    lower_callable_revision,
    lower_callable_revision_with_budget,
    lower_callable_target,
    verify_module,
)
from .llvm import LLVMEmissionError, describe_llvm_signatures, emit_llvm


class JITError(RuntimeError):
    pass


class JITUnavailableError(JITError):
    pass


class JITUnsupportedError(JITError):
    pass


class _NativeRuntimeFailure(JITError):
    pass


@dataclass(frozen=True)
class JITStatus:
    name: str
    revision: int | None
    native: bool
    mode: str
    reason: str
    compile_time_ms: float | None = None
    attributes: tuple[str, ...] = ()


_RAT_SYMBOLS = {
    "es_rat_create",
    "es_rat_retain",
    "es_rat_add",
    "es_rat_subtract",
    "es_rat_multiply",
    "es_rat_divide",
    "es_rat_compare",
    "es_rat_format",
    "es_rat_small",
    "es_rat_floor",
    "es_rat_destroy",
}
_HOST_SYMBOLS = _RAT_SYMBOLS | {
    "puts", "fflush", "exit", "malloc", "free",
    "es_fail_message", "es_fail_value_i64", "es_fail_value_rat",
    "es_trace_push", "es_trace_pop",
    "es_problem_fail", "es_problem_fail_val_i64", "es_problem_fail_val_rat", "es_problem_fail_field",
}
_INTRINSICS = {"llvm.trap", "llvm.assume"}
_OPS = {
    "const", "copy", "phi", "add", "sub", "mul", "div", "mod", "neg", "abs", "is_whole",
    "eq", "ne", "lt", "le", "gt", "ge", "and", "or", "not", "output",
    "jump", "branch", "return", "call",
}

_RAT_SHIM_C = """
#include "es_rat.c"
#include <ctype.h>

ES_RAT_API bool es_rat_try_i64(const es_rat_t *value, int64_t *num, int64_t *den) {
    if (!value || !value->small || !num || !den) return false;
    *num = value->numerator;
    *den = value->denominator;
    return true;
}

ES_RAT_API bool es_rat_export_exact(const es_rat_t *value, char *buffer, int64_t capacity, int64_t *required) {
    if (!value || !required || capacity < 0) return false;
    int sign = 0;
    es_big_t n = {0}, d = {0};
    char *ns = NULL, *ds = NULL;
    size_t nlen = 0, dlen = 0;
    bool ok = false;
    if (!rat_parts(value, &sign, &n, &d)) goto done;
    if (!big_decimal(&n, &ns, &nlen) || !big_decimal(&d, &ds, &dlen)) goto done;
    size_t total = (sign < 0 ? 1 : 0) + nlen + 1 + dlen + 1;
    if (total >= (size_t)INT64_MAX) goto done;
    *required = (int64_t)total;
    if (!buffer || capacity < (int64_t)total) goto done;
    size_t pos = 0;
    if (sign < 0) buffer[pos++] = '-';
    memcpy(buffer + pos, ns, nlen);
    pos += nlen;
    buffer[pos++] = '/';
    memcpy(buffer + pos, ds, dlen);
    pos += dlen;
    buffer[pos] = 0;
    ok = true;
done:
    free(ns);
    free(ds);
    big_free(&n);
    big_free(&d);
    return ok;
}

static bool es_big_from_decimal(const char *digits, es_big_t *out) {
    es_big_t acc = {0};
    if (!digits || !*digits) return false;
    for (const char *p = digits; *p; p++) {
        if (*p < '0' || *p > '9') { big_free(&acc); return false; }
        es_big_t scaled = {0}, digit = {0}, next = {0};
        if (!big_mul_small(&acc, 10, &scaled)) { big_free(&acc); return false; }
        uint32_t dval = (uint32_t)(*p - '0');
        if (dval) {
            if (!big_from_u64(dval, &digit) || !big_add(&scaled, &digit, &next)) {
                big_free(&acc); big_free(&scaled); big_free(&digit);
                return false;
            }
            big_free(&scaled);
            big_free(&digit);
            big_free(&acc);
            acc = next;
        } else {
            big_free(&acc);
            acc = scaled;
        }
    }
    *out = acc;
    return true;
}

ES_RAT_API bool es_rat_from_exact(int sign, const char *num_digits, const char *den_digits, es_rat_t **out) {
    if (!out || !num_digits || !den_digits) return false;
    es_big_t n = {0}, d = {0};
    if (!es_big_from_decimal(num_digits, &n) || !es_big_from_decimal(den_digits, &d)) {
        big_free(&n); big_free(&d);
        return false;
    }
    int norm_sign = n.count == 0 ? 0 : (sign < 0 ? -1 : 1);
    bool ok = rat_build(norm_sign, &n, &d, out);
    big_free(&n);
    big_free(&d);
    return ok;
}
"""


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
            if isinstance(operand, Literal) and operand.type not in {"number", "yes or no", "text", "block", "function"}:
                raise JITUnsupportedError(f"JIT does not support literal type {operand.type!r}.")
    llvm_ir = emit_llvm(module)
    if len(llvm_ir.encode("utf-8")) > 4_194_304:
        raise JITUnsupportedError("JIT refuses generated IR larger than four MiB.")
    return llvm_ir


def _validate_inproc_module(module: Module, entry_id: str) -> str:
    if not isinstance(module, Module):
        raise JITUnsupportedError("In-process JIT accepts only verified ES-IR Module values.")
    try:
        verify_module(module)
    except Exception as error:
        raise JITUnsupportedError(f"Invalid ES-IR module: {error}") from error
    by_id = {fn.id: fn for fn in module.functions}
    if entry_id not in by_id:
        raise JITUnsupportedError(f"Entry function {entry_id!r} was not found in the module.")
    entry_fn = by_id[entry_id]
    if entry_fn.return_type not in {"number", "yes or no"}:
        raise JITUnsupportedError(f"In-process JIT supports number and yes-or-no results only, not {entry_fn.return_type!r}.")
    for fn in module.functions:
        if set(fn.effects) - {"may_fail"}:
            raise JITUnsupportedError("In-process JIT refuses functions with external or I/O effects.")
        for param in fn.params:
            if param.type not in {"number", "yes or no"}:
                raise JITUnsupportedError(f"In-process JIT supports number and yes-or-no inputs only, not {param.type!r}.")
        for instruction in _walk(fn):
            if instruction.opcode not in _OPS:
                raise JITUnsupportedError(f"In-process JIT does not support opcode {instruction.opcode!r}.")
            if instruction.opcode in {"mod", "output", "parallel_sum"}:
                raise JITUnsupportedError(f"In-process JIT does not support opcode {instruction.opcode!r}.")
            if instruction.effects and not set(instruction.effects).issubset({"may_fail"}):
                raise JITUnsupportedError("In-process JIT refuses instructions with uncontrolled effects.")
            values = ([instruction.result] if instruction.result is not None else []) + [
                op for op in instruction.operands if isinstance(op, Value)
            ]
            values.extend(val for _, val in instruction.incoming)
            bad = next((v.type for v in values if v.type not in {"number", "yes or no"}), None)
            if bad is not None:
                raise JITUnsupportedError(f"In-process JIT does not support the {bad!r} type.")
            for op in instruction.operands:
                if isinstance(op, Literal) and op.type not in {"number", "yes or no", "block", "function"}:
                    raise JITUnsupportedError(f"In-process JIT does not support literal type {op.type!r}.")
    try:
        llvm_ir = emit_llvm(module, trap_on_error=False)
    except LLVMEmissionError as error:
        raise JITUnsupportedError(str(error)) from error
    if len(llvm_ir.encode("utf-8")) > 4_194_304:
        raise JITUnsupportedError("In-process JIT refuses generated IR larger than four MiB.")
    return llvm_ir


def _import_llvmlite():
    try:
        import llvmlite.binding as llvm
    except ImportError as error:
        raise JITUnavailableError(
            "Install the optional llvmlite package (pip install englishscript[llvm]) to use the in-process JIT."
        ) from error
    return llvm


def _opt_level_int(optimize: str) -> int:
    levels = {"O0": 0, "O1": 1, "O2": 2, "O3": 3}
    if optimize not in levels:
        raise ValueError(f"Unsupported optimization level {optimize!r}; choose O0, O1, O2, or O3.")
    return levels[optimize]


def emit_object(module: Module, *, optimize: str = "O2", triple: str | None = None) -> bytes:
    if not isinstance(module, Module):
        raise JITUnsupportedError("emit_object requires a verified ES-IR Module.")
    verify_module(module)
    opt_level = _opt_level_int(optimize)
    llvm_ir = emit_llvm(module, trap_on_error=True)
    llvm = _import_llvmlite()
    llvm.initialize_native_target()
    llvm.initialize_native_asmprinter()
    parsed = llvm.parse_assembly(llvm_ir)
    parsed.verify()
    target = llvm.Target.from_triple(triple) if triple else llvm.Target.from_default_triple()
    target_machine = target.create_target_machine(opt=opt_level)
    parsed.triple = target_machine.triple
    parsed.data_layout = str(target_machine.target_data)
    if opt_level > 0:
        pto = llvm.create_pipeline_tuning_options(speed_level=opt_level)
        pb = llvm.create_pass_builder(target_machine, pto)
        mpm = pb.getModulePassManager()
        mpm.run(parsed, pb)
    return bytes(target_machine.emit_object(parsed))


def write_object(module: Module, output_path: str | os.PathLike[str], *, optimize: str = "O2", triple: str | None = None) -> Path:
    data = emit_object(module, optimize=optimize, triple=triple)
    path = Path(output_path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class _NativeRatLib:
    def __init__(self, lib: ctypes.CDLL, path: Path):
        self.lib = lib
        self.path = path
        ptr = ctypes.c_void_p
        i64 = ctypes.c_int64
        p_ptr = ctypes.POINTER(ptr)
        p_i64 = ctypes.POINTER(i64)
        lib.es_rat_create.argtypes = [i64, i64, p_ptr]
        lib.es_rat_create.restype = ctypes.c_bool
        lib.es_rat_destroy.argtypes = [ptr]
        lib.es_rat_destroy.restype = None
        lib.es_rat_try_i64.argtypes = [ptr, p_i64, p_i64]
        lib.es_rat_try_i64.restype = ctypes.c_bool
        lib.es_rat_export_exact.argtypes = [ptr, ctypes.c_char_p, i64, p_i64]
        lib.es_rat_export_exact.restype = ctypes.c_bool
        lib.es_rat_from_exact.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_char_p, p_ptr]
        lib.es_rat_from_exact.restype = ctypes.c_bool
        self._addresses = {
            name: ctypes.cast(getattr(lib, name), ctypes.c_void_p).value
            for name in _RAT_SYMBOLS
        }

    def symbol_addresses(self) -> dict[str, int]:
        return dict(self._addresses)

    def box_fraction(self, value: Fraction) -> int:
        frac = value if isinstance(value, Fraction) else Fraction(value)
        handle = ctypes.c_void_p()
        if _I64_MIN <= frac.numerator <= _I64_MAX and 0 < frac.denominator <= _I64_MAX:
            if not self.lib.es_rat_create(frac.numerator, frac.denominator, ctypes.byref(handle)):
                raise _NativeRuntimeFailure("es_rat_create failed while boxing input.")
            return int(handle.value)
        sign = -1 if frac.numerator < 0 else (1 if frac.numerator > 0 else 0)
        num_bytes = str(abs(frac.numerator)).encode("ascii")
        den_bytes = str(frac.denominator).encode("ascii")
        if not self.lib.es_rat_from_exact(sign, num_bytes, den_bytes, ctypes.byref(handle)):
            raise _NativeRuntimeFailure("es_rat_from_exact failed while boxing arbitrary-precision input.")
        return int(handle.value)

    def unbox_fraction(self, ptr_val: int) -> Fraction:
        if not ptr_val:
            raise _NativeRuntimeFailure("Null exact-number pointer returned from native code.")
        num = ctypes.c_int64()
        den = ctypes.c_int64()
        if self.lib.es_rat_try_i64(ptr_val, ctypes.byref(num), ctypes.byref(den)):
            return Fraction(num.value, den.value)
        req = ctypes.c_int64(0)
        self.lib.es_rat_export_exact(ptr_val, None, 0, ctypes.byref(req))
        if req.value <= 0:
            raise _NativeRuntimeFailure("Could not export exact rational value from native runtime.")
        buf = ctypes.create_string_buffer(req.value)
        if not self.lib.es_rat_export_exact(ptr_val, buf, req.value, ctypes.byref(req)):
            raise _NativeRuntimeFailure("Could not read exact rational value from native runtime.")
        text = buf.value.decode("ascii")
        n_str, d_str = text.split("/", 1)
        return Fraction(int(n_str), int(d_str))

    def destroy(self, ptr_val: int) -> None:
        if ptr_val:
            self.lib.es_rat_destroy(ptr_val)


_RAT_LIB_LOCK = threading.Lock()
_RAT_LIB_SINGLETON: _NativeRatLib | None = None
_RAT_LIB_ERROR: str | None = None


def _jit_cache_dir() -> Path:
    explicit = os.environ.get("ENGLISHSCRIPT_JIT_CACHE")
    if explicit:
        path = Path(explicit).expanduser()
        path.mkdir(parents=True, exist_ok=True)
        return path
    xdg = os.environ.get("XDG_CACHE_HOME")
    candidates = [
        Path(xdg) / "englishscript" / "native" if xdg else Path.home() / ".cache" / "englishscript" / "native",
        Path(tempfile.gettempdir()) / "englishscript-native-cache",
    ]
    for candidate in candidates:
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            return candidate
        except OSError:
            continue
    raise JITError("No writable cache directory is available for the native es_rat library.")


def _find_native_c_compiler() -> tuple[str, ...] | None:
    from .build import NativeBuildError, _find_compiler

    try:
        return _find_compiler(None)
    except NativeBuildError:
        return None


def _get_native_rat_lib() -> _NativeRatLib:
    global _RAT_LIB_SINGLETON, _RAT_LIB_ERROR
    with _RAT_LIB_LOCK:
        if _RAT_LIB_SINGLETON is not None:
            return _RAT_LIB_SINGLETON
        if _RAT_LIB_ERROR is not None:
            raise JITUnavailableError(_RAT_LIB_ERROR)
        from .build import _runtime_dir

        runtime_dir = _runtime_dir()
        rat_c = runtime_dir / "es_rat.c"
        rat_h = runtime_dir / "es_rat.h"
        if not rat_c.is_file() or not rat_h.is_file():
            _RAT_LIB_ERROR = "Bundled runtime/es_rat.c is missing; boxed exact-rational JIT cannot load."
            raise JITUnavailableError(_RAT_LIB_ERROR)
        digest = hashlib.sha256()
        digest.update(rat_c.read_bytes())
        digest.update(rat_h.read_bytes())
        digest.update(_RAT_SHIM_C.encode("utf-8"))
        digest.update(f"{sys.platform}:{platform.machine()}".encode("utf-8"))
        key = digest.hexdigest()[:16]
        ext = ".dll" if os.name == "nt" else (".dylib" if sys.platform == "darwin" else ".so")
        cache_dir = _jit_cache_dir()
        lib_path = cache_dir / f"libes_rat_{key}{ext}"
        if not lib_path.is_file():
            compiler_argv = _find_native_c_compiler()
            if compiler_argv is None:
                _RAT_LIB_ERROR = "No local C compiler was found to build the cached in-process es_rat library."
                raise JITUnavailableError(_RAT_LIB_ERROR)
            shim_path = cache_dir / f".es_rat_shim_{os.getpid()}_{threading.get_ident()}.c"
            staged_path = cache_dir / f".libes_rat_{key}_{os.getpid()}_{threading.get_ident()}{ext}"
            try:
                shim_path.write_text(_RAT_SHIM_C, encoding="utf-8")
                cmd = [*compiler_argv, "-std=c11", "-O2", "-shared"]
                if os.name != "nt":
                    cmd.append("-fPIC")
                cmd.extend([f"-I{runtime_dir}", str(shim_path), "-o", str(staged_path)])
                proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
                if proc.returncode != 0:
                    _RAT_LIB_ERROR = f"Failed to build cached es_rat shared library: {proc.stderr.strip()}"
                    raise JITUnavailableError(_RAT_LIB_ERROR)
                os.replace(staged_path, lib_path)
            finally:
                for leftover in (shim_path, staged_path):
                    try:
                        leftover.unlink(missing_ok=True)
                    except OSError:
                        pass
        lib = ctypes.CDLL(str(lib_path))
        _RAT_LIB_SINGLETON = _NativeRatLib(lib, lib_path)
        return _RAT_LIB_SINGLETON


class _CompiledNativeUnit:
    def __init__(
        self,
        *,
        tracker,
        callable_fn,
        signature: dict,
        rat_lib: _NativeRatLib | None,
        compile_time_s: float,
        llvm_ir: str,
        optimized_ir: str,
        attributes: tuple[str, ...],
        mode: str,
    ):
        self._tracker = tracker
        self._fn = callable_fn
        self.signature = signature
        self._rat_lib = rat_lib
        self.compile_time_s = compile_time_s
        self.llvm_ir = llvm_ir
        self.optimized_ir = optimized_ir
        self.attributes = attributes
        self.mode = mode
        self._lock = threading.Lock()
        self._active_calls = 0
        self._retired = False
        self._closed = False

    @property
    def closed(self) -> bool:
        with self._lock:
            return self._closed

    @property
    def active_calls(self) -> int:
        with self._lock:
            return self._active_calls

    def acquire(self) -> bool:
        with self._lock:
            if self._closed:
                return False
            self._active_calls += 1
            return True

    def release(self) -> None:
        dispose = None
        with self._lock:
            self._active_calls -= 1
            if self._active_calls == 0 and self._retired and not self._closed:
                self._closed = True
                dispose = self._tracker
                self._tracker = None
        if dispose is not None:
            dispose.close()

    def retire(self) -> None:
        dispose = None
        with self._lock:
            self._retired = True
            if self._active_calls == 0 and not self._closed:
                self._closed = True
                dispose = self._tracker
                self._tracker = None
        if dispose is not None:
            dispose.close()

    def call(self, args: tuple) -> Fraction | bool:
        if not self.acquire():
            raise _NativeRuntimeFailure("Attempted to call a retired native code unit.")
        boxed_inputs: list[int] = []
        try:
            params = self.signature["params"]
            if len(args) != len(params):
                raise _NativeRuntimeFailure("Argument count mismatch for native callable.")
            c_args = []
            for raw, (_pid, _ptype, _pi64, _pllvm, kind) in zip(args, params):
                if kind == "i64":
                    if isinstance(raw, bool):
                        raise _NativeRuntimeFailure("Boolean passed to integer parameter.")
                    frac = raw if isinstance(raw, Fraction) else Fraction(raw)
                    if frac.denominator != 1 or not (_I64_MIN <= frac.numerator <= _I64_MAX):
                        raise _NativeRuntimeFailure("Input exceeds 64-bit whole-number bounds.")
                    c_args.append(frac.numerator)
                elif kind == "bool":
                    if not isinstance(raw, bool):
                        raise _NativeRuntimeFailure("Non-boolean passed to yes-or-no parameter.")
                    c_args.append(raw)
                elif kind == "rat_ptr":
                    if self._rat_lib is None:
                        raise _NativeRuntimeFailure("In-process exact-rational library is unavailable.")
                    handle = self._rat_lib.box_fraction(Fraction(raw))
                    boxed_inputs.append(handle)
                    c_args.append(handle)
                else:
                    raise _NativeRuntimeFailure(f"Unsupported native parameter kind {kind!r}.")
            err_flag = None
            if self.signature["has_err_out"]:
                err_flag = ctypes.c_uint8(0)
                c_args.append(ctypes.byref(err_flag))
            raw_ret = self._fn(*c_args)
            if err_flag is not None and err_flag.value != 0:
                raise _NativeRuntimeFailure("Native execution reported a runtime failure.")
            ret_kind = self.signature["ret_kind"]
            if ret_kind == "i64":
                return Fraction(int(raw_ret))
            if ret_kind == "bool":
                return bool(raw_ret)
            if ret_kind == "rat_ptr":
                if not raw_ret:
                    raise _NativeRuntimeFailure("Native execution returned null on runtime failure.")
                try:
                    return self._rat_lib.unbox_fraction(int(raw_ret))
                finally:
                    self._rat_lib.destroy(int(raw_ret))
            raise _NativeRuntimeFailure(f"Unsupported native return kind {ret_kind!r}.")
        finally:
            if self._rat_lib is not None:
                for handle in boxed_inputs:
                    self._rat_lib.destroy(handle)
            self.release()


class _InProcessJITEngine:
    def __init__(self):
        self._lock = threading.Lock()
        self._jit = None
        self._tm = None
        self._llvm = None
        self._seq = 0
        self._opt_ir_cache: dict[tuple[str, int], tuple[str, frozenset[str]]] = {}

    def _ensure_ready(self):
        llvm = _import_llvmlite()
        if self._jit is not None:
            return
        llvm.initialize_native_target()
        llvm.initialize_native_asmprinter()
        llvm.check_jit_execution()
        target = llvm.Target.from_default_triple()
        tm = target.create_target_machine(opt=2)
        try:
            jit = llvm.create_lljit_compiler(tm, use_jit_link=False)
        except Exception:
            jit = llvm.create_lljit_compiler(tm, use_jit_link=True)
        self._llvm = llvm
        self._tm = tm
        self._jit = jit

    def compile_module(self, module: Module, *, entry_id: str, optimize: str = "O2") -> _CompiledNativeUnit:
        t0 = time.perf_counter()
        llvm_ir = _validate_inproc_module(module, entry_id)
        signatures = describe_llvm_signatures(module, trap_on_error=False)
        sig = signatures[entry_id]
        entry_symbol = sig["symbol"]
        opt_level = _opt_level_int(optimize)
        ir_key = (hashlib.sha256(llvm_ir.encode("utf-8")).hexdigest(), opt_level)
        with self._lock:
            self._ensure_ready()
            llvm = self._llvm
            cached = self._opt_ir_cache.get(ir_key)
            if cached is not None:
                optimized_ir, needed_rat = cached
                with llvm.parse_assembly(optimized_ir) as parsed:
                    parsed.verify()
            else:
                with llvm.parse_assembly(llvm_ir) as parsed:
                    parsed.verify()
                    declarations = {fn.name for fn in parsed.functions if fn.is_declaration}
                    invalid = declarations - _RAT_SYMBOLS - _INTRINSICS
                    if invalid:
                        raise JITUnsupportedError(
                            "In-process JIT IR contains disallowed external symbols: " + ", ".join(sorted(invalid))
                        )
                    needed_rat = frozenset(declarations & _RAT_SYMBOLS)
                    if opt_level > 0:
                        with llvm.create_pipeline_tuning_options(speed_level=opt_level) as pto:
                            with llvm.create_pass_builder(self._tm, pto) as pb:
                                with pb.getModulePassManager() as mpm:
                                    mpm.run(parsed, pb)
                    optimized_ir = str(parsed)
                if len(self._opt_ir_cache) >= 256:
                    self._opt_ir_cache.pop(next(iter(self._opt_ir_cache)))
                self._opt_ir_cache[ir_key] = (optimized_ir, needed_rat)
            rat_lib = _get_native_rat_lib() if (needed_rat or sig["ret_kind"] == "rat_ptr" or any(p[4] == "rat_ptr" for p in sig["params"])) else None
            builder = llvm.JITLibraryBuilder().add_ir(optimized_ir).export_symbol(entry_symbol)
            if needed_rat:
                addrs = rat_lib.symbol_addresses()
                for name in sorted(needed_rat):
                    builder.import_symbol(name, addrs[name])
            self._seq += 1
            dylib_name = f"es_inproc_{self._seq}"
            tracker = builder.link(self._jit, dylib_name)
            address = tracker[entry_symbol]
            if not address:
                tracker.close()
                raise JITError(f"LLJIT did not export {entry_symbol!r}.")
        ctype_map = {"i64": ctypes.c_int64, "bool": ctypes.c_bool, "rat_ptr": ctypes.c_void_p}
        c_params = [ctype_map[p[4]] for p in sig["params"]]
        if sig["has_err_out"]:
            c_params.append(ctypes.POINTER(ctypes.c_uint8))
        c_ret = ctype_map[sig["ret_kind"]]
        callable_fn = ctypes.CFUNCTYPE(c_ret, *c_params)(address)
        entry_header = next(
            (ln for ln in llvm_ir.splitlines() if ln.startswith(f"define ") and f"@{entry_symbol}(" in ln),
            "",
        )
        attrs = tuple(
            attr for attr in ("nounwind", "willreturn", "memory(none)", "memory(read)")
            if attr in entry_header
        )
        mode = "i64-direct" if (not needed_rat and sig["ret_kind"] != "rat_ptr" and all(p[4] != "rat_ptr" for p in sig["params"])) else "exact-rational"
        return _CompiledNativeUnit(
            tracker=tracker,
            callable_fn=callable_fn,
            signature=sig,
            rat_lib=rat_lib,
            compile_time_s=time.perf_counter() - t0,
            llvm_ir=llvm_ir,
            optimized_ir=optimized_ir,
            attributes=attrs,
            mode=mode,
        )


_ENGINE = _InProcessJITEngine()


class CompiledCallable:
    def __init__(self, name: str, param_names: tuple[str, ...], unit: _CompiledNativeUnit | None, *, fallback=None, status: JITStatus):
        self.name = name
        self.param_names = param_names
        self._unit = unit
        self._fallback = fallback
        self.status = status

    @property
    def is_native(self) -> bool:
        return self._unit is not None and not self._unit.closed

    @property
    def llvm_ir(self) -> str | None:
        return self._unit.llvm_ir if self._unit is not None else None

    @property
    def compile_time_ms(self) -> float | None:
        return self.status.compile_time_ms

    def call(self, *args):
        if self._unit is not None and not self._unit.closed:
            try:
                return self._unit.call(args)
            except _NativeRuntimeFailure:
                if self._fallback is not None:
                    return self._fallback(*args)
                raise
        if self._fallback is not None:
            return self._fallback(*args)
        raise JITError(f"Callable {self.name!r} has no active native or fallback implementation.")

    def close(self) -> None:
        if self._unit is not None:
            self._unit.retire()


def compile_jit_module(module: Module, *, entry_id: str = "main", optimize: str = "O2") -> _CompiledNativeUnit:
    return _ENGINE.compile_module(module, entry_id=entry_id, optimize=optimize)


def compile_jit_callable(program, target_name: str, *, optimize: str = "O2", max_step_budget: int | None = 100_000) -> CompiledCallable:
    from .ir import analyze_callable_steps

    try:
        module, entry_id = lower_callable_target(program, target_name)
    except (UnsupportedSemanticsError, ValueError) as error:
        status = JITStatus(
            name=target_name,
            revision=None,
            native=False,
            mode="interpreter-fallback",
            reason=f"Fell back to the interpreter because native lowering is unsupported: {error}",
        )
        return CompiledCallable(target_name, (), None, status=status)
    if max_step_budget is not None:
        compiler = getattr(program, "compiler", None)
        key = " ".join(target_name.strip().lower().split())
        obj = None
        if compiler is not None:
            proc = compiler.procs.get(key) if hasattr(compiler, "procs") else None
            if proc is not None:
                obj = getattr(proc, "shapes", (proc,))[0]
            elif hasattr(compiler, "workouts"):
                obj = compiler.workouts.get(key)
        if obj is not None:
            budget = analyze_callable_steps(compiler, obj)
            if budget.max_steps is None or budget.max_steps > max_step_budget:
                detail = (
                    f"its upper step bound ({budget.max_steps:,}) exceeds the {max_step_budget:,}-step budget"
                    if budget.max_steps is not None
                    else f"its step count has no known upper bound within the {max_step_budget:,}-step budget"
                )
                status = JITStatus(
                    name=target_name,
                    revision=None,
                    native=False,
                    mode="interpreter-fallback",
                    reason=f"Fell back to the interpreter because {detail}.",
                )
                return CompiledCallable(target_name, (), None, status=status)
    entry_fn = next(fn for fn in module.functions if fn.id == entry_id)
    param_names = tuple(p.id for p in entry_fn.params)
    try:
        unit = _ENGINE.compile_module(module, entry_id=entry_id, optimize=optimize)
    except JITUnavailableError as error:
        status = JITStatus(
            name=target_name,
            revision=None,
            native=False,
            mode="interpreter-fallback",
            reason=f"Fell back to the interpreter because {error}",
        )
        return CompiledCallable(target_name, param_names, None, status=status)
    except (JITUnsupportedError, JITError) as error:
        status = JITStatus(
            name=target_name,
            revision=None,
            native=False,
            mode="interpreter-fallback",
            reason=f"Fell back to the interpreter because in-process JIT refused this callable: {error}",
        )
        return CompiledCallable(target_name, param_names, None, status=status)
    status = JITStatus(
        name=target_name,
        revision=None,
        native=True,
        mode=unit.mode,
        reason=f"Compiled in-process with LLJIT ({unit.mode}).",
        compile_time_ms=round(unit.compile_time_s * 1000.0, 3),
        attributes=unit.attributes,
    )
    return CompiledCallable(target_name, param_names, unit, status=status)


class _WorldJITState:
    def __init__(self):
        self.lock = threading.Lock()
        self.units: dict[tuple[str, int], _CompiledNativeUnit] = {}
        self.statuses: dict[tuple[str, int], JITStatus] = {}
        self.base_invokers: dict[tuple[str, int], object] = {}
        self.wrapped_invokers: dict[tuple[str, int], object] = {}
        self.lowered_modules: dict[tuple[str, int], tuple[Module, str]] = {}
        self.fallback_events: list[JITStatus] = []

    def retire_all(self) -> None:
        with self.lock:
            to_retire = list(self.units.values())
            self.units.clear()
        for unit in to_retire:
            unit.retire()

    def live_unit_count(self) -> int:
        with self.lock:
            return len(self.units)


_WORLD_STATES_LOCK = threading.Lock()
_WORLD_STATES: dict[int, _WorldJITState] = {}


def _world_jit_state(world) -> _WorldJITState:
    wid = id(world)
    with _WORLD_STATES_LOCK:
        state = _WORLD_STATES.get(wid)
        if state is None:
            state = _WorldJITState()
            _WORLD_STATES[wid] = state

            def _cleanup(key=wid, st=state):
                with _WORLD_STATES_LOCK:
                    if _WORLD_STATES.get(key) is st:
                        _WORLD_STATES.pop(key, None)
                st.retire_all()

            weakref.finalize(world, _cleanup)
        return state


def _pinned_revisions_for_slot(world, slot_id: str) -> set[int]:
    pinned: set[int] = set()
    strands = getattr(world, "strands", None)
    if strands is None:
        return pinned
    candidates = []
    for attr in ("all", "strands", "active", "pending", "running"):
        collection = getattr(strands, attr, None)
        if isinstance(collection, (list, tuple, set)):
            candidates.extend(collection)
        elif isinstance(collection, dict):
            candidates.extend(collection.values())
    current = getattr(strands, "current", None)
    if current is not None:
        candidates.append(current)
    for strand in candidates:
        if getattr(strand, "done", False):
            continue
        pins = getattr(strand, "revision_pins", None)
        if isinstance(pins, dict) and slot_id in pins:
            pinned.add(pins[slot_id])
    return pinned


def reconcile_world_jit(world) -> int:
    state = _world_jit_state(world)
    to_retire: list[_CompiledNativeUnit] = []
    with state.lock:
        for (slot_id, rev_id), unit in list(state.units.items()):
            slot = world.revisions.get(slot_id)
            needed = set()
            if slot is not None:
                needed.add(slot.active_rev)
            pending = world.pending_swaps.get(slot_id)
            if pending is not None:
                needed.add(pending)
            trial = world.revision_trials.get(slot_id)
            if trial is not None:
                needed.add(trial.trial_rev)
            needed.update(_pinned_revisions_for_slot(world, slot_id))
            if rev_id not in needed:
                to_retire.append(state.units.pop((slot_id, rev_id)))
    for unit in to_retire:
        unit.retire()
    return len(to_retire)


def jit_statuses_for_world(world) -> tuple[JITStatus, ...]:
    state = _world_jit_state(world)
    with state.lock:
        items = list(state.statuses.values())
        items.extend(state.fallback_events)
    return tuple(items)


_PRE_CHECKER_CACHE_LOCK = threading.Lock()
_PRE_CHECKER_CACHE: dict[tuple[str, str], object] = {}


def _compile_precondition_checker(contract, type_prelude: str):
    cache_key = (contract.contract_sha256, type_prelude)
    with _PRE_CHECKER_CACHE_LOCK:
        cached = _PRE_CHECKER_CACHE.get(cache_key)
        if cached is not None:
            return cached
    from .._revision import _coerce_runtime_value, _format_type, _format_verb_param
    from ..compiler import compile_source
    from ..runtime import Env, no_digit_limit, using_currencies

    params = [_format_verb_param(prep, name, kind) for prep, name, kind in contract.params]
    heading = " ".join([f"To {contract.verb_id}", *params])
    if contract.return_type is not None:
        heading += f", giving ({_format_type(contract.return_type)}):"
    else:
        heading += ":"
    body = []
    for pre in getattr(contract, "pre_texts", ()):
        clause = pre.strip()
        if not clause.lower().startswith("this verb works only when"):
            clause = f"This verb works only when {clause}"
        if not clause.endswith("."):
            clause += "."
        body.append("  " + clause)
    if contract.return_type == "yes or no":
        body.append("  The answer is yes.")
    else:
        body.append("  The answer is 0.")
    lines = [type_prelude.strip(), "", heading, *body] if type_prelude.strip() else [heading, *body]
    program = compile_source("\n".join(lines) + "\n", name="<precondition>", prove=False)
    proc = program.compiler.procs.get(contract.verb_id.lower())
    frozen_params = tuple(proc.params)
    frozen_pre_fns = tuple(getattr(proc, "pre_fns", ()))
    currencies = dict(program.compiler.currencies)
    needs_compiler = any(p.type not in {"number", "yes or no"} for p in frozen_params)
    compiler_ref = program.compiler if needs_compiler else None
    wanted = {p.name.lower() for p in frozen_params}

    def check_and_extract(world, arguments) -> tuple:
        from ..lexer import EnglishError

        if not isinstance(arguments, Mapping):
            raise ValueError("Inputs must be supplied by name in a mapping.")
        normalized = {str(key).strip().lower(): value for key, value in arguments.items()}
        extras = sorted(set(normalized) - wanted)
        missing = [p.name for p in frozen_params if p.name.lower() not in normalized]
        if extras:
            raise ValueError(f"Unexpected values for: {', '.join(extras)}.")
        if missing:
            raise ValueError(f"Missing values for: {', '.join(missing)}.")
        ordered = []
        if frozen_pre_fns:
            frame = Env(world.globals)
            with no_digit_limit(), using_currencies(currencies):
                for p in frozen_params:
                    coerced = _coerce_runtime_value(normalized[p.name.lower()], p.type, currencies, compiler_ref)
                    frame.vars[p.name] = coerced
                    ordered.append(coerced)
                for pre_fn, pre_text in frozen_pre_fns:
                    if not pre_fn(frame):
                        raise EnglishError(
                            f'"{contract.verb_id}" works only when {pre_text}.',
                            stage="run",
                            recoverable=True,
                            teach="promise_precondition",
                        )
        else:
            with no_digit_limit(), using_currencies(currencies):
                for p in frozen_params:
                    ordered.append(_coerce_runtime_value(normalized[p.name.lower()], p.type, currencies, compiler_ref))
        return tuple(ordered)

    with _PRE_CHECKER_CACHE_LOCK:
        _PRE_CHECKER_CACHE[cache_key] = check_and_extract
    return check_and_extract


def _exact_step_charge(budget: StepBudgetInfo, ordered_args: tuple) -> int | None:
    if budget.exact_formula is None:
        return None
    base, terms = budget.exact_formula
    total = base
    for idx, coeff in terms:
        if idx < 0 or idx >= len(ordered_args):
            return None
        val = ordered_args[idx]
        if isinstance(val, bool):
            return None
        frac = val if isinstance(val, Fraction) else Fraction(val)
        if frac.denominator != 1 or frac < 0:
            return None
        total += coeff * frac.numerator
    return total


def _attach_inproc_jit_to_revision(
    world,
    slot_id: str,
    rev_id: int,
    *,
    type_prelude: str = "",
    optimize: str = "O2",
    warn_on_fallback: bool = True,
    only_if_profitable: bool = False,
) -> JITStatus:
    from .._revision import REVISION_STEP_FUEL, _helper_deps_for, register_verified_revision

    slot = world.revisions[slot_id]
    record = slot.revisions[rev_id]
    implementation = record["implementation"]
    effective_prelude = record.get("type_prelude", type_prelude)
    if world.sandboxed:
        return JITStatus(name=slot_id, revision=rev_id, native=False, mode="interpreter",
                         reason="A program run by the sandbox is not compiled to machine code.")
    state = _world_jit_state(world)
    with state.lock:
        already_wrapped = state.wrapped_invokers.get((slot_id, rev_id))
        cached_lowered = state.lowered_modules.get((slot_id, rev_id))
        checked_invoke = state.base_invokers.get((slot_id, rev_id))
        existing_unit = state.units.get((slot_id, rev_id))
        existing_status = state.statuses.get((slot_id, rev_id))
    if (
        already_wrapped is not None
        and record["invoke"] is already_wrapped
        and existing_unit is not None
        and not existing_unit.closed
        and existing_status is not None
    ):
        reconcile_world_jit(world)
        return existing_status
    if already_wrapped is not None and record["invoke"] is already_wrapped and cached_lowered is not None:
        module, entry_id = cached_lowered
        unit = _ENGINE.compile_module(module, entry_id=entry_id, optimize=optimize)
        status = JITStatus(
            name=slot_id,
            revision=rev_id,
            native=True,
            mode=unit.mode,
            reason=f"Compiled in-process with LLJIT ({unit.mode}).",
            compile_time_ms=round(unit.compile_time_s * 1000.0, 3),
            attributes=unit.attributes,
        )
        with state.lock:
            previous_unit = state.units.pop((slot_id, rev_id), None)
            state.units[(slot_id, rev_id)] = unit
            state.statuses[(slot_id, rev_id)] = status
        if previous_unit is not None and previous_unit is not unit:
            previous_unit.retire()
        reconcile_world_jit(world)
        return status
    if checked_invoke is None:
        checked_invoke = record["invoke"]

    def _record_fallback(reason: str, warn_text: str | None = None) -> JITStatus:
        status = JITStatus(
            name=slot_id,
            revision=rev_id,
            native=False,
            mode="interpreter-fallback",
            reason=reason,
        )
        with state.lock:
            state.statuses[(slot_id, rev_id)] = status
        if warn_on_fallback and warn_text:
            warnings.warn(warn_text, RuntimeWarning, stacklevel=3)
        return status

    helper_deps = _helper_deps_for(slot, rev_id)
    live_helper_ids = tuple(h_id for h_id, _, _ in helper_deps)

    try:
        module, entry_id, step_budget = lower_callable_revision_with_budget(
            slot.sealed_contract,
            implementation,
            effective_prelude,
            source_name=f"<{slot_id}:rev{rev_id}>",
            live_helper_ids=live_helper_ids,
        )
    except (UnsupportedSemanticsError, ValueError) as error:
        return _record_fallback(
            f"Fell back to the interpreter because native lowering is unsupported: {error}",
            f"The verified revision remains on the checked interpreter because native lowering is unsupported: {error}",
        )

    if only_if_profitable and not step_budget.has_loop:
        return _record_fallback(
            "Kept on the interpreter because the verb is too short to gain from native code.",
            None,
        )

    if step_budget.max_steps is None:
        return _record_fallback(
            f"Fell back to the interpreter because its step count has no known upper bound within the {REVISION_STEP_FUEL:,}-step budget.",
            "The verified revision remains on the checked interpreter because its step count has no known upper bound.",
        )

    if step_budget.max_steps > REVISION_STEP_FUEL:
        return _record_fallback(
            f"Fell back to the interpreter because its upper step bound ({step_budget.max_steps:,}) exceeds the {REVISION_STEP_FUEL:,}-step budget.",
            f"The verified revision remains on the checked interpreter because its upper step bound ({step_budget.max_steps:,}) exceeds the {REVISION_STEP_FUEL:,}-step budget.",
        )

    try:
        unit = _ENGINE.compile_module(module, entry_id=entry_id, optimize=optimize)
    except JITUnavailableError as error:
        return _record_fallback(
            f"Fell back to the interpreter because optional llvmlite is unavailable ({error}).",
            "The verified revision remains on the checked interpreter because optional llvmlite is unavailable.",
        )
    except (JITUnsupportedError, JITError) as error:
        return _record_fallback(
            f"Fell back to the interpreter because in-process JIT refused this revision: {error}",
            f"The verified revision remains on the checked interpreter because native lowering is unsupported: {error}",
        )

    pre_checker = _compile_precondition_checker(slot.sealed_contract, effective_prelude)
    status = JITStatus(
        name=slot_id,
        revision=rev_id,
        native=True,
        mode=unit.mode,
        reason=f"Compiled in-process with LLJIT ({unit.mode}).",
        compile_time_ms=round(unit.compile_time_s * 1000.0, 3),
        attributes=unit.attributes,
    )
    with state.lock:
        previous_unit = state.units.pop((slot_id, rev_id), None)
        state.units[(slot_id, rev_id)] = unit
        state.statuses[(slot_id, rev_id)] = status
        state.base_invokers[(slot_id, rev_id)] = checked_invoke
        state.lowered_modules[(slot_id, rev_id)] = (module, entry_id)
    if previous_unit is not None and previous_unit is not unit:
        previous_unit.retire()

    def _note_runtime_fallback(world_state: _WorldJITState, reason: str) -> None:
        item = JITStatus(
            name=slot_id,
            revision=rev_id,
            native=False,
            mode="interpreter-fallback",
            reason=reason,
        )
        with world_state.lock:
            if item not in world_state.fallback_events:
                world_state.fallback_events.append(item)

    def invoke_inproc_native(revision_world, arguments, *, nested=False):
        reconcile_world_jit(revision_world)
        if live_helper_ids and any(h_id in revision_world.revision_trials for h_id in live_helper_ids):
            return checked_invoke(revision_world, arguments, nested=nested)
        ordered = pre_checker(revision_world, arguments)
        world_state = _world_jit_state(revision_world)
        strand = revision_world.strands.current if revision_world.strands is not None else None
        fuel_target = strand if strand is not None else revision_world
        remaining = fuel_target.revision_fuel
        charge = None
        if remaining is not None:
            charge = _exact_step_charge(step_budget, ordered)
            if charge is None:
                _note_runtime_fallback(
                    world_state,
                    "Fell back to the interpreter because the verb has branches with different step counts and must track the exact step budget.",
                )
                return checked_invoke(revision_world, arguments, nested=nested)
            if charge > remaining:
                _note_runtime_fallback(
                    world_state,
                    f"Fell back to the interpreter because the call needs {charge:,} steps and only {remaining:,} remain in the step budget.",
                )
                return checked_invoke(revision_world, arguments, nested=nested)
        with world_state.lock:
            active_unit = world_state.units.get((slot_id, rev_id))
        if active_unit is None or active_unit.closed:
            try:
                rebuilt = _ENGINE.compile_module(module, entry_id=entry_id, optimize=optimize)
            except (JITUnavailableError, JITUnsupportedError, JITError) as error:
                _note_runtime_fallback(
                    world_state,
                    f"Fell back to the interpreter on restore because recompilation failed: {error}",
                )
                return checked_invoke(revision_world, arguments, nested=nested)
            with world_state.lock:
                old = world_state.units.pop((slot_id, rev_id), None)
                world_state.units[(slot_id, rev_id)] = rebuilt
                active_unit = rebuilt
            if old is not None and old is not rebuilt:
                old.retire()
        try:
            result = active_unit.call(ordered)
        except _NativeRuntimeFailure as error:
            _note_runtime_fallback(
                world_state,
                f"Fell back to the interpreter after a native runtime failure: {error}",
            )
            return checked_invoke(revision_world, arguments, nested=nested)
        if remaining is not None and charge is not None:
            fuel_target.revision_fuel = remaining - charge
        return result

    record["invoke"] = invoke_inproc_native
    if not register_verified_revision(
        slot, rev_id, implementation, invoke_inproc_native,
        type_prelude=effective_prelude, helper_deps=helper_deps,
    ):
        record["invoke"] = checked_invoke
        register_verified_revision(
            slot, rev_id, implementation, checked_invoke,
            type_prelude=effective_prelude, helper_deps=helper_deps,
        )
        unit.retire()
        with state.lock:
            state.units.pop((slot_id, rev_id), None)
        return _record_fallback(
            "Fell back to the interpreter because the revision certificate could not be updated.",
            "The verified revision remains on the checked interpreter because certification failed.",
        )
    with state.lock:
        state.wrapped_invokers[(slot_id, rev_id)] = invoke_inproc_native
    reconcile_world_jit(world)
    return status


def offer_jit_revision(world, slot_id: str, candidate_source: str, *, type_prelude: str = "", optimize: str = "O2"):
    from .._revision import offer_revision

    offered = offer_revision(world, slot_id, candidate_source, type_prelude=type_prelude)
    if offered.error is not None or offered.revision is None:
        return offered
    _attach_inproc_jit_to_revision(world, slot_id, offered.revision, type_prelude=type_prelude, optimize=optimize)
    return offered


def restore_jit_revision(world, slot_id: str, revision: int, *, optimize: str = "O2") -> str | None:
    from .._revision import restore_revision

    err = restore_revision(world, slot_id, revision)
    if err is not None:
        return err
    slot = world.revisions.get(slot_id)
    if slot is not None and revision in slot.revisions:
        state = _world_jit_state(world)
        with state.lock:
            existing = state.units.get((slot_id, revision))
        if existing is None or existing.closed:
            _attach_inproc_jit_to_revision(
                world, slot_id, revision,
                type_prelude=slot.revisions[revision].get("type_prelude", ""),
                optimize=optimize,
                warn_on_fallback=False,
            )
    return None


def start_jit_trial(
    world,
    slot_id: str,
    candidate_source: str,
    share_percent: int,
    *,
    seed: int = 0,
    type_prelude: str = "",
    optimize: str = "O2",
):
    from .._revision import start_trial_rollout

    result = start_trial_rollout(
        world, slot_id, candidate_source, share_percent, seed=seed, type_prelude=type_prelude
    )
    if result.error is not None or result.revision is None:
        return result
    _attach_inproc_jit_to_revision(world, slot_id, result.revision, type_prelude=type_prelude, optimize=optimize)
    return result


def enable_world_jit(world, *, optimize: str = "O2", only_if_profitable: bool = False) -> tuple[JITStatus, ...]:
    statuses = []
    for slot_id, slot in world.revisions.items():
        rev_id = slot.active_rev
        rec = slot.revisions.get(rev_id)
        if rec is None:
            continue
        statuses.append(
            _attach_inproc_jit_to_revision(
                world, slot_id, rev_id,
                type_prelude=rec.get("type_prelude", ""),
                optimize=optimize,
                warn_on_fallback=False,
                only_if_profitable=only_if_profitable,
            )
        )
    return tuple(statuses)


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
        symbols["es_rat_small"] = self._callback(ctypes.CFUNCTYPE(boolean, ptr, ptr, ptr), self._small)
        symbols["es_rat_floor"] = self._callback(ctypes.CFUNCTYPE(boolean, ptr, ptr), self._floor)
        symbols["es_rat_destroy"] = self._callback(ctypes.CFUNCTYPE(void, ptr), self._destroy)
        symbols["puts"] = self._callback(ctypes.CFUNCTYPE(ctypes.c_int, ptr), self._puts)
        symbols["fflush"] = self._callback(ctypes.CFUNCTYPE(ctypes.c_int, ptr), lambda _: 0)
        symbols["exit"] = self._callback(ctypes.CFUNCTYPE(void, ctypes.c_int), self._exit)
        symbols["es_fail_message"] = self._callback(ctypes.CFUNCTYPE(void, ptr), lambda _msg: self._exit(1))
        symbols["es_fail_value_i64"] = self._callback(ctypes.CFUNCTYPE(void, i64, ptr), lambda _v, _s: self._exit(1))
        symbols["es_fail_value_rat"] = self._callback(ctypes.CFUNCTYPE(void, ptr, ptr), lambda _v, _s: self._exit(1))
        symbols["es_trace_push"] = self._callback(ctypes.CFUNCTYPE(void, ctypes.c_int32), lambda _lid: None)
        symbols["es_trace_pop"] = self._callback(ctypes.CFUNCTYPE(void), lambda: None)
        symbols["es_problem_fail"] = self._callback(ctypes.CFUNCTYPE(void, ctypes.c_int32, ptr, ptr, ptr, ptr), lambda *_a: self._exit(1))
        symbols["es_problem_fail_val_i64"] = self._callback(ctypes.CFUNCTYPE(void, ctypes.c_int32, ptr, i64, ptr, ptr, ptr, ptr), lambda *_a: self._exit(1))
        symbols["es_problem_fail_val_rat"] = self._callback(ctypes.CFUNCTYPE(void, ctypes.c_int32, ptr, ptr, ptr, ptr, ptr, ptr), lambda *_a: self._exit(1))
        symbols["es_problem_fail_field"] = self._callback(ctypes.CFUNCTYPE(void, ctypes.c_int32, ptr, ptr, ptr, ctypes.c_int32, i64, ptr, i64, ptr, ptr, ptr), lambda *_a: self._exit(1))
        symbols["malloc"] = self._callback(ctypes.CFUNCTYPE(ptr, ctypes.c_uint64), self._malloc)
        symbols["free"] = self._callback(ctypes.CFUNCTYPE(void, ptr), self._free)
        return symbols

    def _small(self, address, num_out, den_out):
        if not address or address not in self.values or not num_out or not den_out:
            return False
        v = self.values[address]
        if _I64_MIN <= v.numerator <= _I64_MAX and 1 <= v.denominator <= _I64_MAX:
            ctypes.c_int64.from_address(num_out).value = v.numerator
            ctypes.c_int64.from_address(den_out).value = v.denominator
            return True
        return False

    def _floor(self, address, out):
        if not address or address not in self.values or not out:
            return False
        v = self.values[address]
        return self._new(Fraction(math.floor(v), 1), out)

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
