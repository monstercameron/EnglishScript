import re
from itertools import takewhile


_EXPECT = re.compile(r"^Expect ((?:\"[^\"]*\"|[^\"])+?) to (.+)\.$", re.IGNORECASE)
_EXIT_AFTER_COMMA = re.compile(r'^( *)((?:"(?:\\.|[^"\\])*"|[^"])+?), (?:(stop)\.|(?:answer|the answer is) (.+)\.)$', re.IGNORECASE)
_ANSWER = re.compile(r"^The answer is (.+)\.$", re.IGNORECASE)
_RESULT = re.compile(r"\bthe result\b", re.IGNORECASE)
_GIVING = re.compile(r", giving \((.+)\):$")


def _exits(text):
    return text == "Stop." or text.startswith("The answer is ") or _EXIT_AFTER_COMMA.match(text) is not None


def lower(source: str, declarations: str | None = None) -> str:
    lines = source.splitlines()
    output = []
    procedure = None
    expectations = []
    snapshots = {}
    serial = 0
    active_return_indent = None

    def emit_checks(indent):
        for guard, condition in expectations:
            nested_indent = indent
            for branch in guard:
                output.append(" " * nested_indent + f"If {branch}:")
                nested_indent += 2
            output.append(" " * nested_indent + f"If not ({condition}):")
            output.append(" " * (nested_indent + 2) + 'Fail because "An On return expectation was not met.".')

    def finish_procedure():
        if expectations and procedure is not None and not answering:
            emit_checks(procedure[1] + 2)

    def answer_checked(line, value):
        indent = len(line) - len(line.lstrip(" "))
        asked = any(_RESULT.search(text) for guard, condition in expectations for text in (*guard, condition))
        if asked and value != "the result":
            if own_result:
                raise ValueError('"On return:" says "the result" for what the verb answers, and this verb also has '
                                 'its own "result". Give that one another name.')
            typed = f" ({answering})" if answering else ""
            output.append(" " * indent + f"Let the result{typed} be {value}.")
            line = " " * indent + "The answer is the result."
        emit_checks(indent)
        output.append(line)

    def parse_expectation(line, indent, guard):
        nonlocal serial
        match = _EXPECT.match(line.strip())
        if not match:
            raise ValueError(f"Unsupported On return statement: {line.strip()}")
        target, assertion = match.groups()
        assertion = assertion.strip()
        identity_negated = target.endswith(" not")
        if identity_negated:
            target = target.removesuffix(" not")
        if assertion.startswith("be unchanged except for "):
            from ._effect_bounds import _declarations
            fields, instances = _declarations(source if declarations is None else declarations)
            owner = target.removeprefix("the ").casefold()
            kind = instances.get(owner, (None, owner))[1]
            if not fields.get(kind):
                raise ValueError("For an unknown record, list its scalar fields.")
            exceptions = re.split(r",\s*(?:and )?| and ", assertion.removeprefix("be unchanged except for "))
            omitted = {name.removeprefix("its ").strip().casefold() for name in exceptions}
            unknown = omitted.difference(name.casefold() for name in fields[kind])
            if unknown:
                raise ValueError(f'Unknown field in unchanged check: {sorted(unknown)[0]}.')
            kept = [name for name in fields[kind] if name.casefold() not in omitted]
            if not kept:
                raise ValueError("An unchanged check needs a field to compare.")
            for name in kept:
                parse_expectation(f"Expect {target}'s {name} to be unchanged.", indent, guard)
            return
        if assertion == "be unchanged" or assertion.startswith("have increased by ") or assertion.startswith("have decreased by "):
            if target not in snapshots:
                serial += 1
                names = ("alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india", "juliet", "kilo", "lima", "mike", "november", "oscar", "papa", "quebec", "romeo", "sierra", "tango", "uniform", "victor", "whiskey", "xray", "yankee", "zulu")
                name = f"the earlier {names[(serial - 1) % len(names)]} value"
                if serial > len(names):
                    name = f"the earlier {names[(serial - 1) // len(names)]} {names[(serial - 1) % len(names)]} value"
                while name in source:
                    name += " earlier"
                snapshots[target] = name
                output.append(" " * (active_return_indent or indent) + f"Let {name} be {target}.")
            earlier = snapshots[target]
            if assertion == "be unchanged":
                condition = f"{target} is {earlier}"
            elif assertion.startswith("have increased by "):
                amount = assertion.removeprefix("have increased by ")
                condition = f"{target} is {earlier} + ({amount})"
            else:
                amount = assertion.removeprefix("have decreased by ")
                condition = f"{target} is {earlier} - ({amount})"
        elif assertion.startswith("be the same ") and " as " in assertion:
            other = assertion.rsplit(" as ", 1)[1]
            relation = "is not" if identity_negated else "is"
            condition = f"{target} {relation} the same thing as {other}"
        elif assertion.startswith("be at most "):
            condition = f"{target} is at most {assertion.removeprefix('be at most ')}"
        elif assertion.startswith("be more than "):
            condition = f"{target} is more than {assertion.removeprefix('be more than ')}"
        elif assertion.startswith("be at least "):
            condition = f"{target} is at least {assertion.removeprefix('be at least ')}"
        elif assertion.startswith("be "):
            condition = f"{target} is {assertion.removeprefix('be ')}"
        else:
            raise ValueError(f"Unsupported On return expectation: {line.strip()}")
        expectations.append((guard, condition))

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        indent = len(line) - len(line.lstrip(" "))
        if stripped and indent == 0 and stripped.endswith(":") and stripped.startswith("To "):
            finish_procedure()
            output.append(line)
            procedure = (i, indent)
            expectations = []
            snapshots = {}
            active_return_indent = None
            header = _GIVING.search(stripped)
            answering = header.group(1) if header else None
            body = takewhile(lambda row: not row.strip() or row[0] == " ", lines[i + 1:])
            own_result = any(row.strip().startswith("Let the result ") for row in body)
            left = False
            i += 1
            continue
        if procedure is not None and stripped and indent == 0:
            finish_procedure()
            procedure = None
            expectations = []
            snapshots = {}
            active_return_indent = None
        if procedure is not None and stripped == "On return:":
            if left:
                raise ValueError('Write "On return:" above the first sentence that leaves the verb, so that it is '
                                 'checked there too.')
            active_return_indent = indent
            guards = []
            i += 1
            while i < len(lines):
                item = lines[i]
                text = item.strip()
                item_indent = len(item) - len(item.lstrip(" "))
                if text and item_indent <= indent:
                    break
                if not text:
                    output.append(item)
                    i += 1
                    continue
                if text.startswith("If ") and text.endswith(":"):
                    while guards and guards[-1][0] >= item_indent:
                        guards.pop()
                    guards.append((item_indent, text[3:-1]))
                elif text == "Otherwise:":
                    while guards and guards[-1][0] > item_indent:
                        guards.pop()
                    if not guards or guards[-1][0] != item_indent:
                        raise ValueError("Otherwise in On return has no matching If.")
                    guard_indent, previous = guards[-1]
                    guards[-1] = (guard_indent, f"not ({previous})")
                elif text.startswith("Expect "):
                    while guards and guards[-1][0] >= item_indent:
                        guards.pop()
                    parse_expectation(item, item_indent, tuple(branch for _, branch in guards))
                else:
                    raise ValueError(f"Unsupported On return statement: {text}")
                i += 1
            continue
        if procedure is not None:
            left = left or _exits(stripped)
            if expectations:
                short = _EXIT_AFTER_COMMA.match(line)
                if short:
                    space, head, stop, value = short.groups()
                    lines[i:i + 1] = [f"{space}{head}:", f"{space}  Stop." if stop else f"{space}  The answer is {value}."]
                    continue
                if stripped == "Stop.":
                    emit_checks(indent)
                answer = _ANSWER.match(stripped)
                if answer:
                    answer_checked(line, answer.group(1))
                    i += 1
                    continue
        output.append(line)
        i += 1
    finish_procedure()
    return "\n".join(output) + ("\n" if source.endswith(("\n", "\r")) else "")
