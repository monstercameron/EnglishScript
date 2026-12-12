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


def prescan_views(compiler, lines):
    if not any(line.tokens and line.tokens[0].is_word("use") and "page" in line.text.lower()
               for line in lines):
        return
    found = []
    for line in lines:
        if not is_at_line(line):
            continue
        for child in line.children:
            match = re.fullmatch(r"\s*Show\s+(.+?)\s*\.\s*", child.text, re.I)
            if match and match.group(1).lower() not in {name.lower() for name in found}:
                found.append(match.group(1))
    compiler.web_route_views = tuple(found)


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
        old = router.fields.get("path")
        router.fields["path"] = path
        if old != path and env.world.indexes:
            env.world.changed_field(router, "path", old)
        router.marks.add("changed")

    compiler.web_route_init_step = compiler.watched(initialize, line)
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
    header = read_source(f'Whenever {compiler.web_route_router_name} becomes changed:\n  Say "".\n', unit=s.line.unit)[0]
    header.number = s.line.number
    header.text = s.line.text
    header.route_block = block
    route_preamble = [
        generated
        for view in compiler.web_route_views
        for generated in read_source(f"Now {view} is hidden.\n", unit=s.line.unit)
    ]
    route_body = []
    for child in s.line.children:
        match = re.fullmatch(r"\s*Show\s+(.+?)\s*\.\s*", child.text, re.I)
        if match:
            shown = match.group(1)
            route_body.extend(read_source(f"Now {shown} is not hidden.\n", unit=child.unit))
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
    out = [step for step in (make_router, reaction) if step is not None]
    if not out:
        return None
    if len(out) == 1:
        return out[0]
    from .prover import SSeq, SNoop

    def combined(env):
        for step in out:
            step(env)

    combined.sym = SSeq(tuple(getattr(step, "sym", SNoop()) for step in out))
    combined.changes = any(getattr(step, "changes", False) for step in out)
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
    from .prover import SConst, SCreate

    creates = []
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
        if isinstance(node, SCreate):
            if id(node) not in seen:
                seen.add(id(node))
                creates.append(node)
            return
        for name in node.__dataclass_fields__:
            if name not in {"line", "proc", "workout"}:
                walk(getattr(node, name, None))

    walk(steps)
    problems = []
    seen_targets = set()
    for node in creates:
        if node.kind != "link":
            continue
        target_sym = next((entry[1] for entry in node.fields if len(entry) >= 2 and entry[0] == "target"), None)
        if not isinstance(target_sym, SConst) or not isinstance(target_sym.value, str):
            continue
        target = target_sym.value.strip()
        if target.startswith("#/"):
            path = target[1:]
        elif target.startswith("/"):
            path = target
        else:
            continue
        normalized = page._normalize_route(path)
        if normalized == "/" or compiler.web_routes.match(normalized) is not None:
            continue
        identity = (normalized, getattr(node.line, "number", None))
        if identity in seen_targets:
            continue
        seen_targets.add(identity)
        problems.append((node.line, target, normalized, node.display or "link"))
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
