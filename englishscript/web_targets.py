from __future__ import annotations

import asyncio
import concurrent.futures
import html
import json
import re
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path, PurePosixPath
from typing import Iterable

from . import _hybrid, app_builder, compile_source, prover
from . import _omission
from . import _shown
from .compiler import article, base, is_opt
from .lexer import EnglishError, Line
from .libraries import _web_style as web_style
from .libraries import page as page_lib
from .runtime import Thing


@dataclass(frozen=True)
class BuildArtifact:
    files: dict[str, bytes]
    routes: tuple[str, ...]
    target: str
    warnings: tuple[str, ...]
    notes: tuple[str, ...] = ()


_VOID_TAGS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
})

_INTERACTIVE_WIDGET_KINDS = frozenset({
    "button", "field", "editor", "toggle", "checkbox", "slider", "menu", "card", "canvas",
})

_AI_LINE_RE = re.compile(
    r"^\s*(?:Judge|Ask\s+the\s+model|Recognize|Assess|Compare|Rank|Extract|Compose|Propose|Interpret)\b"
    r"(?!(?:\s+(?!(?:whether|if|how|the|an?|each|every|it|this|that)\b)[A-Za-z]+)?\s+is\s+\"[^\"]*\"\.?\s*$)",
    re.IGNORECASE,
)

_ASK_PERSON_RE = re.compile(r"^\s*Ask\b", re.IGNORECASE)
_ASK_WEB_RE = re.compile(r"^\s*Ask\s+the\s+web\b", re.IGNORECASE)
_SEND_WEB_RE = re.compile(r"^\s*Send\b.+\bto\b", re.IGNORECASE)
_WHENEVER_RE = re.compile(r"^\s*Whenever\b", re.IGNORECASE)
_FIRST_TIME_RE = re.compile(r"\s*,\s*only\s+the\s+first\s+time(?:\s+for\s+each\s+.+)?$", re.IGNORECASE)
_FIND_RE = re.compile(r"^\s*Find\b.+\bwhere\s*:", re.IGNORECASE)
_PGRE_RE = re.compile(
    r"^\s*(?:Verify\b.+\bas\s+a\s+rewrite\s+of\b|Install\b.+\bfor\b|"
    r"Ask\s+the\s+model\s+for\s+a\s+verified\b|Mount\b)",
    re.IGNORECASE,
)
_AT_ROUTE_RE = re.compile(r'^\s*At\s+"([^"]+)"(?:\s*,\s*when\b[^:]*)?\s*:', re.IGNORECASE)
_DEPENDING_RE = re.compile(r"^\s*Depending\s+on\s+(.+?)\s*:\s*$", re.IGNORECASE)
_FOR_ROUTE_RE = re.compile(r'^\s*For\s+"(/[^"]*)"\s*:\s*$', re.IGNORECASE)
_USING_HANDLER_RE = re.compile(r"^\s*Using\b.+\bas\s+the\b.+:\s*$", re.IGNORECASE)
_AUTHORITY_RE = re.compile(
    r"^\s*(?:Acting\s+as\b.+:|Nobody\s+may\b|No\s+model\s+may\b|Only\b.+\bmay\b)",
    re.IGNORECASE,
)
_TIMED_RE = re.compile(
    r"^\s*(?:Wait\b|Meanwhile\s*:|At\s+the\s+same\s+time\s*:|Whichever\s+succeeds\s+first\s*:|Every\b.+:|"
    r"For\s+each\b.+\bat\s+the\s+same\s+time\s*:|Try\b.+\b(?:within|waiting)\b.+:)",
    re.IGNORECASE,
)
_TIMED_OPAQUE_REASONS = frozenset({
    '"Wait"',
    '"Meanwhile"',
    '"At the same time"',
    '"For each ... at the same time"',
    '"Every"',
    '"Whichever succeeds first"',
})


def _normalize_route(path: str) -> str:
    text = str(path or "").strip()
    if text.startswith("#"):
        text = text[1:]
    if not text or text == "/":
        return "/"
    if not text.startswith("/"):
        text = "/" + text
    while "//" in text:
        text = text.replace("//", "/")
    if len(text) > 1 and text.endswith("/"):
        text = text[:-1]
    return text


def _route_to_html_path(route: str) -> str:
    clean = _normalize_route(route)
    if clean == "/":
        return "index.html"
    segments = [seg for seg in clean.lstrip("/").split("/") if seg and seg not in (".", "..")]
    if not segments:
        return "index.html"
    return "/".join(segments) + "/index.html"


def _root_prefix_for_file(rel_html_path: str) -> str:
    depth = rel_html_path.count("/")
    return "../" * depth


def _hybrid_payload_name(name: str | None) -> str:
    raw = str(name or "app.english").replace("\\", "/")
    clean = PurePosixPath(raw).name
    if not clean or clean in (".", "..") or "\0" in raw:
        raise ValueError("The hybrid app name must be a plain file name.")
    return clean


def _hybrid_payload_chapters(chapters: dict[str, str]) -> dict[str, str]:
    safe = {}
    for raw_name, source in chapters.items():
        raw = str(raw_name).replace("\\", "/")
        parts = raw.split("/")
        path = PurePosixPath(raw)
        if (
            not raw
            or "\0" in raw
            or path.is_absolute()
            or re.match(r"^[A-Za-z]:", raw)
            or any(part in ("", ".", "..") for part in parts)
        ):
            raise ValueError("A hybrid chapter path must be a safe relative path.")
        clean = path.as_posix()
        if clean in safe:
            raise ValueError("Hybrid chapter paths must be unique after normalization.")
        safe[clean] = source
    return safe


def _hybrid_allowed_hosts(allow_hosts: Iterable[str] | None) -> list[str] | None:
    if allow_hosts is None:
        return None
    hosts = set()
    for raw_host in allow_hosts:
        host = str(raw_host).strip().lower().strip("[]").rstrip(".")
        if not host or any(char.isspace() or char in "/\\?#@" for char in host):
            raise ValueError("Hybrid web access needs host names without paths or credentials.")
        hosts.add(host)
    return sorted(hosts)


def _held_by(thing):
    """The element this one stands in. A program's own kind may have a row that is a number."""
    holders = (thing.fields.get(name) for name in ("panel", "table", "row", "menu"))
    return next((holder for holder in holders if isinstance(holder, Thing)), None)


def _confidential_page_text_state(world) -> tuple[bool, bool]:
    has_text = False
    has_visible_text = False
    for things in getattr(world, "things", {}).values():
        for thing in things:
            if thing.removed:
                continue
            current = thing
            omitted = False
            confidential = False
            seen = set()
            while current is not None and current.serial not in seen:
                seen.add(current.serial)
                if _omission.is_confidential_panel_thing(world, current):
                    confidential = True
                if "omitted" in current.marks:
                    omitted = True
                current = _held_by(current)
            if not confidential:
                continue
            if any(
                _contains_serialized_text(value)
                for field, value in thing.fields.items()
                if field not in ("panel", "table", "row", "menu", "format")
                and not str(field).startswith("\0")
            ):
                has_text = True
                if not omitted:
                    has_visible_text = True
    return has_text, has_visible_text


def _omitted_page_text_state(world) -> bool:
    for things in getattr(world, "things", {}).values():
        for thing in things:
            if thing.removed:
                continue
            current = thing
            omitted = False
            seen = set()
            while current is not None and current.serial not in seen:
                seen.add(current.serial)
                omitted = omitted or "omitted" in current.marks
                current = _held_by(current)
            if omitted and any(
                _contains_serialized_text(value)
                for field, value in thing.fields.items()
                if field not in ("panel", "table", "row", "menu", "format")
                and not str(field).startswith("\0")
            ):
                return True
    return False


def _contains_serialized_text(value) -> bool:
    if isinstance(value, str):
        return bool(value)
    if isinstance(value, dict):
        return any(_contains_serialized_text(item) for item in value.values())
    if isinstance(value, (list, tuple, set)):
        return any(_contains_serialized_text(item) for item in value)
    if hasattr(value, "pairs"):
        return any(
            _contains_serialized_text(key) or _contains_serialized_text(item)
            for key, item in value.pairs
        )
    if hasattr(value, "items") and not hasattr(value, "serial"):
        return any(_contains_serialized_text(item) for item in value.items)
    if hasattr(value, "fields") and not hasattr(value, "serial"):
        fields = getattr(value, "fields")
        pairs = fields.items() if isinstance(fields, dict) else fields
        return any(_contains_serialized_text(item) for _, item in pairs)
    return False


def _omitted_page_things(world):
    result = []
    for things in getattr(world, "things", {}).values():
        for thing in things:
            if thing.removed:
                continue
            current = thing
            seen = set()
            omitted = False
            while current is not None and current.serial not in seen:
                seen.add(current.serial)
                omitted = omitted or "omitted" in current.marks
                current = _held_by(current)
            if omitted:
                result.append(thing)
    return result


def _program_writes_omitted_page_value(program, world) -> bool:
    omitted = _omitted_page_things(world)
    if not omitted:
        return False
    compiler = program.compiler
    omitted_names = set()
    omitted_serials = set()
    for thing in omitted:
        omitted_names.add(str(getattr(thing, "name", "")).casefold())
        omitted_names.add(str(getattr(thing, "key", "")).casefold())
        omitted_serials.add(getattr(thing, "serial", None))
    for key, thing in getattr(world, "named", {}).items():
        if any(thing is item for item in omitted):
            omitted_names.add(str(key).casefold())

    for sym in _all_program_syms(program):
        if not isinstance(sym, (prover.SAssign, prover.SAugAssign)) or sym.target_kind != "field":
            continue
        target = sym.target
        value = getattr(target, "value", None)
        if isinstance(target, prover.SConst):
            if (
                str(value).casefold() in omitted_names
                or getattr(value, "serial", None) in omitted_serials
            ):
                return True
            continue
        target_type = str(getattr(target, "type_", "")).casefold().rstrip("?")
        kind = compiler.kinds.get(target_type)
        if _omission.is_page_kind(kind, compiler.kinds):
            for thing in omitted:
                thing_kind = str(getattr(thing, "kind", "")).casefold()
                try:
                    if compiler.is_subkind(target_type, thing_kind) or compiler.is_subkind(thing_kind, target_type):
                        return True
                except Exception:
                    return True
        elif target_type in ("thing", "\0thing") or not target_type:
            return True
    return False


def _refuse_client_confidential_text(world, *, include_source: bool = False):
    has_text, has_visible_text = _confidential_page_text_state(world)
    if has_visible_text or (include_source and has_text):
        raise EnglishError(
            "This build would send text from a confidential panel to the browser. Keep that content on the server.",
            stage="compile",
        )


def _refuse_client_omitted_text(world):
    if _omitted_page_text_state(world):
        raise EnglishError(
            "This build would send text from an omitted page element to the browser app. Keep that content on the server or build a static page.",
            stage="compile",
        )


def _rewrite_static_href(href: str, known_routes: set[str], root_prefix: str) -> str:
    raw = str(href or "").strip()
    if not raw:
        return raw
    if raw.startswith("#/"):
        target = _normalize_route(raw[1:])
        if target in known_routes:
            if target == "/":
                return root_prefix or "./"
            return root_prefix + target.lstrip("/") + "/"
    return raw


def _compile_and_verify(source: str, *, folder=None, name=None):
    program = compile_source(source, folder=folder, name=name)
    compiler = program.compiler
    has_mandatory = bool(
        getattr(compiler, "has_promises", False)
        or getattr(compiler, "has_provably_rules", False)
        or getattr(compiler, "provably_rule_texts", None)
    )
    if has_mandatory and not getattr(compiler, "proof_results", None):
        compiler.check_promises(program.steps, linting=False, check_rules=True)
    provably_texts = set(getattr(compiler, "provably_rule_texts", ()) or ())
    for res in getattr(compiler, "proof_results", ()) or ():
        if getattr(res, "status", "holds") == "holds":
            continue
        rule_text = getattr(res, "rule_text", None)
        if rule_text is None or rule_text in provably_texts:
            line = getattr(res, "line", None)
            col = line.indent if line is not None else 0
            width = max(1, len(line.text.strip())) if line is not None else 1
            raise EnglishError(
                getattr(res, "message", "A required promise could not be proved."),
                line,
                col,
                width,
                hint=getattr(res, "hint", None),
                teach=getattr(res, "teach", None) or "promise_broken",
            )
    return program


def _all_source_texts(program, source: str) -> list[tuple[str, str]]:
    texts = [(getattr(program.compiler.main, "file", None) or "<program>", source)]
    for unit in program.compiler.chapters.values():
        if unit is program.compiler.main:
            continue
        if unit.path is not None and Path(unit.path).is_file():
            try:
                content = Path(unit.path).read_text(encoding="utf-8")
                texts.append((unit.file or Path(unit.path).name, content))
            except OSError:
                pass
    return texts


_PROOF_ONLY_FIELDS = frozenset({
    "line", "proc", "workout", "invariant", "inv_line",
    "inv_clauses", "decreases_exprs", "assumptions", "lifecycle_spec",
})


def _unsupported_web(message: str, line=None):
    col = line.indent if line is not None else 0
    width = max(1, len(line.text.strip())) if line is not None else 1
    return EnglishError(
        message,
        line,
        col,
        width,
        stage="compile",
        hint="Use --build-hybrid or --build-app instead of --build-web.",
    )


def _cannot_work_out(reason):
    """`reason` is either a sentence of the prover's or what it calls the value."""
    unknown = re.fullmatch(r"I can't follow this (.+?)(?: yet)?", reason)
    if unknown:
        what = f"{article(unknown[1])} in this sentence"
    elif reason[:1].islower():
        what = "this value" if reason == "this value" else f"{reason}, which this sentence needs"
    else:
        return f"A page that runs by itself can't carry out this sentence: {reason}."
    return f"A page that runs by itself can't work out {what}."


def _fail_unsupported_web(message: str, line=None):
    raise _unsupported_web(message, line)


def _sent_type(compiler, type_, name, line, *, reply=False):
    """How the page reads a value of this type in the message of another place."""
    from ._locations import _payloads, _plain_type
    from .compiler import is_list, is_set, item_type, set_item_type

    plain = _plain_type(compiler, type_)
    if compiler.is_currency(plain) or compiler.is_measure_type(plain):
        return "number"
    if is_list(plain):
        return "list of " + _sent_type(compiler, item_type(plain), name, line, reply=reply)
    kind = compiler.kinds.get(plain)
    if not reply and is_set(plain):
        return _sent_type(compiler, set_item_type(plain), name, line)
    if not reply and kind is not None and kind.is_record:
        for held in kind.fields.values():
            _sent_type(compiler, held, name, line)
        return plain
    if is_set(plain) or kind is not None or _payloads(compiler, plain):
        _fail_unsupported_web(f'A page can\'t {"receive" if reply else "send"} {compiler.type_text(type_)} such as '
                              f'"{name}" {"from" if reply else "to"} another place yet.', line)
    return plain


def _walk_sym(node, seen, *, skip_proofs: bool = False):
    """Every part of this one that is not in `seen` yet, once each: many parts are shared."""
    ignored = _PROOF_ONLY_FIELDS if skip_proofs else ("line", "proc", "workout")
    waiting = [node]
    while waiting:
        node = waiting.pop()
        if isinstance(node, (list, tuple)):
            waiting.extend(reversed(node))
            continue
        if not hasattr(node, "__dataclass_fields__") or id(node) in seen:
            continue
        if skip_proofs and isinstance(node, (prover.SPromise, prover.SNoop)):
            continue
        seen[id(node)] = node
        yield node
        waiting.extend(getattr(node, name, None) for name in reversed(node.__dataclass_fields__) if name not in ignored)


def _all_program_syms(program, *, skip_proofs: bool = False):
    compiler = program.compiler
    seen = {}
    for step in program.steps:
        yield from _walk_sym(getattr(step, "sym", None), seen, skip_proofs=skip_proofs)
    for entry in getattr(compiler, "reactions_sym", ()) or ():
        if len(entry) >= 2:
            yield from _walk_sym(entry[1], seen, skip_proofs=skip_proofs)
    for _, sym, _ in compiler.kept_sym:
        yield from _walk_sym(sym, seen, skip_proofs=skip_proofs)
    for entry in getattr(compiler, "settled_sym", ()) or ():
        yield from _walk_sym(entry, seen, skip_proofs=skip_proofs)
    lib_units = set(getattr(compiler, "library_units", {}).values())
    for proc in getattr(compiler, "procs", {}).values():
        if getattr(proc, "unit", None) in lib_units:
            continue
        yield from _walk_sym(getattr(proc, "sym_body", None), seen, skip_proofs=skip_proofs)
    for wo in getattr(compiler, "workouts", {}).values():
        if getattr(wo, "unit", None) in lib_units:
            continue
        yield from _walk_sym(getattr(wo, "sym_body", None), seen, skip_proofs=skip_proofs)


def _first_matching_line(texts: list[tuple[str, str]], pattern: re.Pattern) -> int | None:
    for _, content in texts:
        for idx, line in enumerate(content.splitlines(), 1):
            if pattern.match(line):
                return idx
    return None


def _sentence_line(program, texts, pattern):
    for file, content in texts:
        for number, text in enumerate(content.splitlines(), 1):
            if pattern.match(text):
                unit = next((unit for unit in program.compiler.chapters.values() if unit.file == file), program.compiler.main)
                return Line(number, text, len(text) - len(text.lstrip()), unit=unit)
    return None


def _library_line(program, name):
    compiler = program.compiler
    return next((unit.used["library", name] for unit in (compiler.main, *compiler.chapters.values())
                 if ("library", name) in unit.used), None)


def _line_around(program, wanted):
    compiler = program.compiler
    seen = {}

    def search(node, line):
        waiting = [(node, line)]
        while waiting:
            node, line = waiting.pop()
            if node is wanted and line is not None:
                return line
            if isinstance(node, (list, tuple)):
                waiting.extend((part, line) for part in reversed(node))
            elif hasattr(node, "__dataclass_fields__") and (id(node), line is None) not in seen:
                seen[id(node), line is None] = node
                line = getattr(node, "line", None) or line
                waiting.extend((getattr(node, name, None), line) for name in reversed(node.__dataclass_fields__)
                               if name not in _PROOF_ONLY_FIELDS)
        return None
    places = [(getattr(step, "sym", None), getattr(step, "line", None)) for step in program.steps]
    places += [(getattr(item, "sym_body", None), getattr(item, "line", None))
               for item in (*compiler.procs.values(), *compiler.workouts.values())]
    places += [(entry[1], entry[2]) for entry in getattr(compiler, "reactions_sym", ()) or () if len(entry) >= 3]
    places += [(sym, line) for _, sym, line in compiler.kept_sym]
    places += [(entry[0], entry[1]) for entry in getattr(compiler, "settled_sym", ()) or () if len(entry) >= 2]
    return next((found for sym, line in places if (found := search(sym, line)) is not None), None)


def _ai_line(program, texts):
    for sym in _all_program_syms(program):
        if isinstance(sym, prover.SJudge) or isinstance(sym, prover.SAsk) and getattr(sym, "source", "") == "model":
            if getattr(sym, "line", None) is not None:
                return sym.line
    return _sentence_line(program, texts, _AI_LINE_RE)


def _route_table(program):
    table = getattr(program.compiler, "web_routes", None)
    return table if hasattr(table, "match") else None


def _route_patterns(program) -> tuple[str, ...]:
    table = _route_table(program)
    if table is None:
        return ()
    return tuple(
        str(route.pattern)
        for route in getattr(table, "routes", ())
        if isinstance(getattr(route, "pattern", None), str)
    )


def _route_has_parameters(program) -> bool:
    return any("{" in pattern for pattern in _route_patterns(program))


def _literal_internal_link_paths(world) -> tuple[str, ...]:
    state = world.libraries.get("page") if hasattr(world, "libraries") else None
    if not state:
        return ()
    paths = []
    for binding in (state.get("bound") or {}).values():
        if getattr(binding, "kind", None) != "link":
            continue
        raw = str(getattr(binding.thing, "fields", {}).get("target") or "").strip()
        if raw.startswith("#/"):
            path = _normalize_route(raw[1:])
        elif raw.startswith("/"):
            path = _normalize_route(raw)
        else:
            continue
        if path not in paths:
            paths.append(path)
    return tuple(paths)


def _expand_linked_parameter_routes(program, routes: tuple[str, ...]) -> tuple[str, ...]:
    table = _route_table(program)
    if table is None or not _route_has_parameters(program):
        return routes
    found = list(routes)
    index = 0
    while index < len(found):
        route = found[index]
        index += 1
        world, _ = _run_headless_route(program, route, allow_stub_ai=True)
        for path in _literal_internal_link_paths(world):
            if table.match(path) is not None and path not in found:
                found.append(path)
                if len(found) > 512:
                    raise EnglishError(
                        "This static route table expands to more than 512 linked paths.",
                        stage="compile",
                    )
    return tuple(found)


def _dead_internal_link_warnings(program, worlds, known_routes: set[str]) -> tuple[str, ...]:
    table = _route_table(program)
    warnings = []
    seen = set()
    for world in worlds:
        for path in _literal_internal_link_paths(world):
            matches = table.match(path) is not None if table is not None else path in known_routes
            if not matches and path not in seen:
                seen.add(path)
                warnings.append(f'Internal link "{path}" does not match a declared route.')
    return tuple(warnings)


def _unrendered_parameter_route_warnings(program, routes: Iterable[str]) -> tuple[str, ...]:
    table = _route_table(program)
    if table is None:
        return ()
    generated = set(routes)
    warnings = []
    for pattern in _route_patterns(program):
        if "{" not in pattern:
            continue
        if not any(table.match(path) is not None for path in generated if path != "/"):
            warnings.append(
                f'Parameterized route "{pattern}" has no linked concrete path to pre-render.'
            )
    return tuple(warnings)


def _has_ai_calls(program, texts: list[tuple[str, str]]) -> tuple[bool, str | None, int | None]:
    for sym in _all_program_syms(program):
        if isinstance(sym, prover.SJudge):
            line = getattr(sym, "line", None)
            return True, "Judge", getattr(line, "number", None)
        if isinstance(sym, prover.SAsk) and getattr(sym, "source", "") == "model":
            line = getattr(sym, "line", None)
            return True, "Ask the model", getattr(line, "number", None)
    for _, content in texts:
        for idx, line in enumerate(content.splitlines(), 1):
            m = _AI_LINE_RE.match(line)
            if m:
                return True, m.group(0).strip(), idx
    return False, None, None


