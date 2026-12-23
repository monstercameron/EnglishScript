from __future__ import annotations

from dataclasses import dataclass
from contextlib import contextmanager
import re

from .libraries import _routes
from .libraries import page
from .lexer import EnglishError, read_source


@dataclass
class RouteBlock:
    route: _routes.Route | None
    fallback: bool
    guard_text: str | None
    line: object
    body: tuple
    parameters: tuple = ()
    router_slot: object = None
    guard_fn: object = None


def init_compiler_state(compiler):
    compiler.web_routes = _routes.RouteTable()
    compiler.web_route_blocks = []
    compiler.web_route_fallback = None
    compiler.web_route_router_name = None
    compiler.web_route_router_slot = None
    compiler.web_route_init_step = None
    compiler.web_route_views = ()
    compiler.web_route_view_guards = {}
    compiler.web_route_kept_views = set()


def _extract_at_guard(line):
    tokens = line.tokens
    if len(tokens) >= 4 and tokens[1].kind == "STRING" and tokens[2].is_punct(",") and tokens[3].is_word("when"):
        start = tokens[4].col if len(tokens) > 4 else tokens[3].end
        end = tokens[-2].end if len(tokens) >= 2 else len(line.text)
        guard = line.text[start:end].strip()
        return guard or None
    return None


def _route_param_names(line):
    tokens = line.tokens
    if len(tokens) < 2 or tokens[1].kind != "STRING":
        return ()
    try:
        route = _routes.parse(tokens[1].value, line.number)
    except ValueError:
        return ()
    return tuple(segment.name for segment in route.segments if segment.name is not None)


def _guard_uses_params(guard_text, param_names):
    if not guard_text or not param_names:
        return False
    low = guard_text.lower()
    return any(re.search(r"\b" + re.escape(name.lower()) + r"\b", low) for name in param_names)


def _walk_show_views(lines):
    for child in lines:
        match = re.fullmatch(r"\s*Show\s+(.+?)\s*\.\s*", child.text, re.I)
        if match:
            yield match.group(1)
        if getattr(child, "children", ()):
            yield from _walk_show_views(child.children)


def prescan_views(compiler, lines):
    if not any(line.tokens and line.tokens[0].is_word("use") and "page" in line.text.lower()
               for line in lines):
        return
    found = []
    guards = {}
    for line in lines:
        if not is_at_line(line):
            continue
        guard_text = _extract_at_guard(line)
        uses_param = _guard_uses_params(guard_text, _route_param_names(line))
        for view in _walk_show_views(line.children):
            low = view.lower()
            if low not in {name.lower() for name in found}:
                found.append(view)
            guards.setdefault(low, []).append((guard_text, uses_param))
    compiler.web_route_views = tuple(found)
    compiler.web_route_view_guards = guards


def is_at_line(line):
    tokens = line.tokens
    if not tokens or not tokens[0].is_word("at"):
        return False
    if len(tokens) >= 3 and tokens[1].kind == "STRING" and tokens[2].is_punct(","):
        return tokens[3].is_word("when") if len(tokens) > 3 else False
    if len(tokens) == 3 and tokens[1].kind == "STRING" and tokens[2].kind == "END":
        return True
    return len(tokens) == 5 and tokens[1].is_word("any") and tokens[2].is_word("other") and tokens[3].is_word("path") and tokens[4].kind == "END"


def is_at_ahead(compiler, s):
    return "page" in compiler.libraries and is_at_line(s.line)


def _route_text(line, start_col, end_col=None):
    return line.text[start_col:end_col].strip()


