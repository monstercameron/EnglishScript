"""Find calculations that fit the "For example" sentences about a worked-out value, and where they disagree."""
import argparse
import json
import math
import re
import sys
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from ._command_line import DONE, NO, UNSETTLED, WAITING
from .lexer import EnglishError

MOST_CANDIDATES = 20
MOST_AMOUNTS = 1001
FINER = 10_000
MARK = "=the amounts follow="
UNDECIDED = "It is undecided how to work out"
KEPT_WHILE_OPEN = r"  (This value works only when|By the end)"
AMOUNT = r"\$?\d(?:[\d,]*\d)?(?:\.\d+)?"
HEAD = re.compile(
    rf"(?P<lead>To work out|{UNDECIDED}) the (?P<name>[^()]+?) \((?P<type>number|money)\) (?P<prep>\w+) "
    r"(?P<article>an? )?(?P<role>[^()]+?) \((?P<role_type>number|money)\):$")


class Refused(Exception):
    pass


def _indented(line):
    return not line.strip() or line[0] in " \t"


def _block_end(lines, start):
    end = start + 1
    while end < len(lines) and _indented(lines[end]):
        end += 1
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    return end


def _number(text):
    return Fraction(text.lstrip("$").replace(",", ""))


def _written(value, type_):
    exact = Decimal(value.numerator) / Decimal(value.denominator)
    digits = f"{exact:f}"
    if type_ == "money":
        if value.denominator != 1 and len(digits.partition(".")[2]) == 1:
            digits += "0"
        return "$" + digits
    return digits


def _definition(lines, wanted):
    found = []
    for start, line in enumerate(lines):
        head = HEAD.match(line.rstrip())
        if not head or (wanted and head["name"] != wanted):
            continue
        about = re.compile(rf"For example,? the {re.escape(head['name'])} {head['prep']} {AMOUNT} is ")
        if wanted or any(about.match(other.strip()) for other in lines):
            found.append((start, head))
    if not found:
        raise Refused(
            (f'There is no worked-out value called "{wanted}" that this can search.' if wanted else
             'No worked-out value here has "For example" sentences about it.') +
            ' Write "To work out the fee (money) for an order (money):" and, for each known case, '
            '"For example, the fee for $20 is $5."')
    if len(found) > 1:
        named = ", ".join(f'"{head["name"]}"' for _, head in found)
        raise Refused(f"Several values have examples: {named}. Choose one with --value.")
    return found[0]


def _points(lines, head):
    about = re.compile(
        rf"For example,? the {re.escape(head['name'])} {head['prep']} (?P<given>{AMOUNT}) is (?P<not>not )?"
        rf"(?P<answer>{AMOUNT})\.$")
    found, reviewing = [], False
    for number, line in enumerate(lines, 1):
        if line.strip() and not _indented(line):
            reviewing = bool(re.match(r'Example "[^"]*":$', line.rstrip()))
        answered = reviewing and line.startswith("  ") and not line.startswith("   ")
        match = about.match(line[2:].rstrip() if answered else line.rstrip())
        if match:
            found.append({"line": number, "given": _number(match["given"]), "answer": _number(match["answer"]),
                          "excluded": bool(match["not"]), "answered": answered})
    return found


def _conflicts(points):
    found = []
    for index, one in enumerate(points):
        for other in points[index + 1:]:
            if one["given"] != other["given"] or one["excluded"] and other["excluded"]:
                continue
            same = one["answer"] == other["answer"]
            if same == (one["excluded"] or other["excluded"]):
                found.append([one["line"], other["line"]])
    return found


def _domain(contracts, head, points, up_to):
    role = re.escape(head["role"])
    low, high = Fraction(0), None
    for line in contracts:
        if not line.strip().startswith("This value works only when"):
            continue
        match = re.match(
            rf"This value works only when the {role} is at least (?P<low>{AMOUNT})"
            rf"(?: and the {role} is at most (?P<high>{AMOUNT}))?\.$", line.strip())
        if not match:
            raise Refused(f'This can only search a range: write "This value works only when the {head["role"]} is '
                          'at least $0 and the ' + head["role"] + ' is at most $100."')
        low = _number(match["low"])
        high = _number(match["high"]) if match["high"] else None
    given = [point["given"] for point in points]
    if high is None:
        high = max([Fraction(up_to), *given])
    first, last = math.ceil(low), math.floor(high)
    if last - first + 1 > MOST_AMOUNTS:
        raise Refused(f"That is more than {MOST_AMOUNTS} amounts to check. Narrow the range with "
                      '"works only when", or with --up-to.')
    return sorted({*map(Fraction, range(first, last + 1)), *(one for one in given if low <= one <= high)})