def _discover_routes(program, texts: list[tuple[str, str]]) -> tuple[str, ...]:
    found = ["/"]
    seen = {"/"}

    def add_route(raw: str):
        if "{" in raw or "}" in raw:
            return
        norm = _normalize_route(raw)
        if norm not in seen:
            seen.add(norm)
            found.append(norm)

    compiler = program.compiler
    for attr in ("web_routes", "routes", "at_routes"):
        table = getattr(compiler, attr, None)
        if not table:
            continue
        route_items = getattr(table, "routes", None)
        items = route_items if route_items is not None else (table.values() if isinstance(table, dict) else table)
        for item in items:
            pat = getattr(item, "pattern", None) or getattr(item, "path", None)
            if isinstance(pat, str) and pat.startswith("/"):
                add_route(pat)

    for _, content in texts:
        lines = content.splitlines()
        i = 0
        while i < len(lines):
            raw_line = lines[i]
            at_m = _AT_ROUTE_RE.match(raw_line)
            if at_m:
                add_route(at_m.group(1))
                i += 1
                continue
            dep_m = _DEPENDING_RE.match(raw_line)
            if dep_m:
                subject = dep_m.group(1).lower()
                base_indent = len(raw_line) - len(raw_line.lstrip(" "))
                looks_like_route = any(w in subject for w in ("path", "route", "router"))
                j = i + 1
                branch_routes = []
                while j < len(lines):
                    sub = lines[j]
                    if not sub.strip():
                        j += 1
                        continue
                    sub_indent = len(sub) - len(sub.lstrip(" "))
                    if sub_indent <= base_indent:
                        break
                    for_m = _FOR_ROUTE_RE.match(sub)
                    if for_m:
                        branch_routes.append(for_m.group(1))
                    j += 1
                if branch_routes and (looks_like_route or len(branch_routes) >= 1):
                    for r in branch_routes:
                        add_route(r)
            i += 1
    return tuple(found)


class _SeededRouterList(list):
    def __init__(self, route_path: str):
        super().__init__()
        self._route_path = route_path

    def append(self, item):
        if self._route_path != "/" and hasattr(item, "fields") and item.fields.get("path", "/") == "/":
            item.fields["path"] = self._route_path
        super().append(item)


def _noted(answer, consulted):
    """A stub listener that adds to `consulted` when it is asked."""
    def asked(*question):
        if consulted is not None:
            consulted.append(question[0])
        return answer(*question)
    return asked


def _stub_judge(question, state, choices, meanings):
    if choices:
        n = len(choices)
        return {c: Fraction(1, n) for c in choices}
    return Fraction(1, 2)


def _stub_model(question, state, shape, complaint):
    kind = shape.get("kind") if isinstance(shape, dict) else ""
    if kind in ("number", "money", "percent"):
        return "0"
    if kind in ("truth", "yes or no"):
        return "no"
    if isinstance(shape, dict) and shape.get("choices"):
        return str(shape["choices"][0])
    return ""


def _run_for_a_page(program, route, comes_alive):
    """The page of a route. A made-up answer may only fill a page until its own program runs in the browser; a page
    that stays as it was built says what the program says when no model is listening."""
    consulted = []
    world, lines = _run_headless_route(program, route, allow_stub_ai=True, consulted=consulted)
    if not consulted or comes_alive(world, lines):
        return world, lines
    try:
        return _run_headless_route(program, route)
    except EnglishError as error:
        if error.kind != "no model":
            raise
        raise EnglishError(
            "This page would need a model's answer while it is built, and a page that doesn't run in the browser can't ask later.",
            error.line, error.col, error.width, stage="compile",
            hint='Put the question in a "Try:" with "If that fails because of no model:", which says what the page shows then.') from None


def _run_headless_route(program, route_path: str = "/", *, allow_stub_ai: bool = False, places=None, consulted=None):
    clean_route = _normalize_route(route_path)
    captured_out = []

    def seed_world(world):
        world.globals.vars["\0page:route"] = clean_route
        world.globals.vars["\0page:history"] = (clean_route,)
        if clean_route != "/" or _route_table(program) is not None:
            world.things["router"] = _SeededRouterList(clean_route)

    async def _run_async():
        w = await program.run_async(
            out=captured_out.append,
            ask=lambda *_: None,
            model=_noted(_stub_model, consulted) if allow_stub_ai else None,
            judge=_noted(_stub_judge, consulted) if allow_stub_ai else None,
            on_world=seed_world,
            simulated=True,
            places=places,
        )
        has_declarative_routes = bool(getattr(program.compiler, "web_route_blocks", ()))
        if clean_route != "/" and not has_declarative_routes and "page" in w.libraries:
            has_router = bool([t for t in w.things.get("router", ()) if not t.removed])
            has_router_reaction = any(getattr(r, "kind", None) == "router" for r in getattr(w, "reactions", ()))
            if has_router and has_router_reaction:
                page_lib.navigate(w, clean_route)
            if "backend" in w.libraries["page"]:
                page_lib.sync(w)
        if w.strands is not None:
            w.strands.close()
        return w

    saved_store = dict(page_lib.STORE)
    page_lib._HEADLESS_DEPTH += 1
    try:
        try:
            asyncio.get_running_loop()
            in_loop = True
        except RuntimeError:
            in_loop = False
        if in_loop:
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                world = pool.submit(asyncio.run, _run_async()).result()
        else:
            world = asyncio.run(_run_async())
    finally:
        page_lib._HEADLESS_DEPTH -= 1
        page_lib.STORE.clear()
        page_lib.STORE.update(saved_store)
    return world, captured_out


def _node_is_omitted(node, omitted_ids: set[int]) -> bool:
    if id(node) in omitted_ids:
        return True
    if getattr(node, "omitted", False):
        return True
    if node.attributes.get("data-omitted") == "true":
        return True
    return False


def _render_node_html(
    node,
    omitted_ids: set[int],
    *,
    known_routes: set[str] | None = None,
    root_prefix: str = "",
) -> str:
    if _node_is_omitted(node, omitted_ids):
        return ""
    tag = str(node.tag).lower()
    attrs = []
    seen_attrs = set()

    if node.className:
        attrs.append(f'class="{html.escape(str(node.className), quote=True)}"')
        seen_attrs.add("class")

    style_parts = []
    if node.attributes.get("style"):
        style_parts.append(str(node.attributes["style"]).strip().rstrip(";"))
    for prop, val in getattr(node, "styles", {}).items():
        if val is not None and val != "":
            style_parts.append(f"{prop}: {val}")

    for k, v in node.attributes.items():
        lk = str(k).lower()
        if lk in ("class", "style"):
            continue
        if lk == "hidden" and not node.hidden and str(v) == "false":
            continue
        val_str = str(v)
        if tag == "a" and lk == "href" and known_routes is not None:
            val_str = _rewrite_static_href(val_str, known_routes, root_prefix)
        attrs.append(f'{html.escape(k, quote=True)}="{html.escape(val_str, quote=True)}"')
        seen_attrs.add(lk)

    if style_parts:
        merged_style = "; ".join(part for part in style_parts if part)
        attrs.append(f'style="{html.escape(merged_style, quote=True)}"')
        seen_attrs.add("style")

    if tag == "input":
        if node.value != "" and "value" not in seen_attrs:
            attrs.append(f'value="{html.escape(str(node.value), quote=True)}"')
        if node.checked and "checked" not in seen_attrs:
            attrs.append("checked")
    if tag == "option" and node.selected and "selected" not in seen_attrs:
        attrs.append("selected")
    if tag in ("details", "dialog") and node.open and "open" not in seen_attrs:
        attrs.append("open")
    if node.hidden and "hidden" not in seen_attrs:
        attrs.append("hidden")
    if node.disabled and "disabled" not in seen_attrs:
        attrs.append("disabled")

    open_tag = f"<{tag}" + (" " + " ".join(attrs) if attrs else "") + ">"
    if tag in _VOID_TAGS:
        return open_tag

    if tag == "textarea":
        body = html.escape(str(node.value if node.value != "" else node.textContent), quote=False)
        return f"{open_tag}{body}</{tag}>"

    if node.children:
        inner = "".join(
            _render_node_html(
                child,
                omitted_ids,
                known_routes=known_routes,
                root_prefix=root_prefix,
            )
            for child in node.children
        )
    else:
        inner = html.escape(str(node.textContent or ""), quote=False)
    return f"{open_tag}{inner}</{tag}>"


def _extract_snapshot(
    world,
    captured_out: list[str],
    *,
    default_title: str,
    known_routes: set[str] | None = None,
    root_prefix: str = "",
) -> dict:
    title = default_title
    description = ""
    theme = "system"
    css = ""
    font_urls = []
    has_dark_palette = False
    inner_html = ""
    has_live_snippets = False
    visible_kinds = set()

    state = world.libraries.get("page") if hasattr(world, "libraries") else None
    if state and "backend" in state:
        doc = state["backend"].document
        if getattr(doc, "title", ""):
            title = doc.title
        if getattr(doc, "description", ""):
            description = doc.description
        if getattr(doc, "theme", ""):
            theme = doc.theme
        if getattr(doc, "css", ""):
            css = doc.css
        for url in getattr(doc, "font_urls", ()):
            safe = web_style.validate_font_url(url)
            if safe and safe not in font_urls:
                font_urls.append(safe)
        palettes = state.get("palettes") or {}
        for pal in palettes.values():
            if pal.get("dark"):
                has_dark_palette = True
                break
        omitted_ids = set()
        bound = state.get("bound") or {}
        for binding in bound.values():
            if "omitted" in binding.thing.marks:
                omitted_ids.add(id(binding.node))
        inner_html = "".join(
            _render_node_html(
                child,
                omitted_ids,
                known_routes=known_routes,
                root_prefix=root_prefix,
            )
            for child in doc.root.children
        )
        has_live_snippets = "es-snippet-btn" in inner_html
        for binding in bound.values():
            thing = binding.thing
            if thing.removed or "hidden" in thing.marks or "omitted" in thing.marks:
                continue
            cur = thing
            ancestor_hidden = False
            guard = set()
            while cur is not None and cur.serial not in guard:
                guard.add(cur.serial)
                if "hidden" in cur.marks or "omitted" in cur.marks:
                    ancestor_hidden = True
                    break
                cur = _held_by(cur)
            if not ancestor_hidden:
                visible_kinds.add(binding.kind)
    else:
        paragraphs = [
            f'<p class="es-note">{html.escape(line, quote=False)}</p>'
            for line in captured_out
            if line is not None
        ]
        inner_html = "".join(paragraphs)

    if not css:
        css = web_style.BASE_CSS

    return {
        "title": title,
        "description": description,
        "theme": theme,
        "css": css,
        "font_urls": font_urls,
        "has_dark_palette": has_dark_palette,
        "inner_html": inner_html,
        "has_live_snippets": has_live_snippets,
        "visible_kinds": visible_kinds,
    }


def _theme_toggle_inline_script() -> str:
    return (
        "<script>"
        "(function(){"
        'var k="es:theme",r=document.documentElement;'
        "try{var s=localStorage.getItem(k);if(s==='light'||s==='dark')r.setAttribute('data-theme',s);}catch(e){}"
        "document.addEventListener('click',function(ev){"
        "var b=ev.target&&ev.target.closest?ev.target.closest('[data-es-theme-toggle]'):void 0;"
        "if(!b)return;"
        "var cur=r.getAttribute('data-theme');"
        "var nxt=cur==='dark'?'light':'dark';"
        "r.setAttribute('data-theme',nxt);"
        "try{localStorage.setItem(k,nxt);}catch(e){}"
        "});"
        "})();"
        "</script>"
    )


def _render_html_document(
    *,
    title: str,
    description: str,
    theme: str,
    font_urls: list[str],
    css_href: str,
    inner_html: str,
    body_scripts: list[str] | None = None,
) -> str:
    theme_attr = f' data-theme="{html.escape(theme, quote=True)}"' if theme in ("light", "dark") else ""
    desc_tag = f'\n<meta name="description" content="{html.escape(description, quote=True)}">' if description else ""
    font_tags = ""
    if font_urls:
        links = [
            '<link rel="preconnect" href="https://fonts.googleapis.com">',
            '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>',
        ]
        for url in font_urls:
            links.append(f'<link rel="stylesheet" href="{html.escape(url, quote=True)}">')
        font_tags = "\n" + "\n".join(links)
    scripts_block = ""
    if body_scripts:
        scripts_block = "\n" + "\n".join(body_scripts)
    return (
        "<!doctype html>\n"
        f'<html lang="en"{theme_attr}>\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{html.escape(title, quote=False)}</title>{desc_tag}{font_tags}\n"
        f'<link rel="stylesheet" href="{html.escape(css_href, quote=True)}">\n'
        "</head>\n"
        "<body>\n"
        f'<main id="englishscript-page">{inner_html}</main>{scripts_block}\n'
        "</body>\n"
        "</html>\n"
    )


def static_blockers(program, texts: list[tuple[str, str]]):
    compiler = program.compiler
    if "system" in compiler.libraries:
        yield EnglishError(
            'The "system" library accesses local files and cannot be built as a static site.',
            _library_line(program, "system"),
            stage="compile",
            hint='Remove "Use the system library." or run this program with python -m englishscript.',
            teach="library",
        )
    if "sandbox" in compiler.libraries:
        yield EnglishError(
            'This program uses the "sandbox" library, which needs a live browser runtime. Use --build-hybrid or --build-app instead of --build-static.',
            _library_line(program, "sandbox"),
            stage="compile",
            teach="library",
        )
    if compiler.uses_web() or "web" in compiler.libraries:
        line_no = _first_matching_line(texts, _ASK_WEB_RE)
        where = f" (line {line_no})" if line_no else ""
        yield EnglishError(
            f'This program uses "Ask the web"{where}, which needs a browser script. Use --build-web or --build-app instead of --build-static.',
            _sentence_line(program, texts, _ASK_WEB_RE),
            stage="compile",
            teach="library",
        )
    reactions = getattr(compiler, "reactions_sym", ()) or ()
    user_reactions = [
        entry for entry in reactions
        if len(entry) < 3 or getattr(entry[2], "route_block", None) is None
    ]
    if user_reactions or (getattr(compiler, "reactive", False) and not reactions):
        line_no = None
        if user_reactions and len(user_reactions[0]) >= 3 and getattr(user_reactions[0][2], "number", None):
            line_no = user_reactions[0][2].number
        if line_no is None:
            line_no = _first_matching_line(texts, _WHENEVER_RE)
        where = f" (line {line_no})" if line_no else ""
        yield EnglishError(
            f'This program uses "Whenever"{where}, which needs a browser script. Use --build-web or --build-app instead of --build-static.',
            _sentence_line(program, texts, _WHENEVER_RE),
            stage="compile",
        )
    has_ai, ai_kind, ai_line = _has_ai_calls(program, texts)
    if has_ai:
        where = f" (line {ai_line})" if ai_line else ""
        yield EnglishError(
            f'This program uses "{ai_kind}"{where}, which needs a browser script. Use --build-web or --build-app instead of --build-static.',
            _ai_line(program, texts),
            stage="compile",
        )
    if getattr(compiler, "asks", False):
        line_no = _first_matching_line(texts, _ASK_PERSON_RE)
        where = f" (line {line_no})" if line_no else ""
        yield EnglishError(
            f'This program uses "Ask"{where}, which needs a browser script. Use --build-web or --build-app instead of --build-static.',
            _sentence_line(program, texts, _ASK_PERSON_RE),
            stage="compile",
        )
    if getattr(compiler, "timed", False):
        yield EnglishError(
            "This program uses timed actions, which need a browser script. Use --build-web or --build-app instead of --build-static.",
            _sentence_line(program, texts, _TIMED_RE),
            stage="compile",
        )


def _check_static_eligibility(program, texts: list[tuple[str, str]]):
    for blocker in static_blockers(program, texts):
        raise blocker


def build_static_site(source: str, *, folder=None, name=None) -> BuildArtifact:
    program = _compile_and_verify(source, folder=folder, name=name)
    texts = _all_source_texts(program, source)
    _check_static_eligibility(program, texts)

    routes = _expand_linked_parameter_routes(program, _discover_routes(program, texts))
    route_set = set(routes)
    default_title = Path(name).stem if name else "EnglishScript Page"

    files: dict[str, bytes] = {}
    chosen_css = ""
    warnings: list[str] = []
    route_worlds = []

    for route in routes:
        rel_html = _route_to_html_path(route)
        prefix = _root_prefix_for_file(rel_html)
        world, out_lines = _run_headless_route(program, route, allow_stub_ai=True)
        route_worlds.append(world)
        _refuse_client_confidential_text(world)
        snap = _extract_snapshot(
            world,
            out_lines,
            default_title=default_title,
            known_routes=route_set,
            root_prefix=prefix,
        )
        if not chosen_css or (chosen_css == web_style.BASE_CSS and snap["css"] != web_style.BASE_CSS):
            chosen_css = snap["css"]
        scripts = [_theme_toggle_inline_script()] if snap["has_dark_palette"] else []
        doc_html = _render_html_document(
            title=snap["title"],
            description=snap["description"],
            theme=snap["theme"],
            font_urls=snap["font_urls"],
            css_href=prefix + "style.css",
            inner_html=snap["inner_html"],
            body_scripts=scripts,
        )
        files[rel_html] = doc_html.encode("utf-8")

    files["style.css"] = (chosen_css or web_style.BASE_CSS).encode("utf-8")
    warnings.extend(_unrendered_parameter_route_warnings(program, routes))
    warnings.extend(_dead_internal_link_warnings(program, route_worlds, route_set))
    return BuildArtifact(
        files=files,
        routes=routes,
        target="static",
        warnings=tuple(warnings),
    )


def web_app_blockers(program, texts: list[tuple[str, str]], ai_proxy: str | None, *, allow_place_crossings: bool = False):
    compiler = program.compiler
    if "system" in compiler.libraries:
        yield EnglishError(
            'The "system" library accesses local files and arguments and cannot run in a web app. Use --build-app or run with python -m englishscript.',
            _library_line(program, "system"),
            stage="compile",
            teach="library",
        )
    if "sandbox" in compiler.libraries:
        yield EnglishError(
            'The "sandbox" library compiles EnglishScript live in the browser and needs --build-hybrid or --build-app instead of --build-web.',
            _library_line(program, "sandbox"),
            stage="compile",
            teach="library",
        )
    if "vulkan" in compiler.libraries:
        yield EnglishError(
            'The "vulkan" library needs a native graphics card and cannot run in a web app.',
            _library_line(program, "vulkan"),
            stage="compile",
            teach="library",
        )
    if compiler.uses_web() or "web" in compiler.libraries or _first_matching_line(texts, _ASK_WEB_RE) is not None:
        yield EnglishError(
            'Web requests ("Ask the web" and "Send") are not supported in --build-web. Use --build-hybrid or --build-app instead.',
            _sentence_line(program, texts, _ASK_WEB_RE) or _library_line(program, "web"),
            stage="compile",
            teach="library",
        )
    for lib_name in compiler.libraries:
        if lib_name not in ("page", "system", "sandbox", "vulkan", "web"):
            yield EnglishError(
                f'The "{lib_name}" library is not supported in --build-web. Use --build-hybrid or --build-app instead.',
                _library_line(program, lib_name),
                stage="compile",
                teach="library",
            )
    forgettable = sorted(compiler.structured.forgettable_fields) if compiler.structured else ()
    if forgettable:
        kind, name = forgettable[0]
        yield EnglishError(
            f"A page built with --build-web can't keep the promise to forget {article(kind)}'s {name}: it doesn't know "
            f"which copies to erase. Use --build-hybrid or --build-app instead.",
            stage="compile",
        )
    find_line = _first_matching_line(texts, _FIND_RE)
    if find_line is not None or getattr(compiler, "has_constraints", False):
        yield EnglishError(
            'Constraint solving with "Find" is not supported in --build-web. Use --build-hybrid or --build-app instead.',
            _sentence_line(program, texts, _FIND_RE),
            stage="compile",
        )
    pgre_line = _first_matching_line(texts, _PGRE_RE)
    if pgre_line is not None or getattr(compiler, "has_hot_swaps", False):
        yield EnglishError(
            "Live verification rewrites and mounting need --build-hybrid or --build-app instead of --build-web.",
            _sentence_line(program, texts, _PGRE_RE),
            stage="compile",
        )
    has_ai, _, _ = _has_ai_calls(program, texts)
    has_timed_sym = any(
        isinstance(sym, prover.SOpaque) and getattr(sym, "reason", "") in _TIMED_OPAQUE_REASONS
        for sym in _all_program_syms(program, skip_proofs=True)
    )
    only_place_waits = allow_place_crossings and getattr(compiler, "location_has_wait_crossings", False)
    if (
        has_timed_sym
        or _first_matching_line(texts, _TIMED_RE) is not None
        or ((getattr(compiler, "timed", False) or getattr(compiler, "strands_started", False)) and not has_ai and not only_place_waits)
    ):
        yield EnglishError(
            'Timed and concurrent blocks ("Wait", "Meanwhile", "Whichever succeeds first", "At the same time", or "Every") are not supported in --build-web. Use --build-hybrid or --build-app instead.',
            _sentence_line(program, texts, _TIMED_RE),
            stage="compile",
        )
    authority_rules = getattr(compiler, "authority_rules", None) or {}
    authority_checks = getattr(compiler, "authority_checks", None) or ()
    gated_authority_checks = any(
        bool(getattr(check[0], "needs_actor", False))
        or bool(authority_rules.get(getattr(check[0], "verb", "")))
        for check in authority_checks
        if check
    )
    if authority_rules or gated_authority_checks or _first_matching_line(texts, _AUTHORITY_RE) is not None:
        yield EnglishError(
            "Authority rules and actor scopes are not supported in --build-web. Use --build-hybrid or --build-app instead.",
            _sentence_line(program, texts, _AUTHORITY_RE),
            stage="compile",
        )
    if (
        _first_matching_line(texts, _USING_HANDLER_RE) is not None
        or bool(getattr(compiler, "effect_handlers", None))
        or bool(getattr(compiler, "using_handlers", None))
    ):
        yield EnglishError(
            'Scoped "Using ... as the ..." handlers are not supported in --build-web. Use --build-hybrid or --build-app instead.',
            _sentence_line(program, texts, _USING_HANDLER_RE),
            stage="compile",
        )
    if has_ai and not ai_proxy:
        yield EnglishError(
            "Browser apps never hold model keys. Pass --ai-proxy /api/ai, or use --build-hybrid or --build-app.",
            _ai_line(program, texts),
            stage="compile",
        )
    for sym in _all_program_syms(program, skip_proofs=True):
        if isinstance(sym, prover.SUnknown):
            reason = getattr(sym, "reason", "") or "this value"
            yield _unsupported_web(
                _cannot_work_out(reason),
                _line_around(program, sym),
            )
        if isinstance(sym, prover.SAsk) and getattr(sym, "source", "") != "model":
            yield _unsupported_web(
                'Interactive "Ask" prompts are not supported in --build-web. Use --build-hybrid or --build-app instead.',
                getattr(sym, "line", None),
            )
        if isinstance(sym, (prover.SDrawChance, prover.SDrawInt, prover.SPick, prover.SSeedRandom, prover.SShuffle)):
            yield _unsupported_web(
                "Random choices are not supported in --build-web. Use --build-hybrid or --build-app instead.",
                getattr(sym, "line", None),
            )
        if isinstance(sym, prover.SIndirectCall):
            yield _unsupported_web(
                "Indirect calls are not supported in --build-web. Use --build-hybrid or --build-app instead.",
                getattr(sym, "line", None),
            )
        if isinstance(sym, prover.SMutate) and sym.kind not in ("library", "var"):
            yield _unsupported_web(
                "This change is not supported in --build-web. Use --build-hybrid or --build-app instead.",
                getattr(sym, "line", None),
            )
        if isinstance(sym, prover.SQuant):
            yield _unsupported_web(
                "Quantified checks are not supported in --build-web. Use --build-hybrid or --build-app instead.",
                getattr(sym, "line", None),
            )
        if isinstance(sym, prover.SOpaque):
            reason = getattr(sym, "reason", "") or "This step"
            if reason != "the page library" and not (allow_place_crossings and reason == "place_crossing"):
                yield _unsupported_web(
                    f"{reason} is not supported in --build-web. Use --build-hybrid or --build-app instead.",
                    getattr(sym, "line", None),
                )
        if isinstance(sym, prover.SAssign) and sym.expr is None:
            yield _unsupported_web(
                "A value in this assignment is not supported in --build-web. Use --build-hybrid or --build-app instead.",
                getattr(sym, "line", None),
            )
        if isinstance(sym, prover.SAugAssign) and sym.expr is None:
            yield _unsupported_web(
                "A value in this change is not supported in --build-web. Use --build-hybrid or --build-app instead.",
                getattr(sym, "line", None),
            )


