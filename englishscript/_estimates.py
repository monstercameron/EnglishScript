from __future__ import annotations

import re

from .lexer import EnglishError, read_source

KIND = "estimate"
RECORD = ("An estimate is a record with a chance (percent, if any), a mean (money, if any), "
          "a cases (number), a matched (number), an amount (money), a waiting (number), a days (number), "
          "a known (date) and a reason (text).")
_HEADER = re.compile(r"Let (?P<name>.+?) be an estimate, as known on (?P<known>.+):$")
_PARTS = {
    "follow": re.compile(r"Follow each (?P<cases>.+) for (?P<days>\d+) days? from its (?P<start>[^,]+), "
                         r"entered on its (?P<entered>[^,]+)\.$"),
    "look": re.compile(r"Look for (?P<events>.+), dated by their (?P<date>[^,]+?) and entered on their "
                       r"(?P<entered>[^,]+)\.$"),
    "complete": re.compile(r"The records are complete through (?P<covered>.+)\.$"),
    "require": re.compile(r"Require at least (?P<minimum>[1-9]\d*) cases?\.$"),
    "average": re.compile(r"Average the (?P<value>.+?) of those (?P<plural>.+?) for each (?P<noun>.+?)"
                          r"(?P<some> that has one)?\.$"),
}
_WRITTEN = {
    "follow": "Follow each order for 90 days from its sent day, entered on its entry day.",
    "look": "Look for purchases whose source is the order, dated by their day and entered on their entry day.",
    "complete": "The records are complete through the covered date.",
    "require": "Require at least 30 cases.",
}
_QUOTED = re.compile(r'"(?:[^"]|"")*"')
_TEST = re.compile(r"(?P<name>.+?) is (?:not |more than |less than |at least |at most )?(?P<value>.+)$")
_WRITTEN_OUT = re.compile(r'(?:""|-?\$?\d[\d,.]*%?|nothing|the date "")$')


def _said(text):
    return " ".join(_QUOTED.sub('""', text).casefold().split())


def _is_header(line):
    return len(line.tokens) > 4 and line.tokens[0].is_word("let") and _HEADER.match(line.text.strip()) is not None


def _used(lines):
    return any(_is_header(line) or _used(line.children) for line in lines)


def declare(compiler, lines, after):
    """Describe what an estimate keeps, once, ahead of the first sentences that make one."""
    if KIND in compiler.kinds or not _used(lines):
        return lines
    at = 0
    while at < len(lines) and after(lines[at]):
        at += 1
    return [*lines[:at], *_built(compiler, [(0, RECORD, lines[at])]), *lines[at:]]


def lower(compiler, lines):
    if not any(map(_is_header, lines)):
        return lines
    made = []
    for line in lines:
        made += _lowered(compiler, line) if _is_header(line) else [line]
    return made


def _refuse(line, message, hint=None):
    raise EnglishError(message, line, line.indent, max(1, len(line.text.strip())), hint=hint, teach="sentence_form")


def _built(compiler, rows):
    """The lines that (depth, sentence, the line it comes from) rows stand for."""
    text = "\n".join("  " * depth + sentence for depth, sentence, _ in rows)
    top = read_source(text, unit=compiler.unit)

    def placed(line):
        source = rows[line.number - 1][2]
        for child in line.children:
            placed(child)
        line.number = line.end_number = source.number
        line.indent += source.indent
        line.raw = " " * line.indent + line.text.strip()
        line.library, line.carried = source.library, source.carried

    for line in top:
        placed(line)
    return top


def _parts(header):
    found = {}
    for child in header.children:
        text = child.text.strip()
        name, match = next(((name, pattern.match(text)) for name, pattern in _PARTS.items() if pattern.match(text)),
                           (None, None))
        if name is None or child.children:
            _refuse(child, "An estimate doesn't have a sentence like this.",
                    "Its sentences are: " + " ".join(f'"{sentence}"' for sentence in _WRITTEN.values()))
        if name in found:
            _refuse(child, "An estimate says this once.")
        found[name] = (match, child)
    for name, sentence in _WRITTEN.items():
        if name not in found:
            _refuse(header, "This estimate leaves something out.", f'Add a sentence such as "{sentence}"')
    return found


