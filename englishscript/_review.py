"""Reviewable decisions about what a program leaves unsaid, each with a case that shows the choice."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import _inventory as inv
from ._command_line import cannot_open, cannot_write
from ._gaps import _kind_of, detect, rule_edit
from ._settle import Trial
from ._unasked import MOST_SENTENCES, Limit
from .compiler import article, compile_source
from .lexer import EnglishError, read_source

SUPPORTED = {"may_go_below_zero", "may_be_negative", "used_in_any_state"}
BALANCE, AMOUNT = 30, 35
OPEN, DISMISS, KEEP = "open", "dismiss", "keep"
TOP = ("before", "after")
UNPROVED = "not proved: a case would break it, and that is refused while running"


def record_path(program):
    return Path(program).with_suffix(".decisions.json")


def read_record(path):
    path = Path(path)
    if not path.is_file():
        return {"version": 1, "decisions": {}}
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(found, dict) or not isinstance(found.get("decisions"), dict):
            raise ValueError("it has no table of decisions")
        for identity, decision in found["decisions"].items():
            if not {"question", "choice", "means", "add", "inside", "about", "depends_on"} <= set(decision):
                raise ValueError(f'the entry "{identity}" is incomplete')
    except (OSError, ValueError, AttributeError) as error:
        raise EnglishError(f"I couldn't read the decision record {path}: {error}.") from None
    return found


def words(line):
    return " ".join(token.low if token.kind == "WORD" else token.text for token in line.tokens if token.kind != "END")


def sentence_words(sentence):
    return words(read_source(sentence, problems=[])[0])


def tree(line, skip, depth=0):
    if words(line) in skip:
        return
    yield f"{depth} {words(line)}"
    for child in line.children:
        yield from tree(child, skip, depth + 1)


def concerns(said, kind):
    if said.startswith(f"{article(kind)} "):
        return True
    return f" {kind} " in f" {said} " and any(rule in f" {said} " for rule in (" never ", " always "))


def every(lines):
    for line in lines:
        yield line
        yield from every(line.children)


def digest(found):
    return hashlib.sha256("\n".join(found).encode("utf-8")).hexdigest()[:16]


class Sources:
    def __init__(self, inventory):
        self.inventory = inventory
        units = [inventory.compiler.main, *getattr(inventory.compiler, "chapters", {}).values()]
        self.paths = [str(unit.path) for unit in units if getattr(unit, "path", None) and Path(unit.path).is_file()]
        main = str(inventory.compiler.main.path or "")
        texts = {inventory.name: inventory.source}
        for unit in units[1:]:
            if str(getattr(unit, "path", None)) in self.paths and str(unit.path) != main:
                texts[unit.file] = Path(unit.path).read_text(encoding="utf-8")
        self.files = {file: read_source(text, problems=[]) for file, text in texts.items()}
        self.lines = [line for lines in self.files.values() for line in lines]

    def place(self, file, number):
        for top in self.files.get(file, self.files[self.inventory.name]):
            for part in every([top]):
                if part.number == number:
                    return top, part
        return None, None

    def fingerprint(self, about, decisions, added=()):
        drafted = [*added, *(sentence for decision in decisions.values() for sentence in decision["add"])]
        skip = {sentence_words(sentence) for sentence in drafted}
        found = {}
        if about.get("block"):
            own = [part for line in self.lines if words(line) == about["block"] for part in tree(line, skip)]
            found["the block it is in"] = digest(own)
        for verb in about["verbs"]:
            own = [part for line in self.lines if words(line).startswith(f"to {verb} ") for part in tree(line, skip)]
            found[f"the sentences of \"{verb}\""] = digest(own)
        for name in about["values"]:
            own = [part for line in self.lines if words(line).startswith(f"to work out the {name} ")
                   for part in tree(line, skip)]
            found[f"the sentences of \"the {name}\""] = digest(own)
        for word in about["kinds"]:
            own = [part for line in self.lines if concerns(words(line), word) for part in tree(line, skip)]
            found[f"the sentences about {article(word)}"] = digest(own)
        for verb in about["verbs"][:1]:
            found[f"who may {verb}"] = digest([words(line) for line in self.lines
                                              if f" may {verb}" in words(line) and words(line) not in skip])
        return found

    def says(self, decision):
        verb = f"to {decision['about']['verbs'][0]} "
        top = {words(line) for line in self.lines}
        inside = {words(part) for line in self.lines if words(line).startswith(verb) for part in every(line.children)}
        return bool(decision["add"]) and all(
            sentence_words(sentence) in (inside if sentence in decision["inside"] else top)
            for sentence in decision["add"])


@dataclass
class Case:
    facts: str
    setup: list
    call: str
    watched: list = field(default_factory=list)
    not_checked: list = field(default_factory=list)


def literal(compiler, type_, number):
    zero = inv.zero(compiler, type_)
    shown = zero.replace("0", str(abs(number)), 1)
    return f"-{shown}" if number < 0 else shown


def fields_of(compiler, kind):
    found = {}
    while kind in compiler.kinds:
        found = {**compiler.kinds[kind].fields, **found}
        kind = compiler.kinds[kind].parent
    return found


def case_for(inventory, action, item, permitted=False):
    """A small case for the question, or with permitted the same one without what the question doubts."""
    compiler = inventory.compiler
    category, detail = item["category"], item["key"].rsplit("|", 1)[1]
    if category not in SUPPORTED:
        return None, "No case can be written for this kind of question yet."
    parts = detail.split(".")
    target = next((p for p in action.params if category == "used_in_any_state" and p.name == parts[0]), None)
    written = {(w.kind, w.name) for w in action.writes if w.scope == "field"}
    setup, given, watched, facts, things = [], [], [], [], 0
    amount = AMOUNT if category == "may_go_below_zero" else -5 if category == "may_be_negative" else 5
    for param in action.params:
        kind = _kind_of(inventory, param.type)
        if inv.is_numeric(compiler, param.type):
            value = amount if category != "may_be_negative" or param.name == detail and not permitted else 5
            given.append((param.prep, literal(compiler, param.type, value)))
            facts.append(f'"{action.name}" is given {given[-1][1]}.')
        elif kind is not None and not compiler.kinds[kind].is_record:
            things += 1
            name = "sample" if things == 1 else f"sample {things}"
            record = compiler.kinds[kind]
            values = {}
            for prop, type_ in fields_of(compiler, kind).items():
                if inv.is_numeric(compiler, type_):
                    values[prop] = literal(compiler, type_, BALANCE)
                    if any(prop == changed and record.name == owner for owner, changed in written):
                        watched.append((name, prop, values[prop]))
                        facts.append(f"The {record.word}'s {prop} is {values[prop]}.")
                elif inv.base_type(type_) == "text":
                    values[prop] = f'"{prop} 1"'
            doubted = param is target and not permitted
            if doubted and len(parts) == 3:
                values[parts[1]] = parts[2]
                facts.append(f"The {record.word}'s {parts[1]} is {parts[2]}.")
            whose = " and ".join(f"{prop} is {value}" for prop, value in values.items())
            setup.append(f"Let {name} be a new {record.word}" + (f" whose {whose}." if whose else "."))
            if doubted and len(parts) == 2:
                setup.append(f"Now {name} is {parts[1]}.")
                facts.append(f"The {record.word} is {parts[1]}.")
            given.append((param.prep, f"the {name}"))
        else:
            return None, f'I can\'t make up {article(param.name)} {param.name} for "{action.name}".'
    call = " ".join([action.name.capitalize(), *(f"{prep} {value}" if prep else value for prep, value in given)])
    extra = sorted({w.name for w in action.writes if w.scope != "field"})
    return Case(" ".join(facts), setup, call + ".", watched,
                [f"what it does to {name}" for name in extra]), None


def attempt(case, pad):
    return [*(pad + line for line in case.setup), f"{pad}Let refused be no.", f"{pad}Try:", f"{pad}  {case.call}",
            f"{pad}If that fails:", f"{pad}  Set refused to yes."]


def probe_text(case):
    lines = attempt(case, "")
    lines.append('Say "{refused}".')
    lines += [f'Say "{{{name}\'s {prop}}}".' for name, prop, _ in case.watched]
    return "\n".join(lines) + "\n"


def example_text(title, case, refused, values):
    lines = [f'Example "{title}":', *attempt(case, "  "), f"  Expect refused to be {'yes' if refused else 'no'}."]
    lines += [f"  Expect {name}'s {prop} to be {value}." for (name, prop, _), value in zip(case.watched, values)]
    return "\n".join(lines) + "\n"


def compiled(inventory, action, edits, tail):
    """The program with these edits, and these lines at the end of the file that teaches the verb."""
    trial = Trial(inventory, action.path, action.line, edits)
    trial.append(action.path, tail)
    return compile_source(trial.source, **trial.arguments())


def elsewhere(inventory, path):
    """The file at this path, as named from the program's folder, when it is not the program itself."""
    if not path or path == str(inventory.compiler.main.path or ""):
        return None
    return Path(os.path.relpath(path, inventory.folder or ".")).as_posix()