def _check_web_app_eligibility(program, texts: list[tuple[str, str]], ai_proxy: str | None, *, allow_place_crossings: bool = False):
    for blocker in web_app_blockers(program, texts, ai_proxy, allow_place_crossings=allow_place_crossings):
        raise blocker


def _js_ident(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", str(raw or "").strip().lower())
    if not cleaned or cleaned[0].isdigit():
        cleaned = "v_" + cleaned
    return cleaned


def _problem_name(compiler, slot) -> str:
    """How a page names a kind of problem: the language's own by its words, the program's also by its chapter."""
    kinds = compiler.problem_kinds.every() if compiler is not None else ()
    own = next((kind for _, kind in kinds if kind.slot == slot), None)
    if own is None:
        return str(slot)
    return "\n".join((own.name, own.unit.title if getattr(own.unit, "kind", None) == "chapter" else ""))


def _own_problem(compiler, step):
    problem = prover.detail_of(step).get("problem")
    return None if problem is None else _problem_name(compiler, problem[1])


def _emit_reason(step, env_map, self_var, compiler, line) -> str:
    """What a "Fail because" says."""
    said = getattr(step, "message", None)
    said = prover.detail_of(step).get("said") if said is None else said
    if said is None:
        return '""'
    return f"w.fmt({_emit_sym_val(said, env_map, self_var, compiler=compiler, line=line)}, 'text')"


def _encode_js_value(value) -> object:
    if value is None:
        return {"__es": "none"}
    if isinstance(value, bool):
        return value
    if isinstance(value, Fraction):
        return {"__es": "rat", "n": str(value.numerator), "d": str(value.denominator)}
    if isinstance(value, int):
        return {"__es": "rat", "n": str(value), "d": "1"}
    if isinstance(value, float):
        frac = Fraction(str(value))
        return {"__es": "rat", "n": str(frac.numerator), "d": str(frac.denominator)}
    if isinstance(value, str):
        return value
    if hasattr(value, "serial") and hasattr(value, "kind") and hasattr(value, "fields"):
        return {"__es": "ref", "serial": int(value.serial)}
    if isinstance(value, (list, tuple)):
        return [_encode_js_value(v) for v in value]
    if hasattr(value, "pairs"):
        return {"__es": "map", "pairs": [[_encode_js_value(k), _encode_js_value(v)] for k, v in value.pairs]}
    if hasattr(value, "items") and not isinstance(value, dict):
        return {"__es": "set", "items": [_encode_js_value(v) for v in value.items]}
    if hasattr(value, "fields") and hasattr(value, "tag"):
        return {
            "__es": "tagged",
            "tag": str(value.tag),
            "fields": [[str(k), _encode_js_value(v)] for k, v in value.fields],
        }
    if hasattr(value, "fields") and hasattr(value, "kind"):
        return {
            "__es": "record",
            "kind": str(value.kind),
            "fields": [[str(k), _encode_js_value(v)] for k, v in value.fields],
        }
    return str(value)


def _page_kinds(compiler) -> dict:
    """What a page has to know of each kind: the kinds it is a kind of, what draws it, and what may not lose its thing."""
    facts = {}
    for name, kind in compiler.kinds.items():
        above = [str(each) for each in compiler.ancestors(name) if each != name]
        fixed = sorted(kind.permanent_fields | kind.append_only)
        needed = sorted(prop for prop, type_ in kind.fields.items()
                        if base(type_) in compiler.kinds and (not is_opt(type_) or prop in fixed))
        fact = {"is": above, "needs": needed, "fixed": fixed}
        fact["drawn"] = next((each for each in (name, *above) if each in page_lib.KINDS), None)
        if fact["drawn"] == name:
            fact["drawn"] = None
        found = {key: value for key, value in fact.items() if value}
        if found:
            facts[str(name)] = found
    return facts


def _capture_initial_world_data(world, compiler) -> dict:
    vars_data = {}
    for k, v in world.globals.vars.items():
        if str(k).startswith("\0"):
            continue
        vars_data[str(k)] = _encode_js_value(v)

    things_by_serial = {}
    for kind_things in world.things.values():
        for thing in kind_things:
            if thing.removed or thing.serial in things_by_serial:
                continue
            fields_out = {}
            for fk, fv in thing.fields.items():
                if str(fk).startswith("\0"):
                    continue
                if str(fk) == "target" and world.is_kind(thing, "link"):
                    fv = page_lib._safe(fv)
                fields_out[str(fk)] = _encode_js_value(fv)
            layers = list(thing.fields.get("\0layers") or ())
            styles = list(thing.fields.get("\0style") or ())
            arrange = list(thing.fields.get("\0arrange") or ())
            base_kind = world.base_kind(thing.kind, page_lib.KINDS) or thing.kind
            look_definitions = world.libraries.get("page", {}).get("looks") or {}
            kind_looks = dict(world.globals.vars.get("\0page:kind_looks") or ())
            attached_looks = [thing.fields.get("look")] + list(layers)
            attached_looks.extend(kind_looks.get(kind) for kind in world.ancestors(thing.kind))
            attached_looks = list(dict.fromkeys(
                str(name).lower() for name in attached_looks
                if name and str(name).lower() in look_definitions
                and look_definitions[str(name).lower()].get("containers")
            ))
            self_container_looks = attached_looks if web_style.can_host_container_query(
                str(base_kind), [look_definitions[name] for name in attached_looks]
            ) else []
            things_by_serial[thing.serial] = {
                "serial": int(thing.serial),
                "kind": str(base_kind),
                "ownKind": str(thing.kind),
                "name": str(thing.name),
                "key": str(thing.name).lower(),
                "fields": fields_out,
                "marks": sorted(str(m) for m in thing.marks),
                "layers": layers,
                "styles": styles,
                "arrange": arrange,
                "containerLooks": attached_looks,
                "selfContainerLooks": self_container_looks,
            }

    named_map = {}
    for key, thing in world.named.items():
        if not thing.removed:
            named_map[str(key).lower()] = int(thing.serial)

    currencies = {}
    for code, pair in (getattr(compiler, "currencies", {}) or {}).items():
        currencies[str(code)] = [str(pair[0]), int(pair[1])]

    page_state = world.libraries.get("page", {})
    container_looks = [
        str(name) for name, look in (page_state.get("looks") or {}).items()
        if look.get("containers")
    ]
    return {
        "kinds": _page_kinds(compiler),
        "made": {str(kind): int(count) for kind, count in world.made.items() if count},
        "title": str(world.globals.vars.get("\0page:title") or ""),
        "theme": str(world.globals.vars.get("\0page:theme") or "system"),
        "route": str(world.globals.vars.get("\0page:route") or "/"),
        "vars": vars_data,
        "things": [things_by_serial[s] for s in sorted(things_by_serial)],
        "named": named_map,
        "nextSerial": max(things_by_serial.keys(), default=0) + 1,
        "currencies": currencies,
        **{table: getattr(getattr(compiler, "currencies", None), table, {})
           for table in ("records", "choices", "bases")},
        "containerLooks": container_looks,
    }


def _js_lit(value) -> str:
    if value is None:
        return "void 0"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Fraction):
        return f"new Rat({value.numerator}n, {value.denominator}n)"
    if isinstance(value, int):
        return f"new Rat({value}n, 1n)"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False).replace("<", "\\u003c")
    return json.dumps(str(value), ensure_ascii=False).replace("<", "\\u003c")


def _is_a_named_thing(node, compiler) -> bool:
    return compiler is not None and isinstance(node.value, str) and base(str(node.type_)) in compiler.kinds


def _is_worked_out(node, compiler) -> bool:
    """Whether this is an adjective or a property that a page's things don't hold, such as one told by a "when"."""
    if not isinstance(node, (prover.SAdj, prover.SField)) or compiler is None:
        return False
    adjective = isinstance(node, prover.SAdj)
    kind = compiler.kinds.get(base(str(node.kind if adjective else getattr(node.target, "type_", None))))
    if kind is None:
        return False
    if adjective:
        return node.adj in kind.adjectives and not kind.adjectives[node.adj].stored
    return node.prop not in kind.fields and (node.prop in kind.props or node.prop in ("name", "value"))


def _refuse_what_is_worked_out(node, compiler, line):
    if _is_worked_out(node, compiler):
        word = node.adj if isinstance(node, prover.SAdj) else node.prop
        what = "tell a thing's name" if word == "name" else f'work out "{word}"'
        _fail_unsupported_web(
            f"A page built with --build-web can't {what} yet. Use --build-hybrid or --build-app instead.", line)


def _emit_sym_val(node, env_map: dict[str, str], self_var: str = "self", *, compiler=None, line=None) -> str:
    if node is None:
        _fail_unsupported_web(
            "A value in this program is not supported in --build-web. Use --build-hybrid or --build-app instead.",
            line,
        )
    if isinstance(node, prover.SUnknown):
        reason = getattr(node, "reason", "") or "this value"
        _fail_unsupported_web(
            _cannot_work_out(reason),
            line,
        )
    if isinstance(node, prover.SConst):
        if _is_a_named_thing(node, compiler):
            return _emit_target_ref(node, env_map, self_var, compiler=compiler, line=line)
        return _js_lit(node.value)
    if isinstance(node, prover.SVar):
        slot = str(node.slot or node.name)
        if slot in env_map:
            return env_map[slot]
        name = str(node.name or slot)
        if name in env_map:
            return env_map[name]
        return f"w.getVar({json.dumps(slot)})"
    if isinstance(node, prover.SField):
        _refuse_what_is_worked_out(node, compiler, line)
        target = _emit_target_ref(node.target, env_map, self_var, compiler=compiler, line=line)
        return f"w.getField({target}, {json.dumps(str(node.prop))})"
    if isinstance(node, prover.SAdj):
        _refuse_what_is_worked_out(node, compiler, line)
        target = _emit_target_ref(node.target, env_map, self_var, compiler=compiler, line=line)
        return f"w.hasMark({target}, {json.dumps(str(node.adj))})"
    if isinstance(node, prover.SNeg):
        return f"Rat.from({_emit_sym_val(node.inner, env_map, self_var, compiler=compiler, line=line)}).neg()"
    if isinstance(node, prover.SAbs):
        return f"Rat.from({_emit_sym_val(node.inner, env_map, self_var, compiler=compiler, line=line)}).abs()"
    if isinstance(node, prover.SRound):
        how = json.dumps(str(node.how or "nearest"))
        return f"Rat.from({_emit_sym_val(node.inner, env_map, self_var, compiler=compiler, line=line)}).round({how})"
    if isinstance(node, prover.SBin):
        left = _emit_sym_val(node.left, env_map, self_var, compiler=compiler, line=line)
        right = _emit_sym_val(node.right, env_map, self_var, compiler=compiler, line=line)
        op = node.op
        if op == "+":
            return f"Rat.from({left}).add(Rat.from({right}))"
        if op == "-":
            return f"Rat.from({left}).sub(Rat.from({right}))"
        if op == "*":
            return f"Rat.from({left}).mul(Rat.from({right}))"
        if op == "/":
            return f"Rat.from({left}).div(Rat.from({right}))"
        if op == "//":
            return f"Rat.from({left}).div(Rat.from({right})).round('down')"
        if op == "%":
            return f"Rat.from({left}).mod(Rat.from({right}))"
        if op == "^":
            return f"Rat.from({left}).pow(Rat.from({right}))"
        _fail_unsupported_web(
            f'Arithmetic "{op}" is not supported in --build-web. Use --build-hybrid or --build-app instead.',
            line,
        )
    if isinstance(node, prover.SMinMax):
        left = _emit_sym_val(node.left, env_map, self_var, compiler=compiler, line=line)
        right = _emit_sym_val(node.right, env_map, self_var, compiler=compiler, line=line)
        if node.op == "min":
            return f"(Rat.from({left}).cmp(Rat.from({right})) <= 0 ? Rat.from({left}) : Rat.from({right}))"
        return f"(Rat.from({left}).cmp(Rat.from({right})) >= 0 ? Rat.from({left}) : Rat.from({right}))"
    if isinstance(node, prover.STextTest):
        left = _emit_sym_val(node.left, env_map, self_var, compiler=compiler, line=line)
        right = _emit_sym_val(node.right, env_map, self_var, compiler=compiler, line=line)
        method = {"contains": "includes", "starts with": "startsWith", "ends with": "endsWith"}[node.op]
        return f"w.fmt({left}, 'text').{method}(w.fmt({right}, 'text'))"
    if isinstance(node, prover.SCmp):
        left = _emit_sym_val(node.left, env_map, self_var, compiler=compiler, line=line)
        right = _emit_sym_val(node.right, env_map, self_var, compiler=compiler, line=line)
        op = node.op
        if op in ("==", "="):
            return f"w.eq({left}, {right})"
        if op == "!=":
            return f"(!w.eq({left}, {right}))"
        if op == "<":
            return f"(w.cmp({left}, {right}) < 0)"
        if op == "<=":
            return f"(w.cmp({left}, {right}) <= 0)"
        if op == ">":
            return f"(w.cmp({left}, {right}) > 0)"
        if op == ">=":
            return f"(w.cmp({left}, {right}) >= 0)"
        _fail_unsupported_web(
            f'Comparison "{op}" is not supported in --build-web. Use --build-hybrid or --build-app instead.',
            line,
        )
    if isinstance(node, prover.SBool):
        joiner = " && " if node.op == "and" else " || "
        parts = [f"({_emit_sym_val(p, env_map, self_var, compiler=compiler, line=line)})" for p in node.parts]
        return "(" + joiner.join(parts) + ")" if parts else ("true" if node.op == "and" else "false")
    if isinstance(node, prover.SNot):
        return f"(!({_emit_sym_val(node.inner, env_map, self_var, compiler=compiler, line=line)}))"
    if isinstance(node, prover.SBetween):
        v = _emit_sym_val(node.val, env_map, self_var, compiler=compiler, line=line)
        lo = _emit_sym_val(node.lo, env_map, self_var, compiler=compiler, line=line)
        hi = _emit_sym_val(node.hi, env_map, self_var, compiler=compiler, line=line)
        return f"(w.cmp({v}, {lo}) >= 0 && w.cmp({v}, {hi}) <= 0)"
    if isinstance(node, prover.SIn):
        v = _emit_sym_val(node.val, env_map, self_var, compiler=compiler, line=line)
        opts = ", ".join(_emit_sym_val(o, env_map, self_var, compiler=compiler, line=line) for o in node.options)
        return f"[{opts}].some(_o => w.eq({v}, _o))"
    if isinstance(node, prover.SInColl):
        needle = _emit_sym_val(node.needle, env_map, self_var, compiler=compiler, line=line)
        cont = _emit_sym_val(node.container, env_map, self_var, compiler=compiler, line=line)
        return f"w.contains({cont}, {needle})"
    if isinstance(node, prover.SIsNone):
        t = _emit_sym_val(node.target, env_map, self_var, compiler=compiler, line=line)
        return f"({t} == void 0)"
    if isinstance(node, prover.SIsWhole):
        t = _emit_sym_val(node.target, env_map, self_var, compiler=compiler, line=line)
        return f"Rat.from({t}).isWhole()"
    if isinstance(node, prover.SIsKind):
        t = _emit_target_ref(node.target, env_map, self_var, compiler=compiler, line=line)
        return f"({t} != void 0 && w.isA({t}, {json.dumps(str(node.kind))}))"
    if isinstance(node, prover.SCond):
        c = _emit_sym_val(node.cond, env_map, self_var, compiler=compiler, line=line)
        t = _emit_sym_val(node.then_expr, env_map, self_var, compiler=compiler, line=line)
        e = _emit_sym_val(node.else_expr, env_map, self_var, compiler=compiler, line=line)
        return f"(({c}) ? ({t}) : ({e}))"
    if isinstance(node, prover.SOrElse):
        left = _emit_sym_val(node.left, env_map, self_var, compiler=compiler, line=line)
        right = _emit_sym_val(node.right, env_map, self_var, compiler=compiler, line=line)
        return f"((_v => _v == void 0 ? ({right}) : _v)({left}))"
    if isinstance(node, prover.SWhether):
        return f"(!!({_emit_sym_val(node.cond, env_map, self_var, compiler=compiler, line=line)}))"
    if isinstance(node, prover.SStrConcat):
        chunks = []
        for part, ptype in node.parts:
            if (isinstance(part, prover.SConst) and isinstance(part.value, str)
                    and not _is_a_named_thing(part, compiler)):
                chunks.append(json.dumps(part.value, ensure_ascii=False))
            else:
                v = _emit_sym_val(part, env_map, self_var, compiler=compiler, line=line)
                chunks.append(f"w.fmt({v}, {json.dumps(str(ptype or ''))})")
        return "(" + " + ".join(chunks) + ")" if chunks else '""'
    if isinstance(node, prover.SWordCount):
        words = f"(w.fmt({_emit_sym_val(node.expr, env_map, self_var, compiler=compiler, line=line)}, 'text').match(/\\S+/gu) || [])"
        return f"new Rat(BigInt({words}.length), 1n)"
    if isinstance(node, prover.SStrLen):
        return f"new Rat(BigInt((w.fmt({_emit_sym_val(node.expr, env_map, self_var, compiler=compiler, line=line)}, 'text')).length), 1n)"
    if isinstance(node, prover.SStrTrim):
        return f"w.fmt({_emit_sym_val(node.expr, env_map, self_var, compiler=compiler, line=line)}, 'text').trim()"
    if isinstance(node, prover.SStrFirstLast):
        s = f"w.fmt({_emit_sym_val(node.expr, env_map, self_var, compiler=compiler, line=line)}, 'text')"
        c = f"Number(Rat.from({_emit_sym_val(node.count, env_map, self_var, compiler=compiler, line=line)}).scaled(0))"
        if node.which == "first":
            return f"{s}.slice(0, Math.max(0, {c}))"
        return f"({c} <= 0 ? '' : {s}.slice(-{c}))"
    if isinstance(node, prover.SStrSlice):
        s = f"w.fmt({_emit_sym_val(node.expr, env_map, self_var, compiler=compiler, line=line)}, 'text')"
        st = f"Number(Rat.from({_emit_sym_val(node.start, env_map, self_var, compiler=compiler, line=line)}).scaled(0))"
        en = f"Number(Rat.from({_emit_sym_val(node.end, env_map, self_var, compiler=compiler, line=line)}).scaled(0))"
        return f"{s}.slice(Math.max(0, {st} - 1), Math.max(0, {en}))"
    if isinstance(node, prover.SCollLen):
        return f"w.countOf({_emit_sym_val(node.target, env_map, self_var, compiler=compiler, line=line)})"
    if isinstance(node, prover.SListLit):
        items = ", ".join(_emit_sym_val(it, env_map, self_var, compiler=compiler, line=line) for it in node.items)
        return f"[{items}]"
    if isinstance(node, prover.SSetLit):
        items = ", ".join(_emit_sym_val(it, env_map, self_var, compiler=compiler, line=line) for it in node.items)
        return f"w.makeSet([{items}])"
    if isinstance(node, prover.SMapLit):
        return "new Map()"
    if isinstance(node, prover.SMapGet):
        m = _emit_sym_val(node.mapping, env_map, self_var, compiler=compiler, line=line)
        k = _emit_sym_val(node.key, env_map, self_var, compiler=compiler, line=line)
        return f"w.mapGet({m}, {k})"
    if isinstance(node, prover.SCollUpdate):
        op_str = str(node.op)
        if op_str not in (
            "list_add", "list_set_at", "list_remove_at", "list_remove_end", "list_remove_val",
            "set_add", "set_remove", "map_set", "map_remove",
        ):
            _fail_unsupported_web(
                f'Collection update "{op_str}" is not supported in --build-web. Use --build-hybrid or --build-app instead.',
                getattr(node, "line", None) or line,
            )
        tref = _emit_sym_val(node.target, env_map, self_var, compiler=compiler, line=getattr(node, "line", None) or line)
        a1 = _emit_sym_val(node.arg1, env_map, self_var, compiler=compiler, line=getattr(node, "line", None) or line) if node.arg1 is not None else "void 0"
        a2 = _emit_sym_val(node.arg2, env_map, self_var, compiler=compiler, line=getattr(node, "line", None) or line) if node.arg2 is not None else "void 0"
        return f"w.collValue({json.dumps(op_str)}, {tref}, {a1}, {a2})"
    if isinstance(node, (prover.SFilter, prover.SEachValue)):
        at = getattr(node, "line", None) or line
        src = _emit_sym_val(node.source, env_map, self_var, compiler=compiler, line=at)
        item_id = _js_ident("flt_" + str(node.var_slot))
        sub_env = dict(env_map)
        sub_env[str(node.var_slot)] = item_id
        items_js = f"w.iterItems({src})"
        if node.cond is not None:
            cond_js = _emit_sym_val(node.cond, sub_env, self_var, compiler=compiler, line=at)
            items_js += f".filter({item_id} => ({cond_js}))"
        if isinstance(node, prover.SEachValue):
            body_js = _emit_sym_val(node.body, sub_env, self_var, compiler=compiler, line=at)
            items_js += f".map({item_id} => ({body_js}))"
            if node.form in ("total", "product"):
                method, start = ("add", "0n") if node.form == "total" else ("mul", "1n")
                return f"{items_js}.reduce((all, one) => all.{method}(Rat.from(one)), new Rat({start}, 1n))"
        return f"w.makeSet({items_js})" if node.type_.startswith("set of ") else items_js
    if isinstance(node, prover.SConvert):
        amt = _emit_sym_val(node.amount, env_map, self_var, compiler=compiler, line=getattr(node, "line", None) or line)
        rate = _emit_sym_val(node.rate, env_map, self_var, compiler=compiler, line=getattr(node, "line", None) or line)
        return f"Rat.from({amt}).mul(Rat.from({rate}))"
    if isinstance(node, prover.SWorkout):
        wo_name = str(getattr(node.workout, "name", "") or "")
        lib_units = set(getattr(compiler, "library_units", {}).values()) if compiler is not None else set()
        if getattr(node.workout, "unit", None) in lib_units or not getattr(node.workout, "sym_body", None):
            if wo_name == "current route":
                return "w.route"
            if wo_name == "current theme":
                return "w.theme"
            _fail_unsupported_web(
                f'The worked-out value "{wo_name}" is not supported in --build-web. Use --build-hybrid or --build-app instead.',
                getattr(node, "line", None) or line,
            )
        wname = _js_ident("wo_" + wo_name)
        args = ", ".join(_emit_sym_val(a, env_map, self_var, compiler=compiler, line=getattr(node, "line", None) or line) for a in node.args)
        return f"(await {wname}(w{', ' + args if args else ''}))"
    if isinstance(node, prover.SMustSucceed):
        line = getattr(node, "line", None) or line
        inner = _emit_sym_val(node.inner, env_map, self_var, compiler=compiler, line=line)
        reason = _emit_reason(node, env_map, self_var, compiler, line)
        if "await " in reason:
            _fail_unsupported_web(
                'What "or else fail because" says here is not supported in --build-web. '
                'Use --build-hybrid or --build-app instead.', line)
        return (f'((_v) => {{ if (_v == void 0) throw new EsFailure("failure", {reason}, '
                f'{json.dumps(_own_problem(compiler, node))}); return _v; }})({inner})')
    if isinstance(node, prover.SRecord):
        pairs = ", ".join(
            f"[{json.dumps(str(k))}, {_emit_sym_val(v, env_map, self_var, compiler=compiler, line=line)}]"
            for k, v, *_ in node.fields
        )
        return f"{{ __es: 'record', kind: {json.dumps(str(node.kind))}, fields: [{pairs}] }}"
    if isinstance(node, prover.SRecordCopy):
        src = _emit_sym_val(node.source, env_map, self_var, compiler=compiler, line=line)
        updates = ", ".join(
            f"[{json.dumps(str(k))}, {_emit_sym_val(v, env_map, self_var, compiler=compiler, line=line)}]"
            for k, v, *_ in node.updates
        )
        return f"w.copyRecord({json.dumps(str(node.kind))}, {src}, [{updates}])"
    if isinstance(node, prover.STagged):
        pairs = ", ".join(
            f"[{json.dumps(str(k))}, {_emit_sym_val(v, env_map, self_var, compiler=compiler, line=line)}]"
            for k, v, *_ in node.fields
        )
        return f"{{ __es: 'tagged', tag: {json.dumps(str(node.variant))}, fields: [{pairs}] }}"
    _fail_unsupported_web(
        "A value in this program is not supported in --build-web. Use --build-hybrid or --build-app instead.",
        getattr(node, "line", None) or line,
    )