def _compile_guard(compiler, block):
    from .compiler import Binding, Scope, Sentence

    line = read_source(f'If {block.guard_text}:\n  Say "".\n', unit=block.line.unit)[0]
    scope = Scope(compiler.globals)
    for name, type_name, slot in block.parameters:
        scope.names[name] = Binding(name, type_name, fixed=True, slot=slot)
    saved_scope, saved_line, saved_present = compiler.scope, compiler.line, compiler.present
    try:
        compiler.scope = scope
        compiler.line = line
        sentence = Sentence(line)
        sentence.next()
        condition = compiler.condition(sentence)
        compiler.end(sentence)
        block.guard_fn = condition.fn
    finally:
        compiler.scope, compiler.line, compiler.present = saved_scope, saved_line, saved_present


def _ensure_router(compiler, line):
    if compiler.web_route_router_slot is not None:
        return None
    from .compiler import Sentence
    name = "EnglishScriptRoutesInternal"
    while name.lower() in compiler.names:
        name += "Internal"
    generated = read_source(f"There is a router called {name}.\n", unit=line.unit)[0]
    step = compiler.create_thing(Sentence(generated))
    compiler.web_route_router_name = name
    compiler.web_route_router_slot = compiler.names[name.lower()].slot

    slot = compiler.web_route_router_slot

    def initialize(env):
        router = env.world.named[slot]
        path = page.value_current_route(env.world)
        env.world.globals.vars["\0page:route"] = path
        old = router.fields.get("path")
        router.fields["path"] = path
        if old != path and env.world.indexes:
            env.world.changed_field(router, "path", old)
        router.marks.add("changed")

    from .prover import SConst, SSetAdj
    compiler.web_route_init_step = compiler.watched(initialize, line)
    compiler.web_route_init_step.line = line
    compiler.web_route_init_step.sym = SSetAdj(SConst(slot, "router"), "changed", True, line)
    return step


