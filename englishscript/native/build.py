from __future__ import annotations

import importlib.util
from importlib import metadata
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .c11 import emit_c11
from .ir import verify_module


class NativeBuildError(RuntimeError):
    pass


@dataclass(frozen=True)
class NativeBuild:
    output: Path
    backend: str
    compiler: str
    command: tuple[str, ...]
    source: Path | None
    diagnostics: str = ""


def _zig_module_available() -> bool:
    try:
        return importlib.util.find_spec("ziglang") is not None
    except (ImportError, ValueError):
        return False


def _find_compiler(compiler: str | os.PathLike[str] | None) -> tuple[str, ...]:
    if compiler is not None:
        candidate = os.fspath(compiler)
        if Path(candidate).is_file():
            resolved = str(Path(candidate).resolve())
            if Path(candidate).stem.casefold() == "zig":
                return resolved, "cc"
            return (resolved,)
        tokens = shlex.split(candidate)
        normalized = tuple(token.casefold() for token in tokens)
        if normalized in {("zig", "cc"), ("zig",)}:
            zig = shutil.which(tokens[0])
            if zig:
                return zig, "cc"
            raise NativeBuildError("A local Zig compiler was not found on PATH.")
        if normalized in {
            ("ziglang",),
            ("python", "-m", "ziglang", "cc"),
            ("python3", "-m", "ziglang", "cc"),
        }:
            if _zig_module_available():
                return sys.executable, "-m", "ziglang", "cc"
            raise NativeBuildError("The ziglang Python package is not installed in this interpreter.")
        resolved = shutil.which(candidate)
        if resolved:
            return (resolved,)
        raise NativeBuildError(f"The selected native compiler does not exist: {candidate}")
    for name in ("clang", "clang.exe"):
        resolved = shutil.which(name)
        if resolved:
            return (resolved,)
    if os.name == "nt":
        candidate = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "LLVM" / "bin" / "clang.exe"
        if candidate.is_file():
            return (str(candidate),)
    zig = shutil.which("zig")
    if zig:
        return zig, "cc"
    if _zig_module_available():
        return sys.executable, "-m", "ziglang", "cc"
    raise NativeBuildError("No local Clang or Zig compiler was found. Install one or pass compiler= with its path.")


def _is_zig(compiler: tuple[str, ...]) -> bool:
    if len(compiler) > 1 and compiler[-1] == "cc":
        return True
    return Path(compiler[0]).stem.casefold() == "zig"


def _is_msvc_target(target: str | None) -> bool:
    if target is None:
        return os.name == "nt"
    lowered = target.casefold()
    return "windows" in lowered and "msvc" in lowered


def _runtime_dir() -> Path:
    package_dir = Path(__file__).resolve().parents[1]
    packaged = package_dir / "_runtime"
    if packaged.is_dir():
        return packaged
    try:
        distribution = metadata.distribution("englishscript")
        has_record = any(str(path).endswith(".dist-info/RECORD") for path in distribution.files or ())
        installed = Path(distribution.locate_file("englishscript")).resolve() if has_record else None
    except metadata.PackageNotFoundError:
        installed = None
    if installed == package_dir:
        return packaged
    root = package_dir.parent
    if (root / "pyproject.toml").is_file() and (root / "runtime" / "es_rat.c").is_file():
        return root / "runtime"
    return packaged


def _module_types(module) -> set[str]:
    types = set()
    for function in module.functions:
        types.add(function.return_type)
        types.update(value.type for value in function.params)
        for block in function.blocks:
            for instruction in block.instructions + (block.terminator,):
                if instruction.result is not None:
                    types.add(instruction.result.type)
                types.update(operand.type for operand in instruction.operands if hasattr(operand, "type"))
                types.update(value.type for _, value in instruction.incoming)
    return types