def _emit_target_ref(target, env_map: dict[str, str], self_var: str = "self", *, compiler=None, line=None) -> str:
    if isinstance(target, str):
        if target in env_map:
            return env_map[target]
        return f"w.resolveTarget({json.dumps(target)}, {self_var})"
    if isinstance(target, prover.SConst) and isinstance(target.value, str):
        key = target.value
        if key in env_map:
            return env_map[key]
        return f"w.resolveTarget({json.dumps(key)}, {self_var})"
    return _emit_sym_val(target, env_map, self_var, compiler=compiler, line=line)


def _emit_opaque_line(step, env_map: dict[str, str], self_var: str, indent: str) -> list[str]:
    line = getattr(step, "line", None)
    if line is None:
        reason = getattr(step, "reason", "") or "This step"
        _fail_unsupported_web(
            f"{reason} is not supported in --build-web. Use --build-hybrid or --build-app instead.",
        )
    text = line.text.strip().rstrip(".")
    low = text.lower()
    m = re.match(r'^Title\s+the\s+page\s+"([^"]*)"$', text, re.IGNORECASE)
    if m:
        return [f"{indent}w.setTitle({json.dumps(m.group(1))});"]
    m = re.match(r'^Describe\s+the\s+page\s+as\s+"([^"]*)"$', text, re.IGNORECASE)
    if m:
        return []
    if low == "use dark mode":
        return [f'{indent}w.setTheme("dark");']
    if low == "use light mode":
        return [f'{indent}w.setTheme("light");']
    if low == "use system mode":
        return [f'{indent}w.setTheme("system");']
    if low == "scroll to the top":
        return [f"{indent}if (typeof window !== 'undefined') window.scrollTo(0, 0);"]
    m = re.match(r'^Go\s+to\s+"([^"]*)"$', text, re.IGNORECASE)
    if m:
        return [f"{indent}await w.navigate({json.dumps(m.group(1))});"]
    if low == "go back":
        return [f"{indent}await w.goBack();"]
    m = re.match(r"^Open\s+(.+)$", text, re.IGNORECASE)
    if m:
        return [f"{indent}w.setMark(w.resolveTarget({json.dumps(m.group(1).strip().lower())}, {self_var}), 'opened', true);"]
    m = re.match(r"^Close\s+(.+)$", text, re.IGNORECASE)
    if m:
        return [f"{indent}w.setMark(w.resolveTarget({json.dumps(m.group(1).strip().lower())}, {self_var}), 'opened', false);"]
    m = re.match(r'^Say\s+"([^"]*)"$', text, re.IGNORECASE)
    if m:
        return [f"{indent}w.say({json.dumps(m.group(1))});"]
    _fail_unsupported_web(
        f'"{text}" is not supported in --build-web. Use --build-hybrid or --build-app instead.',
        line,
    )


def _split_list_items(raw: str) -> list[str]:
    chunks: list[str] = []
    buf: list[str] = []
    in_quote = False
    escaped = False
    for ch in raw:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if in_quote:
            buf.append(ch)
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_quote = False
            continue
        if ch == '"':
            in_quote = True
            buf.append(ch)
        elif ch == ",":
            piece = "".join(buf).strip()
            if piece:
                chunks.append(piece)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        chunks.append(tail)

    items: list[str] = []
    for idx, chunk in enumerate(chunks):
        part = chunk
        if idx == len(chunks) - 1:
            if part.lower().startswith("and "):
                part = part[4:].strip()
            else:
                split_at = -1
                q = False
                esc = False
                low_part = part.lower()
                for pos in range(len(part)):
                    c = part[pos]
                    if esc:
                        esc = False
                        continue
                    if q:
                        if c == "\\":
                            esc = True
                        elif c == '"':
                            q = False
                        continue
                    if c == '"':
                        q = True
                    elif low_part.startswith(" and ", pos):
                        split_at = pos
                if split_at > 0:
                    left = part[:split_at].strip()
                    right = part[split_at + 5:].strip()
                    if left:
                        items.append(left)
                    if right:
                        items.append(right)
                    continue
        if part:
            items.append(part)
    return items


def _emit_simple_item_js(raw: str, env_map: dict[str, str], self_var: str, known_vars: set[str], compiler) -> str | None:
    t = raw.strip()
    if not t:
        return None
    low = t.lower()
    if low == "yes":
        return "true"
    if low == "no":
        return "false"
    if low == "nothing":
        return "void 0"
    if len(t) >= 2 and t[0] == '"' and t[-1] == '"':
        return json.dumps(t[1:-1], ensure_ascii=False)
    if re.match(r"^-?\d+(?:\.\d+)?$", t):
        return f"Rat.from({json.dumps(t)})"
    if "'s " in t and '"' not in t:
        owner_raw, prop_raw = t.split("'s ", 1)
        owner_low = owner_raw.strip().lower()
        if owner_low.startswith("the "):
            owner_low = owner_low[4:].strip()
        prop_low = prop_raw.strip().lower()
        if owner_low in env_map:
            ojs = env_map[owner_low]
        elif owner_low in known_vars:
            ojs = f"w.getVar({json.dumps(owner_low)})"
        else:
            ojs = f"w.resolveTarget({json.dumps(owner_low)}, {self_var})"
        return f"w.getField({ojs}, {json.dumps(prop_low)})"
    cand = low[4:].strip() if low.startswith("the ") else low
    if cand in env_map:
        return env_map[cand]
    if cand in known_vars:
        return f"w.getVar({json.dumps(cand)})"
    if compiler is not None and cand in getattr(compiler, "names", {}):
        return f"w.resolveTarget({json.dumps(cand)}, {self_var})"
    return None


def _parse_literal_collection(coll_raw: str, env_map: dict[str, str], self_var: str, known_vars: set[str], compiler) -> str | None:
    text = coll_raw.strip()
    if re.match(r"^(?:an?\s+)?empty\s+(?:list|set)$", text, re.IGNORECASE):
        return "[]"
    m = re.match(r"^(?:a\s+)?(list|set)\s+of\s+(.+)$", text, re.IGNORECASE)
    if not m:
        return None
    coll_kind = m.group(1).lower()
    raw_items = _split_list_items(m.group(2).strip())
    if not raw_items:
        return "[]"
    js_items = []
    for item in raw_items:
        js = _emit_simple_item_js(item, env_map, self_var, known_vars, compiler)
        if js is None:
            return None
        js_items.append(js)
    arr_js = "[" + ", ".join(js_items) + "]"
    if coll_kind == "set":
        return f"w.iterItems(w.makeSet({arr_js}))"
    return arr_js


def _find_kind_adjective(compiler, kind_key: str, adj_word: str):
    kinds = getattr(compiler, "kinds", {}) or {}
    cur = kinds.get(kind_key)
    seen = set()
    while cur is not None and cur.name not in seen:
        seen.add(cur.name)
        adjs = getattr(cur, "adjectives", {}) or {}
        if adj_word in adjs:
            return adjs[adj_word]
        parent_name = getattr(cur, "parent", None)
        cur = kinds.get(parent_name) if parent_name else None
    return None


def _parse_kind_group(phrase: str, compiler, *, expect_plural: bool) -> tuple[str | None, str | None, str | None]:
    if compiler is None:
        return None, None, None
    words = [w for w in re.split(r"[\s,]+", phrase.strip().lower()) if w]
    if not words:
        return None, None, None
    if words[0] in ("all", "the"):
        words = words[1:]
    if not words:
        return None, None, None
    nouns = getattr(compiler, "nouns", {}) or {}
    kinds = getattr(compiler, "kinds", {}) or {}
    for slen in range(len(words), 0, -1):
        cand = " ".join(words[len(words) - slen:])
        entry = nouns.get(cand)
        kind_key = None
        if entry is not None and bool(entry[1]) == expect_plural:
            kind_key = entry[0]
        elif not expect_plural and cand in kinds:
            kind_key = cand
        if kind_key is None or kind_key not in kinds:
            continue
        prefix = words[:len(words) - slen]
        adj_checks: list[tuple[str, bool]] = []
        neg = False
        ok = True
        for word in prefix:
            if word == "and":
                continue
            if word == "not":
                neg = True
                continue
            adj_obj = _find_kind_adjective(compiler, kind_key, word)
            if adj_obj is None:
                ok = False
                break
            if not getattr(adj_obj, "stored", True):
                return None, None, f'computed adjective "{word}"'
            adj_checks.append((word, not neg))
            neg = False
        if not ok or neg:
            continue
        base_js = f"w.thingsOfKind({json.dumps(str(kind_key))})"
        if adj_checks:
            cond = " && ".join(
                f"w.hasMark(_it, {json.dumps(a)})" if want else f"(!w.hasMark(_it, {json.dumps(a)}))"
                for a, want in adj_checks
            )
            return f"{base_js}.filter(_it => ({cond}))", str(kind_key), None
        return base_js, str(kind_key), None
    return None, None, None


def _compile_each_header(
    step,
    env_map: dict[str, str],
    self_var: str,
    compiler,
    known_vars: set[str],
) -> tuple[str, str, str | None, bool]:
    line = getattr(step, "line", None)
    for node in _walk_sym(step.source, {}):
        _refuse_what_is_worked_out(node, compiler, line)
    if line is None:
        _fail_unsupported_web(
            'This "For each" loop is not supported in --build-web. Use --build-hybrid or --build-app instead.',
        )
    raw = line.text.strip().rstrip(":").strip()
    m_pos = re.match(r"^For\s+each\s+(.+?)\s+at\s+([A-Za-z][A-Za-z0-9_ ]*?)\s+in\s+(.+)$", raw, re.IGNORECASE)
    m_in = None if m_pos else re.match(r"^For\s+each\s+(.+?)\s+in\s+(.+)$", raw, re.IGNORECASE)
    if m_pos or m_in:
        if m_pos:
            var_raw, pos_raw, coll_raw = m_pos.groups()
            pos_slot = " ".join(pos_raw.lower().split())
        else:
            var_raw, coll_raw = m_in.groups()
            pos_slot = None
        var_slot = " ".join(var_raw.lower().split())
        coll_text = coll_raw.strip()
        if re.search(r"\bwhere\b", coll_text, re.IGNORECASE):
            _fail_unsupported_web(
                f'Filtered "For each" collection "{coll_text}" is not supported in --build-web. Use --build-hybrid or --build-app instead.',
                line,
            )
        low_coll = coll_text.lower()
        cand_var = low_coll[4:].strip() if low_coll.startswith("the ") else low_coll
        if cand_var in env_map:
            return f"w.iterItems({env_map[cand_var]})", var_slot, pos_slot, False
        if cand_var in known_vars:
            return f"w.iterItems(w.getVar({json.dumps(cand_var)}))", var_slot, pos_slot, False
        lit_js = _parse_literal_collection(coll_text, env_map, self_var, known_vars, compiler)
        if lit_js is not None:
            return lit_js, var_slot, pos_slot, False
        m_field = re.match(r"^(.+?)'s\s+([A-Za-z][A-Za-z0-9_ ]*)$", coll_text)
        if m_field and '"' not in coll_text:
            owner_raw, prop_raw = m_field.groups()
            owner_low = owner_raw.strip().lower()
            if owner_low.startswith("the "):
                owner_low = owner_low[4:].strip()
            prop_low = " ".join(prop_raw.lower().split())
            if owner_low in env_map:
                owner_js = env_map[owner_low]
            elif owner_low in known_vars:
                owner_js = f"w.getVar({json.dumps(owner_low)})"
            else:
                owner_js = f"w.resolveTarget({json.dumps(owner_low)}, {self_var})"
            return f"w.iterItems(w.getField({owner_js}, {json.dumps(prop_low)}))", var_slot, pos_slot, False
        grp_js, _, grp_err = _parse_kind_group(coll_text, compiler, expect_plural=True)
        if grp_err is not None:
            _fail_unsupported_web(
                f'Filtering a "For each" loop by {grp_err} is not supported in --build-web. Use --build-hybrid or --build-app instead.',
                line,
            )
        if grp_js is not None:
            return grp_js, var_slot, pos_slot, True
        _fail_unsupported_web(
            f'The "For each" collection "{coll_text}" is not supported in --build-web. Use --build-hybrid or --build-app instead.',
            line,
        )

    m_grp = re.match(r"^For\s+each\s+(.+)$", raw, re.IGNORECASE)
    if m_grp:
        grp_text = m_grp.group(1).strip()
        if re.search(r"\bwhere\b", grp_text, re.IGNORECASE):
            _fail_unsupported_web(
                f'Filtered "For each" group "{grp_text}" is not supported in --build-web. Use --build-hybrid or --build-app instead.',
                line,
            )
        grp_js, kind_key, grp_err = _parse_kind_group(grp_text, compiler, expect_plural=False)
        if grp_err is not None:
            _fail_unsupported_web(
                f'Filtering a "For each" loop by {grp_err} is not supported in --build-web. Use --build-hybrid or --build-app instead.',
                line,
            )
        if grp_js is not None and kind_key is not None:
            kind_obj = compiler.kinds[kind_key]
            var_slot = str(getattr(kind_obj, "word", kind_key))
            return grp_js, var_slot, None, True
        _fail_unsupported_web(
            f'The "For each" group "{grp_text}" is not supported in --build-web. Use --build-hybrid or --build-app instead.',
            line,
        )

    _fail_unsupported_web(
        f'This "For each" loop ("{raw}") is not supported in --build-web. Use --build-hybrid or --build-app instead.',
        line,
    )


def _known_vars_for_compiler(compiler, extra_vars: set[str] | None = None) -> set[str]:
    found: set[str] = set(extra_vars or ())
    if compiler is not None:
        gnames = getattr(getattr(compiler, "globals", None), "names", None) or {}
        for k, b in gnames.items():
            found.add(str(k).lower())
            slot = getattr(b, "slot", None)
            if slot:
                found.add(str(slot).lower())
    return found


def _word_of(compiler, kind) -> str:
    known = compiler.kinds.get(kind) if compiler is not None else None
    return str(known.word if known is not None else kind)


def _emit_new_name(step, env_map, self_var, compiler, line) -> str:
    """The name of a new thing, or nothing if the page has to count it: "dragon 3"."""
    if step.display:
        return json.dumps(str(step.display), ensure_ascii=False)
    called = prover.detail_of(step).get("named")
    if not called:
        return "void 0"
    return f"w.fmt({_emit_sym_val(called[0], env_map, self_var, compiler=compiler, line=line)}, 'text')"


