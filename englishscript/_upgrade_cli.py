from __future__ import annotations

import argparse
import difflib
import json
from pathlib import Path
import re
import sys

from ._chapter_pin import canonical_chapter_pin
from ._staged_migration import (
    StagedMigrationError,
    _check_reactive_candidate,
    _reaction_blocks,
    stage_reaction_upgrade,
)
from .compiler import compile_source


def _read_chapter(value):
    path = Path(value)
    try:
        absolute = path.absolute()
        current = Path(absolute.anchor)
        for component in absolute.parts[1:]:
            current = current / component
            is_junction = getattr(current, "is_junction", lambda: False)()
            if current.is_symlink() or is_junction:
                raise StagedMigrationError(f"Chapter path must not contain links or junctions: {value}")
        resolved = path.resolve(strict=True)
    except StagedMigrationError:
        raise
    except (OSError, RuntimeError) as error:
        raise StagedMigrationError(f"Cannot read chapter {value}: {error}") from None
    if not resolved.is_file():
        raise StagedMigrationError(f"Chapter path is not a regular file: {value}")
    try:
        source = resolved.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as error:
        raise StagedMigrationError(f"Cannot read chapter {value}: {error}") from None
    if any(re.match(r"\s*use(?:\s|$)", line, re.I) for line in source.splitlines()):
        raise StagedMigrationError("A reactive upgrade supports self-contained chapters without imports.")
    return source


def _candidate_preflight(source, name):
    try:
        program = compile_source(source)
    except StagedMigrationError:
        raise
    except Exception as error:
        raise StagedMigrationError(f"The {name} chapter could not be compiled: {error}") from None
    try:
        _check_reactive_candidate(program)
    except StagedMigrationError:
        raise
    except Exception as error:
        raise StagedMigrationError(f"The {name} chapter has invalid reactive initialization: {error}") from None
    return program


def _report(program, world, candidate_source, candidate_program, reaction_index, expected_pin):
    source = program.compiler.main.source
    source_pin = canonical_chapter_pin(source)
    proposal = stage_reaction_upgrade(program, world,
                                      expected_pin if expected_pin is not None else source_pin, candidate_source,
                                      reaction_index, candidate_program=candidate_program)
    candidate_pin = canonical_chapter_pin(candidate_source)
    old_block = _reaction_blocks(source)[1][reaction_index]
    new_block = _reaction_blocks(candidate_source)[1][reaction_index]
    change = "".join(difflib.unified_diff(old_block, new_block,
                                          fromfile="current reaction", tofile="candidate reaction"))
    return {
        "status": "ready",
        "reaction": reaction_index + 1,
        "source_pin": source_pin,
        "candidate_pin": candidate_pin,
        "change": change,
        "activated": False,
        "files_changed": False,
        "proposal": "staged in memory; no live program was replaced",
    }, proposal


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m englishscript check-upgrade")
    parser.add_argument("current")
    parser.add_argument("candidate")
    parser.add_argument("--reaction", type=int, required=True, help="one-based reaction number")
    parser.add_argument("--pin", dest="expected_pin", help="expected SHA-256 pin of the current chapter")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)
    try:
        if args.reaction < 1:
            raise StagedMigrationError("--reaction must be a positive one-based reaction number.")
        current_source = _read_chapter(args.current)
        candidate_source = _read_chapter(args.candidate)
        current_program = _candidate_preflight(current_source, "current")
        candidate_program = _candidate_preflight(candidate_source, "candidate")
        output = []
        errors = []
        try:
            current_world = current_program.run(out=output.append, err=errors.append,
                                                ask=lambda _question: None, testing=True)
        except Exception as error:
            raise StagedMigrationError(f"The current chapter initialization failed safely: {error}") from None
        if output or errors or current_world.model_tainted:
            raise StagedMigrationError("The current chapter produced output, error output, or used a model during validated initialization.")
        result, _proposal = _report(current_program, current_world, candidate_source, candidate_program,
                                    args.reaction - 1, args.expected_pin)
    except StagedMigrationError as error:
        if args.as_json:
            print(json.dumps({"status": "refused", "reason": str(error)}, ensure_ascii=False))
        else:
            print(f"Upgrade refused: {error}", file=sys.stderr)
        return 2
    if args.as_json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(f"Reaction {result['reaction']} passed its checks.")
        print(f"Current pin:   {result['source_pin']}")
        print(f"Candidate pin: {result['candidate_pin']}")
        print(result["change"], end="")
        print("Your running program and files are unchanged.")
    return 0
