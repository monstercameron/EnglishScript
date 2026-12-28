from __future__ import annotations

import json
import re
from contextlib import contextmanager
from pathlib import Path

from .. import _cases, _try_verb, compile_source, explain, lint, prove_source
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
To work out the triable verbs (list of text) of a source (text) is done by the library.
To work out the trial inputs (list of text) of a verb (text) from a source (text) is done by the library.
To work out the trial terms (text) of a verb (text) from a source (text) is done by the library.
To work out the trial result (text) of a verb (text) with an intake (list of text) from a source (text) is done by the library.
To work out the drafted change (text) of a verb (text) with an intake (list of text) for an expectation (text) from a source (text) is done by the library.
To work out the lengthened program (text) of a verb (text) with an intake (list of text) for an expectation (text) from a source (text) is done by the library.
To work out the section outline (text) of a wording (text) is done by the library.
To work out the bundled wording (text, if any) of a path (text) is done by the library.
'''


def _shelf_folder():
    cwd = Path.cwd()
    for candidate in (cwd / "shelf", cwd / "examples", cwd):
        if candidate.is_dir():
            return candidate
    return cwd


def _run_text(source, prove=True):
    said = []
    refusal = None
    saved_store = dict(page_lib.STORE)
    page_lib._HEADLESS_DEPTH += 1
    try:
        program = compile_source(str(source), folder=_shelf_folder(), prove=prove)
        program.run(out=lambda text="": said.append(str(text)), ask=lambda *_: None, sandboxed=True)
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


def value_unproved_output(world, source):
    """What the program says, without proving its rules first. They are still checked while it runs."""
    _, output = _run_text(source, prove=False)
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


@contextmanager
def _apart():
    saved_store = dict(page_lib.STORE)
    page_lib._HEADLESS_DEPTH += 1
    try:
        yield
    except (_try_verb.CannotTry, _cases.Unsupported) as problem:
        said = str(problem).rstrip(".")
        if isinstance(problem, _cases.Unsupported):
            said = f"This can't be written as an example: {said}"
        raise EnglishError(said + ".", stage="run", recoverable=True) from None
    except EnglishError as error:
        raise EnglishError(error.render(), stage="run", recoverable=True) from None
    finally:
        page_lib._HEADLESS_DEPTH -= 1
        page_lib.STORE.clear()
        page_lib.STORE.update(saved_store)


def _form(source, verb):
    compiler = compile_source(str(source), folder=_shelf_folder(), prove=False).compiler
    item = _try_verb.find(compiler, str(verb))
    _try_verb._check(compiler, item)
    return _try_verb.form(compiler, item)


def _drafted(source, verb, intake, expectation):
    row = _try_verb.typed_row(str(source), str(verb), intake, folder=_shelf_folder())
    return _try_verb.draft(str(source), str(verb), row, expected=expectation, folder=_shelf_folder())


def value_triable_verbs(world, source):
    """The program's verbs and worked-out values that can be tried apart from it."""
    with _apart():
        return tuple(_try_verb.triable(compile_source(str(source), folder=_shelf_folder(), prove=False).compiler))


def value_trial_inputs(world, verb, source):
    """A label for each input, in order: its name and what it should be."""
    with _apart():
        return tuple(f"{role['name']} ({role['described']})" for role in _form(source, verb)["roles"])


def value_trial_terms(world, verb, source):
    """The first line of the verb, and when it works."""
    with _apart():
        form = _form(source, verb)
        return "\n".join([form["sentence"], *(f"It works only when {one}." for one in form["works_only_when"])])


def value_trial_result(world, verb, intake, source):
    """The JSON of what was given, what came back, what decided it, and the lines carried out."""
    with _apart():
        row = _try_verb.typed_row(str(source), str(verb), intake, folder=_shelf_folder())
        tried = _try_verb.attempt(str(source), str(verb), [row], folder=_shelf_folder(), prove=False)["rows"][0]
    given = ", ".join(f"{name} {said}" for name, said in zip(row, intake)) or "nothing"
    path = "\n".join(f"line {one['line']}: {one['sentence']}" for one in tried["path"]) or "No line of it was carried out."
    branch, answer = tried["branch"], tried["answer"]
    reason = ((tried["detail"] or "") if answer is None else "It has no lines of its own." if branch is None
              else f"line {branch['line']}, under \"{branch['under']}\"" if branch["under"]
              else f"line {branch['line']}: {branch['sentence']}")
    return json.dumps({"input": given, "result": f"No answer: {tried['status']}" if answer is None else answer["shown"],
                       "reason": reason, "path": path}, ensure_ascii=False)


def value_drafted_change(world, verb, intake, expectation, source):
    """The change that would keep one trial as an example, and what to know about it."""
    with _apart():
        kept = _drafted(source, verb, intake, expectation)
    said = [kept["diff"]]
    if not kept["agrees"]:
        said.append(f"You expect {kept['expected']['shown']}, and it gives {kept['answer']['shown']}, so this example fails for now.")
    if kept["reached_by_test"] is False:
        said.append("The program ends or stops before its examples when it is tested, so a test won't run this one.")
    return "\n\n".join(said)


def value_lengthened_program(world, verb, intake, expectation, source):
    with _apart():
        return _drafted(source, verb, intake, expectation)["after"]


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
