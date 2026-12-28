from __future__ import annotations

from dataclasses import dataclass, field

from .lexer import EnglishError
from .runtime import RecordValue


@dataclass
class RoleView:
    role: str
    kind: str
    shows: tuple = ()
    never_reveal: tuple = ()
    line: object = None
    disclosure_lines: dict = field(default_factory=dict)
    record_kind: object = None


def init_role_views(c):
    c.role_views = {}


def _titled(role):
    from .compiler import article

    return article(role).capitalize()


def _head(s):
    if not s.peek().is_word("a", "an"):
        return None
    i = s.i + 1
    words = []
    while s.toks[i].kind == "WORD" and not s.toks[i].is_word("view"):
        words.append(s.toks[i].low)
        i += 1
    if not words or not s.toks[i].is_word("view") or not s.toks[i + 1].is_word("of"):
        return None
    role = " ".join(words)
    kind_start = i + 2
    if not s.toks[kind_start].is_word("a", "an"):
        return None
    return role, kind_start, i


def view_decl_ahead(s):
    head = _head(s)
    if head is None:
        return False
    kind_start = head[1]
    j = kind_start
    while s.toks[j].kind == "WORD":
        if s.toks[j].is_word("shows"):
            return s.line.terminator == ":" and j == len(s.toks) - 2
        if s.toks[j].is_word("may") and s.toks[j + 1].is_word("never") and s.toks[j + 2].is_word("reveal"):
            return s.line.terminator == "." and j == len(s.toks) - 6 and s.toks[j + 3].is_word("its")
        j += 1
    return False


def _read_head(c, s):
    head = _head(s)
    if head is None:
        s.fail('Write "A <role> view of a <kind> shows:".', teach="role_view")
    role, kind_start, view_at = head
    role_toks = s.toks[s.i + 1:view_at]
    c.check_new_name(s, role_toks, "a role name")
    while s.i < kind_start:
        s.next()
    s.next()  # the article before the kind
    kind = c.read_kind(s)
    return role, kind


def _view_for(c, role, kind):
    return c.role_views.get((role.lower(), kind))


def _record_kind(c, spec):
    if spec.record_kind is not None:
        return spec.record_kind
    from .compiler import Kind, View

    word = f"{spec.role} view of {c.kinds[spec.kind].word}"
    key = f"\0role-view:{spec.kind}\0{word}"
    kind = Kind(key, f"{word}s", spec.line, unit=c.unit, word=word, has_own=False, is_record=True)
    for name in spec.shows:
        type_, _ = c.getter(spec.kind, name)
        kind.fields[name] = type_
    kind.props = View(lambda name, prop: False)
    kind.private_fields = _confidential(c, spec)
    c.kinds[key] = kind
    spec.record_kind = key
    return key


def _confidential(c, spec):
    """The shown properties that stay confidential inside the view."""
    K = c.kinds[spec.kind]
    found = set()
    for name in spec.shows:
        prop = K.props.get(name) if name not in K.fields else None
        if (name in K.private_fields or name in c.forgettable_fields(spec.kind)
                or c.type_contains_protected(c.getter(spec.kind, name)[0])
                or (prop is not None and prop.protected)
                or any(field_name in c.kinds[kind].private_fields
                       for kind, field_name in _dependency_fields(c, spec.kind, name) if kind in c.kinds)):
            found.add(name)
    return found


def confidential_shown(c, spec):
    """Sorted shown properties that stay confidential inside a role view."""
    return sorted(_confidential(c, spec))


def _dependency_fields(c, kind, prop_name):
    K = c.kinds[kind]
    if prop_name in K.fields:
        return frozenset(((kind, prop_name),))
    prop = K.props.get(prop_name)
    return prop.field_deps if prop is not None else frozenset()


def _same_things(c, spec):
    """The views of this name that can show a thing this one can: those of this kind, a broader or a narrower one."""
    return [other for (role, kind), other in c.role_views.items()
            if role == spec.role.lower() and (kind == spec.kind or c.is_subkind(kind, spec.kind)
                                              or c.is_subkind(spec.kind, kind))]


def _validate_exposure(c, s, spec, prop_name, tok):
    K = c.kinds[spec.kind]
    if prop_name not in K.fields and prop_name not in K.props:
        s.fail(f'{c.describe(spec.kind).capitalize()} has no "{prop_name}".', tok,
               hint=f'{c.describe(spec.kind).capitalize()} has: ' + ", ".join(c.member_list(spec.kind)) + ".",
               teach="unknown_property")
    fields = _dependency_fields(c, spec.kind, prop_name)
    forgotten = next((name for kind, name in ((spec.kind, prop_name), *fields)
                      if kind in c.kinds and name in c.forgettable_fields(kind)), None)
    if forgotten is not None:
        said = "is forgettable" if forgotten == prop_name else f'depends on "{forgotten}", which is forgettable'
        s.fail(f'"{prop_name}" {said}, so a view can\'t show it: a view keeps its own copy, which "Forget" can\'t reach.',
               tok, teach="privacy")
    ruled = next(((name, other) for other in _same_things(c, spec) for name in other.never_reveal
                  if name == prop_name or any(field_name == name for _, field_name in fields)), None)
    if ruled is not None:
        blocked, other = ruled
        detail = f'"{prop_name}" depends on "{blocked}".' if blocked != prop_name else f'"{prop_name}" is "{blocked}".'
        if other.kind != spec.kind:
            narrow, broad = (other.kind, spec.kind) if c.is_subkind(other.kind, spec.kind) else (spec.kind, other.kind)
            said = f'The {spec.role} view of {K.word} shows it, and {c.describe(narrow)} is also {c.describe(broad)}.'
            detail = said if blocked == prop_name else f"{detail} {said}"
        s.fail(f'{_titled(spec.role)} view of {c.kinds[other.kind].word} may never reveal its "{blocked}", and {detail}',
               tok, teach="privacy")