def _emit_sym_steps(
    steps,
    env_map: dict[str, str],
    *,
    self_var: str = "self",
    indent: str = "  ",
    ai_proxy: str | None = None,
    compiler=None,
    loop_stack: tuple[int | None, ...] = (),
    local_vars: set[str] | None = None,
    loop_seq: list[int] | None = None,
) -> list[str]:
    out: list[str] = []
    if not steps:
        return out
    seen_locals = set(local_vars) if local_vars is not None else set()
    seq = loop_seq if loop_seq is not None else [0]
    for step in steps:
        if step is None or isinstance(step, (prover.SNoop, prover.SPromise)):
            continue
        sline = getattr(step, "line", None)
        if isinstance(step, prover.SPaired):
            out.append(f"{indent}await w.runPaired(async () => {{")
            out.extend(_emit_sym_steps(
                step.steps, env_map, self_var=self_var, indent=indent + "  ", ai_proxy=ai_proxy,
                compiler=compiler, loop_stack=(), local_vars=seen_locals, loop_seq=seq,
            ))
            out.append(f"{indent}}});")
        elif isinstance(step, prover.SSeq):
            out.extend(_emit_sym_steps(
                step.steps, env_map, self_var=self_var, indent=indent, ai_proxy=ai_proxy,
                compiler=compiler, loop_stack=loop_stack, local_vars=seen_locals, loop_seq=seq,
            ))
        elif isinstance(step, prover.SAssign):
            val = _emit_sym_val(step.expr, env_map, self_var, compiler=compiler, line=sline)
            if step.target_kind == "var":
                slot = str(step.target)
                seen_locals.add(slot.lower())
                if slot in env_map:
                    out.append(f"{indent}{env_map[slot]} = {val};")
                else:
                    out.append(f"{indent}w.setVar({json.dumps(slot)}, {val});")
            elif step.target_kind == "field":
                tref = _emit_target_ref(step.target, env_map, self_var, compiler=compiler, line=sline)
                out.append(f"{indent}w.setField({tref}, {json.dumps(str(step.prop))}, {val});")
            else:
                _fail_unsupported_web(
                    "This assignment target is not supported in --build-web. Use --build-hybrid or --build-app instead.",
                    sline,
                )
        elif isinstance(step, prover.SAugAssign):
            val = _emit_sym_val(step.expr, env_map, self_var, compiler=compiler, line=sline)
            op_map = {"+": "add", "-": "sub", "*": "mul", "/": "div"}
            method = op_map.get(step.op)
            if method is None:
                _fail_unsupported_web(
                    f'Arithmetic update "{step.op}" is not supported in --build-web. Use --build-hybrid or --build-app instead.',
                    sline,
                )
            if step.target_kind == "var":
                slot = str(step.target)
                if slot in env_map:
                    vname = env_map[slot]
                    out.append(f"{indent}{vname} = Rat.from({vname}).{method}(Rat.from({val}));")
                else:
                    out.append(f"{indent}w.setVar({json.dumps(slot)}, Rat.from(w.getVar({json.dumps(slot)})).{method}(Rat.from({val})));")
            elif step.target_kind == "field":
                tref = _emit_target_ref(step.target, env_map, self_var, compiler=compiler, line=sline)
                prop = json.dumps(str(step.prop))
                out.append(f"{indent}w.setField({tref}, {prop}, Rat.from(w.getField({tref}, {prop})).{method}(Rat.from({val})));")
            else:
                _fail_unsupported_web(
                    "This update target is not supported in --build-web. Use --build-hybrid or --build-app instead.",
                    sline,
                )
        elif isinstance(step, prover.SSetAdj):
            tref = _emit_target_ref(step.target, env_map, self_var, compiler=compiler, line=sline)
            adj = json.dumps(str(step.adj))
            bval = "true" if step.value else "false"
            out.append(f"{indent}w.setMark({tref}, {adj}, {bval});")
        elif isinstance(step, prover.SCreate):
            field_entries = ", ".join(
                f"{json.dumps(str(fk))}: {_emit_sym_val(fv, env_map, self_var, compiler=compiler, line=sline)}"
                for fk, fv in step.fields
            )
            marks_js = json.dumps([str(a) for a in step.adjs])
            name_js = _emit_new_name(step, env_map, self_var, compiler, sline)
            key_js = json.dumps(str(step.thing_key or ""))
            create_expr = f"w.createThing({json.dumps(str(step.kind))}, {name_js}, {key_js}, {{{field_entries}}}, {marks_js}, {json.dumps(_word_of(compiler, step.kind))})"
            if step.slot:
                local_id = _js_ident("loc_" + str(step.slot))
                env_map[str(step.slot)] = local_id
                seen_locals.add(str(step.slot).lower())
                out.append(f"{indent}let {local_id} = {create_expr};")
            else:
                out.append(f"{indent}{create_expr};")
        elif isinstance(step, prover.SRemove):
            tref = _emit_target_ref(step.target, env_map, self_var, compiler=compiler, line=sline)
            out.append(f"{indent}w.removeThing({tref});")
        elif isinstance(step, prover.SIf):
            for idx, (cond, branch_steps) in enumerate(step.branches):
                kw = "if" if idx == 0 else "else if"
                out.append(f"{indent}{kw} ({_emit_sym_val(cond, env_map, self_var, compiler=compiler, line=sline)}) {{")
                out.extend(_emit_sym_steps(
                    branch_steps, dict(env_map), self_var=self_var, indent=indent + "  ", ai_proxy=ai_proxy,
                    compiler=compiler, loop_stack=loop_stack, local_vars=seen_locals, loop_seq=seq,
                ))
                out.append(f"{indent}}}")
            if step.else_steps:
                out.append(f"{indent}else {{")
                out.extend(_emit_sym_steps(
                    step.else_steps, dict(env_map), self_var=self_var, indent=indent + "  ", ai_proxy=ai_proxy,
                    compiler=compiler, loop_stack=loop_stack, local_vars=seen_locals, loop_seq=seq,
                ))
                out.append(f"{indent}}}")
        elif isinstance(step, prover.SLoop):
            seq[0] += 1
            tag_num = seq[0]
            lid = getattr(step, "loop_id", None)
            label_prefix = f"_loop_{lid}: " if lid is not None else ""
            next_stack = loop_stack + (lid,)
            if step.kind == "repeat" and step.count_expr is not None:
                c_expr = _emit_sym_val(step.count_expr, env_map, self_var, compiler=compiler, line=sline)
                out.append(f"{indent}{label_prefix}for (let _i_{tag_num} = 0, _n_{tag_num} = Number(Rat.from({c_expr}).scaled(0)); _i_{tag_num} < _n_{tag_num}; _i_{tag_num}++) {{")
                out.extend(_emit_sym_steps(
                    step.body, dict(env_map), self_var=self_var, indent=indent + "  ", ai_proxy=ai_proxy,
                    compiler=compiler, loop_stack=next_stack, local_vars=seen_locals, loop_seq=seq,
                ))
                out.append(f"{indent}}}")
            elif step.kind == "each":
                known_vars = _known_vars_for_compiler(compiler, seen_locals)
                coll_js, var_slot, pos_slot, is_group = _compile_each_header(step, env_map, self_var, compiler, known_vars)
                each_id = f"_each_{tag_num}"
                item_id = f"_item_{tag_num}"
                body_env = dict(env_map)
                body_env[var_slot] = item_id
                out.append(f"{indent}const {each_id} = {coll_js};")
                if pos_slot is not None:
                    idx_id = f"_idx_{tag_num}"
                    pos_id = f"_pos_{tag_num}"
                    body_env[pos_slot] = pos_id
                    out.append(f"{indent}let {idx_id} = 0;")
                out.append(f"{indent}{label_prefix}for (const {item_id} of {each_id}) {{")
                if is_group:
                    out.append(f"{indent}  if ({item_id} && {item_id}.removed) continue;")
                if pos_slot is not None:
                    out.append(f"{indent}  {idx_id}++;")
                    out.append(f"{indent}  const {pos_id} = new Rat(BigInt({idx_id}), 1n);")
                out.extend(_emit_sym_steps(
                    step.body, body_env, self_var=self_var, indent=indent + "  ", ai_proxy=ai_proxy,
                    compiler=compiler, loop_stack=next_stack, local_vars=seen_locals, loop_seq=seq,
                ))
                out.append(f"{indent}}}")
            elif step.cond is not None:
                out.append(f"{indent}{label_prefix}for (let _g_{tag_num} = 0; _g_{tag_num} < 10000 && ({_emit_sym_val(step.cond, env_map, self_var, compiler=compiler, line=sline)}); _g_{tag_num}++) {{")
                out.extend(_emit_sym_steps(
                    step.body, dict(env_map), self_var=self_var, indent=indent + "  ", ai_proxy=ai_proxy,
                    compiler=compiler, loop_stack=next_stack, local_vars=seen_locals, loop_seq=seq,
                ))
                out.append(f"{indent}}}")
            else:
                _fail_unsupported_web(
                    f'This "{step.kind}" loop is not supported in --build-web. Use --build-hybrid or --build-app instead.',
                    sline,
                )
        elif isinstance(step, prover.SLoopCtrl):
            if step.kind in ("stop", "break"):
                kw = "break"
            elif step.kind in ("skip", "continue"):
                kw = "continue"
            else:
                _fail_unsupported_web(
                    f'Loop exit "{step.kind}" is not supported in --build-web. Use --build-hybrid or --build-app instead.',
                    sline,
                )
            lid = getattr(step, "loop_id", None)
            if lid is not None and lid in loop_stack and loop_stack[-1] != lid:
                out.append(f"{indent}{kw} _loop_{lid};")
            else:
                out.append(f"{indent}{kw};")
        elif isinstance(step, prover.SReturn):
            if step.expr is not None:
                out.append(f"{indent}return {_emit_sym_val(step.expr, env_map, self_var, compiler=compiler, line=sline)};")
            else:
                out.append(f"{indent}return;")
        elif isinstance(step, prover.SFail):
            again = step.kind == "again"
            out.append(f"{indent}throw _err;" if again else
                       f'{indent}throw new EsFailure("failure", {_emit_reason(step, env_map, self_var, compiler, sline)}, '
                       f'{json.dumps(_own_problem(compiler, step))});')
        elif isinstance(step, prover.SAtomic):
            out.append(f"{indent}await w.runAtomic(async () => {{")
            out.extend(_emit_sym_steps(
                step.body, dict(env_map), self_var=self_var, indent=indent + "  ", ai_proxy=ai_proxy,
                compiler=compiler, loop_stack=(), local_vars=seen_locals, loop_seq=seq,
            ))
            out.append(f"{indent}}});")
        elif isinstance(step, prover.STry):
            if getattr(step, "retry_wait_sym", None) is not None:
                _fail_unsupported_web(
                    '"Try up to ... times, waiting ..." is not supported in --build-web. Use --build-hybrid or --build-app instead.',
                    sline,
                )
            retry_sym = getattr(step, "retry_count_sym", None)
            retry_js = _emit_sym_val(retry_sym, env_map, self_var, compiler=compiler, line=sline) if retry_sym is not None else "1"
            seq[0] += 1
            attempt_slot = prover.detail_of(step).get("attempt_slot")
            attempt_names = {} if attempt_slot is None else {attempt_slot: f"attempt{seq[0]}"}
            out.append(f"{indent}await w.runTry(async ({', '.join(attempt_names.values())}) => {{")
            out.extend(_emit_sym_steps(
                step.body, {**env_map, **attempt_names}, self_var=self_var, indent=indent + "  ", ai_proxy=ai_proxy,
                compiler=compiler, loop_stack=(), local_vars=seen_locals, loop_seq=seq,
            ))
            out.append(f"{indent}}}, async (_err) => {{")
            caught_names = getattr(step, "caught_names", ()) or ()
            has_catch_all = False
            has_specific = False
            again = []
            final = prover.detail_of(step).get("final") or ()
            for h_idx, h_entry in enumerate(step.handlers or ()):
                h_steps = h_entry[1] if isinstance(h_entry, tuple) and len(h_entry) > 1 else ()
                if h_idx < len(caught_names):
                    h_kinds = caught_names[h_idx]
                else:
                    raw_kinds = h_entry[0] if isinstance(h_entry, tuple) else None
                    if isinstance(raw_kinds, (list, tuple, set, frozenset)) and all(isinstance(k, str) for k in raw_kinds):
                        h_kinds = tuple(raw_kinds)
                    else:
                        h_kinds = None
                if h_kinds:
                    has_specific = True
                    cond = f"_err.isOneOf({json.dumps([_problem_name(compiler, each) for each in h_kinds])})"
                    kw = "if" if h_idx == 0 else "else if"
                    again.append((cond, h_idx < len(final) and final[h_idx]))
                    out.append(f"{indent}  {kw} ({cond}) {{")
                    out.extend(_emit_sym_steps(
                        h_steps, dict(env_map), self_var=self_var, indent=indent + "    ", ai_proxy=ai_proxy,
                        compiler=compiler, loop_stack=(), local_vars=seen_locals, loop_seq=seq,
                    ))
                    out.append(f"{indent}  }}")
                else:
                    has_catch_all = True
                    again.append(("true", h_idx < len(final) and final[h_idx]))
                    if h_idx > 0:
                        out.append(f"{indent}  else {{")
                        out.extend(_emit_sym_steps(
                            h_steps, dict(env_map), self_var=self_var, indent=indent + "    ", ai_proxy=ai_proxy,
                            compiler=compiler, loop_stack=(), local_vars=seen_locals, loop_seq=seq,
                        ))
                        out.append(f"{indent}  }}")
                    else:
                        out.extend(_emit_sym_steps(
                            h_steps, dict(env_map), self_var=self_var, indent=indent + "  ", ai_proxy=ai_proxy,
                            compiler=compiler, loop_stack=(), local_vars=seen_locals, loop_seq=seq,
                        ))
            if not has_catch_all and not has_specific:
                out.append(f"{indent}  throw _err;")
            elif not has_catch_all:
                out.append(f"{indent}  else {{ throw _err; }}")
            worth_another = "(_err) => " + "".join(
                f"{cond} ? {'false' if ends else 'true'} : " for cond, ends in again) + ("false" if again else "true")
            always_arg = "void 0"
            if step.always_steps:
                out.append(f"{indent}}}, async () => {{")
                out.extend(_emit_sym_steps(
                    step.always_steps, dict(env_map), self_var=self_var, indent=indent + "  ", ai_proxy=ai_proxy,
                    compiler=compiler, loop_stack=(), local_vars=seen_locals, loop_seq=seq,
                ))
                out.append(f"{indent}}}, {retry_js}, {worth_another});")
            else:
                out.append(f"{indent}}}, {always_arg}, {retry_js}, {worth_another});")
        elif isinstance(step, prover.SCall):
            lib_units = set(getattr(compiler, "library_units", {}).values()) if compiler is not None else set()
            if compiler is not None and (getattr(step.proc, "unit", None) in lib_units or not getattr(step.proc, "sym_body", None)):
                _fail_unsupported_web(
                    f'The action "{step.proc.verb}" is not supported in --build-web. Use --build-hybrid or --build-app instead.',
                    sline,
                )
            pname = _js_ident("proc_" + str(step.proc.verb))
            args = ", ".join(_emit_sym_val(a, env_map, self_var, compiler=compiler, line=sline) for a in step.args)
            call_js = f"await {pname}(w{', ' + args if args else ''})"
            if step.ret_slot:
                seen_locals.add(str(step.ret_slot).lower())
                out.append(f"{indent}w.setVar({json.dumps(str(step.ret_slot))}, {call_js});")
            else:
                out.append(f"{indent}{call_js};")
        elif isinstance(step, prover.SCollUpdate):
            if str(step.op) not in ("add", "remove", "set"):
                _fail_unsupported_web(
                    f'Collection update "{step.op}" is not supported in --build-web. Use --build-hybrid or --build-app instead.',
                    sline,
                )
            tref = _emit_target_ref(step.target, env_map, self_var, compiler=compiler, line=sline)
            a1 = _emit_sym_val(step.arg1, env_map, self_var, compiler=compiler, line=sline) if step.arg1 is not None else "void 0"
            a2 = _emit_sym_val(step.arg2, env_map, self_var, compiler=compiler, line=sline) if step.arg2 is not None else "void 0"
            owner = "void 0"
            if isinstance(step.target, prover.SField):
                owner = _emit_target_ref(step.target.target, env_map, self_var, compiler=compiler, line=sline)
            out.append(f"{indent}w.collUpdate({json.dumps(str(step.op))}, {tref}, {a1}, {a2}, {owner});")
        elif isinstance(step, prover.SJudge):
            proxy_lit = json.dumps(ai_proxy or "/api/ai")
            q_expr = _emit_sym_val(step.question_expr, env_map, self_var, compiler=compiler, line=sline) if step.question_expr is not None else json.dumps(str(step.question_text or ""))
            s_expr = _emit_sym_val(step.subject_expr, env_map, self_var, compiler=compiler, line=sline) if step.subject_expr is not None else "void 0"
            choices_js = json.dumps(list(step.cset.choices)) if getattr(step, "cset", None) is not None else "void 0"
            reply = f"_jr{len(out)}"
            out.append(
                f"{indent}const {reply} = await callAiProxy({proxy_lit}, "
                f"{{ mode: 'judge', question: {q_expr}, subject: {s_expr}, choices: {choices_js} }}, w.strands.signal());"
            )
            if step.slot:
                seen_locals.add(str(step.slot).lower())
                out.append(f"{indent}w.setVar({json.dumps(str(step.slot))}, {reply}.answer);")
            if step.lslot:
                seen_locals.add(str(step.lslot).lower())
                out.append(f"{indent}w.setVar({json.dumps(str(step.lslot))}, Rat.from({reply}.likelihood));")
        elif isinstance(step, prover.SAsk):
            if step.source == "model":
                proxy_lit = json.dumps(ai_proxy or "/api/ai")
                prompt_js = json.dumps(str(step.prompt or ""))
                shape_js = json.dumps({"type": str(step.type_ or "text")})
                reply = f"_ar{len(out)}"
                out.append(
                    f"{indent}const {reply} = await callAiProxy({proxy_lit}, "
                    f"{{ mode: 'model', question: {prompt_js}, shape: {shape_js} }}, w.strands.signal());"
                )
                if step.slot:
                    seen_locals.add(str(step.slot).lower())
                    out.append(f"{indent}w.setVar({json.dumps(str(step.slot))}, {reply}.answer);")
            else:
                _fail_unsupported_web(
                    'Interactive "Ask" prompts are not supported in --build-web. Use --build-hybrid or --build-app instead.',
                    sline,
                )
        elif isinstance(step, prover.SOpaque):
            _cm = getattr(compiler, "location_crossing_syms", {}).get(id(step)) if compiler is not None else None
            meta = _cm[1] if _cm is not None and _cm[0] is step else None
            if meta is not None:
                in_pairs = []
                for in_name, in_slot, in_type in meta["inputs"]:
                    _sent_type(compiler, in_type, in_name, sline)
                    ref = env_map.get(str(in_slot), f"w.getVar({json.dumps(str(in_slot))})")
                    in_pairs.append(f"{json.dumps(in_name)}: {ref}")
                out_types = {out_name: _sent_type(compiler, out_type, out_name, sline, reply=True)
                             for out_name, _, out_type in meta["outputs"]}
                key_js = _emit_sym_val(meta["key_sym"], env_map, self_var, compiler=compiler, line=sline) if meta.get("key_sym") is not None else "void 0"
                reply = f"_cr{len(out)}"
                out.append(
                    f"{indent}const {reply} = await w.crossPlace({json.dumps(meta['to_place'])}, "
                    f"{json.dumps(meta['crossing_id'])}, {{{', '.join(in_pairs)}}}, {json.dumps(out_types)}, {key_js});"
                )
                for out_name, out_slot, _ in meta["outputs"]:
                    ref = env_map.get(str(out_slot))
                    if ref:
                        out.append(f"{indent}{ref} = {reply}[{json.dumps(out_name)}];")
                    else:
                        out.append(f"{indent}w.setVar({json.dumps(str(out_slot))}, {reply}[{json.dumps(out_name)}]);")
            else:
                out.extend(_emit_opaque_line(step, env_map, self_var, indent))
        else:
            _fail_unsupported_web(
                "A step in this program is not supported in --build-web. Use --build-hybrid or --build-app instead.",
                sline,
            )
    return out


def _parse_reaction_header(line_text: str) -> tuple[str | None, str | None, str, bool]:
    clean = _FIRST_TIME_RE.sub("", line_text.strip().rstrip(":").strip())
    m = re.match(
        r"^Whenever\s+(?:(a|an)\s+)?(.+?)\s+(becomes|is)\s+(?:(not)\s+)?([A-Za-z][A-Za-z0-9_-]*)$",
        clean,
        re.IGNORECASE,
    )
    if not m:
        return None, None, "pressed", True
    article, subject, verb, neg, adj = m.groups()
    subject_key = subject.strip().lower()
    if article:
        return subject_key, None, adj.lower(), neg is None
    return None, subject_key, adj.lower(), neg is None


def _number_files_by_order(compiler, text: str) -> str:
    """A private name carries the number of its file, which counts every file this process has ever read. In a page it
    is the file's place in the program, so that a program always gives the same page."""
    units = dict.fromkeys((compiler.main, *compiler.chapters.values(), *compiler.library_units.values()))
    order = {str(unit.number): str(at) for at, unit in enumerate(units)}
    return re.sub(r"(?<!\\)\\u0000(\d+)", lambda found: "\\u0000" + order.get(found[1], found[1]), text)


def _refuse_what_a_page_would_drop(compiler):
    """A page answers what a person does. It has no part yet for a sentence that something else sets off."""
    if "page" not in compiler.library_units:
        return
    answers = {id(effects.line): effects for _, effects in compiler.reaction_effects}
    named = {name.lower() for name, _ in compiler.names.every()}
    kinds = {kind.word.lower() for kind in compiler.kinds.values()}
    other = "Use --build-hybrid or --build-app instead."
    for _, _, line in compiler.reactions_sym:
        if getattr(line, "route_block", None) is not None:
            continue
        kind, thing, _, _ = _parse_reaction_header(line.text)
        effects = answers.get(id(line))
        marks = {mark for _, mark in getattr(effects, "momentary_marks", None) or ()}
        if not marks or not marks <= {"pressed", "changed", "entered"}:
            _fail_unsupported_web(
                f"A page built with --build-web runs a \"Whenever\" only when a person presses, changes or enters "
                f"something, so this one would never run. Write what it does in the answer to that. {other}", line)
        if kind not in kinds and thing not in named:
            _fail_unsupported_web(
                f"A page built with --build-web can't run this \"Whenever\" yet: it has to name one thing or one kind, "
                f"outside every \"Inside each ...:\". {other}", line)
    for _, line in compiler.settled_sym:
        _fail_unsupported_web(
            f"A page built with --build-web doesn't carry out \"Whenever everything has settled:\" yet. {other}", line)
    for _, sym, line in compiler.kept_sym:
        if sym is None:
            _fail_unsupported_web(
                f"A page built with --build-web can't keep this up to date yet, because it is about the parts of "
                f"something. {other}", line)


def _changed_by_a_page(compiler):
    """The properties, adjectives and kinds of things that the answers of a page may change."""
    bodies = [body for _, body, _ in compiler.reactions_sym]
    own = [*compiler.procs.values(), *compiler.workouts.values()]
    libraries = set(compiler.library_units.values())
    bodies += [each.sym_body for each in own if each.unit not in libraries and getattr(each, "sym_body", None)]
    changed, made, removed, seen = set(), set(), set(), {}
    for body in bodies:
        for node in _walk_sym(body, seen):
            if isinstance(node, (prover.SAssign, prover.SAugAssign)) and node.target_kind == "field":
                changed.add(str(node.prop))
            elif isinstance(node, prover.SCollUpdate) and isinstance(node.target, prover.SField):
                changed.add(str(node.target.prop))
            elif isinstance(node, prover.SSetAdj):
                changed.add(str(node.adj))
            elif isinstance(node, prover.SCreate):
                made.update(str(kind) for kind in compiler.ancestors(node.kind))
            elif isinstance(node, prover.SRemove):
                removed.add(base(str(getattr(node.target, "type_", None) or "")))
    changed.update(str(effects.changes[0][0][2]) for effects, _, _ in compiler.kept_sym if effects.changes)
    if removed:
        changed.update(str(prop) for kind in compiler.kinds.values() for prop, type_ in kind.fields.items()
                       if is_opt(type_) and base(type_) in compiler.kinds)
    return changed, made, removed


def _read_by(rule):
    """The properties and adjectives that a rule is about."""
    names = {str(name) for name in (rule.prop, *(getattr(rule, "props", None) or ())) if name}
    for node in _walk_sym((getattr(rule, "sym", None), getattr(rule, "unless_nothing", None)), {}):
        if isinstance(node, prover.SField):
            names.add(str(node.prop))
        elif isinstance(node, prover.SAdj):
            names.add(str(node.adj))
    return names


def _emit_rule(rule, kind, world, compiler) -> str | None:
    """The rule as the page checks it, or nothing if a page can't."""
    test = getattr(rule, "sym", None)
    optional = getattr(rule, "unless_nothing", None)
    if hasattr(rule, "remember") or (test is None and optional is None):
        return None
    slots = {str(node.slot) for node in _walk_sym(test or optional, {}) if isinstance(node, prover.SVar)}
    if any(slot != kind and (slot.startswith("\0") or slot not in world.globals.vars) for slot in slots):
        return None
    try:
        written = _emit_sym_val(test or optional, {str(kind): "self"}, "self", compiler=compiler, line=rule.line)
    except EnglishError:
        return None
    if "await " in written:
        return None
    if test is None:
        written = f"w.getField(self, {json.dumps(str(rule.prop))}) == void 0 || {written}"
    return (f"  w.addRule({json.dumps(str(kind))}, {json.dumps(rule.text, ensure_ascii=False)}, "
            f"(w, self) => {written});")


def _rules_of_a_page(world, compiler) -> list[str]:
    """Every rule that something on the page could break. What a page can't check is refused, never dropped."""
    changed, made, _ = _changed_by_a_page(compiler)
    lines = []

    def in_reach(kind, props):
        return kind in made or not changed.isdisjoint(props) or (
            "wording" in props and world.base_kind(kind, page_lib.KINDS) in ("field", "editor"))

    libraries = set(compiler.library_units.values())

    for kind, rules in world.rules.items():
        for rule in rules:
            reached = in_reach(kind, _read_by(rule) or changed)
            if not reached and compiler.kinds[kind].unit in libraries:
                continue
            written = _emit_rule(rule, kind, world, compiler)
            if written is not None:
                lines.append(written)
            elif reached:
                _refuse_a_rule(rule.text, getattr(rule, "line", None))
    lines_of = {rule.text: rule.line for rule in compiler.unique_rules}
    for kind, prop, text, _ in world.unique_rules:
        if in_reach(kind, {str(prop)}):
            _refuse_a_rule(text, lines_of.get(text))
    return lines


def _refuse_a_rule(text, line):
    _fail_unsupported_web(
        f"A page built with --build-web can't check this rule yet, so a press could break it: \"{text.rstrip('.')}\". "
        "Use --build-hybrid or --build-app instead.", line)


def _refuse_parts_on_a_page(compiler):
    """A page can't build or take away the parts that belong to a thing."""
    whole = {str(name) for name, kind in compiler.kinds.items() if kind.components}
    if not whole:
        return
    _, made, removed = _changed_by_a_page(compiler)
    gone = {name for name in whole if removed.intersection((*compiler.ancestors(name), ""))}
    if made & whole or gone:
        word = _word_of(compiler, sorted(made & whole or gone)[0])
        _fail_unsupported_web(
            f"A page built with --build-web can't make or remove {article(word)} yet, because it has parts of its own. "
            "Use --build-hybrid or --build-app instead.")


