"""Lower proposed Expect and Require checks to ordinary assertions and guards."""

import re


_EXPECT = re.compile(r"^(?P<indent>[ \t]*)Expect (?P<subject>.+?) (?P<negative>not )?to (?P<test>.+)\.(?P<tail>[ \t]*)$", re.IGNORECASE)
_REQUIRE = re.compile(r"^(?P<indent>[ \t]*)Require (?P<subject>.+?) (?P<negative>not )?to (?P<test>.+)\.(?P<tail>[ \t]*)$", re.IGNORECASE)
_ONLY_ONE = re.compile(r"\bthe only one of the (?P<items>.+?), if any\b", re.IGNORECASE)
_BE = re.compile(r"^be (?P<value>.+)$", re.IGNORECASE)


def _check(subject, test, negative=False):
    test = test.strip()
    if test.casefold() == "exist":
        return f"{subject} is {'' if negative else 'not '}nothing"
    match = _BE.match(test)
    if match:
        value = match.group("value").strip()
        return f"{subject} is {'not ' if negative else ''}{value}"
    if test.lower().startswith("have "):
        return f"{subject} has {'not ' if negative else ''}{test[5:]}"
    if test.lower().startswith("be "):
        return f"{subject} is {'not ' if negative else ''}{test[3:]}"
    return f"{subject} {'not ' if negative else ''}{test}"


def _negate(check):
    patterns = (
        (r"^(.*?) is not (.+)$", r"\1 is \2"),
        (r"^(.*?) is at least (.+)$", r"\1 is less than \2"),
        (r"^(.*?) is at most (.+)$", r"\1 is more than \2"),
        (r"^(.*?) is less than (.+)$", r"\1 is at least \2"),
        (r"^(.*?) is more than (.+)$", r"\1 is at most \2"),
        (r"^(.*?) is (.+)$", r"\1 is not \2"),
        (r"^(.*?) has not (.+)$", r"\1 has \2"),
        (r"^(.*?) has (.+)$", r"\1 has not \2"),
    )
    for pattern, replacement in patterns:
        if re.match(pattern, check, re.IGNORECASE):
            return re.sub(pattern, replacement, check, count=1, flags=re.IGNORECASE)
    return f"not ({check})"


def _diagnostic(items, indent):
    return (
        f'{indent}If the number of items in {items} is more than 1:\n'
        f'{indent}  Fail because "Expected at most one result, but {items} has more than one.".'
    )


def lower(source: str) -> str:
    """Lower stand-alone checks and optional unique-result expressions.

    Logical lines and their indentation are preserved. A unique-result query
    returns nothing for an empty list and fails with a useful diagnostic if
    the list contains multiple values.
    """
    output = []
    for line in source.splitlines(keepends=True):
        ending = "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""
        body = line[:-len(ending)] if ending else line

        def unique(match):
            items = match.group("items").strip()
            return f"item 1 of {items}"

        only_one = _ONLY_ONE.search(body)
        if only_one:
            indent = re.match(r"^[ \t]*", body).group()
            items = only_one.group("items").strip()
            body = _ONLY_ONE.sub(unique, body)
            output.append(_diagnostic(items, indent) + ending)

        match = _EXPECT.match(body)
        if match:
            assertion = _check(match.group("subject").strip(), match.group("test"), bool(match.group("negative")))
            body = f"{match.group('indent')}For example, {assertion}.{match.group('tail')}"
        else:
            match = _REQUIRE.match(body)
            if match:
                indent = match.group("indent")
                subject = match.group("subject").strip()
                check = _check(subject, match.group("test"), bool(match.group("negative")))
                negated = _negate(check)
                reason = f"Requirement failed: {check}.".replace('"', '\\"')
                body = f'{indent}If {negated}:\n{indent}  Fail because "{reason}".'

        output.append(body + ending)
    return "".join(output)