def outcome(inventory, action, edits, case):
    from ._question_cases import OUTSIDE, self_contained

    said = []
    try:
        program = compiled(inventory, action, edits, probe_text(case))
        if not self_contained(program.compiler) or OUTSIDE & set(program.compiler.replay_barriers):
            return {"result": "not run", "says": "It reaches outside the program, so the case was not run."}
        limit = Limit(MOST_SENTENCES)
        program.run(out=said.append, ask=lambda question: None, testing=True, simulated=True, seed=0, trace=limit)
    except EnglishError as error:
        stage = "refused when compiled" if error.stage != "run" else "stopped"
        return {"result": stage, "says": error.message.split(" Here ")[0]}
    if limit.said is not None:
        return {"result": "stopped", "says": limit.said}
    values = said[len(said) - len(case.watched):]
    refused = said[len(said) - len(case.watched) - 1] == "yes"
    told = [f"the {prop} {'stays' if value == before else 'becomes'} {value}"
            for (_, prop, before), value in zip(case.watched, values)]
    return {"result": "refused" if refused else "allowed", "values": values,
            "says": "; ".join(["It is refused" if refused else "It is allowed", *told]) + "."}


def holds(inventory, action, edits, example):
    from ._question_cases import OUTSIDE, self_contained

    heading, _, body = example.partition("\n")
    title = heading.split('"')[1] + ", run by review"
    try:
        program = compiled(inventory, action, edits, f'Example "{title}":\n{body}')
        if not self_contained(program.compiler) or OUTSIDE & set(program.compiler.replay_barriers):
            return False, "it now reaches outside the program, so the example was not run"
        report = program.test_report()
    except EnglishError as error:
        return False, error.message
    run = next((run for run in report.runs if run.title == title), None)
    if run is None or run.problem is not None or not run.outcomes:
        return False, "the example did not run to its end"
    failed = [one.fact for one in run.outcomes if not one.held]
    return not failed, failed[0] if failed else None