def _compile_web_app_js(program, world, *, ai_proxy: str | None = None, place_peers: dict[str, str] | None = None) -> str:
    compiler = program.compiler
    _refuse_what_a_page_would_drop(compiler)
    _refuse_parts_on_a_page(compiler)
    rule_defs = _rules_of_a_page(world, compiler)
    initial_data = _capture_initial_world_data(world, compiler)
    initial_json = json.dumps(initial_data, ensure_ascii=False).replace("<", "\\u003c")
    proxy_js = json.dumps(ai_proxy) if ai_proxy else "void 0"
    peers_js = json.dumps(place_peers or {}, ensure_ascii=False).replace("<", "\\u003c")

    ir = getattr(program, "ir", None)

    proc_defs: list[str] = []
    lib_units = set(getattr(compiler, "library_units", {}).values())
    for proc in getattr(compiler, "procs", {}).values():
        if getattr(proc, "unit", None) in lib_units or not getattr(proc, "sym_body", None):
            continue
        fn_name = _js_ident("proc_" + str(proc.verb))
        env_map = {}
        param_names = []
        for p in proc.params:
            pid = _js_ident("p_" + str(p.name))
            env_map[str(p.name)] = pid
            param_names.append(pid)
        body_lines = _emit_sym_steps(proc.sym_body, env_map, self_var="void 0", indent="  ", ai_proxy=ai_proxy, compiler=compiler)
        sig = ", ".join(["w"] + param_names)
        proc_defs.append(f"export async function {fn_name}({sig}) {{\n" + "\n".join(body_lines) + "\n}")

    for wo in getattr(compiler, "workouts", {}).values():
        if getattr(wo, "unit", None) in lib_units or not getattr(wo, "sym_body", None):
            continue
        fn_name = _js_ident("wo_" + str(wo.name))
        env_map = {}
        param_names = []
        for p in wo.params:
            pid = _js_ident("p_" + str(p.name))
            env_map[str(p.name)] = pid
            param_names.append(pid)
        body_lines = _emit_sym_steps(wo.sym_body, env_map, self_var="void 0", indent="  ", ai_proxy=ai_proxy, compiler=compiler)
        sig = ", ".join(["w"] + param_names)
        proc_defs.append(f"export async function {fn_name}({sig}) {{\n" + "\n".join(body_lines) + "\n}")

    keeper_defs: list[str] = []
    if isinstance(ir, dict) and ir.get("keepers"):
        for k_entry in ir["keepers"]:
            target_key = json.dumps(str(k_entry.get("target") or ""))
            prop = json.dumps(str(k_entry.get("prop") or ""))
            expr_js = k_entry.get("js") or "void 0"
            keeper_defs.append(
                f"  w.addKeeper(() => {{\n"
                f"    const _t = w.resolveTarget({target_key});\n"
                f"    if (_t && !_t.removed) w.setField(_t, {prop}, {expr_js});\n"
                f"  }});"
            )
    else:
        named = {id(line): slot for (slot, _), line in compiler.kept_things.items()}
        for effects, sym, line in compiler.kept_sym:
            section, kind_name, kept_name = effects.changes[0][0][:3]
            if sym is None or section not in ("field", "mark"):
                continue
            value = _emit_sym_val(sym, {str(kind_name): "self"}, "self", compiler=compiler, line=line)
            store = f"setField(self, {json.dumps(str(kept_name))}, {value})" if section == "field" else (
                f"setMark(self, {json.dumps(str(kept_name))}, {value})")
            things = f"w.thingsOfKind({json.dumps(str(kind_name))})"
            if id(line) in named:
                things = f"[w.resolveTarget({json.dumps(str(named[id(line)]).lower())})]"
            keeper_defs.append(
                f"  w.addKeeper(() => {{\n"
                f"    for (const self of {things}) {{\n"
                f"      if (self && !self.removed) w.{store};\n"
                f"    }}\n"
                f"  }});"
            )

    reaction_defs: list[str] = []
    for entry in getattr(compiler, "reactions_sym", ()) or ():
        shared_kind, body_syms, rline = entry
        hdr_kind, hdr_thing, adj, becomes = _parse_reaction_header(rline.text if rline else "")
        kind_lit = json.dumps(hdr_kind or shared_kind) if (hdr_kind or shared_kind) else "void 0"
        thing_lit = json.dumps(hdr_thing) if hdr_thing else "void 0"
        adj_lit = json.dumps(adj)
        becomes_lit = "true" if becomes else "false"
        route_block = getattr(rline, "route_block", None) if rline else None
        route_spec = "void 0"
        if route_block is not None:
            adj_lit = json.dumps("changed")
            segments = []
            route = getattr(route_block, "route", None)
            for segment in getattr(route, "segments", ()) if route is not None else ():
                segments.append({
                    "literal": getattr(segment, "literal", None),
                    "name": getattr(segment, "name", None),
                    "kind": getattr(segment, "kind", None),
                })
            parameters = [
                {"name": name, "kind": kind, "slot": slot}
                for name, kind, slot in getattr(route_block, "parameters", ())
            ]
            route_spec = json.dumps({
                "routerSlot": getattr(route_block, "router_slot", None),
                "fallback": bool(getattr(route_block, "fallback", False)),
                "segments": segments,
                "parameters": parameters,
            }, ensure_ascii=False)
        body_lines = _emit_sym_steps(body_syms, {}, self_var="self", indent="    ", ai_proxy=ai_proxy, compiler=compiler)
        if route_block is not None:
            parameter_slots = {
                name.casefold(): (kind, slot)
                for name, kind, slot in getattr(route_block, "parameters", ())
            }
            interpolated_lines = []
            for body_line in body_lines:
                title_call = re.fullmatch(r'(\s*w\.setTitle\()((?:"(?:\\.|[^"\\])*"))(\);)', body_line)
                if title_call:
                    try:
                        title_text = json.loads(title_call.group(2))
                    except (TypeError, ValueError):
                        title_text = None
                    if isinstance(title_text, str):
                        parts = []
                        cursor = 0
                        for placeholder in re.finditer(r"\{the ([A-Za-z]+(?: [A-Za-z]+)*)\}", title_text, re.I):
                            parameter = parameter_slots.get(placeholder.group(1).casefold())
                            if parameter is None:
                                continue
                            if placeholder.start() > cursor:
                                parts.append(json.dumps(title_text[cursor:placeholder.start()]))
                            kind, slot = parameter
                            parts.append(f"w.fmt(w.getVar({json.dumps(slot)}), {json.dumps('number' if kind == 'number' else 'text')})")
                            cursor = placeholder.end()
                        if cursor:
                            if cursor < len(title_text):
                                parts.append(json.dumps(title_text[cursor:]))
                            body_line = title_call.group(1) + "(" + " + ".join(parts) + ")" + title_call.group(3)
                interpolated_lines.append(body_line)
            body_lines = interpolated_lines
        first = next((each.first for each in world.reactions if each.first is not None and each.line is rline), None)
        first = "" if first is None else f" first: {[serial for rule, serial in world.past if rule == first.rule]},"
        reaction_defs.append(
            f"  w.addReaction({{ kind: {kind_lit}, thingKey: {thing_lit}, adjective: {adj_lit}, becomes: {becomes_lit},{first} routeSpec: {route_spec}, async run(w, self) {{\n"
            + "\n".join(body_lines)
            + "\n  }});"
        )

    runtime_core = _WEB_APP_RUNTIME_JS.replace("__INITIAL_DATA__", initial_json).replace("__AI_PROXY__", proxy_js).replace("__PLACE_PEERS_JSON__", peers_js)
    extra_parts = []
    if proc_defs:
        extra_parts.append("\n\n".join(proc_defs))
    wire_lines = ["export function registerProgram(w) {"]
    wire_lines.extend(rule_defs)
    wire_lines.extend(keeper_defs)
    wire_lines.extend(reaction_defs)
    wire_lines.append("}")
    extra_parts.append("\n".join(wire_lines))
    extra_parts.append(
        "export function boot(mount) {\n"
        "  const w = new World(INITIAL_DATA, AI_PROXY);\n"
        "  registerProgram(w);\n"
        "  w.settle();\n"
        "  if (mount != void 0) w.mount(mount);\n"
        "  if (typeof window !== 'undefined') {\n"
        "    window.addEventListener('hashchange', () => { const next = normalizeRoute(window.location.hash); void w.event(() => next !== w.route ? w.navigate(next, false) : void 0); });\n"
        "    const initialRoute = normalizeRoute(window.location.hash); if (initialRoute !== w.route) void w.event(() => w.navigate(initialRoute, false));\n"
        "  }\n"
        "  return w;\n"
        "}\n"
        'if (typeof document !== "undefined") {\n'
        '  const _root = document.getElementById("englishscript-page");\n'
        "  if (_root != void 0) boot(_root);\n"
        "}\n"
    )
    return _number_files_by_order(program.compiler, runtime_core + "\n\n" + "\n\n".join(extra_parts))