def _family(points, head):
    given = sorted({point["given"]: point["answer"] for point in points
                    if not point["excluded"] and not point["answered"]}.items())
    if not given:
        raise Refused('There is nothing to start from: write at least one "For example, the '
                      f'{head["name"]} {head["prep"]} ... is ..." sentence that says what the answer is.')
    role = f"the {head['role']}"
    into = lambda value: _written(value, head["role_type"])
    out = lambda value: _written(value, head["type"])

    def answer(value):
        return f"  The answer is {out(value)}."

    def steps(bounds, test, last):
        body = []
        for bound, value in bounds:
            body += [f"  If {role} is {test} {into(bound)}:", "    The answer is " + value + "."]
        return body + [answer(last)]

    if len({value for _, value in given}) == 1:
        return [("one amount", [answer(given[0][1])])]
    pairs = list(zip(given, given[1:]))
    lines = [(given[0][0], out(given[0][1]))]
    for (x0, y0), (x1, y1) in pairs:
        width = x1 - x0
        along = f"({role} - {into(x0)}) / {into(width)}"
        lines.append((x1, out(y0) if y0 == y1 else
                      f"({out(y0)} {'+' if y1 > y0 else '-'} {along} * {out(abs(y1 - y0))})"))
    return [
        ("lower steps", steps([(x1, out(y0)) for (_, y0), (x1, _) in pairs], "less than", given[-1][1])),
        ("upper steps", steps([(x0, out(y0)) for (x0, y0), _ in pairs], "at most", given[-1][1])),
        ("nearest steps", steps([((x0 + x1) / 2, out(y0)) for (x0, y0), (x1, _) in pairs], "at most",
                                given[-1][1])),
        ("straight lines", steps(lines, "at most", given[-1][1])),
    ]


def _ways(block):
    found = []
    for line in block:
        if not line.strip():
            continue
        short = re.match(r"  By (?P<name>[^,:]+), use (?P<value>.+)\.$", line.rstrip())
        long = re.match(r"  By (?P<name>[^,:]+):$", line.rstrip())
        if short:
            found.append((short["name"], [f"  The answer is {short['value']}."]))
        elif long:
            found.append((long["name"], []))
        elif found and line.startswith("    "):
            found[-1][1].append(line[2:])
        else:
            raise Refused(f"I can't read this way of working it out: {line.strip()}")
    return found


def _exact(said, finer):
    sign = lambda text: -1 if text.startswith("-") else 1
    return _number(said.lstrip("-")) * sign(said) * FINER == _number(finer.lstrip("-")) * sign(finer)


def _examples(program):
    report = program.test_report()
    for problem in (report.base_problem, *(error for _, error in report.refused),
                    *(run.problem for run in report.runs)):
        if problem is not None:
            raise problem
    before = {(one.file, one.line) for one in report.base}
    return [*report.base,
            *(one for run in report.runs for one in run.outcomes if (one.file, one.line) not in before)]