def draft(inventory, action, identity, key, edits, case, permitted):
    found = outcome(inventory, action, edits, case)
    made = {"outcome": found["says"]}
    shown = found
    if found["result"] == "refused when compiled":
        made["check"] = {"setup": case.setup, "call": case.call, "expect": "refused when compiled"}
        case, shown = permitted, outcome(inventory, action, edits, permitted)
        if shown["result"] != "allowed":
            return {**made, "unresolved": f"No permitted call could be shown. {shown['says']}"}
    if shown["result"] not in ("refused", "allowed"):
        return {**made, "unresolved": "No example could be run for this choice."}
    refused = shown["result"] == "refused"
    values = [before for _, _, before in case.watched] if refused else shown["values"]
    example = example_text(f"{identity} {key}", case, refused, values)
    held, why = holds(inventory, action, edits, example)
    made.update(example=example, candidate_meets_example=held)
    if not held:
        made["unresolved"] = why
    return made


def still_refused(inventory, action, check):
    """Whether an example that makes this call is still refused when the program is compiled."""
    case = Case("", check["setup"], check["call"])
    try:
        compiled(inventory, action, [], "\n".join(['Example "still refused":', *attempt(case, "  ")]) + "\n")
    except EnglishError as error:
        return error.stage != "run"
    return False