_WEB_APP_RUNTIME_JS = r'''const _STR_KIND = typeof "";
const _BOOL_KIND = typeof true;
export const KEEP_ROUNDS = 10;

function normalizeRoute(path) {
  let clean = ("" + (path || "")).trim();
  if (clean.startsWith("#")) clean = clean.slice(1);
  if (!clean || clean === "/") return "/";
  if (!clean.startsWith("/")) clean = "/" + clean;
  while (clean.includes("//")) clean = clean.replace("//", "/");
  if (clean.length > 1 && clean.endsWith("/")) clean = clean.slice(0, -1);
  return clean;
}

export class EsFailure extends Error {
  constructor(kind, detail = "", own = null) {
    super(detail || kind);
    this.kind = kind;
    this.own = own;
    this.recoverable = true;
  }

  isOneOf(kinds) {
    return kinds.includes(this.own === null ? this.kind : this.own) || (this.own !== null && kinds.includes("failure"));
  }
}

export function refusalOf(body, place) {
  const said = (body && body.error) || "It gave no reason.";
  const refused = body && body.refused;
  if (!refused) return new EsFailure("network outage", "The " + place + " couldn't carry out the request: " + said);
  if (refused.recoverable === false) return new Error(said);
  return new EsFailure("" + refused.kind, said, refused.own ? refused.own.join("\n") : null);
}

function _gcd(a, b) {
  let x = a < 0n ? -a : a;
  let y = b < 0n ? -b : b;
  while (y !== 0n) {
    const t = x % y;
    x = y;
    y = t;
  }
  return x === 0n ? 1n : x;
}

function _own(table, key) {
  return Object.prototype.hasOwnProperty.call(table, key) ? table[key] : void 0;
}

function _groupInt(digits) {
  let out = "";
  let count = 0;
  for (let i = digits.length - 1; i >= 0; i--) {
    if (count > 0 && count % 3 === 0) out = "," + out;
    out = digits[i] + out;
    count++;
  }
  return out;
}

function safeLinkAddress(value) {
  const address = (value == void 0 ? "" : "" + value).trim();
  const cleaned = address.replace(/[\x00-\x20]+/g, "");
  const head = cleaned.split(/[/?#]/, 1)[0];
  if (!head.includes(":")) return address;
  const scheme = head.split(":", 1)[0].toLowerCase();
  return scheme === "http" || scheme === "https" || scheme === "mailto" ? address : "";
}

export class Rat {
  constructor(n, d = 1n) {
    let num = typeof n === "bigint" ? n : BigInt(n);
    let den = typeof d === "bigint" ? d : BigInt(d);
    if (den === 0n) throw new EsFailure("division by zero", "I can't divide by zero.");
    if (den < 0n) {
      num = -num;
      den = -den;
    }
    if (num === 0n) {
      this.n = 0n;
      this.d = 1n;
    } else {
      const g = _gcd(num, den);
      this.n = num / g;
      this.d = den / g;
    }
  }

  static fromText(raw) {
    const s = ("" + raw).trim().replace(/,/g, "");
    if (!s) return new Rat(0n, 1n);
    if (s.includes("/")) {
      const [a, b] = s.split("/", 2);
      return new Rat(BigInt(a.trim()), BigInt(b.trim()));
    }
    const neg = s.startsWith("-");
    const body = neg || s.startsWith("+") ? s.slice(1) : s;
    const dot = body.indexOf(".");
    if (dot < 0) {
      const v = BigInt(body);
      return new Rat(neg ? -v : v, 1n);
    }
    const whole = body.slice(0, dot) || "0";
    const frac = body.slice(dot + 1);
    const den = 10n ** BigInt(frac.length);
    const num = BigInt(whole) * den + BigInt(frac || "0");
    return new Rat(neg ? -num : num, den);
  }

  static from(v) {
    if (v instanceof Rat) return v;
    if (typeof v === "bigint") return new Rat(v, 1n);
    if (typeof v === "number") return Rat.fromText("" + v);
    if (typeof v === _STR_KIND) return Rat.fromText(v);
    if (v && v.__es === "rat") return new Rat(BigInt(v.n), BigInt(v.d));
    return new Rat(0n, 1n);
  }

  add(o) {
    const b = Rat.from(o);
    return new Rat(this.n * b.d + b.n * this.d, this.d * b.d);
  }

  sub(o) {
    const b = Rat.from(o);
    return new Rat(this.n * b.d - b.n * this.d, this.d * b.d);
  }

  mul(o) {
    const b = Rat.from(o);
    return new Rat(this.n * b.n, this.d * b.d);
  }

  div(o) {
    const b = Rat.from(o);
    if (b.n === 0n) throw new EsFailure("division by zero", "I can't divide by zero.");
    return new Rat(this.n * b.d, this.d * b.n);
  }

  mod(o) {
    const b = Rat.from(o);
    if (b.n === 0n) throw new EsFailure("division by zero", "I can't divide by zero.");
    const q = this.div(b).round("down");
    return this.sub(b.mul(q));
  }

  pow(o) {
    const b = Rat.from(o);
    if (b.d !== 1n) return Rat.fromText("" + Math.pow(Number(this.n) / Number(this.d), Number(b.n) / Number(b.d)));
    const exp = b.n;
    if (exp === 0n) return new Rat(1n, 1n);
    if (exp < 0n) return new Rat(this.d ** (-exp), this.n ** (-exp));
    return new Rat(this.n ** exp, this.d ** exp);
  }

  neg() {
    return new Rat(-this.n, this.d);
  }

  abs() {
    return new Rat(this.n < 0n ? -this.n : this.n, this.d);
  }

  cmp(o) {
    const b = Rat.from(o);
    const diff = this.n * b.d - b.n * this.d;
    return diff < 0n ? -1 : (diff > 0n ? 1 : 0);
  }

  isWhole() {
    return this.d === 1n;
  }

  scaled(places = 0) {
    const factor = 10n ** BigInt(places);
    const num = this.n * factor;
    const absNum = num < 0n ? -num : num;
    const whole = (absNum * 2n + this.d) / (2n * this.d);
    return num < 0n ? -whole : whole;
  }

  round(how = "nearest") {
    if (this.d === 1n) return this;
    if (how === "nearest") return new Rat(this.scaled(0), 1n);
    const q = this.n / this.d;
    const r = this.n % this.d;
    if (how === "down") return new Rat(r < 0n ? q - 1n : q, 1n);
    if (how === "up") return new Rat(r > 0n ? q + 1n : q, 1n);
    return new Rat(this.scaled(0), 1n);
  }

  fmt(kind = "number", currencies = {}) {
    const clean = ("" + (kind || "number")).replace(/\?$/, "");
    if (clean === "money") {
      const cents = this.scaled(2);
      const sign = cents < 0n ? "-" : "";
      const absC = cents < 0n ? -cents : cents;
      const dollars = absC / 100n;
      const rest = absC % 100n;
      const restText = rest === 0n ? "" : "." + ("" + rest).padStart(2, "0");
      return sign + "$" + _groupInt("" + dollars) + restText;
    }
    if (currencies && Object.prototype.hasOwnProperty.call(currencies, clean)) {
      const [sym, dec] = currencies[clean];
      const units = this.scaled(dec);
      const sign = units < 0n ? "-" : "";
      const absU = units < 0n ? -units : units;
      let numText;
      if (dec === 0) {
        numText = _groupInt("" + absU);
      } else {
        const base = 10n ** BigInt(dec);
        const whole = absU / base;
        const rest = absU % base;
        const restText = rest === 0n ? "" : "." + ("" + rest).padStart(dec, "0");
        numText = _groupInt("" + whole) + restText;
      }
      return sym ? (sign + sym + numText) : (sign + numText + " " + clean);
    }
    if (clean === "percent") {
      return this.mul(new Rat(100n, 1n)).fmt("number", currencies) + "%";
    }
    if (clean.slice(1, 9) === "measure:" && 10000n % this.d !== 0n) return this.n + "/" + this.d;
    if (this.d === 1n) {
      const sign = this.n < 0n ? "-" : "";
      const absN = this.n < 0n ? -this.n : this.n;
      return sign + _groupInt("" + absN);
    }
    const n = this.scaled(4);
    const sign = n < 0n ? "-" : "";
    const absN = n < 0n ? -n : n;
    const whole = absN / 10000n;
    const rest = absN % 10000n;
    let frac = ("" + rest).padStart(4, "0").replace(/0+$/, "");
    return sign + _groupInt("" + whole) + (frac ? "." + frac : "");
  }
}

export class UndoLog {
  constructor() {
    this.frames = [];
  }

  begin() {
    this.frames.push([]);
  }

  record(entry) {
    if (this.frames.length > 0) this.frames[this.frames.length - 1].push(entry);
  }

  commit() {
    const frame = this.frames.pop();
    if (frame && this.frames.length > 0) {
      const parent = this.frames[this.frames.length - 1];
      for (const item of frame) parent.push(item);
    }
  }

  rollback(world) {
    const frame = this.frames.pop() || [];
    for (let i = frame.length - 1; i >= 0; i--) {
      const entry = frame[i];
      if (entry[0] === "var") {
        if (entry[2]) world.vars.set(entry[1], entry[3]);
        else world.vars.delete(entry[1]);
      } else if (entry[0] === "field") {
        if (entry[3]) entry[1].fields[entry[2]] = entry[4];
        else delete entry[1].fields[entry[2]];
      } else if (entry[0] === "mark") {
        if (entry[3]) entry[1].marks.add(entry[2]);
        else entry[1].marks.delete(entry[2]);
      } else if (entry[0] === "made") {
        world.made.set(entry[1], entry[2]);
      } else if (entry[0] === "create") {
        entry[1].removed = true;
        world.things.delete(entry[1].serial);
        if (entry[1].key) {
          if (entry[2]) world.named.set(entry[1].key, entry[3]);
          else world.named.delete(entry[1].key);
        }
      } else if (entry[0] === "remove") {
        entry[1].removed = entry[2];
      } else if (entry[0] === "list") {
        entry[1].length = 0;
        for (const it of entry[2]) entry[1].push(it);
      } else if (entry[0] === "map") {
        entry[1].clear();
        for (const [k, v] of entry[2]) entry[1].set(k, v);
      } else if (entry[0] === "set") {
        entry[1].items = entry[2];
      }
    }
    world.dirtyAll = true;
  }
}

export class Strands {
  constructor() {
    this.controllers = new Set();
  }

  signal() {
    const ctrl = new AbortController();
    this.controllers.add(ctrl);
    return ctrl.signal;
  }

  wait(seconds, signal) {
    const ms = Math.max(0, Number(Rat.from(seconds).scaled(3)));
    return new Promise((resolve, reject) => {
      if (signal && signal.aborted) {
        reject(new EsFailure("cancelled"));
        return;
      }
      const id = setTimeout(resolve, ms);
      if (signal) {
        signal.addEventListener("abort", () => {
          clearTimeout(id);
          reject(new EsFailure("cancelled"));
        }, { once: true });
      }
    });
  }

  async fetchWeb(url, options = {}, signal) {
    const ctrl = new AbortController();
    this.controllers.add(ctrl);
    const sig = signal || ctrl.signal;
    try {
      const res = await fetch(url, { ...options, signal: sig });
      if (!res.ok) throw new EsFailure("web failure", "HTTP " + res.status);
      return await res.text();
    } finally {
      this.controllers.delete(ctrl);
    }
  }

  async all(tasks) {
    const ctrl = new AbortController();
    this.controllers.add(ctrl);
    try {
      return await Promise.all(tasks.map(fn => fn(ctrl.signal)));
    } catch (err) {
      ctrl.abort();
      throw err;
    } finally {
      this.controllers.delete(ctrl);
    }
  }

  cancelAll() {
    for (const ctrl of this.controllers) ctrl.abort();
    this.controllers.clear();
  }
}

export async function callAiProxy(proxyUrl, payload, signal) {
  const res = await fetch(proxyUrl, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
  if (!res.ok) throw new EsFailure("no model", "Proxy returned status " + res.status);
  const data = await res.json();
  if (payload.mode === "judge") {
    const likelihood = data && data.likelihood != void 0 ? Rat.from(data.likelihood) : Rat.from("0.5");
    if (likelihood.cmp(new Rat(0n, 1n)) < 0 || likelihood.cmp(new Rat(1n, 1n)) > 0) {
      throw new EsFailure("a bad reply", "Likelihood must be between 0 and 1.");
    }
    const answer = data && data.answer != void 0 ? data.answer : (likelihood.cmp(new Rat(1n, 2n)) >= 0);
    if (Array.isArray(payload.choices) && payload.choices.length > 0 && !payload.choices.includes(answer)) {
      throw new EsFailure("a bad reply", "Reply was not one of the allowed choices.");
    }
    return { answer, likelihood };
  }
  const want = payload.shape && payload.shape.type ? payload.shape.type : "text";
  const raw = data && data.answer != void 0 ? data.answer : data;
  if (want === "number" || want === "money" || want === "percent") {
    return { answer: Rat.from(raw) };
  }
  if (want === "truth" || want === "yes or no") {
    return { answer: raw === true || raw === "yes" };
  }
  return { answer: raw == void 0 ? "" : ("" + raw) };
}

function _hydrateValue(raw, thingsBySerial) {
  if (raw == void 0) return void 0;
  if (Array.isArray(raw)) return raw.map(v => _hydrateValue(v, thingsBySerial));
  if (typeof raw === "object") {
    if (raw.__es === "none") return void 0;
    if (raw.__es === "rat") return new Rat(BigInt(raw.n), BigInt(raw.d));
    if (raw.__es === "ref") return thingsBySerial.get(raw.serial);
    if (raw.__es === "map") {
      const m = new Map();
      for (const [k, v] of raw.pairs || []) m.set(_hydrateValue(k, thingsBySerial), _hydrateValue(v, thingsBySerial));
      return m;
    }
    if (raw.__es === "set") {
      return { __es: "set", items: (raw.items || []).map(v => _hydrateValue(v, thingsBySerial)) };
    }
  }
  return raw;
}

const _MOMENTARY = {
  button: ["pressed"],
  panel: ["pressed"],
  field: ["changed", "entered"],
  editor: ["changed"],
  toggle: ["changed"],
  checkbox: ["changed"],
  slider: ["changed"],
  card: ["reworded", "dismissed"],
  dialog: ["dismissed"],
  router: ["changed"],
};

export class World {
  constructor(data, aiProxy) {
    this.aiProxy = aiProxy;
    this.vars = new Map();
    this.things = new Map();
    this.named = new Map();
    this.keepers = [];
    this.listKeepers = [];
    this.reactions = [];
    this.undo = new UndoLog();
    this.kinds = data.kinds || {};
    this.made = new Map(Object.entries(data.made || {}));
    this.rules = [];
    this.paired = null;
    this.problems = [];
    this.alertEl = void 0;
    this.strands = new Strands();
    this.dirty = new Set();
    this.dirtyAll = true;
    this.currencies = data.currencies || {};
    this.records = data.records || {};
    this.choices = data.choices || {};
    this.bases = data.bases || {};
    this.nextSerial = data.nextSerial || 1;
    this.title = data.title || "";
    this.theme = data.theme || "system";
    this.route = data.route || "/";
    this.history = [this.route];
    this.mountEl = void 0;
    this.domNodes = new Map();
    this.domContainers = new Map();
    this.containerLooks = new Set(data.containerLooks || []);
    this.output = [];
    this.placePeers = Object.assign({}, PLACE_PEERS, (typeof globalThis !== "undefined" && globalThis.__PLACE_PEERS__) || {});
    this._events = [];
    this._inEvent = false;
    this._acting = 0;
    this._tryStack = [];
    this._trySeq = 0;
    this._runId = "";

    for (const item of data.things || []) {
      const t = {
        serial: item.serial,
        kind: item.kind,
        ownKind: item.ownKind || item.kind,
        name: item.name,
        key: item.key || item.name.toLowerCase(),
        containerLooks: item.containerLooks || [],
        selfContainerLooks: item.selfContainerLooks || [],
        fields: {},
        marks: new Set(item.marks || []),
        layers: item.layers || [],
        styles: item.styles || [],
        arrange: item.arrange || [],
        removed: false,
      };
      this.things.set(t.serial, t);
    }
    for (const item of data.things || []) {
      const t = this.things.get(item.serial);
      for (const [fk, fv] of Object.entries(item.fields || {})) {
        t.fields[fk] = _hydrateValue(fv, this.things);
      }
    }
    for (const [k, serial] of Object.entries(data.named || {})) {
      const t = this.things.get(serial);
      if (t) this.named.set(k.toLowerCase(), t);
    }
    for (const [vk, vv] of Object.entries(data.vars || {})) {
      this.vars.set(vk, _hydrateValue(vv, this.things));
    }
  }

  getVar(name) {
    return this.vars.get(name);
  }

  setVar(name, value) {
    const had = this.vars.has(name);
    const old = this.vars.get(name);
    if (had && this.eq(old, value)) return false;
    this.undo.record(["var", name, had, old]);
    this.vars.set(name, value);
    this.dirty.add("var:" + name);
    return true;
  }

  resolveTarget(key, selfThing) {
    if (key && typeof key === "object" && key.serial != void 0) return key;
    const low = ("" + (key || "")).toLowerCase();
    if (selfThing && (low === selfThing.kind || low === selfThing.key)) return selfThing;
    return this.named.get(low);
  }

  kindsOf(thing) {
    return [thing.ownKind, ...((_own(this.kinds, thing.ownKind) || {}).is || [])];
  }

  isA(thing, kind) {
    return thing.kind === kind || this.kindsOf(thing).includes(kind);
  }

  alive(thing) {
    if (thing && thing.removed) throw new EsFailure("removed thing", thing.name + " has been removed, so it can't be used any more.");
    return thing;
  }

  addRule(kind, text, holds) {
    this.rules.push({ kind, text, holds });
  }

  brokenRule(thing) {
    if (this.rules.length === 0) return void 0;
    for (const kind of this.kindsOf(thing)) {
      for (const rule of this.rules) {
        if (rule.kind === kind && !rule.holds(this, thing)) return rule.text;
      }
    }
    return void 0;
  }

  keepRules(thing, putBack) {
    if (this.paired) {
      this.paired.add(thing);
      return;
    }
    const broken = this.brokenRule(thing);
    if (broken === void 0) return;
    putBack();
    throw new EsFailure("broken rule", 'That would break a rule: "' + broken + '"');
  }

  async runPaired(fn) {
    const outer = this.paired;
    const pair = new Set();
    this.paired = pair;
    this.undo.begin();
    try {
      await fn();
      this.paired = null;
      for (const thing of pair) this.keepRules(thing, () => {});
      this.undo.commit();
    } catch (err) {
      this.undo.rollback(this);
      throw err;
    } finally {
      this.paired = outer;
    }
  }

  thingsOfKind(kind) {
    const out = [];
    for (const t of this.things.values()) {
      if (!t.removed && this.isA(t, kind)) out.push(t);
    }
    out.sort((a, b) => a.serial - b.serial);
    return out;
  }

  getField(thing, prop) {
    if (typeof thing === _STR_KIND) thing = this.resolveTarget(thing);
    if (!this.alive(thing) || !thing.fields) return void 0;
    return thing.fields[prop];
  }

  setField(thing, prop, value) {
    if (typeof thing === _STR_KIND) thing = this.resolveTarget(thing);
    if (!this.alive(thing) || !thing.fields) return false;
    const had = Object.prototype.hasOwnProperty.call(thing.fields, prop);
    const old = thing.fields[prop];
    if (had && this.eq(old, value)) return false;
    this.undo.record(["field", thing, prop, had, old]);
    thing.fields[prop] = value;
    this.keepRules(thing, () => {
      if (had) thing.fields[prop] = old;
      else delete thing.fields[prop];
    });
    this.dirty.add("thing:" + thing.serial + ":" + prop);
    return true;
  }

  hasMark(thing, adj) {
    if (typeof thing === _STR_KIND) thing = this.resolveTarget(thing);
    return !!(this.alive(thing) && thing.marks && thing.marks.has(adj));
  }

  setMark(thing, adj, active) {
    if (typeof thing === _STR_KIND) thing = this.resolveTarget(thing);
    if (!this.alive(thing) || !thing.marks) return false;
    const had = thing.marks.has(adj);
    const want = !!active;
    if (had === want) return false;
    this.undo.record(["mark", thing, adj, had]);
    if (want) thing.marks.add(adj);
    else thing.marks.delete(adj);
    this.dirty.add("mark:" + thing.serial + ":" + adj);
    return true;
  }

  createThing(kind, name, key, fields = {}, marks = [], word = kind) {
    const serial = this.nextSerial++;
    const count = (this.made.get(kind) || 0) + 1;
    this.undo.record(["made", kind, count - 1]);
    this.made.set(kind, count);
    if (name === void 0) name = word + " " + count;
    const t = {
      serial,
      kind: (_own(this.kinds, kind) || {}).drawn || kind,
      ownKind: kind,
      name,
      key: (key || name || "").toLowerCase(),
      fields: { ...fields },
      marks: new Set(marks),
      layers: [],
      styles: [],
      arrange: [],
      removed: false,
    };
    const broken = this.brokenRule(t);
    if (broken !== void 0) throw new EsFailure("broken rule", name + ' would break a rule: "' + broken + '"');
    this.things.set(serial, t);
    const hadNamed = t.key ? this.named.has(t.key) : false;
    const oldNamed = t.key ? this.named.get(t.key) : void 0;
    if (t.key) this.named.set(t.key, t);
    this.undo.record(["create", t, hadNamed, oldNamed]);
    this.dirtyAll = true;
    return t;
  }

  removeThing(thing) {
    if (!this.alive(thing)) return;
    this.letGoOf(thing);
    this.undo.record(["remove", thing, thing.removed]);
    thing.removed = true;
    this.dirtyAll = true;
  }

  letGoOf(thing) {
    const blockers = [], cleared = [], held = [];
    for (const other of this.things.values()) {
      if (other === thing || other.removed) continue;
      const facts = _own(this.kinds, other.ownKind) || {};
      for (const [prop, value] of Object.entries(other.fields)) {
        if (value === thing) ((facts.needs || []).includes(prop) ? blockers : cleared).push([other, prop]);
        else if (this.without(value, thing) !== value) ((facts.fixed || []).includes(prop) ? blockers : held).push([other, prop]);
      }
    }
    if (blockers.length > 0) {
      const names = blockers.map(([other, prop]) => other.name + "'s " + prop);
      const which = names.length === 1 ? names[0] : names.slice(0, -1).join(", ") + " and " + names[names.length - 1];
      throw new EsFailure("refused removal", "I can't remove " + thing.name + " while " + which + " still " + (names.length === 1 ? "points" : "point") + " at it.");
    }
    for (const [other, prop] of held.concat(cleared)) {
      const old = other.fields[prop];
      this.undo.record(["field", other, prop, true, old]);
      other.fields[prop] = old === thing ? void 0 : this.without(old, thing);
    }
    for (const [other] of cleared) {
      const broken = this.brokenRule(other);
      if (broken === void 0) continue;
      for (const [back, prop] of cleared) back.fields[prop] = thing;
      throw new EsFailure("broken rule", "Removing " + thing.name + ' would break a rule: "' + broken + '"');
    }
  }

  without(value, thing) {
    if (Array.isArray(value)) return value.includes(thing) ? value.filter(x => x !== thing) : value;
    if (value instanceof Map) {
      const kept = Array.from(value).filter(([k, v]) => k !== thing && v !== thing);
      return kept.length === value.size ? value : new Map(kept);
    }
    if (value && value.__es === "set" && value.items.includes(thing)) return { __es: "set", items: value.items.filter(x => x !== thing) };
    return value;
  }

  eq(a, b) {
    if (a === b) return true;
    if (a == void 0 || b == void 0) return a == void 0 && b == void 0;
    if (a instanceof Rat || b instanceof Rat) return Rat.from(a).cmp(Rat.from(b)) === 0;
    if (typeof a !== "object" || typeof b !== "object" || a.serial != void 0 || b.serial != void 0) return false;
    if (Array.isArray(a) || Array.isArray(b)) {
      return Array.isArray(a) && Array.isArray(b) && a.length === b.length && a.every((x, i) => this.eq(x, b[i]));
    }
    if (a instanceof Map || b instanceof Map) {
      return a instanceof Map && b instanceof Map && a.size === b.size && Array.from(a).every(([k, v]) => b.has(k) && this.eq(v, b.get(k)));
    }
    if (a.__es !== b.__es) return false;
    if (a.__es === "set") return a.items.length === b.items.length && a.items.every(x => b.items.some(y => this.eq(x, y)));
    if (!Array.isArray(a.fields) || !Array.isArray(b.fields) || a.kind !== b.kind || a.tag !== b.tag) return false;
    const other = new Map(b.fields);
    return a.fields.length === b.fields.length && a.fields.every(([k, v]) => other.has(k) && this.eq(v, other.get(k)));
  }

  cmp(a, b) {
    if (a instanceof Rat || b instanceof Rat || typeof a === "number" || typeof b === "number") {
      return Rat.from(a).cmp(Rat.from(b));
    }
    const sa = "" + a;
    const sb = "" + b;
    return sa < sb ? -1 : (sa > sb ? 1 : 0);
  }

  fmt(v, kind = "") {
    if (v == void 0) return "nothing";
    const written = kind.endsWith("?") ? kind.slice(0, -1) : kind;
    const type = _own(this.bases, written) || written;
    if (v instanceof Rat) {
      if (type === "time") return v.fmt("number", this.currencies) + (v.fmt("number", this.currencies) === "1" && v.d === 1n ? " second" : " seconds");
      return v.fmt(type || "number", this.currencies);
    }
    if (typeof v === _BOOL_KIND) return v ? "yes" : "no";
    if (typeof v === "object" && v.serial != void 0 && v.name != void 0) return v.name;
    if (typeof v === "object" && (v.__es === "tagged" || v.__es === "record")) {
      if (v.__es === "tagged" && (!v.fields || v.fields.length === 0)) return v.tag;
      const held = this.heldTypes(v, type);
      return (v.__es === "tagged" ? v.tag : v.kind) + " (" + v.fields.map(([k, x]) => k + " is " + this.fmt(x, _own(held, k) || "")).join(", ") + ")";
    }
    if (typeof v === "object" && v.__es === "set") return v.items.map(x => this.fmt(x, type.slice("set of ".length))).join(", ");
    if (Array.isArray(v)) return "(" + v.map(x => this.fmt(x, type.slice("list of ".length))).join(", ") + ")";
    if (v instanceof Map) {
      const [key, held] = type.slice("map from ".length).split(String.fromCharCode(0) + "to" + String.fromCharCode(0));
      return "{" + Array.from(v).map(([k, x]) => this.fmt(k, key) + ": " + this.fmt(x, held)).join(", ") + "}";
    }
    return "" + v;
  }

  heldTypes(v, type) {
    if (v.__es === "record") return _own(this.records, v.kind) || {};
    const tag = v.tag.toLowerCase();
    const named = _own(_own(this.choices, type) || {}, tag);
    if (named) return named;
    const fits = Object.values(this.choices).map(tags => _own(tags, tag)).filter(held => held && v.fields.every(([k]) => _own(held, k)));
    return fits.length && fits.every(held => JSON.stringify(held) === JSON.stringify(fits[0])) ? fits[0] : {};
  }

  contains(container, needle) {
    if (Array.isArray(container)) return container.some(x => this.eq(x, needle));
    if (container instanceof Map) return container.has(needle);
    if (container && container.__es === "set") return container.items.some(x => this.eq(x, needle));
    if (typeof container === _STR_KIND) return container.includes("" + needle);
    return false;
  }

  countOf(container) {
    if (Array.isArray(container)) return new Rat(BigInt(container.length), 1n);
    if (container instanceof Map) return new Rat(BigInt(container.size), 1n);
    if (container && container.__es === "set") return new Rat(BigInt(container.items.length), 1n);
    return new Rat(0n, 1n);
  }

  makeSet(items) {
    const out = [];
    for (const item of items) {
      if (!out.some(x => this.eq(x, item))) out.push(item);
    }
    return { __es: "set", items: out };
  }

  mapGet(m, k) {
    if (m instanceof Map) return m.get(k);
    return void 0;
  }

  iterItems(coll) {
    if (Array.isArray(coll)) return coll.slice();
    if (coll && coll.__es === "set") return (coll.items || []).slice();
    return [];
  }

  copyRecord(kind, src, updates) {
    const map = new Map();
    if (src && src.__es === "record" && Array.isArray(src.fields)) {
      for (const [k, v] of src.fields) map.set(k, v);
    }
    for (const [k, v] of updates || []) map.set(k, v);
    return { __es: "record", kind, fields: Array.from(map.entries()) };
  }

  collValue(op, target, a1, a2) {
    if (op === "list_add") {
      const out = Array.isArray(target) ? target.slice() : [];
      out.push(a1);
      return out;
    }
    if (op === "list_set_at") {
      const out = Array.isArray(target) ? target.slice() : [];
      const pos = Number(Rat.from(a1).scaled(0)) - 1;
      if (pos < 0 || pos >= out.length) throw new EsFailure("out of range", "List position is out of range.");
      out[pos] = a2;
      return out;
    }
    if (op === "list_remove_at") {
      const out = Array.isArray(target) ? target.slice() : [];
      const pos = Number(Rat.from(a1).scaled(0)) - 1;
      if (pos < 0 || pos >= out.length) throw new EsFailure("out of range", "List position is out of range.");
      out.splice(pos, 1);
      return out;
    }
    if (op === "list_remove_end") {
      const out = Array.isArray(target) ? target.slice() : [];
      if (out.length === 0) throw new EsFailure("empty list", "Cannot remove from an empty list.");
      if (a1 === "first") out.shift();
      else out.pop();
      return out;
    }
    if (op === "list_remove_val") {
      const out = Array.isArray(target) ? target.slice() : [];
      const idx = out.findIndex(x => this.eq(x, a1));
      if (idx >= 0) out.splice(idx, 1);
      return out;
    }
    if (op === "set_add") {
      const items = target && target.__es === "set" ? target.items.slice() : [];
      if (!items.some(x => this.eq(x, a1))) items.push(a1);
      return { __es: "set", items };
    }
    if (op === "set_remove") {
      const items = target && target.__es === "set" ? target.items.slice() : [];
      const idx = items.findIndex(x => this.eq(x, a1));
      if (idx >= 0) items.splice(idx, 1);
      return { __es: "set", items };
    }
    if (op === "map_set") {
      const out = target instanceof Map ? new Map(target) : new Map();
      out.set(a1, a2);
      return out;
    }
    if (op === "map_remove") {
      const out = target instanceof Map ? new Map(target) : new Map();
      out.delete(a1);
      return out;
    }
    return target;
  }

  collUpdate(op, target, a1, a2, owner) {
    if (!owner) return this.changeInside(op, target, a1, a2);
    this.undo.begin();
    try {
      this.changeInside(op, target, a1, a2);
      this.keepRules(this.alive(typeof owner === _STR_KIND ? this.resolveTarget(owner) : owner), () => {});
      this.undo.commit();
    } catch (err) {
      this.undo.rollback(this);
      throw err;
    }
  }

  changeInside(op, target, a1, a2) {
    if (Array.isArray(target)) {
      this.undo.record(["list", target, target.slice()]);
      if (op === "add") target.push(a1);
      else if (op === "remove") {
        const idx = target.findIndex(x => this.eq(x, a1));
        if (idx >= 0) target.splice(idx, 1);
      }
      this.dirtyAll = true;
    } else if (target instanceof Map) {
      this.undo.record(["map", target, Array.from(target.entries())]);
      if (op === "set") target.set(a1, a2);
      else if (op === "remove") target.delete(a1);
      this.dirtyAll = true;
    } else if (target && target.__es === "set") {
      this.undo.record(["set", target, target.items.slice()]);
      if (op === "add") {
        if (!target.items.some(x => this.eq(x, a1))) target.items.push(a1);
      } else if (op === "remove") {
        const idx = target.items.findIndex(x => this.eq(x, a1));
        if (idx >= 0) target.items.splice(idx, 1);
      }
      this.dirtyAll = true;
    }
  }

  setTitle(t) {
    this.title = "" + t;
    if (typeof document !== "undefined") document.title = this.title;
  }

  setTheme(mode) {
    this.theme = "" + mode;
    if (typeof document !== "undefined") {
      if (this.theme === "system") document.documentElement.removeAttribute("data-theme");
      else document.documentElement.setAttribute("data-theme", this.theme);
    }
  }

  async navigate(path, updateLocation = true) {
    const clean = normalizeRoute(path);
    if (clean === this.route) return;
    this.route = clean;
    if (this.history[this.history.length - 1] !== clean) this.history.push(clean);
    const routers = this.thingsOfKind("router");
    for (const r of routers) {
      await this.act(r, "changed", () => {
        this.setField(r, "path", clean);
        this.setMark(r, "changed", true);
      });
    }
    if (updateLocation && typeof window !== "undefined") {
      const hash = "#" + clean;
      if (window.location.hash !== hash) window.location.hash = hash;
    }
  }

  goBack() {
    if (this.history.length > 1) {
      this.history.pop();
      return this.navigate(this.history[this.history.length - 1]);
    }
  }

  say(text) {
    this.output.push("" + text);
  }

  addKeeper(fn) {
    this.keepers.push(fn);
  }

  addListKeeper(spec) {
    this.listKeepers.push({ spec, byKey: new Map() });
  }

  addReaction(spec) {
    this.reactions.push(spec);
  }

  async runAtomic(fn) {
    this.undo.begin();
    try {
      const res = await fn();
      this.undo.commit();
      return res;
    } catch (err) {
      this.undo.rollback(this);
      throw err;
    }
  }

  async runTry(fn, onFail, onAlways, maxTries = 1, worthAnother = () => true) {
    const attempts = Math.max(1, Number(Rat.from(maxTries).scaled(0)));
    const around = this._tryStack[this._tryStack.length - 1];
    if (around) around.parts += 1;
    else this._trySeq += 1;
    const tried = { name: around ? around.name + "." + around.parts : "" + this._trySeq,
      asked: around ? around.asked : new Map(), again: new Set(), parts: 0 };
    this._tryStack.push(tried);
    try {
      for (let idx = 0; idx < attempts; idx++) {
        tried.parts = 0;
        tried.again.clear();
        this.undo.begin();
        try {
          await fn(new Rat(BigInt(idx + 1), 1n));
          this.undo.commit();
          return;
        } catch (err) {
          this.undo.rollback(this);
          if (!(err instanceof EsFailure)) throw err;
          if (idx + 1 < attempts && worthAnother(err)) continue;
          if (onFail) {
            tried.name += ".failed";
            tried.parts = 0;
            tried.again.clear();
            await onFail(err);
            return;
          }
          throw err;
        }
      }
    } finally {
      this._tryStack.pop();
      if (onAlways) await onAlways();
    }
  }

  _toWire(val) {
    if (val == void 0) return null;
    if (val instanceof Rat) {
      const near = Number(val.n);
      return val.d === 1n && Number.isSafeInteger(near) ? near : val.n + "/" + val.d;
    }
    if (Array.isArray(val)) return val.map(v => this._toWire(v));
    if (typeof val === "object" && val.__es === "set") return val.items.map(v => this._toWire(v));
    if (typeof val === "object" && val.__es === "record") {
      const out = {};
      const fields = val.fields || [];
      for (const [k, v] of Array.isArray(fields) ? fields : Object.entries(fields)) out[k] = this._toWire(v);
      return out;
    }
    return val;
  }

  _fromWire(val, typeKey) {
    if (val == void 0) return void 0;
    const plain = ("" + (typeKey || "")).replace(/\?$/, "");
    if (plain === "number" || plain === "money" || plain === "percent" || plain === "time") return Rat.from(val);
    if (plain === "yes or no") return !!val;
    if (plain === "text") return "" + val;
    if (plain.startsWith("list of ")) return val.map(v => this._fromWire(v, plain.slice(8)));
    return val;
  }

  async crossPlace(place, crossingId, inputs, outputTypes, explicitKey) {
    const key = "" + place;
    const slug = key.trim().toLowerCase().replace(/\s+/g, "_");
    const peers = Object.assign({}, this.placePeers, (typeof globalThis !== "undefined" && globalThis.__PLACE_PEERS__) || {});
    const baseUrl = (peers[key] || peers[key.toLowerCase()] || peers[slug] || "").replace(/\/+$/, "");
    if (!baseUrl) throw new EsFailure("network outage", "No peer URL for " + place);
    const wireInputs = {};
    for (const [k, v] of Object.entries(inputs || {})) wireInputs[k] = this._toWire(v);
    let idemKey;
    if (!this._runId) this._runId = Array.from(crypto.getRandomValues(new Uint32Array(4)), n => n.toString(36)).join("-") + ":";
    if (explicitKey != void 0) {
      idemKey = crossingId + ":" + explicitKey;
    } else if (this._tryStack.length > 0) {
      const top = this._tryStack[this._tryStack.length - 1];
      const asker = top.name + ":" + crossingId + ":";
      const request = JSON.stringify(wireInputs);
      const asked = top.asked.get(asker) || [];
      top.asked.set(asker, asked);
      let found = asked.findIndex((earlier, at) => earlier === request && !top.again.has(asker + at));
      if (found < 0) found = asked.push(request) - 1;
      top.again.add(asker + found);
      idemKey = this._runId + "try:" + asker + (found + 1);
    } else {
      this._trySeq += 1;
      idemKey = this._runId + "call:" + this._trySeq + ":" + crossingId;
    }
    let res;
    try {
      res = await fetch(baseUrl + "/cross/" + encodeURIComponent(crossingId), {
        method: "POST",
        headers: { "Content-Type": "application/json", "Idempotency-Key": idemKey },
        body: JSON.stringify({ idempotency_key: idemKey, inputs: wireInputs }),
      });
    } catch (err) {
      throw new EsFailure("network outage", "Fetch failed for " + place + ": " + (err && err.message ? err.message : err));
    }
    let body;
    try {
      body = await res.json();
    } catch (err) {
      throw new EsFailure("network outage", "HTTP " + res.status + " from " + place);
    }
    if (!body || !body.ok) throw refusalOf(body, place);
    const out = {};
    for (const [k, t] of Object.entries(outputTypes || {})) out[k] = this._fromWire(body.outputs ? body.outputs[k] : void 0, t);
    return out;
  }

  reconcileListKeepers() {
    for (const entry of this.listKeepers) {
      const items = entry.spec.source(this) || [];
      const seen = new Set();
      for (let i = 0; i < items.length; i++) {
        const item = items[i];
        const key = item && item.serial != void 0 ? item.serial : i;
        seen.add(key);
        let widget = entry.byKey.get(key);
        if (!widget || widget.removed) {
          widget = entry.spec.create(this, item);
          entry.byKey.set(key, widget);
        }
        if (entry.spec.update) entry.spec.update(this, widget, item, i);
      }
      for (const [key, widget] of Array.from(entry.byKey.entries())) {
        if (!seen.has(key)) {
          this.removeThing(widget);
          entry.byKey.delete(key);
        }
      }
    }
  }

  settle() {
    for (let round = 0; round < KEEP_ROUNDS; round++) {
      if (!this.dirtyAll && this.dirty.size === 0) break;
      this.dirty.clear();
      this.dirtyAll = false;
      this.reconcileListKeepers();
      for (const k of this.keepers) k(this);
      if (!this.dirtyAll && this.dirty.size === 0) return;
    }
    if (this.dirtyAll || this.dirty.size > 0) {
      throw new EsFailure("a circle of Keep rules", "Keep rules did not settle within " + KEEP_ROUNDS + " rounds.");
    }
  }

  async event(fn) {
    this._events.push(fn);
    if (this._inEvent) return;
    this._inEvent = true;
    while (this._events.length > 0) await this._turn(this._events.shift());
    this._inEvent = false;
  }

  async _turn(fn) {
    const { route, title, theme } = this;
    const history = this.history.slice();
    this.undo.begin();
    try {
      await fn();
      this.undo.commit();
      this.showProblem();
    } catch (err) {
      while (this.undo.frames.length > 0) this.undo.rollback(this);
      this.dirty.clear();
      this.dirtyAll = false;
      this.paired = null;
      this._acting = 0;
      this._tryStack = [];
      Object.assign(this, { route, history });
      if (this.title !== title) this.setTitle(title);
      if (this.theme !== theme) this.setTheme(theme);
      if (typeof window !== "undefined" && window.location && normalizeRoute(window.location.hash) !== route) window.location.hash = "#" + route;
      this.couldNot(err);
    }
  }

  couldNot(err) {
    const known = err instanceof EsFailure;
    if (!known && typeof console !== "undefined") console.error(err);
    const message = known ? err.message : "Something went wrong on this page.";
    this.problems.push(message);
    this.say("That could not be done: " + message);
    this.render();
    this.showProblem(message);
  }

  showProblem(message) {
    if (this.alertEl) this.alertEl.remove();
    this.alertEl = void 0;
    if (message === void 0 || this.mountEl == void 0) return;
    this.alertEl = document.createElement("p");
    this.alertEl.className = "es-problem";
    this.alertEl.setAttribute("role", "alert");
    this.alertEl.textContent = message;
    this.mountEl.insertBefore(this.alertEl, this.mountEl.firstChild);
  }

  async act(thing, adj, mutateFn) {
    this._acting += 1;
    try {
      await this._answer(thing, adj, mutateFn);
      if (this._acting === 1) this.settle();
    } finally {
      this._acting -= 1;
    }
    if (this._acting > 0) return;
    for (const t of this.things.values()) {
      for (const m of _MOMENTARY[t.kind] || []) t.marks.delete(m);
    }
    this.render();
  }

  async _answer(thing, adj, mutateFn) {
    if (mutateFn) mutateFn();
    for (const r of this.reactions) {
      const matchesThing = r.thingKey != void 0 ? (thing.key === r.thingKey) : this.isA(thing, r.kind);
      if (matchesThing && r.adjective === adj) {
        if (r.routeSpec) {
          const path = thing.fields.path == void 0 ? this.route : thing.fields.path;
          const values = this._routeValues(r.routeSpec, path);
          if (values == void 0) continue;
          for (const [slot, value] of values) this.setVar(slot, value);
        }
        const active = thing.marks.has(adj);
        if (active === r.becomes) {
          if (r.first && (r.first.includes(thing.serial) || !this.setVar("\0first:" + this.reactions.indexOf(r) + ":" + thing.serial, true))) continue;
          await r.run(this, thing);
        }
      }
    }
  }

  _routeValues(spec, path) {
    const clean = normalizeRoute(path);
    const parts = clean === "/" ? [] : clean.slice(1).split("/");
    const match = route => {
      if (!route || route.fallback || route.segments.length !== parts.length) return void 0;
      const values = new Map();
      for (let i = 0; i < route.segments.length; i++) {
        const segment = route.segments[i];
        const part = parts[i];
        if (segment.literal != void 0) {
          if (segment.literal !== part) return void 0;
        } else {
          if (!part) return void 0;
          if (segment.kind === "whole number") {
            if (!/^-?[0-9]+$/.test(part)) return void 0;
            values.set(segment.name, new Rat(BigInt(part), 1n));
          } else values.set(segment.name, part);
        }
      }
      return values;
    };
    if (spec.fallback) {
      const matched = this.reactions.some(reaction => {
        const other = reaction.routeSpec;
        return other && !other.fallback && other.routerSlot === spec.routerSlot && match(other) != void 0;
      });
      return matched ? void 0 : new Map();
    }
    const matched = match(spec);
    if (matched == void 0) return void 0;
    return new Map((spec.parameters || []).map(parameter => [parameter.slot, matched.get(parameter.name)]));
  }

  mount(rootEl) {
    this.mountEl = rootEl;
    this.domNodes.clear();
    this.domContainers.clear();
    rootEl.textContent = "";
    this.render();
  }

  _makeElement(thing) {
    const k = thing.kind;
    let el;
    if (k === "heading") {
      const lvl = Math.min(6, Math.max(1, Number(Rat.from(thing.fields.level || 1).scaled(0))));
      el = document.createElement("h" + lvl);
    } else if (k === "panel") {
      el = document.createElement("section");
      const h = document.createElement("h2");
      h.className = "es-panel-title";
      const body = document.createElement("div");
      body.className = "es-panel-body";
      el.appendChild(h);
      el.appendChild(body);
    } else if (k === "header") el = document.createElement("header");
    else if (k === "navigation") el = document.createElement("nav");
    else if (k === "sidebar") el = document.createElement("aside");
    else if (k === "article") el = document.createElement("article");
    else if (k === "footer") el = document.createElement("footer");
    else if (k === "button") {
      el = document.createElement("button");
      el.setAttribute("type", "button");
      el.addEventListener("click", () => {
        void this.event(() => this.act(thing, "pressed", () => this.setMark(thing, "pressed", true)));
      });
    } else if (k === "field") {
      el = document.createElement("input");
      el.setAttribute("type", "text");
      el.addEventListener("input", () => {
        const typed = el.value;
        void this.event(() => this.act(thing, "changed", () => {
          this.setField(thing, "wording", typed);
          this.setMark(thing, "changed", true);
        }));
      });
      el.addEventListener("keydown", ev => {
        if (ev.key === "Enter") {
          const typed = el.value;
          void this.event(() => this.act(thing, "entered", () => {
            this.setField(thing, "wording", typed);
            this.setMark(thing, "entered", true);
          }));
        }
      });
    } else if (k === "editor") {
      el = document.createElement("textarea");
      el.addEventListener("input", () => {
        const typed = el.value;
        void this.event(() => this.act(thing, "changed", () => {
          this.setField(thing, "wording", typed);
          this.setMark(thing, "changed", true);
        }));
      });
    } else if (k === "toggle" || k === "checkbox") {
      el = document.createElement("label");
      const box = document.createElement("input");
      box.setAttribute("type", "checkbox");
      if (k === "toggle") box.setAttribute("role", "switch");
      const span = document.createElement("span");
      el.appendChild(box);
      el.appendChild(span);
      box.addEventListener("change", () => {
        const checked = box.checked;
        void this.event(() => this.act(thing, "changed", () => {
          this.setMark(thing, "checked", checked);
          this.setMark(thing, "changed", true);
        }));
      });
    } else if (k === "link") {
      el = document.createElement("a");
    } else if (k === "divider") {
      el = document.createElement("hr");
    } else if (k === "badge") {
      el = document.createElement("span");
    } else if (k === "quote") {
      el = document.createElement("blockquote");
    } else {
      el = document.createElement("p");
    }
    el.setAttribute("data-kind", k);
    el.setAttribute("data-name", thing.name);
    el.setAttribute("data-serial", "" + thing.serial);
    return el;
  }

  _updateElement(thing, el) {
    const k = thing.kind;
    const classes = ["es-" + k];
    if (thing.fields.look) classes.push("look-" + ("" + thing.fields.look).toLowerCase().replace(/[^a-z0-9]+/g, "-"));
    el.className = classes.join(" ");
    el.hidden = thing.marks.has("hidden");
    if (k === "panel") {
      const h = el.querySelector(":scope > .es-panel-title");
      if (h) {
        const title = thing.fields.title;
        h.textContent = title == void 0 ? "" : "" + title;
        h.hidden = title == void 0;
      }
    } else if (k === "button") {
      el.textContent = thing.fields.label == void 0 ? "" : "" + thing.fields.label;
      el.disabled = thing.marks.has("disabled");
    } else if (k === "field" || k === "editor") {
      const val = thing.fields.wording == void 0 ? "" : "" + thing.fields.wording;
      if (el.value !== val) el.value = val;
      if (thing.fields.hint) el.setAttribute("placeholder", "" + thing.fields.hint);
      el.disabled = thing.marks.has("disabled");
    } else if (k === "toggle" || k === "checkbox") {
      const box = el.querySelector("input");
      const span = el.querySelector("span");
      if (box) {
        box.checked = thing.marks.has("checked");
        box.disabled = thing.marks.has("disabled");
      }
      if (span) span.textContent = thing.fields.label == void 0 ? "" : "" + thing.fields.label;
    } else if (k === "link") {
      el.textContent = thing.fields.wording == void 0 ? "" : "" + thing.fields.wording;
      const href = safeLinkAddress(thing.fields.target);
      if (href) el.setAttribute("href", href); else el.removeAttribute("href");
    } else if (k === "heading" || k === "paragraph" || k === "note" || k === "badge" || k === "quote") {
      el.textContent = thing.fields.wording == void 0 ? "" : "" + thing.fields.wording;
    }
  }

  render() {
    if (this.mountEl == void 0) return;
    const active = [];
    const holderFields = ["panel", "table", "row", "menu"];
    const isOmitted = (thing) => {
      const seen = new Set();
      let current = thing;
      while (current && !seen.has(current.serial)) {
        seen.add(current.serial);
        if (current.removed || current.marks.has("omitted")) return true;
        let holder;
        for (const field of holderFields) {
          const candidate = current.fields[field];
          if (candidate && candidate.serial != void 0) {
            holder = candidate;
            break;
          }
        }
        current = holder;
      }
      return false;
    };
    for (const t of this.things.values()) {
      if (t.removed || t.kind === "router" || t.kind === "keyboard") continue;
      if (isOmitted(t)) continue;
      active.push(t);
    }
    active.sort((a, b) => a.serial - b.serial);
    const activeIds = new Set(active.map(t => t.serial));
    for (const [serial, node] of Array.from(this.domNodes.entries())) {
      if (!activeIds.has(serial)) {
        const container = this.domContainers.get(serial);
        const display = container || node;
        if (display.parentNode) display.parentNode.removeChild(display);
        this.domNodes.delete(serial);
        this.domContainers.delete(serial);
      }
    }
    for (const t of active) {
      let el = this.domNodes.get(t.serial);
      if (!el) {
        el = this._makeElement(t);
        this.domNodes.set(t.serial, el);
      }
      this._updateElement(t, el);
      const lookNames = [...new Set([...(t.containerLooks || []), t.fields.look, ...(t.layers || [])])]
        .filter(Boolean).map(name => ("" + name).toLowerCase())
        .filter(name => this.containerLooks.has(name));
      const selfNames = new Set(t.selfContainerLooks || []);
      const selfClasses = lookNames.filter(name => selfNames.has(name)).map(name => "es-container-" + ("" + name).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, ""));
      el.className = [el.className, ...selfClasses].filter(Boolean).join(" ");
      const wrapNames = lookNames.filter(name => !selfNames.has(name));
      let container = this.domContainers.get(t.serial);
      if (wrapNames.length) {
        if (!container) {
          container = document.createElement("div");
          container.appendChild(el);
          this.domContainers.set(t.serial, container);
        }
        const classes = [...new Set(wrapNames.map(name => "es-container-" + ("" + name).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "")))];
        container.className = "es-self-container " + classes.join(" ");
      } else if (container) {
        if (container.parentNode) {
          container.parentNode.insertBefore(el, container);
          container.parentNode.removeChild(container);
        } else {
          container.removeChild(el);
        }
        this.domContainers.delete(t.serial);
      }
    }
    for (const t of active) {
      const el = this.domNodes.get(t.serial);
      const display = this.domContainers.get(t.serial) || el;
      const holder = t.fields.panel;
      let parent = this.mountEl;
      if (holder && holder.serial != void 0 && this.domNodes.has(holder.serial)) {
        const pNode = this.domNodes.get(holder.serial);
        parent = pNode.querySelector(":scope > .es-panel-body") || pNode;
      }
      if (display.parentNode !== parent) parent.appendChild(display);
    }
  }
}

const INITIAL_DATA = __INITIAL_DATA__;
const AI_PROXY = __AI_PROXY__;
const PLACE_PEERS = __PLACE_PEERS_JSON__;'''