def compile_at(compiler, s):
    if "page" not in compiler.libraries:
        s.fail('An "At" route needs the page library.', teach="library")
    from .compiler import Binding, Sentence

    start = s.peek()
    s.expect_word("at", teach="sentence_form")
    fallback = False
    pattern = None
    if s.at_words("any", "other", "path"):
        s.next()
        s.next()
        s.next()
        fallback = True
    elif s.peek().kind == "STRING":
        pattern = s.next().value
    else:
        s.fail('Write a route as "At \"/path\":", or use "At any other path:".', teach="sentence_form")

    guard_text = None
    if s.eat_punct(","):
        s.expect_word("when", teach="sentence_form")
        first = s.peek().col
        last = s.toks[-2].end
        guard_text = _route_text(s.line, first, last)
        if not guard_text:
            s.fail("A route guard needs a condition.", teach="sentence_form")
        s.i = len(s.toks) - 1
    compiler.end(s)

    route = None
    if fallback:
        if compiler.web_route_fallback is not None:
            s.fail('Only one "At any other path:" block is allowed.', teach="taken")
    else:
        try:
            route = compiler.web_routes.add(pattern, s.line.number)
        except ValueError as error:
            raise EnglishError(str(error), s.line, start.col, max(1, len(s.line.text.strip())),
                               teach="sentence_form") from None

    parameters = []
    if route is not None:
        for segment in route.segments:
            if segment.name is None:
                continue
            type_name = "number" if segment.kind == "whole number" else "text"
            slot = f"\0route:{compiler.uid()}:{segment.name}"
            parameters.append((segment.name, type_name, slot))

    block = RouteBlock(route, fallback, guard_text, s.line, tuple(s.line.children), tuple(parameters),
                       compiler.web_route_router_slot)
    if fallback:
        compiler.web_route_fallback = block
    compiler.web_route_blocks.append(block)

    make_router = _ensure_router(compiler, s.line)
    block.router_slot = compiler.web_route_router_slot
    if compiler.web_route_init_step is not None:
        from .prover import SConst, SSetAdj
        compiler.web_route_init_step.line = s.line
        compiler.web_route_init_step.sym = SSetAdj(
            SConst(compiler.web_route_router_slot, "router"), "changed", True, s.line
        )
    header = read_source(f'Whenever {compiler.web_route_router_name} becomes changed:\n  Say "".\n', unit=s.line.unit)[0]
    header.number = s.line.number
    header.text = s.line.text
    header.route_block = block
    def _strict_top_guards(view_name):
        entries = compiler.web_route_view_guards.get(view_name.lower(), ())
        if not entries or not all(guard and not uses_param for guard, uses_param in entries):
            return None
        return tuple(dict.fromkeys(guard for guard, _ in entries))

    def _param_guarded_only(view_name):
        entries = compiler.web_route_view_guards.get(view_name.lower(), ())
        return bool(entries) and all(guard is not None for guard, _ in entries) and any(uses_param for _, uses_param in entries)

    route_preamble = []
    for view in compiler.web_route_views:
        route_preamble.extend(read_source(f"Now {view} is hidden.\n", unit=s.line.unit))
        if _param_guarded_only(view):
            route_preamble.extend(read_source(f"Now {view} is omitted.\n", unit=s.line.unit))
    route_body = []
    guard_keep_steps = []
    for child in s.line.children:
        match = re.fullmatch(r"\s*Show\s+(.+?)\s*\.\s*", child.text, re.I)
        if match:
            shown = match.group(1)
            route_body.extend(read_source(f"Now {shown} is not hidden.\n", unit=child.unit))
            if _param_guarded_only(shown):
                route_body.extend(read_source(f"Now {shown} is not omitted.\n", unit=child.unit))
            strict_guards = _strict_top_guards(shown)
            if strict_guards is not None and shown.lower() not in compiler.web_route_kept_views:
                named = compiler.names.get(shown.lower())
                if named is not None:
                    view_kind = compiler.kinds.get(named[1])
                    if (view_kind is not None and "omitted" in view_kind.adjectives
                            and (named.slot, ("adjective", "omitted")) not in compiler.kept_things):
                        combined_guard = (strict_guards[0] if len(strict_guards) == 1
                                          else " or ".join(f"({item})" for item in strict_guards))
                        keep_line = read_source(f"Keep {shown} omitted unless {combined_guard}.\n", unit=s.line.unit)[0]
                        keep_line.number = s.line.number
                        guard_keep_steps.append(compiler.define_keep(Sentence(keep_line)))
                        compiler.web_route_kept_views.add(shown.lower())
        else:
            text = child.text
            for name, _, _ in parameters:
                text = re.sub(r"\{" + re.escape(name) + r"\}", "{the " + name + "}", text,
                              flags=re.I)
            if text != child.text:
                generated = read_source(text.lstrip() + "\n", unit=child.unit)[0]
                generated.number = child.number
                route_body.append(generated)
            else:
                route_body.append(child)
    if guard_text:
        guard = read_source(f'If {guard_text}:\n  Say "".\n', unit=s.line.unit)[0]
        guard.number = s.line.number
        guard.text = s.line.text
        guard.children = route_body
        header.children = route_preamble + [guard]
    else:
        header.children = route_preamble + route_body
    reaction = compiler.define_reaction(Sentence(header))
    if guard_text:
        _compile_guard(compiler, block)
    out = [step for step in (make_router, *guard_keep_steps, reaction) if step is not None]
    if not out:
        return None
    if len(out) == 1:
        step = out[0]
        if getattr(step, "line", None) is None:
            step.line = s.line
        return step
    from .prover import SSeq, SNoop

    def combined(env):
        for step in out:
            step(env)

    combined.sym = SSeq(tuple(getattr(step, "sym", SNoop()) for step in out))
    combined.changes = any(getattr(step, "changes", False) for step in out)
    combined.line = s.line
    return combined


def route_reaction_matches(block, compiler, world, thing):
    thing.marks.discard("changed")
    path = str(thing.fields.get("path", "/"))
    page.begin_route_boundary(world, path)
    if block.fallback:
        matches = compiler.web_routes.match(path) is None
        return matches, {}
    match = block.route.match(path)
    return (match is not None), (match or {})