def options_for(inventory, action, item, limit=None):
    choices = [{"means": answer["means"], "edits": answer["edits"]} for answer in item["answers"]]
    if item["category"] == "may_go_below_zero":
        kind, prop = item["key"].rsplit("|", 1)[1].split(".", 1)
        record = inventory.compiler.kinds[kind]
        type_ = fields_of(inventory.compiler, kind)[prop]
        overdraft = {"means": "Permit going below it, down to a stated limit.", "edits": [], "needs": "a limit"}
        if limit is not None:
            zero = inv.zero(inventory.compiler, type_)
            symbol = zero.replace("0", "")
            digits = limit.lstrip("-").removeprefix(symbol).lstrip("-")
            if not digits.replace(".", "", 1).isdigit():
                raise EnglishError(f'"{limit}" is not an amount. Give the limit as a number, as in B:100.')
            written = "-" + zero.replace("0", digits, 1)
            overdraft["edits"] = [rule_edit(inventory, kind, action, f"{article(record.word).capitalize()}'s {prop} "
                                                                     f"is never less than {written}.")]
            del overdraft["needs"]
        choices.insert(1, overdraft)
    choices.append({"means": "Leave the question open.", "edits": [], "defers": True})
    for letter, choice in zip("ABCDEFGHIJ", choices):
        choice["key"] = letter
    return choices


def identity_of(action, item, taken):
    detail = item["key"].rsplit("|", 1)[1]
    name = f"{item['category']}:{action.name}:{detail}"
    if name in taken:
        name += ":" + "-".join(p.prep or "object" for p in action.params)
    while name in taken:
        name += "+"
    taken.add(name)
    return name


def about(inventory, action):
    values = {a.name for a in inventory.actions if a.sort == "value"}
    reached, waiting = set(), list(action.calls)
    while waiting:
        called_name = waiting.pop()
        if called_name not in reached:
            reached.add(called_name)
            waiting += [name for one in inventory.actions if one.name == called_name for name in one.calls]
    called = sorted(reached)
    kinds = sorted({inventory.compiler.kinds[kind].word for kind in
                    (_kind_of(inventory, p.type) for p in action.params) if kind is not None})
    return {"verbs": [action.name, *(name for name in called if name not in values and name != action.name)],
            "values": [name for name in called if name in values], "kinds": kinds, "file": action.file}


def questions_of(inventory):
    actions = {(a.name, a.file, a.line): a for a in inventory.actions if a.sort == "verb"}
    taken = set()
    for item in detect(inventory):
        action = actions[(item["verb"], item["file"], item["line"])]
        yield identity_of(action, item, taken), action, item


def fallbacks(sources, source, folder, name):
    from .describe import analyze_questions

    taken = set()
    for item in analyze_questions(source, folder=folder, name=name):
        if item["check"] != "unhandled_optional_or_find":
            continue
        top, part = sources.place(item["file"], item["line"])
        if part is None:
            continue
        action = next((a.name for a in sources.inventory.actions
                       if a.line == top.number and Path(a.file).name == Path(item["file"]).name), "program")
        identity = f"missing_fallback:{action}:{digest([words(part)])[:8]}"
        while identity in taken:
            identity += "+"
        taken.add(identity)
        yield {"id": identity, "question": item["question"], "file": item["file"], "line": item["line"],
               "case": None, "block": words(top),
               "unsupported": "No sentence or case is drafted for this: say in the program what happens "
                              "when nothing is found.",
               "options": [{"key": "A", "means": "Leave the question open.", "defers": True}]}


def status_of(sources, decision, decisions):
    if not decision["add"] and not decision["present"]:
        return "closed", "The program no longer raises this question."
    now = sources.fingerprint(decision["about"], decisions)
    changed = [label for label, was in decision["depends_on"].items() if now.get(label) != was]
    changed += [label for label in now if label not in decision["depends_on"]]
    if changed:
        return "reopened", f"Since this was decided, {' and '.join(sorted(changed))} changed."
    if decision["choice"] == OPEN:
        return "deferred", None
    if decision["choice"] == DISMISS:
        return "dismissed", None
    return ("accepted" if sources.says(decision) else "draft"), None