def _lowered(compiler, header):
    opening = _HEADER.match(header.text.strip())
    name, known = opening["name"], opening["known"]
    parts = _parts(header)
    follow, followed = parts["follow"]
    look, looked = parts["look"]
    cases, start, entered = follow["cases"], follow["start"], follow["entered"]
    events = look["events"]
    link = re.match(r"(?P<plural>.+?) whose .+? is the (?P<noun>.+?)(?: and whose |$)", events)
    if link is None:
        _refuse(looked, "Say which case each record belongs to.",
                'Write, for example, "Look for purchases whose source is the order, ...".')
    noun = link["noun"]
    if re.search(r"\bor\b", _said(events)):
        _refuse(looked, 'Choose the records with "and whose", not with "or".')
    if "average" in parts:
        average, averaged = parts["average"]
        if (average["plural"], average["noun"]) != (link["plural"], noun):
            _refuse(averaged, f'This averages something else. Write "of those {link["plural"]} for each {noun}".')
    else:
        average, averaged = None, header
    compiler.estimates.append({"cases": cases, "noun": noun, "plural": link["plural"], "events": events,
                               "start": start, "entered": entered, "date": look["date"],
                               "logged": look["entered"], "value": average and average["value"],
                               "followed": followed, "looked": looked, "averaged": averaged})
    minimum = parts["require"][0]["minimum"]
    denominator = "tallied matches" if average and average["some"] else "tallied cases"
    rows = [
        (0, f"Let {name} (estimate) be an estimate whose chance is nothing and whose mean is nothing and whose cases "
            f"is 0 and whose matched is 0 and whose amount is $0 and whose waiting is 0 and whose days is "
            f"{follow['days']} and whose known is {known} and whose reason is \"\".", header),
        (0, "If 0 is 0:", header),
        (1, f"Let tallied horizon be {parts['complete'][0]['covered']}.", parts["complete"][1]),
        (1, f"If {known} is less than tallied horizon:", header),
        (2, f"Set tallied horizon to {known}.", header),
        (1, "Let tallied cases be 0.", header),
        (1, "Let tallied matches be 0.", header),
        (1, "Let tallied waiting be 0.", header),
        (1, "Let tallied amount be $0.", header),
        (1, f"For each {cases}:", followed),
        (2, f"If the {noun}'s {entered} is at most {known} and the {noun}'s {start} is at most {known}:", followed),
        (3, f"Let tallied finish be {follow['days']} days after the {noun}'s {start}.", followed),
        (3, "If tallied finish is at most tallied horizon:", followed),
        (4, "Add 1 to tallied cases.", followed),
        (4, f"Let tallied records be {events} and whose {look['date']} is more than the {noun}'s {start} and whose "
            f"{look['date']} is at most tallied finish and whose {look['entered']} is at most {known}.", looked),
        (4, "If the number of tallied records is at least 1:", looked),
        (5, "Add 1 to tallied matches.", looked),
    ]
    if average:
        rows.append((5, f"Add the total {average['value']} of tallied records to tallied amount.", averaged))
    rows += [
        (3, "Otherwise:", followed),
        (4, "Add 1 to tallied waiting.", followed),
        (1, "Let tallied chance (percent, if any) be nothing.", header),
        (1, "Let tallied mean (money, if any) be nothing.", header),
        (1, "Let tallied reason be \"\".", header),
        (1, f"If tallied cases is at least {minimum}:", parts["require"][1]),
        (2, "Set tallied chance to (tallied matches / tallied cases) * 100%.", parts["require"][1]),
        (1, "Otherwise:", parts["require"][1]),
        (2, f"Set tallied reason to \"only {{tallied cases}} cases have finished; {minimum} are needed\".",
         parts["require"][1]),
    ]
    if average:
        rows += [
            (1, f"If {denominator} is at least {minimum}:", averaged),
            (2, f"Set tallied mean to (tallied amount / {denominator}) rounded to the nearest $0.01.", averaged),
        ]
        if average["some"]:
            rows += [
                (1, "Otherwise if tallied reason is \"\":", averaged),
                (2, f"Set tallied reason to \"only {{tallied matches}} cases have one; {minimum} are needed\".",
                 averaged),
            ]
    rows.append((1, f"Set {name} to an estimate whose chance is tallied chance and whose mean is tallied mean and "
                    f"whose cases is tallied cases and whose matched is tallied matches and whose amount is "
                    f"tallied amount and whose waiting is tallied waiting and whose days is {follow['days']} and "
                    f"whose known is {known} and whose reason is tallied reason.", header))
    return _built(compiler, rows)


def finish(compiler):
    """An estimate reads only what can't change after its record is made, and chooses cases by nothing learned later."""
    for spec in compiler.estimates:
        try:
            _sound(compiler, spec)
        except EnglishError as error:
            if compiler.lint is None:
                raise
            compiler.lint.add(error, "error")


def _sound(compiler, spec):
    case = _kind(compiler, spec["followed"], spec["noun"])
    event = _kind(compiler, spec["looked"], spec["plural"])
    _cohort(compiler, spec, case)
    for fname in (spec["start"], spec["entered"]):
        _fixed(spec["followed"], case, fname)
    for fname in [spec["date"], spec["logged"], *re.findall(r"\bwhose (.+?) is\b", _said(spec["events"]))]:
        _fixed(spec["looked"], event, fname)
    if spec["value"]:
        _fixed(spec["averaged"], event, spec["value"])


def _kind(compiler, line, words):
    from .compiler import pluralize

    for name, kind in compiler.kinds.items():
        if words in (name, kind.word, getattr(kind, "plural", None) or pluralize(kind.word)):
            return kind
    _refuse(line, f'"{words}" isn\'t a kind of thing.', "An estimate follows things, such as orders and purchases.")


def _fixed(line, kind, fname):
    from .compiler import article

    if fname in kind.fields and fname not in kind.permanent_fields:
        _refuse(line, f"{article(kind.word).capitalize()}'s {fname} can change, so an earlier estimate could not "
                      "be made again.", f'Declare it as "a permanent {fname}".')


def _cohort(compiler, spec, case):
    line, chosen = spec["followed"], _said(spec["cases"])
    before, whose, after = chosen.partition(" whose ")
    if before != case.word:
        _refuse(line, "Cases are chosen only by what was fixed when each one began.",
                f'Write "each {case.word} whose ... is ..." with permanent properties. An adjective may rest on '
                "something learned later.")
    if not whose:
        return
    choices = {choice for chosen_from in compiler.choice_sets.values() for choice in chosen_from.choices}
    for test in after.split(" and whose "):
        compared = _TEST.match(test)
        if compared is None or not (_WRITTEN_OUT.match(compared["value"]) or compared["value"] in choices):
            _refuse(line, "This chooses cases by something that may be learned later.",
                    'Compare each permanent property with a value written out, and join the tests with "and whose".')
        if compared["name"] not in case.permanent_fields:
            _refuse(line, f'The cases are chosen by "{compared["name"]}", which is not fixed when a case begins.',
                    f'Choose by a permanent property, or declare it as "a permanent {compared["name"]}".')