@contextmanager
def mount_scope(world, route_block, frame):
    owner = route_block if route_block is not None and route_block.guard_text else None
    allowed = None
    if owner is not None:
        captured_path = page._normalize_route(str(frame.vars.get("\0route:path", page.value_current_route(world))))

        def allowed(current_world):
            current_path = page._normalize_route(str(page.value_current_route(current_world)))
            route_matches = owner.route is None or owner.route.match(captured_path) is not None
            return current_path == captured_path and route_matches and bool(owner.guard_fn(frame))
    with page.route_mount_scope(world, owner, allowed):
        yield


def dead_links(compiler, steps):
    if not compiler.web_route_blocks:
        return ()
    from .prover import SAssign, SConst, SCreate, SOpaque

    candidates = []
    seen = set()

    def walk(node):
        if node is None:
            return
        if isinstance(node, (list, tuple)):
            for item in node:
                walk(item)
            return
        if callable(node):
            walk(getattr(node, "sym", None))
            return
        if not hasattr(node, "__dataclass_fields__"):
            return
        if id(node) in seen:
            return
        seen.add(id(node))
        if isinstance(node, SCreate):
            if compiler.is_subkind(node.kind, "link"):
                target_sym = next((entry[1] for entry in node.fields if len(entry) >= 2 and entry[0] == "target"), None)
                if isinstance(target_sym, SConst) and isinstance(target_sym.value, str):
                    candidates.append((node.line, target_sym.value, node.display or "link"))
            return
        if isinstance(node, SAssign):
            if (node.target_kind == "field" and node.prop == "target"
                    and node.thing_kind is not None and compiler.is_subkind(node.thing_kind, "link")
                    and isinstance(node.expr, SConst) and isinstance(node.expr.value, str)):
                name = "link"
                if isinstance(node.target, SConst):
                    named = compiler.names.get(str(node.target.value).lower())
                    name = named[0] if named is not None else str(node.target.value)
                candidates.append((node.line, node.expr.value, name))
            return
        if isinstance(node, SOpaque):
            line = getattr(node, "line", None)
            toks = getattr(line, "tokens", ()) if line is not None else ()
            if (len(toks) == 4 and toks[0].is_word("go") and toks[1].is_word("to")
                    and toks[2].kind == "STRING" and toks[3].kind == "END"):
                candidates.append((line, toks[2].value, "navigation"))
            return
        for name in node.__dataclass_fields__:
            if name not in {"line", "proc", "workout"}:
                walk(getattr(node, name, None))

    walk(steps)
    for _, sym_body, _ in getattr(compiler, "reactions_sym", ()):
        walk(sym_body)
    for _, proc in compiler.procs.every():
        for shape in proc.shapes:
            if shape.unit is not None and not getattr(shape.line, "library", False):
                walk(getattr(shape, "sym_body", ()))

    problems = []
    seen_targets = set()
    for line, raw_target, name in candidates:
        target = raw_target.strip()
        if target.startswith("#/"):
            path = target[1:]
        elif target.startswith("/"):
            path = target
        else:
            continue
        normalized = page._normalize_route(path)
        if compiler.web_routes.match(normalized) is not None:
            continue
        identity = (normalized, getattr(line, "number", None))
        if identity in seen_targets:
            continue
        seen_targets.add(identity)
        problems.append((line, target, normalized, name))
    return tuple(problems)


def check_dead_links(compiler, steps, *, linting=False):
    if not linting or compiler.lint is None:
        return
    for line, target, normalized, name in dead_links(compiler, steps):
        compiler.lint.warn(
            line, 0, max(1, len(line.text.strip())),
            f'Link "{name}" points to "{target}", but no "At" route matches "{normalized}".',
            hint='Change the link target or declare the route it should open.',
            teach="unknown",
        )


def startup_step(compiler):
    return compiler.web_route_init_step