def current_check(inventory, decision, status):
    check = decision.get("check", {})
    if status != "accepted" or not (decision.get("example") or "setup" in check):
        return status, None
    verb = decision["about"]["verbs"][0]
    named = [a for a in inventory.actions if a.name == verb]
    if not named:
        return "reopened", f'"{verb}" is no longer taught.'
    action = next((a for a in named if a.file == decision["about"].get("file")), named[0])
    if "setup" in check and not still_refused(inventory, action, check):
        return "reopened", f'The call it refused, "{check["call"]}", is no longer refused when compiled.'
    if not decision.get("example"):
        return status, None
    held, why = holds(inventory, action, [], decision["example"])
    return (status, None) if held else ("reopened", f"Its example no longer holds. {why}")


def proof_of(inventory, sentences):
    told = {}
    for sentence in sentences:
        said = sentence_words(sentence)
        for kind in inventory.kinds.values():
            for rule in [*kind.rules, *kind.history_rules]:
                if rule.line is not None and words(rule.line) == said:
                    how = inv.rule_status(inventory, rule)
                    told[sentence] = UNPROVED if how == "broken" else how
    return told


def review(source, *, folder=None, name=None, record=None):
    inventory = inv.load(source, folder=folder, name=name)
    sources = Sources(inventory)
    decisions = read_record(record)["decisions"] if record else {}
    found, seen = [], set()
    for identity, action, item in questions_of(inventory):
        seen.add(identity)
        case, unsupported = case_for(inventory, action, item)
        entry = {"id": identity, "question": item["question"], "file": item["file"], "line": item["line"],
                 "case": case.facts + " " + case.call if case else None, "options": []}
        if case:
            entry["as_written"] = outcome(inventory, action, [], case)["says"]
            if case.not_checked:
                entry["not_checked"] = case.not_checked
        else:
            entry["unsupported"] = unsupported
        for option in options_for(inventory, action, item):
            shown = {"key": option["key"], "means": option["means"],
                     "add": [edit.sentence for edit in option["edits"]]}
            where = [elsewhere(inventory, edit.path or action.path) for edit in option["edits"]]
            if any(where):
                shown["where"] = where
            if option.get("needs"):
                shown["needs"] = option["needs"]
            if option.get("defers"):
                shown["defers"] = True
            elif case and option["edits"]:
                permitted = case_for(inventory, action, item, permitted=True)[0]
                shown.update(draft(inventory, action, identity, option["key"], option["edits"], case, permitted))
            entry["options"].append(shown)
        found.append(entry)
    for entry in fallbacks(sources, source, folder, name):
        seen.add(entry["id"])
        del entry["block"]
        found.append(entry)
    for identity, decision in decisions.items():
        if identity not in seen:
            found.append({"id": identity, "question": decision["question"], "options": []})
    for entry in found:
        decision = decisions.get(entry["id"])
        if decision is None:
            entry["status"] = "open"
            continue
        status, reason = status_of(sources, {**decision, "present": entry["id"] in seen}, decisions)
        if status == "accepted":
            status, reason = current_check(inventory, decision, status)
        entry["status"] = status
        entry["decision"] = {key: decision[key] for key in ("choice", "means", "because", "add", "example", "check")
                             if decision.get(key)}
        if reason:
            entry["reason"] = reason
        proof = proof_of(inventory, decision["add"])
        if proof:
            entry["proof"] = proof
    found.sort(key=lambda entry: entry["id"])
    return {"report": "review", "file": inventory.name, "record": str(record) if record else None,
            "questions": found}