def stmt_view(c, s):
    if c.scope is not c.globals:
        s.fail("A role view belongs at the top level.", s.toks[0], teach="top_level")
    role, kind = _read_head(c, s)
    if s.eat_word("shows"):
        c.needs_block(s, True)
        key = (role.lower(), kind.name)
        if key in c.role_views:
            s.fail(f'{_titled(role)} view of {kind.word} is already described.', s.toks[0], teach="taken")
        spec = RoleView(role, kind.name, line=s.line)
        names = []
        for line in s.line.children:
            child = type(s)(line)
            if not child.eat_word("its"):
                child.fail('A view lists properties as "Its <property>.".', child.peek(), teach="role_view")
            match = c.match_words(child, c.member_list(kind.name))
            if match is None:
                c.no_member(child, kind.name)
            name, count = match
            tok = child.peek()
            for _ in range(count):
                child.next()
            if not child.at_end():
                child.fail('A view lists one property in each "Its <property>." sentence.', child.peek(),
                           teach="role_view")
            if name in names:
                child.fail(f'The view lists "{name}" twice.', tok, teach="taken")
            _validate_exposure(c, child, spec, name, tok)
            names.append(name)
        if not names:
            s.fail("A role view must show at least one property.", s.toks[0], teach="role_view")
        spec.shows = tuple(names)
        c.role_views[key] = spec
        return None

    s.expect_word("may", teach="role_view")
    s.expect_word("never", teach="role_view")
    s.expect_word("reveal", teach="role_view")
    s.expect_word("its", teach="role_view")
    prop_match = c.match_words(s, c.member_list(kind.name))
    if prop_match is None:
        c.no_member(s, kind.name)
    prop, count = prop_match
    for _ in range(count):
        s.next()
    if not s.at_end():
        s.fail('A non-disclosure rule names one property: "may never reveal its <property>."', s.peek(),
               teach="role_view")
    key = (role.lower(), kind.name)
    spec = c.role_views.get(key)
    if spec is None:
        s.fail(f'Describe the {role} view of {kind.word} before limiting what it may reveal.',
               s.toks[0], teach="role_view")
    if prop in spec.never_reveal:
        s.fail(f'The {role} view already may never reveal its "{prop}".', s.toks[0], teach="taken")
    spec.never_reveal = (*spec.never_reveal, prop)
    spec.disclosure_lines[prop] = s.line
    for other in _same_things(c, spec):
        for shown in other.shows:
            _validate_exposure(c, s, other, shown, s.toks[0])
    return None


def view_expr_ahead(c, s):
    if not s.peek().is_word("the"):
        return None
    words = []
    i = 1
    while s.toks[s.i + i].kind == "WORD":
        if s.toks[s.i + i].is_word("view") and s.toks[s.i + i + 1].is_word("of"):
            role = " ".join(words)
            specs = [spec for (r, _), spec in c.role_views.items() if r == role]
            if specs:
                return role, s.i + i, specs
            return None
        words.append(s.toks[s.i + i].low)
        i += 1
    return None


def view_expr(c, s):
    ahead = view_expr_ahead(c, s)
    if ahead is None:
        return None
    role, view_at, specs = ahead
    s.i = view_at + 2
    owner = c.primary(s)
    kind = owner.type
    spec = _view_for(c, role, kind)
    if spec is None:
        s.fail(f'There is no {role} view of {c.describe(kind)}.', s.toks[0], teach="role_view")
    record_kind = _record_kind(c, spec)
    pairs = []
    sources = []
    for name in spec.shows:
        source = c.member_expr(owner, name)
        getter = c.getter(kind, name)[1]
        pairs.append((name, lambda env, fn=getter, own=owner.fn: fn(env.world, own(env))))
        if name not in c.kinds[record_kind].private_fields:
            sources.append(source)
    from .compiler import Expr

    out = Expr(record_kind, lambda env, rk=record_kind, ps=tuple(pairs):
               RecordValue(rk, tuple((name, fn(env)) for name, fn in ps)))
    if c.is_value_protected(owner):
        sources.append(owner)
    c.propagate_privacy(out, *sources)
    out.sym = None
    return out


def check_role_views(c):
    for spec in c.role_views.values():
        K = c.kinds[spec.kind]
        for name in spec.shows:
            fields = {field_name for _, field_name in _dependency_fields(c, spec.kind, name)}
            blocked = next((item for item in spec.never_reveal if item in fields), None)
            if blocked is not None:
                line = spec.disclosure_lines.get(blocked, spec.line)
                raise EnglishError(
                    f'{_titled(spec.role)} view of {K.word} may never reveal its "{blocked}", and '
                    f'"{name}" depends on "{blocked}".', line, line.tokens[0].col, 1, teach="privacy")
        if spec.record_kind is None:
            continue
        late = _confidential(c, spec) - c.kinds[spec.record_kind].private_fields
        if late:
            name = min(late)
            raise EnglishError(
                f'The {spec.role} view of {K.word} was used before its "{name}" was known to be private.',
                spec.line, spec.line.tokens[0].col, 1,
                hint=f'Describe the "{name}" of {K.word} before using the view.', teach="privacy")