def build_native(
    module,
    output: str | os.PathLike[str],
    *,
    backend: str = "c11",
    compiler: str | os.PathLike[str] | None = None,
    target: str | None = None,
    optimize: str = "O0",
    source_output: str | os.PathLike[str] | None = None,
    report_perf: bool = False,
) -> NativeBuild:
    if backend not in {"c11", "llvm"}:
        raise NativeBuildError(f"Unsupported native backend: {backend}")
    if optimize not in {"O0", "O1", "O2", "O3", "Os", "Oz"}:
        raise NativeBuildError(f"Unsupported optimization level: {optimize}")
    verify_module(module)
    if backend == "c11":
        source_text = emit_c11(module)
        suffix = ".c"
    else:
        from .llvm import emit_llvm
        source_text = emit_llvm(module)
        suffix = ".ll"
    output_path = Path(output).expanduser().resolve()
    source_path = Path(source_output).expanduser().resolve() if source_output is not None else None
    if source_path is not None and source_path == output_path:
        raise NativeBuildError("The generated source and executable cannot use the same output path.")
    compiler_argv = _find_compiler(compiler)
    zig = _is_zig(compiler_argv)
    compiler_path = compiler_argv[0]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if source_path is not None:
        source_path.parent.mkdir(parents=True, exist_ok=True)
        source_path.write_text(source_text, encoding="utf-8", newline="\n")
    with tempfile.TemporaryDirectory(prefix=".englishscript-native-", dir=output_path.parent) as temp:
        input_path = Path(temp) / f"module{suffix}"
        compiled_path = Path(temp) / output_path.name
        input_path.write_text(source_text, encoding="utf-8", newline="\n")
        command = [*compiler_argv, f"-{optimize}"]
        if report_perf:
            passes = "(loop-vectorize|slp-vectorizer|loop-parallelize)"
            command.extend(f"-{flag}={passes}" for flag in ("Rpass", "Rpass-missed", "Rpass-analysis"))
        if target:
            command.extend(["-target", target] if zig else [f"--target={target}"])
        if backend == "llvm":
            command.append("-Wno-override-module")
        command.append(str(input_path))
        if backend == "llvm":
            if not any(fn.name == "main" and fn.return_type == "nothing" and not fn.params for fn in module.functions):
                raise NativeBuildError("Native LLVM build currently requires one parameterless main entrypoint that returns nothing.")
            value_types_preview = _module_types(module)
            has_rat_runtime = bool(value_types_preview & {"number", "percent", "money"})
            harness_lines = [
                "#include <stdbool.h>",
                "#include <stdint.h>",
                "#include <stdio.h>",
                "#include <stdlib.h>",
                "extern void es_main(void);",
                "void es_fail_message(const char *msg) {",
                "  if (msg != NULL) { fputs(msg, stderr); fputc('\\n', stderr); fflush(stderr); }",
                "  exit(1);",
                "}",
                "void es_fail_value_i64(int64_t val, const char *suffix) {",
                "  fprintf(stderr, \"%lld%s\\n\", (long long)val, suffix != NULL ? suffix : \"\");",
                "  fflush(stderr);",
                "  exit(1);",
                "}",
            ]
            if has_rat_runtime:
                harness_lines.extend([
                    "typedef struct es_rat es_rat_t;",
                    "extern bool es_rat_format(const es_rat_t *value, char *buffer, int64_t capacity, int64_t *required);",
                    "void es_fail_value_rat(const es_rat_t *val, const char *suffix) {",
                    "  int64_t req = 0;",
                    "  if (val != NULL) es_rat_format(val, NULL, 0, &req);",
                    "  if (req > 0) {",
                    "    char *buf = (char *)malloc((size_t)req);",
                    "    if (buf != NULL && es_rat_format(val, buf, req, &req)) {",
                    "      fprintf(stderr, \"%s%s\\n\", buf, suffix != NULL ? suffix : \"\");",
                    "    }",
                    "    free(buf);",
                    "  }",
                    "  fflush(stderr);",
                    "  exit(1);",
                    "}",
                ])
            harness_lines.append("int main(void) { es_main(); return 0; }")
            harness = Path(temp) / "entrypoint.c"
            harness.write_text("\n".join(harness_lines) + "\n", encoding="utf-8", newline="\n")
            command.append(str(harness))
        if _is_msvc_target(target) and not zig:
            command.append("-Wl,/subsystem:console")
        runtime_dir = _runtime_dir()
        value_types = _module_types(module)
        runtime_sources = []
        if any(ins.opcode == "parallel_sum" for fn in module.functions for block in fn.blocks for ins in block.instructions):
            if backend != "c11":
                raise NativeBuildError("Parallel counted reductions currently require the C11 backend.")
            runtime_sources.append(runtime_dir / "es_parallel.c")
        if value_types & {"number", "percent", "money"}:
            runtime_sources.append(runtime_dir / "es_rat.c")
        if "money" in value_types:
            runtime_sources.append(runtime_dir / "es_money.c")
        missing = [path.name for path in runtime_sources if not path.is_file()]
        if missing:
            raise NativeBuildError(f"The native runtime source is missing: {', '.join(missing)}.")
        command.extend(str(path) for path in runtime_sources)
        command.extend(["-o", str(compiled_path)])
        try:
            result = subprocess.run(command, capture_output=True, text=True, check=False)
        except OSError as error:
            raise NativeBuildError(f"Could not run the native compiler: {error}") from error
        if result.returncode:
            details = "\n".join(part for part in (result.stdout.strip(), result.stderr.strip()) if part)
            raise NativeBuildError(f"Native compilation failed with exit code {result.returncode}.\n{details}")
        compiled_path.replace(output_path)
    diagnostics = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part and part.strip())
    return NativeBuild(output_path, backend, compiler_path, tuple(command), source_path, diagnostics)