def answer(source, given, *, record, folder=None, name=None, because=None):
    identity, _, chosen = given.rpartition("=")
    chosen, _, limit = chosen.partition(":")
    if not identity or not chosen:
        raise EnglishError(f'Answer as ID=A, ID={OPEN}, ID={DISMISS} or ID={KEEP}, with an ID that review lists.')
    inventory = inv.load(source, folder=folder, name=name)
    sources = Sources(inventory)
    kept = read_record(record)
    found = next(((i, a, item) for i, a, item in questions_of(inventory) if i == identity), None)
    earlier = kept["decisions"].get(identity)
    if chosen.lower() == KEEP and earlier is None:
        raise EnglishError(f'Nothing is recorded for "{identity}" yet, so there is nothing to keep.')
    if earlier and (chosen.lower() == KEEP or found is None and chosen.lower() in (OPEN, DISMISS)):
        decision = {**earlier, "because": because or earlier.get("because")}
        if chosen.lower() != KEEP:
            decision.update(choice=chosen.lower(), means="Left open." if chosen.lower() == OPEN else "Dismissed.",
                            add=[], inside=[])
            decision.pop("example", None)
            decision.pop("check", None)
        if found:
            decision["about"] = about(inventory, found[1])
        return write_down(sources, record, kept, identity, decision, {})
    if found is None:
        fallback = next((entry for entry in fallbacks(sources, source, folder, name) if entry["id"] == identity), None)
        if fallback is not None:
            if chosen.upper() != "A" and chosen.lower() not in (OPEN, DISMISS):
                raise EnglishError(f'"{identity}" can only be left open ({OPEN} or A) or dismissed ({DISMISS}).')
            subject = {"verbs": [], "values": [], "kinds": [], "block": fallback["block"]}
            return write_down(sources, record, kept, identity, {
                "question": fallback["question"], "choice": DISMISS if chosen.lower() == DISMISS else OPEN,
                "means": "Dismissed." if chosen.lower() == DISMISS else "Left open.", "because": because,
                "add": [], "inside": [], "about": subject}, {})
        if earlier:
            raise EnglishError(f'"{identity}" is not open now. Answer {identity}={KEEP} to keep the choice, '
                               f'or {OPEN} or {DISMISS}.')
        raise EnglishError(f'There is no open question "{identity}". Run review for the list.')
    _, action, item = found
    options = options_for(inventory, action, item, limit or None)
    if chosen.lower() in (OPEN, DISMISS):
        option = {"key": chosen.lower(), "means": "Left open." if chosen.lower() == OPEN else "Dismissed.",
                  "edits": []}
    else:
        option = next((option for option in options if option["key"] == chosen.upper()), None)
        if option is None:
            raise EnglishError(f'"{identity}" has no choice {chosen}. The choices are '
                               f"{', '.join(option['key'] for option in options)}.")
        if option.get("needs"):
            raise EnglishError(f'Choice {option["key"]} needs a limit, as in {identity}={option["key"]}:100.')
    choice = OPEN if option.get("defers") else option["key"]
    added = [edit.sentence for edit in option["edits"]]
    decision = {"question": item["question"], "choice": choice, "means": option["means"], "because": because,
                "add": added, "inside": [edit.sentence for edit in option["edits"] if edit.place not in TOP],
                "about": about(inventory, action)}
    case, unsupported = case_for(inventory, action, item)
    made = {}
    if added and case:
        permitted = case_for(inventory, action, item, permitted=True)[0]
        made = draft(inventory, action, identity, option["key"], option["edits"], case, permitted)
        decision.update({key: made[key] for key in ("example", "check") if key in made})
        if "example" in made and elsewhere(inventory, action.path):
            made["example_in"] = elsewhere(inventory, action.path)
    where = [elsewhere(inventory, edit.path or action.path) for edit in option["edits"]]
    if any(where):
        made["where"] = where
    if unsupported and added:
        made["unresolved"] = unsupported
    return write_down(sources, record, kept, identity, decision, made)


