from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .._shown import holds_private
from ..compiler import compile_file
from ..lexer import EnglishError
from ..project import ProjectError, load_project
from .build import NativeBuildError, build_native
from .c11 import C11EmissionError, emit_c11
from .ir import IRValidationError, UnsupportedSemanticsError, lower_program
from .lean import LeanNativeError
from .llvm import LLVMEmissionError, emit_llvm
from .report import render_performance_report


def _resolve_source(source: str) -> Path:
    path = Path(source).expanduser().resolve()
    if path.is_dir():
        return path
    if not path.exists():
        raise FileNotFoundError(f"The source or project does not exist: {source}")
    return path


def _load_program(source: Path):
    if source.is_dir() or source.name.casefold() == "project.english":
        project = load_project(source if source.is_dir() else source.parent)
        if "main" not in project.programs:
            declared = ", ".join(sorted(project.programs)) or "none"
            raise ProjectError(f"The project has no main program. Declared programs: {declared}.")
        selected = project.programs["main"]
        program = compile_file(selected)
        protected = [project.root / "project.english", *project.programs.values(), *_program_sources(program)]
        return program, selected, protected
    if source.suffix.casefold() != ".english":
        raise ProjectError("Native source must be a .english file, a project folder, or project.english.")
    program = compile_file(source)
    return program, source, [source, *_program_sources(program)]


def _program_sources(program) -> list[Path]:
    chapters = getattr(getattr(program, "compiler", None), "chapters", {})
    return [Path(path) for path in chapters]


def _same_file(left: Path, right: Path) -> bool:
    try:
        if os.path.samefile(left, right):
            return True
    except OSError:
        pass
    return left.resolve(strict=False) == right.resolve(strict=False)


def _check_destinations(inputs, output, emitted_source, emitted_object=None):
    destinations = []
    for label, raw in (("executable", output), ("emitted source", emitted_source), ("emitted object", emitted_object)):
        if raw is None:
            continue
        target = Path(raw).expanduser()
        for source in inputs:
            if _same_file(target, source):
                raise NativeBuildError(f"The {label} path would overwrite the EnglishScript source: {source}")
        for previous_label, previous in destinations:
            if _same_file(target, previous):
                raise NativeBuildError(f"The {label} path aliases the {previous_label} path: {target}")
        destinations.append((label, target))


def _emit(module, backend: str) -> str:
    if backend == "c11":
        return emit_c11(module)
    return emit_llvm(module)


def _build_with_lean(args, program, program_path):
    from .lean_program import build_lean_program, emit_lean_program, render_checks

    if holds_private(program.compiler):
        raise ProjectError("The Lean build can't yet keep private values out of its messages. Build this program "
                           "without --backend.")
    for given, option in ((args.compiler, "--compiler"), (args.target, "--target"),
                          (args.optimize != "O0", "--optimize"), (args.report_perf, "--report-perf"),
                          (args.emit_object, "--emit-object")):
        if given:
            raise ProjectError(f"{option} can't be used with --backend lean, because Lean chooses its own compiler.")
    if not args.output:
        source, _ = emit_lean_program(program, program_path)
        Path(args.emit_source).expanduser().write_text(source, encoding="utf-8")
        print(f"Wrote Lean source to {args.emit_source}. Its proofs haven't been checked yet.")
        return 0
    build = build_lean_program(program, args.output, source_name=program_path, source_output=args.emit_source)
    print(f"Built Lean program at {build.output}.")
    print(render_checks(build.checks))
    return 0


def _whole_program(program, source_name):
    """The C source of a whole program and the runtime files it needs, in columns where they pay."""
    from ._c_runtime import COLUMN_RUNTIME, PROGRAM_RUNTIME
    from ._columns import column_program
    from .c_program import emit_c_program

    columns = None if holds_private(program.compiler) else column_program(program, source_name)
    if columns:
        return columns.c11_source, COLUMN_RUNTIME
    return emit_c_program(program, source_name), PROGRAM_RUNTIME


def _build_whole_program(args, program, shown_name):
    from ._c_runtime import build_source

    source, runtime = _whole_program(program, shown_name)
    if not args.output:
        target = Path(args.emit_source).expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source, encoding="utf-8", newline="\n")
        print(f"Wrote C11 source to {target}.")
        return 0
    output, _ = build_source(source, runtime, args.output, compiler=args.compiler, target=args.target,
                             optimize=args.optimize, source_output=args.emit_source)
    print(f"Built C11 program at {output}.")
    return 0


