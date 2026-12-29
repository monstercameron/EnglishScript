"""Lower explicit continuation syntax into saved state and a dispatcher."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from .lexer import EnglishError, read_source


_PAUSE = re.compile(r"^(\s*)Pause and save the rest in (.+)\.$", re.I)
_RESUME = re.compile(r"^(\s*)Resume (.+)\.$", re.I)
_ROUTINE = re.compile(r"^To (.+):$", re.I)
_ORDINALS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
             "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
             "eighteen", "nineteen", "twenty")


_HOLDER = "continuation holder"


def _fail(message, sentence=None, index=None):
    error = EnglishError(message)
    error.index = index
    error.sentence = sentence.strip() if sentence else None
    raise error


def _owner_kind(owner, signature, instances, properties):
    """(kind, whether it is a role) of the thing a continuation is saved on."""
    named = instances.get(owner.casefold())
    if named:
        return named, False
    role = re.fullmatch(r"the (.+)", owner, re.I)
    if not role:
        return None, False
    name = role.group(1).casefold()
    kind = _params(signature).get(name)
    if kind is None and name in properties and re.search(rf"\ban? {re.escape(name)}\b", signature, re.I):
        kind = name
    return kind, kind is not None


def _field_ref(text):
    match = re.fullmatch(r"(.+?)'s (.+)", text.strip(), re.I)
    if not match:
        _fail(f'A reply is kept in a property of a thing, such as "the order\'s answer", not in "{text.strip()}".')
    return match.group(1).strip(), match.group(2).strip()


def _name(text):
    return re.sub(r"^(?:the|a|an)\s+", "", text.strip(), flags=re.I)


def _routine_blocks(lines):
    starts = [(i, match) for i, line in enumerate(lines) if (match := _ROUTINE.match(line))]
    result = []
    for start, match in starts:
        end = start + 1
        while end < len(lines) and (not lines[end].strip() or lines[end][0].isspace()):
            end += 1
        result.append((start, end, match.group(1)))
    return result


def _kind_tables(lines):
    instances = {}
    properties = {}
    for index, line in enumerate(lines):
        match = re.match(r"There is an? (.+?) called (.+?)(?: whose|\.)", line, re.I)
        if match:
            instances[match.group(2).strip().casefold()] = match.group(1).strip()
        kind = re.match(r"(?:A|An) (.+?) (?:also )?has(?::| (.+)\.)$", line, re.I)
        if kind:
            props = properties.setdefault(kind.group(1).strip().casefold(), {})
            if kind.group(2):
                for item in re.finditer(r"(?:^|,|\band\b)\s*(?:a|an|the|some)\s+(.+?)\s+\(([^()]+)\)", kind.group(2), re.I):
                    props[item.group(1).strip().casefold()] = item.group(2).strip()
            else:
                following = index + 1
                while following < len(lines) and lines[following].startswith((" ", "\t")):
                    item = re.match(r"\s*(?:A|An|The|Some) (.+?) \(([^()]+)\)\.", lines[following], re.I)
                    if item:
                        props[item.group(1).strip().casefold()] = item.group(2).strip()
                    following += 1
    return instances, properties


def _params(signature):
    out = {}
    for match in re.finditer(r"\(([^()]+)\)", signature):
        before = signature[:match.start()]
        before = re.split(r",|\band\b", before, flags=re.I)[-1]
        name_match = re.search(r"\b(?:a|an|the|some)\s+([A-Za-z][A-Za-z0-9 _'-]*)\s*$", before, re.I)
        if name_match:
            name = _name(name_match.group(1))
            if name.casefold() not in {"to", "work out", "return"}:
                out[name.casefold()] = match.group(1).strip()
    return out


def _infer_type(expression, locals_, instances, properties):
    expression = expression.strip()
    if re.fullmatch(r'"(?:[^"\\]|\\.)*"', expression):
        return "text"
    if re.fullmatch(r"-?\d+(?:\.\d+)?", expression):
        return "number"
    if _name(expression).casefold() in locals_:
        return locals_[_name(expression).casefold()]
    prop = re.fullmatch(r"(.+?)'s (.+)", expression)
    if prop:
        kind = instances.get(prop.group(1).strip().casefold())
        if kind:
            return properties.get(kind.casefold(), {}).get(prop.group(2).strip().casefold())
    for operator in (" + ", " - ", " * ", " / "):
        if operator in expression:
            left, right = expression.split(operator, 1)
            return _infer_type(left, locals_, instances, properties) or _infer_type(right, locals_, instances, properties)
    return None


def _used(name, texts):
    return any(re.search(rf"(?<![\w']){re.escape(name)}(?![\w'])", text, re.I) for text in texts)


def _default_value(typ, lines):
    basic = {"text": '""', "money": "$0", "number": "0", "yes or no": "no", "flag": "0"}
    if typ.casefold() in basic:
        return basic[typ.casefold()]
    for line in lines:
        match = re.match(rf"A {re.escape(typ)} is one of (.+)\.", line, re.I)
        if match:
            return re.split(r",|\bor\b", match.group(1), flags=re.I)[0].strip()
        match = re.match(rf"A {re.escape(typ)} is a whole number of (.+)\.", line, re.I)
        if match:
            return f"0 {match.group(1).strip()}"
    for line in lines:
        match = re.match(rf"There is an? {re.escape(typ)} called (.+?)(?: whose|\.)", line, re.I)
        if match:
            return match.group(1).strip()
    _fail(f"I cannot choose a safe starting value for a saved {typ}.")


def _walk(lines):
    for line in lines:
        yield line
        yield from _walk(line.children)


def _written(lines):
    return [" " * line.indent + line.text.strip() for line in _walk(lines)]


def expand(lines, declarations, stand_ins):
    """The lines of a file whose routines pause, with each pause written as saved state and a dispatcher."""
    originals = list(_walk(lines))
    paused = next((line for line in originals if _PAUSE.match(line.text.strip())), None)
    if paused is None:
        return lines
    old = _written(lines)
    try:
        lowered = lower("\n".join(old), declarations, stand_ins)
    except EnglishError as error:
        said, at = getattr(error, "sentence", None), getattr(error, "index", None)
        candidates = [*originals[at:at + 1], *originals] if at is not None else originals
        error.line = next((line for line in candidates if line.text.strip() == said), paused)
        raise
    new = [text for text in lowered.split("\n") if text.strip()]
    stripped = [text.strip() for text in old]
    written_at = {}
    for text, line in zip(stripped, originals):
        written_at.setdefault(text, line)
    sources = [paused] * len(new)
    matcher = SequenceMatcher(a=stripped, b=[text.strip() for text in new], autojunk=False)
    for operation, start, end, out_start, out_end in matcher.get_opcodes():
        for offset, index in enumerate(range(out_start, out_end)):
            if operation == "equal":
                sources[index] = originals[start + offset]
                continue
            found = written_at.get(new[index].strip())
            if found is None and operation == "replace":
                found = originals[min(start + offset, end - 1)]
            sources[index] = found or (sources[index - 1] if index else paused)
    unchanged = {}
    for line in lines:
        unchanged.setdefault("\n".join(_written([line])), []).append(line)
    result, start = [], 0
    for index in range(1, len(new) + 1):
        if index < len(new) and new[index][:1].isspace():
            continue
        kept = unchanged.get("\n".join(new[start:index]))
        if kept:
            result.append(kept.pop(0))
        else:
            first = sources[start]
            made = read_source("\n".join(new[start:index]), unit=first.unit, math_symbols=first.math_symbols)
            for line, source in zip(_walk(made), sources[start:index], strict=True):
                line.number, line.library, line.raw = source.number, source.library, None
                offsets, deeper = source.source_offsets, line.indent - source.indent
                if offsets and deeper:
                    offsets = [*[offsets[0]] * deeper, *offsets] if deeper > 0 else offsets[-deeper:]
                line.source_map, line.source_offsets = source.source_map, offsets
            result += made
        start = index
    return result


def lower(source: str, declarations=None, stand_ins=None) -> str:
    """Translate top-level pause/resume lines into saved-state dispatch.

    This intentionally accepts only pauses that are direct statements in a
    ``To`` body and a matching ``Resume`` dispatch. Unsupported
    shapes fail closed rather than leaving a partly lowered program.
    """
    lines = source.splitlines()
    if declarations is None:
        declaration_lines = []
    elif isinstance(declarations, str):
        declaration_lines = declarations.splitlines()
    else:
        declaration_lines = [line for unit in declarations for line in str(unit).splitlines()]
    semantic_lines = declaration_lines + lines
    blocks = _routine_blocks(lines)
    pauses = []
    for start, end, signature in blocks:
        body_indent = None
        for i in range(start + 1, end):
            if lines[i].strip():
                body_indent = len(lines[i]) - len(lines[i].lstrip())
                break
        routine_pauses = []
        for i in range(start + 1, end):
            match = _PAUSE.match(lines[i])
            if match:
                if body_indent is None or len(match.group(1)) != body_indent:
                    _fail("A pause has to be a step of its own in its routine, not inside an \"If\" or a loop.", lines[i], i)
                routine_pauses.append((i, match.group(1), match.group(2)))
        for index, pause in enumerate(routine_pauses):
            i, indent, destination = pause
            pauses.append({"routine": signature, "start": start, "end": end, "index": index + 1,
                           "line": i, "indent": indent, "destination": _field_ref(destination),
                           "next_pause": routine_pauses[index + 1][0] if index + 1 < len(routine_pauses) else end})

    if not pauses:
        return source
    if len(pauses) > len(_ORDINALS):
        _fail(f"One file can pause at most {len(_ORDINALS)} times, and this one pauses {len(pauses)} times.")

    instances, properties = _kind_tables(semantic_lines)
    routines = {signature: (start, end) for start, end, signature in blocks}
    for serial, pause in enumerate(pauses, 1):
        start, end = routines[pause["routine"]]
        local_types = _params(pause["routine"])
        holders = dict(instances)
        for word in properties:
            if re.search(rf"\ban? {re.escape(word)}\b", pause["routine"], re.I):
                holders[f"the {word}"] = word
        holders.update((f"the {name}", kind) for name, kind in local_types.items())
        for i in range(start + 1, pause["line"]):
            match = re.match(r"\s*Let (.+?) be (.+)\.$", lines[i], re.I)
            if match:
                name, expr = _name(match.group(1)), match.group(2).strip()
                typ = _infer_type(expr, local_types, holders, properties)
                if typ:
                    local_types[name.casefold()] = typ
        suffix = [line.strip() for line in lines[pause["line"] + 1:pause["next_pause"]]]
        remaining = [line.strip() for line in lines[pause["next_pause"] + 1:end]]
        live_text = suffix + remaining
        live = []
        for name, typ in list(local_types.items()):
            if _used(name, live_text):
                if not typ:
                    _fail(f"I cannot determine the type of saved value {name}.")
                live.append((name, typ))
        pause["captures"] = live
        owner = pause["destination"][0]
        pause["kind"], pause["role"] = _owner_kind(owner, pause["routine"], instances, properties)
        if not pause["kind"]:
            _fail(f"I can't tell what kind of thing {owner} is, so I don't know where to save the rest. Make it "
                  "first, or give the verb a role for it.", lines[pause["line"]])
        if pause["role"]:
            live = [(name, typ) for name, typ in live if name != _name(owner).casefold()]
        pause["marker"] = f"continuation stage {_ORDINALS[serial - 1]}"
        pause["serial"] = serial
        ordinal = _ORDINALS[serial - 1]
        if len(live) > len(_ORDINALS):
            _fail("I can save at most twenty local values at one pause.")
        pause["fields"] = [(f"saved {ordinal} value {_ORDINALS[index]}", typ, name)
                           for index, (name, typ) in enumerate(live)]
        if stand_ins is not None:
            for index, (field, _, name) in enumerate(pause["fields"]):
                stand_ins[field] = f"saved {name}"
                stand_ins[f"continuation {ordinal} value {_ORDINALS[index]}"] = f"the {name}"
            stand_ins["continuation state"] = "the saved step"

    destinations = {(None if pause["role"] else pause["destination"][0].casefold(), pause["kind"].casefold(),
                     pause["destination"][1].casefold()) for pause in pauses}
    if len(destinations) != 1:
        _fail("Every pause in a program saves the rest in the same property, and this one names another.",
              lines[pauses[-1]["line"]])
    named_owner, owner_kind, saved_field = next(iter(destinations))
    resumes = []
    for start, end, signature in blocks:
        for i in range(start + 1, end):
            match = _RESUME.match(lines[i])
            if match:
                field = None
                for prior in range(i - 1, start, -1):
                    let = re.match(r"\s*Let (.+?) be (.+)\.$", lines[prior], re.I)
                    if let and _name(let.group(1)).casefold() == _name(_RESUME.match(lines[i]).group(2)).casefold():
                        try:
                            field = _field_ref(let.group(2).strip())
                        except EnglishError:
                            break
                        break
                if field is None or field[1].casefold() != saved_field:
                    continue
                kind, role = _owner_kind(field[0], signature, instances, properties)
                if (kind or "").casefold() == owner_kind and (
                        named_owner is None or role or field[0].casefold() == named_owner):
                    resumes.append((i, field[0]))
    if len(resumes) != 1:
        _fail(f"{'Nothing resumes' if not resumes else 'More than one place resumes'} what this pause saves. In one "
              f"place, write \"Let step be ...'s {saved_field}.\" and then \"Resume step.\"",
              lines[pauses[0]["line"]])
    resume_at, resume_owner = resumes[0]
    held = named_owner is None
    if held and any(pause["fields"] for pause in pauses):
        for line in lines:
            copied = re.match(rf"\s*Set .+?'s {re.escape(saved_field)} to (.+)\.$", line, re.I)
            if copied and copied.group(1).casefold() != "nothing":
                _fail("What a pause saved stays with the thing it was saved on, so it can't be copied to another. "
                      f"Resume it from there, or set the {saved_field} to nothing.", line)

    rewritten = list(lines)
    for i, line in enumerate(rewritten):
        rewritten[i] = re.sub(r"\(continuation,\s*if any\)", "(text, if any)", line, flags=re.I)
    kind_name = pauses[0]["kind"]
    declaration_index = next((i for i, line in enumerate(rewritten)
                              if re.match(rf"(?:A|An) {re.escape(kind_name)} has(?::| )", line, re.I)), None)
    if declaration_index is None:
        _fail(f"I cannot add saved values to {kind_name}.")
    generated_fields = []
    for pause in pauses:
        for field_name, typ, _ in pause["fields"]:
            item = f"a {field_name} ({typ})"
            if item.casefold() not in [field.casefold() for field in generated_fields]:
                generated_fields.append(item)
    kind_insertion_delta = 0
    if generated_fields:
        line = rewritten[declaration_index]
        if line.rstrip().endswith(":"):
            insert_at = declaration_index + 1
            while insert_at < len(rewritten) and rewritten[insert_at].startswith((" ", "\t")):
                insert_at += 1
            rewritten.insert(insert_at, f"A {kind_name} also has " + " and ".join(generated_fields) + ".")
            kind_insertion_delta = int(insert_at <= resume_at)
        else:
            rewritten[declaration_index] = line[:-1] + ", " + " and ".join(generated_fields) + "."

    initializers = []
    for pause in pauses:
        for field_name, typ, _ in pause["fields"]:
            if not any(field_name.casefold() == existing.casefold() for existing, _ in initializers):
                initializers.append((field_name, _default_value(typ, semantic_lines)))
    called = ".+" if held else re.escape(pauses[0]["destination"][0])
    owner_lines = [i for i, line in enumerate(rewritten)
                   if re.match(rf"There is an? {re.escape(kind_name)} called {called}(?: whose .+)?\.$", line, re.I)]
    if initializers and not owner_lines:
        _fail(f"I can only save continuation values on a named {kind_name}.", lines[pauses[0]["line"]])
    if initializers:
        for owner_line in owner_lines:
            line = rewritten[owner_line]
            joint = " and whose " if " whose " in line else " whose "
            rewritten[owner_line] = line[:-1] + joint + " and whose ".join(
                f"{name} is {value}" for name, value in initializers) + "."

    resume_index = resume_at + kind_insertion_delta
    indent = _RESUME.match(rewritten[resume_index]).group(1)
    resume_operand = _RESUME.match(rewritten[resume_index]).group(2)
    holder_argument = f" for {resume_owner}" if held else ""
    resume_block = [f"{indent}Process {resume_operand}{holder_argument}."]

    replacements = {resume_index: resume_block}
    pause_positions = [i for i, line in enumerate(rewritten) if _PAUSE.match(line)]
    if len(pause_positions) != len(pauses):
        _fail("I lost a pause while preparing its saved state.")
    for pause, index in zip(pauses, pause_positions):
        indent = pause["indent"]
        owner, field_name = pause["destination"]
        replacement = [f'{indent}Set {owner}\'s {field_name} to "{pause["marker"]}".']
        replacement.extend(f"{indent}Set {owner}'s {field} to {name}." for field, _, name in pause["fields"])
        replacement.append(f"{indent}Stop.")
        replacements[index] = replacement

    holder_role = f" for a {_HOLDER} ({kind_name})" if held else ""
    helpers = [f"To process a continuation state (text){holder_role}:", "  Depending on the continuation state:"]
    for pause in pauses:
        _, end = routines[pause["routine"]]
        boundary = pause["next_pause"]
        segment = lines[pause["line"] + 1:min(boundary + 1, end)]
        indent = pause["indent"]
        owner, field_name = pause["destination"]
        role_name = _name(owner) if held else None
        if held:
            owner = f"the {_HOLDER}"
        aliases = {}
        helpers.append(f'    For "{pause["marker"]}":')
        for value_index, (field, typ, name) in enumerate(pause["fields"]):
            alias = f"continuation {_ORDINALS[pause['serial'] - 1]} value {_ORDINALS[value_index]}"
            aliases[name.casefold()] = alias
            helpers.append(f"      Let {alias} be {owner}'s {field}.")
        for raw in segment:
            match = _PAUSE.match(raw)
            if match:
                next_pause = next(item for item in pauses if item["line"] == boundary)
                helpers.append(f'      Set {owner}\'s {field_name} to "{next_pause["marker"]}".')
                helpers.extend(f"      Set {owner}'s {field} to {aliases.get(name.casefold(), name)}."
                               for field, _, name in next_pause["fields"])
                helpers.append("      Stop.")
            else:
                text = raw[len(indent):] if raw.startswith(indent) else raw
                if held:
                    text = re.sub(rf"(?<![\w'])the {re.escape(role_name)}(?![\w])", owner, text, flags=re.I)
                for name in sorted((name for name, _ in pause["captures"]), key=len, reverse=True):
                    text = re.sub(rf"(?<!'s )(?<![\w']){re.escape(name)}(?![\w'])",
                                  aliases.get(name.casefold(), name), text, flags=re.I)
                helpers.append("      " + text)
        helpers.append("")

    dead_ranges = []
    for start, end, signature in blocks:
        first_pause = next((pause for pause in pauses if pause["routine"] == signature), None)
        if first_pause:
            dead_ranges.append((first_pause["line"] + 1, end))
    for index in sorted(replacements, reverse=True):
        rewritten[index:index + 1] = replacements[index]
    for start, end in sorted(dead_ranges, reverse=True):
        shift_start = sum(len(replacements[i]) - 1 for i in replacements if i < start)
        shift_end = sum(len(replacements[i]) - 1 for i in replacements if i < end)
        del rewritten[start + shift_start:end + shift_end]

    resume_routine = next((signature for start, end, signature in blocks if start < resume_at < end), None)
    dispatcher_at = next((i for i, line in enumerate(rewritten)
                          if resume_routine and _ROUTINE.match(line)
                          and _ROUTINE.match(line).group(1) == resume_routine), len(rewritten))
    rewritten[dispatcher_at:dispatcher_at] = [""] + helpers
    return "\n".join(rewritten).rstrip() + "\n"