class _Search:
    def __init__(self, path, wanted, limit, up_to):
        from .compiler import compile_source

        self.compile = compile_source
        self.path = Path(path)
        source = self.path.read_text(encoding="utf-8-sig")
        self.lines = source.splitlines()
        broken = None
        try:
            self.compiled(source)
        except EnglishError as error:
            broken = error
        try:
            self.start, self.head = _definition(self.lines, wanted)
        except Refused:
            if broken:
                raise broken
            raise
        end = _block_end(self.lines, self.start)
        block = self.lines[self.start + 1:end]
        self.until = []
        undecided = self.head["lead"] == UNDECIDED
        if undecided:
            after = end
            while after < len(self.lines) and not self.lines[after].strip():
                after += 1
            end = _block_end(self.lines, after)
            self.until = self.lines[after:end]
        self.end = end
        self.points = _points(self.lines, self.head)
        self.contracts = [line for line in block if re.match(r"  (This value |By the end)", line)]
        if broken:
            if not (undecided and self.contracts):
                raise broken
            self.compiled("\n".join([*self.lines[:self.start + 1], *(line for line in block if line not in self.contracts),
                                     *self.lines[self.start + 1 + len(block):]]) + "\n")
        self.supplied = undecided
        self.candidates = _ways([line for line in block if line not in self.contracts]) if undecided else None
        self.amounts = _domain(self.contracts, self.head, self.points, up_to)
        self.limit = limit
        self.inexact = set()

    def compiled(self, source):
        return self.compile(source, folder=self.path.parent, name=str(self.path))

    def heading(self, lead):
        head = self.head
        return (f"{lead} the {head['name']} ({head['type']}) {head['prep']} {head['article'] or ''}"
                f"{head['role']} ({head['role_type']}):")

    def replaced(self, block):
        return [*self.lines[:self.start], *block, *self.lines[self.end:]]

    def tried(self, name, body):
        block = [self.heading("To work out"), *self.contracts, *body]
        said, entry = [], {"way": name, "fits": False, "failed": [], "problem": None}
        written = [_written(amount, self.head["role_type"]) for amount in self.amounts]
        asked = [sentence for amount in written for value in [f"the {self.head['name']} {self.head['prep']} {amount}"]
                 for sentence in (f"Say {value}.", f"Say ({value}) * {FINER}.")]
        try:
            program = self.compiled("\n".join([*self.replaced(block), "", f'Say "{MARK}".', *asked]) + "\n")
            examples = _examples(program)
            program.run(out=said.append, ask=lambda question: None, testing=True, simulated=True)
        except EnglishError as error:
            entry["problem"] = " ".join(filter(None, [error.message, (error.hint or "").split("\n")[0]]))
            return entry, None
        moved = len(block) - (self.end - self.start)
        for example in examples:
            if not example.held and example.file is None:
                line = example.line - moved if example.line > self.start + len(block) else example.line
                entry["failed"].append({"line": line, "sentence": example.sentence, "fact": example.fact})
        heard = said[said.index(MARK) + 1:] if MARK in said else []
        table = tuple(heard[::2])
        self.inexact.update(index for index, pair in enumerate(zip(table, heard[1::2])) if not _exact(*pair))
        if len(heard) != 2 * len(written):
            entry["problem"] = "The program stopped before every amount had been worked out."
            return entry, None
        entry["fits"] = not entry["failed"]
        return entry, table

    def witness(self, groups):
        known = [point["given"] for point in self.points if not point["excluded"]]

        def interest(index):
            answers = {table[index] for table in groups}
            apart = min((abs(self.amounts[index] - given) for given in known), default=Fraction(0))
            return index not in self.inexact, len(answers), apart, -self.amounts[index]

        index = max((index for index in range(len(self.amounts)) if len({table[index] for table in groups}) > 1),
                    key=interest)
        amount = _written(self.amounts[index], self.head["role_type"])
        value = f"the {self.head['name']} {self.head['prep']} {amount}"
        answers = {}
        for table, names in groups.items():
            answers.setdefault(table[index], []).extend(names)
        if index in self.inexact:
            value = f"({value}) rounded to the nearest {'$0.01' if self.head['type'] == 'money' else '0.0001'}"
        return {"amount": amount, "answers": [
            {"answer": said, "ways": ways, "sentence": f"For example, {value} is {said}."}
            for said, ways in answers.items()]}

    def draft(self, chosen):
        if len(chosen) == 1:
            block = [self.heading("To work out"), *self.contracts, *chosen[0][1]]
        else:
            block = [self.heading(UNDECIDED),
                     *(line for line in self.contracts if re.match(KEPT_WHILE_OPEN, line))]
            for name, body in chosen:
                block += [f"  By {name}:", *("  " + line for line in body if line.strip())]
            block += self.until or ["Until decided, if they disagree:",
                                    f'  Say "A person must decide the {self.head["name"]}.".']
        source = "\n".join(self.replaced(block)) + "\n"
        try:
            examples = _examples(self.compiled(source))
        except EnglishError as error:
            return source, {"problem": error.message}
        return source, {"examples": len(examples), "held": sum(one.held for one in examples)}


def discover(path, value=None, limit=MOST_CANDIDATES, up_to=100):
    search = _Search(path, value, limit, up_to)
    head = search.head
    report = {
        "format": 1, "value": head["name"], "takes": head["role"], "status": None,
        "decides": f"the {head['name']} {head['prep']} {head['article'] or ''}{head['role']} ({head['role_type']})",
        "supplied": search.supplied,
        "amounts": {"count": len(search.amounts),
                    "from": _written(search.amounts[0], head["role_type"]) if search.amounts else None,
                    "to": _written(search.amounts[-1], head["role_type"]) if search.amounts else None},
        "conflicts": _conflicts(search.points), "candidates": [], "not_considered": [], "together": [],
        "question": None, "draft": None, "draft_checked": None, "left_out": [],
    }
    if report["conflicts"]:
        report["status"] = "inconsistent"
        return report
    if not search.amounts:
        raise Refused("There is no whole amount in that range to check.")
    candidates = search.candidates if search.supplied else _family(search.points, head)
    report["not_considered"] = [name for name, _ in candidates[limit:]]
    groups, bodies = {}, {}
    for name, body in candidates[:limit]:
        entry, table = search.tried(name, body)
        report["candidates"].append(entry)
        if entry["fits"]:
            groups.setdefault(table, []).append(name)
            bodies[name] = body
    if len(groups) > 1:
        report["status"] = "several"
        report["question"] = search.witness(groups)
    elif report["not_considered"]:
        report["status"] = "unfinished"
    elif groups:
        report["status"] = "one"
    else:
        report["status"] = "none"
        report["together"] = _together(report["candidates"])
    if groups:
        chosen = [(names[0], bodies[names[0]]) for names in groups.values()]
        report["draft"], report["draft_checked"] = search.draft(chosen)
        if len(chosen) > 1:
            report["left_out"] = [line.strip() for line in search.contracts if not re.match(KEPT_WHILE_OPEN, line)]
    return report


