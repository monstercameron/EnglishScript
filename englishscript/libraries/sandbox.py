from __future__ import annotations

from pathlib import Path

from .. import compile_source, lint, prove_source
from ..lexer import EnglishError
from ..linter import tally
from . import page as page_lib

NAME = "sandbox"

SOURCE = '''
To work out the run output (text) of a source (text) is done by the library.
To work out the run status (text) of a source (text) is done by the library.
To work out the lint report (text) of a source (text) is done by the library.
To work out the proof report (text) of a source (text) is done by the library.
To work out the bundled wording (text, if any) of a path (text) is done by the library.
'''


def _shelf_folder():
    cwd = Path.cwd()
    for candidate in (cwd / "shelf", cwd / "examples", cwd):
        if candidate.is_dir():
            return candidate
    return cwd


def _run_text(source):
    said = []
    refusal = None
    saved_store = dict(page_lib.STORE)
    page_lib._HEADLESS_DEPTH += 1
    try:
        program = compile_source(str(source), folder=_shelf_folder())
        program.run(out=lambda text="": said.append(str(text)), ask=lambda *_: None)
    except EnglishError as error:
        refusal = error.render()
    finally:
        page_lib._HEADLESS_DEPTH -= 1
        page_lib.STORE.clear()
        page_lib.STORE.update(saved_store)
    if refusal is not None:
        if said:
            said.append("")
        said.append(refusal)
        return "refused", "\n".join(said)
    return "ok", "\n".join(said)


def value_run_output(world, source):
    _, output = _run_text(source)
    return output


def value_run_status(world, source):
    status, _ = _run_text(source)
    return status


def value_lint_report(world, source):
    problems = lint(str(source), folder=_shelf_folder())
    parts = [p.render() for p in problems]
    parts.append(tally(problems))
    return "\n\n".join(parts)


def value_proof_report(world, source):
    try:
        results, summary, _ = prove_source(str(source), folder=_shelf_folder())
    except EnglishError as error:
        return error.render()
    lines = []
    for res in results:
        line_obj = getattr(res, "line", None)
        where = f" (line {line_obj.number})" if line_obj is not None else ""
        lines.append(f"[{res.status}]{where} {res.message}")
        if res.hint:
            lines.append("  " + res.hint)
    if summary:
        lines.append("")
        if isinstance(summary, (list, tuple)):
            lines.extend(str(item) for item in summary)
        else:
            lines.append(str(summary))
    return "\n".join(lines) if lines else "No promises in this program."


def value_bundled_wording(world, path):
    rel = str(path).replace("\\", "/").lstrip("/")
    if not rel or "\x00" in rel or ".." in rel.split("/"):
        return None
    for base in (Path.cwd(), _shelf_folder()):
        try:
            resolved_base = base.resolve()
            candidate = (resolved_base / rel).resolve()
            candidate.relative_to(resolved_base)
            if candidate.is_file():
                return candidate.read_text(encoding="utf-8").replace("\r\n", "\n")
        except (OSError, ValueError):
            continue
    return None
