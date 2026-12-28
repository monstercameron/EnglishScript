from __future__ import annotations

import re
from pathlib import Path

from .. import compile_source, explain, lint, prove_source
from ..lexer import EnglishError
from ..linter import tally
from . import _web_style as web_style
from . import page as page_lib

NAME = "sandbox"

SOURCE = '''
To work out the run output (text) of a source (text) is done by the library.
To work out the unproved output (text) of a source (text) is done by the library.
To work out the run status (text) of a source (text) is done by the library.
To work out the lint report (text) of a source (text) is done by the library.
To work out the proof report (text) of a source (text) is done by the library.
To work out the explanation (text) of a source (text) is done by the library.
To work out the section outline (text) of a wording (text) is done by the library.
To work out the bundled wording (text, if any) of a path (text) is done by the library.
'''


def _shelf_folder():
    cwd = Path.cwd()
    for candidate in (cwd / "shelf", cwd / "examples", cwd):
        if candidate.is_dir():
            return candidate
    return cwd


def _run_text(source, prove=True, offline=False):
    said = []
    refusal = None
    saved_store = dict(page_lib.STORE)
    page_lib._HEADLESS_DEPTH += 1
    try:
        program = compile_source(str(source), folder=_shelf_folder(), prove=prove)
        program.run(out=lambda text="": said.append(str(text)), ask=lambda *_: None, offline=offline)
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
    _, output = _run_text(source, offline=world.offline)
    return output


def value_unproved_output(world, source):
    """What the program says, without proving its rules first. They are still checked while it runs."""
    _, output = _run_text(source, prove=False, offline=world.offline)
    return output


def value_run_status(world, source):
    status, _ = _run_text(source, offline=world.offline)
    return status


def value_lint_report(world, source):
    problems = lint(str(source), folder=_shelf_folder())
    parts = [p.render() for p in problems]
    parts.append(tally(problems))
    return "\n\n".join(parts)


def value_proof_report(world, source):
    try:
        results, proved_rules, compiler = prove_source(str(source), folder=_shelf_folder())
    except EnglishError as error:
        return error.render()
    lines = []
    for res in results:
        line_obj = getattr(res, "line", None)
        where = f" (line {line_obj.number})" if line_obj is not None else ""
        lines.append(f"[{res.status}]{where} {res.message}")
        if res.hint:
            lines.append("  " + res.hint)
    for text in proved_rules:
        lines.append(f'[holds] Proved rule: "{text}"')
    for text in compiler.unsettled_rules:
        lines.append(f'[unknown] Can\'t tell for every change: "{text}"')
    if not lines:
        src_text = str(source)
        if any(tok in src_text for tok in ("works only when", "changes only")):
            return "[holds] All compile-time preconditions and frame promises hold."
        return "No promises in this program."
    return "\n".join(lines)


def value_explanation(world, source):
    try:
        return explain(str(source), folder=_shelf_folder())
    except EnglishError as error:
        return error.render()


def value_section_outline(world, wording):
    lines = []
    in_fence = False
    for raw in str(wording).replace("\r\n", "\n").split("\n"):
        stripped = raw.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = re.match(r"^##\s+(.*)$", stripped)
        if not match:
            continue
        title = match.group(1).strip()
        slug = web_style.slugify(title)
        label = re.sub(r"`[^`]*`", "", title).replace("**", "").replace("*", "").strip()
        if label:
            lines.append(f"- [{label}](#{slug})")
    return "\n".join(lines)


def value_bundled_wording(world, path):
    rel = str(path).replace("\\", "/").lstrip("/")
    if not rel or "\x00" in rel or ".." in rel.split("/"):
        return None
    for base in (getattr(world, "folder", None), Path.cwd(), Path.cwd() / "site", _shelf_folder()):
        if base is None:
            continue
        try:
            resolved_base = base.resolve()
            candidate = (resolved_base / rel).resolve()
            candidate.relative_to(resolved_base)
            if candidate.is_file():
                return candidate.read_text(encoding="utf-8").replace("\r\n", "\n")
        except (OSError, ValueError):
            continue
    return None