def _together(candidates):
    failed = [{item["line"] for item in entry["failed"]} for entry in candidates if entry["problem"] is None]
    if not failed:
        return []
    lines = sorted(set().union(*failed))
    alone = [line for line in lines if all(line in one for one in failed)]
    pairs = [[first, second] for index, first in enumerate(lines) for second in lines[index + 1:]
             if first not in alone and second not in alone and all(first in one or second in one for one in failed)]
    return [[line] for line in alone] + pairs


def format_report(report):
    name, amounts = report["value"], report["amounts"]
    lines = [f'The {name}, for each {report["takes"]}']
    if report["status"] == "inconsistent":
        lines += [f"  Lines {first} and {second} contradict each other." for first, second in report["conflicts"]]
        return "\n".join(lines + ["  Nothing was searched."])
    lines.append(f'  Checked {amounts["count"]} amounts from {amounts["from"]} to {amounts["to"]}. Money is '
                 "compared to the cent.")
    for entry in report["candidates"]:
        lines.append(f'  {entry["way"]}: {"fits" if entry["fits"] else "does not fit"}')
        lines += [f'    line {item["line"]}: {item["sentence"]}' for item in entry["failed"]]
        if entry["problem"]:
            lines.append(f'    {entry["problem"]}')
    if report["not_considered"]:
        lines.append("  Not considered, because of the limit: " + ", ".join(report["not_considered"]))
    searched = f'the {len(report["candidates"])} searched'
    question = report["question"]
    if question:
        choices = [f'{one["answer"]} ({", ".join(one["ways"])})' for one in question["answers"]]
        lines += [f'  Calculations that fit disagree. For {question["amount"]}, should the {name} be '
                  + ", ".join(choices[:-1]) + " or " + choices[-1] + "?",
                  '  To answer, put one of these sentences under Example "reviewed answers": at the end of the '
                  "file and run this again:",
                  *(f'    {one["sentence"]}' for one in question["answers"]),
                  "  Or use the draft below, which leaves this open. --questions shows what hangs on it, and "
                  f'"It is decided that {report["decides"]} is worked out by <way>." settles it.']
    elif report["status"] == "one":
        lines.append(f"  Every one of {searched} that fits gives the same answers. A calculation that was not "
                     "searched could still differ.")
    elif report["status"] == "unfinished":
        lines.append("  The search is not finished, so nothing says there is only one answer.")
    else:
        lines.append(f"  None of {searched} fits. Another calculation might.")
        for group in report["together"]:
            lines.append(f"  None of them satisfies line {group[0]}." if len(group) == 1 else
                         f"  None of them satisfies both line {group[0]} and line {group[1]}.")
    if report["draft"]:
        checked = report["draft_checked"]
        lines.append("  The draft below " + (
            f'was not accepted: {checked["problem"]}' if "problem" in checked else
            f'holds {checked["held"]} of {checked["examples"]} examples.') +
            (f' While the ways differ it leaves out "{", ".join(report["left_out"])}", which comes back with a single way.'
             if report["left_out"] else "") + " Nothing was written to a file.")
        lines += ["", report["draft"].rstrip()]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m englishscript discover",
        description='Find calculations that fit the "For example" sentences about a worked-out value, and ask '
                    "where they disagree. Uses no model and writes no file.")
    parser.add_argument("file")
    parser.add_argument("--value", metavar="NAME", help="which worked-out value, when several have examples")
    parser.add_argument("--limit", type=int, default=MOST_CANDIDATES, metavar="N",
                        help=f"try at most N calculations (1 to {MOST_CANDIDATES})")
    parser.add_argument("--up-to", type=int, default=100, metavar="N",
                        help="check whole amounts up to N when the value gives no range of its own")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not 1 <= args.limit <= MOST_CANDIDATES:
        parser.error(f"--limit is a whole number from 1 to {MOST_CANDIDATES}")
    try:
        report = discover(args.file, args.value, args.limit, args.up_to)
    except (OSError, UnicodeError) as error:
        print(f"{args.file} cannot be read: {error}", file=sys.stderr)
        return NO
    except EnglishError as error:
        print(error, file=sys.stderr)
        return NO
    except Refused as error:
        print(error, file=sys.stderr)
        return NO
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else format_report(report))
    return {"one": DONE, "several": WAITING, "unfinished": UNSETTLED}.get(report["status"], NO)
