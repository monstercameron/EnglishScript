from __future__ import annotations

import hashlib
import os
import subprocess
import tempfile
from pathlib import Path

from .build import NativeBuildError, _find_compiler, _is_msvc_target, _is_zig, _runtime_dir

COLUMN_RUNTIME = ("libesrt.c", "es_rat.c", "es_money.c")
PROGRAM_PARTS = ("es_program", "es_program_asking", "es_program_choices", "es_program_libraries",
                 "es_program_reactions", "es_program_text", "es_program_time", "es_program_undoing", "es_program_units")
PROGRAM_RUNTIME = ("es_rat.c", "es_pool.c", *(f"{part}.c" for part in PROGRAM_PARTS))


def runtime_sources(names=None):
    folder = _runtime_dir()
    files = [folder / name for name in names or PROGRAM_RUNTIME]
    missing = [path.name for path in files if not path.is_file()]
    if missing:
        raise NativeBuildError(f"The native runtime source is missing: {', '.join(missing)}.")
    return folder, files


def run_compiler(command):
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False)
    except OSError as error:
        raise NativeBuildError(f"Could not run the native compiler: {error}") from error
    if result.returncode:
        raise NativeBuildError(f"Native compilation failed with exit code {result.returncode}.\n"
                               f"{(result.stdout + result.stderr).strip()}")
    return result.stdout


def cache_folder():
    if os.name == "nt":
        root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        root = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    folder = root / "englishscript" / "native-cache"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def compiled_runtime(command, names):
    """The C runtime compiled with this command, kept between builds; its sources if nothing can be kept."""
    folder, files = runtime_sources(names)
    try:
        cache = cache_folder()
    except OSError:
        return files
    shared = hashlib.sha256("\0".join([*command, run_compiler([*command, "--version"])]).encode("utf-8"))
    for header in sorted(folder.glob("*.h")):
        shared.update(header.read_bytes())
    return [compiled(command, folder, source, cache, shared.copy()) for source in files]


def compiled(command, folder, source, cache, key):
    key.update(source.read_bytes())
    kept = cache / f"{source.stem}-{key.hexdigest()[:32]}.o"
    if not kept.is_file():
        with tempfile.TemporaryDirectory(prefix=".build-", dir=cache) as temporary:
            made = Path(temporary) / kept.name
            run_compiler([*command, "-I", str(folder), "-c", str(source), "-o", str(made)])
            os.replace(made, kept)
    return kept


def build_source(source, names, output, *, compiler=None, target=None, optimize="O2", source_output=None,
                 flags=()):
    """Compile C source with the named runtime files; the finished path and the command that made it."""
    chosen = _find_compiler(compiler)
    command = [*chosen, "-std=gnu11", f"-{optimize}", *flags]
    if target:
        command += ["-target", target] if _is_zig(chosen) else [f"--target={target}"]
    if "es_pool.c" in names and not (target and "windows" in target.lower()) and os.name != "nt":
        command.append("-pthread")
    output = Path(output).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    if source_output is not None:
        Path(source_output).expanduser().write_text(source, encoding="utf-8", newline="\n")
    runtime = compiled_runtime(command, names)
    with tempfile.TemporaryDirectory(prefix=".englishscript-native-", dir=output.parent) as temporary:
        written, built = Path(temporary) / "program.c", Path(temporary) / output.name
        written.write_text(source, encoding="utf-8", newline="\n")
        command += ["-I", str(_runtime_dir()), str(written), *map(str, runtime), "-o", str(built)]
        if _is_msvc_target(target) and not _is_zig(chosen):
            command.append("-Wl,/subsystem:console")
        run_compiler(command)
        os.replace(built, output)
    return output, tuple(command)