def build_web_app(source: str, *, folder=None, name=None, ai_proxy: str | None = None, place_peers: dict[str, str] | None = None) -> BuildArtifact:
    program = _compile_and_verify(source, folder=folder, name=name)
    texts = _all_source_texts(program, source)
    _check_web_app_eligibility(program, texts, ai_proxy, allow_place_crossings=place_peers is not None)

    routes = _discover_routes(program, texts)
    default_title = Path(name).stem if name else "EnglishScript App"
    stub_places = None
    if place_peers is not None:
        from ._locations import SimulatedPlaces
        stub_places = SimulatedPlaces(faults={"*": ["network outage"] * 64})
    world, out_lines = _run_headless_route(program, "/", allow_stub_ai=True, places=stub_places)
    _refuse_client_confidential_text(world, include_source=True)
    _refuse_client_omitted_text(world)
    if _program_writes_omitted_page_value(program, world):
        raise EnglishError(
            "This build cannot prove that text written to an omitted page element stays out of the browser app. Keep that content on the server or build a static page.",
            stage="compile",
        )
    snap = _extract_snapshot(world, out_lines, default_title=default_title)

    app_js = _compile_web_app_js(program, world, ai_proxy=ai_proxy, place_peers=place_peers)
    doc_html = _render_html_document(
        title=snap["title"],
        description=snap["description"],
        theme=snap["theme"],
        font_urls=snap["font_urls"],
        css_href="style.css",
        inner_html=snap["inner_html"],
        body_scripts=['<script type="module" src="app.js"></script>'],
    )
    files = {
        "index.html": doc_html.encode("utf-8"),
        "style.css": (snap["css"] or web_style.BASE_CSS).encode("utf-8"),
        "app.js": app_js.encode("utf-8"),
    }
    return BuildArtifact(
        files=files,
        routes=routes,
        target="web",
        warnings=_dead_internal_link_warnings(program, [world], set(routes)),
        notes=_shown.carried_note(program.compiler, "app.js"),
    )


def _normalize_interactive_routes(interactive_routes: Iterable[str] | str | None) -> list[str] | None:
    if interactive_routes is None:
        return None
    if isinstance(interactive_routes, str):
        parts = [p.strip() for p in interactive_routes.split(",") if p.strip()]
    else:
        parts = [str(p).strip() for p in interactive_routes if str(p).strip()]
    return [_normalize_route(p) for p in parts]


def _route_is_auto_interactive(route: str, snap: dict, program, route_count: int) -> bool:
    if snap["visible_kinds"] & _INTERACTIVE_WIDGET_KINDS:
        return True
    if "sandbox" in program.compiler.libraries and (
        route_count == 1
        or any(seg in route.lower() for seg in ("playground", "proofs", "studio", "sandbox"))
    ):
        return True
    if route_count == 1 and (
        getattr(program.compiler, "reactive", False)
        or getattr(program.compiler, "timed", False)
        or program.compiler.uses_web()
    ):
        return True
    return False


def _hybrid_hydrator_js(pyodide_url: str) -> str:
    return _hybrid.hydrator_js(pyodide_url)


def _hybrid_route_boot_script(root_prefix: str, route: str) -> str:
    return _hybrid.route_boot_script(root_prefix, route)


def _hybrid_lazy_snippet_script(root_prefix: str, route: str) -> str:
    return _hybrid.lazy_snippet_script(root_prefix, route)


def build_hybrid_site(
    source: str,
    *,
    folder=None,
    name=None,
    pyodide_url: str | None = None,
    interactive_routes: Iterable[str] | str | None = None,
    allow_hosts: Iterable[str] | None = (),
) -> BuildArtifact:
    program = _compile_and_verify(source, folder=folder, name=name)
    if "system" in program.compiler.libraries:
        raise EnglishError(
            'The "system" library accesses local files and arguments and cannot be packaged into a browser app.',
            stage="compile",
            hint='Remove "Use the system library." or run this program with python -m englishscript.',
            teach="library",
        )

    texts = _all_source_texts(program, source)
    routes = _expand_linked_parameter_routes(program, _discover_routes(program, texts))
    default_title = Path(name).stem if name else "EnglishScript Site"

    explicit = _normalize_interactive_routes(interactive_routes)
    warnings: list[str] = []
    route_table = _route_table(program)
    if explicit is not None:
        for req in explicit:
            if req not in routes and route_table is not None and route_table.match(req) is not None:
                routes = (*routes, req)
            if req not in routes:
                warnings.append(f'Interactive route "{req}" does not match any route in this program.')
        forced_interactive = {req for req in explicit if req in routes}
    else:
        forced_interactive = None
    routes = tuple(routes)
    route_set = set(routes)

    files: dict[str, bytes] = {}
    chosen_css = ""
    any_interactive = False
    has_confidential_source = False
    has_omitted_source = False
    has_omitted_writer = False
    route_worlds = []

    def comes_alive(route, prefix):
        if forced_interactive is not None:
            return lambda *_: route in forced_interactive

        def alive(world, lines):
            snap = _extract_snapshot(world, lines, default_title=default_title, known_routes=route_set, root_prefix=prefix)
            return _route_is_auto_interactive(route, snap, program, len(routes)) or snap["has_live_snippets"]
        return alive

    for route in routes:
        rel_html = _route_to_html_path(route)
        prefix = _root_prefix_for_file(rel_html)
        world, out_lines = _run_for_a_page(program, route, comes_alive(route, prefix))
        route_worlds.append(world)
        has_confidential_text, _ = _confidential_page_text_state(world)
        has_confidential_source = has_confidential_source or has_confidential_text
        has_omitted_source = has_omitted_source or _omitted_page_text_state(world)
        has_omitted_writer = has_omitted_writer or _program_writes_omitted_page_value(program, world)
        _refuse_client_confidential_text(world)
        snap = _extract_snapshot(
            world,
            out_lines,
            default_title=default_title,
            known_routes=route_set,
            root_prefix=prefix,
        )
        if not chosen_css or (chosen_css == web_style.BASE_CSS and snap["css"] != web_style.BASE_CSS):
            chosen_css = snap["css"]

        if forced_interactive is not None:
            is_interactive = route in forced_interactive
        else:
            is_interactive = _route_is_auto_interactive(route, snap, program, len(routes))

        scripts: list[str] = []
        if snap["has_dark_palette"]:
            scripts.append(_theme_toggle_inline_script())
        if is_interactive:
            any_interactive = True
            scripts.append(_hybrid_route_boot_script(prefix, route))
        elif snap["has_live_snippets"]:
            any_interactive = True
            scripts.append(_hybrid_lazy_snippet_script(prefix, route))

        doc_html = _render_html_document(
            title=snap["title"],
            description=snap["description"],
            theme=snap["theme"],
            font_urls=snap["font_urls"],
            css_href=prefix + "style.css",
            inner_html=snap["inner_html"],
            body_scripts=scripts,
        )
        files[rel_html] = doc_html.encode("utf-8")

    files["style.css"] = (chosen_css or web_style.BASE_CSS).encode("utf-8")
    warnings.extend(_unrendered_parameter_route_warnings(program, routes))
    warnings.extend(_dead_internal_link_warnings(program, route_worlds, route_set))
    if any_interactive and has_confidential_source:
        raise EnglishError(
            "This build would send text from a confidential panel in its app source. Keep that content on the server.",
            stage="compile",
        )
    if any_interactive and (has_omitted_source or has_omitted_writer):
        raise EnglishError(
            "This build would send or later write values for an omitted page element in its app source. Keep that content on the server or build a static page.",
            stage="compile",
        )
    if any_interactive:
        files["es-runtime.zip"] = app_builder.build_runtime_zip()
        try:
            chapters = _hybrid_payload_chapters(app_builder._collect_chapters(program, folder, source))
            payload_name = _hybrid_payload_name(name)
            allowed_hosts = _hybrid_allowed_hosts(allow_hosts)
        except ValueError as exc:
            raise EnglishError(str(exc), stage="compile") from exc
        app_payload = {
            "main": source.replace("\r\n", "\n"),
            "name": payload_name,
            "chapters": chapters,
            "timed": bool(program.compiler.timed or program.compiler.asks or program.compiler.uses_web()),
            "allow_hosts": allowed_hosts,
        }
        files["es-app.json"] = json.dumps(app_payload, ensure_ascii=False).encode("utf-8")
        files["es-hydrate.js"] = _hybrid_hydrator_js(pyodide_url or app_builder.DEFAULT_PYODIDE_URL).encode("utf-8")

    return BuildArtifact(
        files=files,
        routes=routes,
        target="hybrid",
        warnings=tuple(warnings),
        notes=_shown.carried_note(program.compiler, "es-app.json") if "es-app.json" in files else (),
    )


def write_build_artifact(artifact: BuildArtifact, out_dir: str | Path) -> list[Path]:
    root = Path(out_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for rel in sorted(artifact.files):
        clean = str(rel).replace("\\", "/").lstrip("/")
        parts = [p for p in clean.split("/") if p]
        if not parts or any(p in (".", "..") for p in parts):
            raise ValueError(f'Unsafe output file path "{rel}".')
        dest = (root / Path(*parts)).resolve()
        try:
            dest.relative_to(root)
        except ValueError as err:
            raise ValueError(f'Output file "{rel}" escapes destination folder.') from err
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(artifact.files[rel])
        written.append(dest)
    return written