def main(argv):
    """0 when every recorded choice still stands, 1 when one was reopened or nothing could be done."""
    parser = argparse.ArgumentParser(prog="python -m englishscript review",
                                     description="Show each thing the program leaves open as a choice on a small case, "
                                                 "with what was already decided. Never changes the program.")
    parser.add_argument("file", metavar="FILE")
    parser.add_argument("--answer", metavar="ID=CHOICE", help="record a choice, ID=open to put it off or ID=dismiss to drop it")
    parser.add_argument("--because", metavar="TEXT", help="with --answer: why this was chosen")
    parser.add_argument("--record", metavar="FILE", help="the decision record (default: <program>.decisions.json)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.because and not args.answer:
        parser.error("--because goes with --answer")
    try:
        source = Path(args.file).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        print(cannot_open(args.file, error), file=sys.stderr)
        return 1
    where = {"record": args.record or record_path(args.file), "folder": str(Path(args.file).parent), "name": args.file}
    try:
        report = answer(source, args.answer, because=args.because, **where) if args.answer else review(source, **where)
    except EnglishError as error:
        print("\n" + error.render(args.file), file=sys.stderr)
        return 1
    except OSError as error:
        print(cannot_write(where["record"], error), file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else render(report))
    return int(any(entry["status"] == "reopened" for entry in report.get("questions", ())))


def write_down(sources, record, kept, identity, decision, made):
    decision["depends_on"] = sources.fingerprint(decision["about"], kept["decisions"], decision["add"])
    kept["decisions"][identity] = decision
    Path(record).write_text(json.dumps(kept, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    status, _ = status_of(sources, {**decision, "present": True}, kept["decisions"])
    return {"report": "review-answer", "id": identity, "status": status, "choice": decision["choice"],
            "add": decision["add"], "record": str(record), **made}


def in_files(shown):
    sentences = shown.get("add", ())
    return zip(sentences, shown.get("where") or [None] * len(sentences))


def placed(sentence, file):
    return f"{sentence}    [in {file}]" if file else sentence


def render(report):
    if report["report"] == "review-answer":
        lines = [f"{report['id']}: recorded {report['choice']} ({report['status']}) in {report['record']}."]
        if report["add"] and report["status"] == "draft":
            lines += ["This is a draft. The program is unchanged. To accept it, add:",
                      *("  " + placed(sentence, file) for sentence, file in in_files(report))]
        if report.get("outcome"):
            lines.append(f"With it: {report['outcome']}")
        if report.get("check"):
            lines.append(f'"{report["check"]["call"]}" is then refused when the program is compiled.')
        if report.get("example"):
            title = f"Its example, for {report['example_in']}:" if report.get("example_in") else "Its example:"
            lines += [title, *("  " + line for line in report["example"].rstrip().split("\n"))]
        if report.get("unresolved"):
            lines.append(f"Unresolved: {report['unresolved']}")
        return "\n".join(lines)
    if not report["questions"]:
        return "Nothing to review."
    blocks = []
    for entry in report["questions"]:
        lines = [f"{entry['id']} — {entry['status']}"]
        if entry.get("reason"):
            lines.append(f"  {entry['reason']}")
        if entry["status"] in ("accepted", "dismissed", "closed"):
            decision = entry["decision"]
            lines.append(f"  {decision['means']}" + (f" ({decision['because']})" if decision.get("because") else ""))
            lines += [f"  {sentence} [{how}]" for sentence, how in entry.get("proof", {}).items()]
            blocks.append("\n".join(lines))
            continue
        if entry.get("case"):
            lines += [f"  {entry['case']}", f"  As written: {entry['as_written']}"]
        lines.append(f"  {entry['question']}")
        for option in entry["options"]:
            lines.append(f"    {option['key']}. {option['means']}"
                         + (f" Answer {option['key']}:<limit>." if option.get("needs") else ""))
            lines += ["         add: " + placed(sentence, file) for sentence, file in in_files(option)]
            if option.get("outcome"):
                lines.append(f"         then: {option['outcome']}")
            if option.get("unresolved"):
                lines.append(f"         unresolved: {option['unresolved']}")
        lines += [f"  Not checked: {part}." for part in entry.get("not_checked", ())]
        if entry.get("unsupported"):
            lines.append(f"  {entry['unsupported']}")
        if entry.get("decision"):
            lines.append(f"  Recorded: {entry['decision']['choice']}"
                         + (f" ({entry['decision']['because']})" if entry["decision"].get("because") else ""))
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)