def _lower(args, program, program_path):
    """The program for the optimizing backends, or None if only the whole-program translation takes it."""
    if holds_private(program.compiler):
        if args.backend != "c11" or args.workers > 1 or args.emit_object or args.report_perf:
            raise UnsupportedSemanticsError(
                "Only the plain C11 build keeps private values out of its messages. Build this program without "
                "--backend, --workers, --emit-object and --report-perf.")
        return None
    try:
        return lower_program(program, source_name=str(program_path), parallel_workers=args.workers,
                             fold_constants=args.optimize != "O0")
    except UnsupportedSemanticsError:
        if args.backend != "c11" or args.workers > 1 or args.emit_object or args.report_perf:
            raise
        return None


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(
        prog="python -m englishscript native",
        description="Lower one EnglishScript program to native IR and build it with Clang or Zig.",
    )
    parser.add_argument("source", help="a .english file, project folder, or project.english")
    parser.add_argument("-o", "--output", help="path for the native executable")
    parser.add_argument("--backend", choices=("c11", "llvm", "lean"), default="c11",
                        help="lean leaves out only the checks that Lean proves unnecessary")
    parser.add_argument("--workers", type=int, default=0, help="use up to 64 workers for eligible C11 counted sums")
    parser.add_argument("--compiler", help="Clang or Zig compiler name or executable path")
    parser.add_argument("--target", help="Clang or Zig target triple")
    parser.add_argument("--optimize", choices=("O0", "O1", "O2", "O3", "Os", "Oz"), default="O0")
    parser.add_argument("--emit-source", metavar="PATH", help="write generated C11 or LLVM source")
    parser.add_argument("--emit-object", metavar="PATH", help="write a host native object file directly via optional llvmlite")
    parser.add_argument("--report-perf", action="store_true", help="report native IR facts and compiler optimization remarks")
    parser.add_argument("--json", action="store_true", help="say a refusal as data")
    args = parser.parse_args(argv)
    if not args.output and not args.emit_source and not args.emit_object:
        parser.error("-o/--output is required unless --emit-source or --emit-object is used")

    try:
        source = _resolve_source(args.source)
        program, program_path, protected_sources = _load_program(source)
        _check_destinations(protected_sources, args.output, args.emit_source, args.emit_object)
        if not 0 <= args.workers <= 64 or (args.workers > 1 and args.backend != "c11"):
            raise ProjectError("Choose 0 through 64 workers. Parallel sums require the C11 backend.")
        if args.backend == "lean":
            return _build_with_lean(args, program, program_path)
        module = _lower(args, program, program_path)
        if module is None:
            return _build_whole_program(args, program, args.source if program_path == source else str(program_path))
        if args.emit_object:
            from .jit import JITError, write_object
            obj_opt = args.optimize if args.optimize in {"O0", "O1", "O2", "O3"} else "O2"
            try:
                obj_path = write_object(module, args.emit_object, optimize=obj_opt, triple=args.target)
            except JITError as error:
                raise NativeBuildError(str(error)) from error
            print(f"Wrote native object file to {obj_path}.")
        if args.emit_source and not args.output:
            generated = _emit(module, args.backend)
            target = Path(args.emit_source).expanduser().resolve()
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(generated, encoding="utf-8", newline="\n")
            print(f"Wrote {args.backend.upper()} source to {target}.")
        if not args.output:
            if args.report_perf:
                print()
                print(render_performance_report(module, backend="llvm" if args.emit_object and not args.emit_source else args.backend,
                                                optimize=args.optimize, compiler=args.compiler, compiled=False, program=program))
            return 0
        build = build_native(
            module,
            args.output,
            backend=args.backend,
            compiler=args.compiler,
            target=args.target,
            optimize=args.optimize,
            source_output=args.emit_source,
            report_perf=args.report_perf,
        )
        print(f"Built {build.backend.upper()} program at {build.output}.")
        if args.report_perf:
            print()
            generated_source = next((part for part in build.command
                                     if Path(part).name in {"module.c", "module.ll"}), None)
            print(render_performance_report(module, backend=build.backend, optimize=args.optimize,
                                            compiler=build.compiler,
                                            diagnostics=getattr(build, "diagnostics", ""), compiled=True,
                                            generated_source=generated_source, program=program))
        return 0
    except EnglishError as error:
        print("\n" + error.render(args.source), file=sys.stderr)
        return 1
    except (OSError, ProjectError, NativeBuildError, IRValidationError,
            UnsupportedSemanticsError, C11EmissionError, LLVMEmissionError, LeanNativeError) as error:
        print(f"Native build error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
