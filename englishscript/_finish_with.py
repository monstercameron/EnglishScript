import re
from itertools import count

from ._effect_bounds import _targets
from ._expect_forms import _EXPECT, _check


_FIELD = r"(?:the )?[\w ]+'s [\w ]+?"
_TARGET = rf"(?:the count of [\w ]+ in )?{_FIELD}"
_SET = re.compile(rf"Set ({_TARGET}) to (.+)\.")
_DELTA = re.compile(r"(Add|Subtract) (.+?) (to|from) (" + _TARGET + r")\.")
_LEAVE = re.compile(rf"Leave ({_FIELD}) unchanged\.")


def _names(source):
    source = source.casefold()
    for index in count(1):
        name = f"planned value number{index}"
        if name not in source:
            yield "the " + name


def _separate_fields(steps):
    for step in steps:
        if step.startswith("Leave ") and step.endswith(" unchanged.") and not _LEAVE.fullmatch(step):
            fields = _targets(step[len("Leave "):-len(" unchanged.")])
            if len(fields) < 2 or not all(re.fullmatch(_FIELD, field) for field in fields):
                raise ValueError(f"Leave needs stored fields. Found {step}")
            for field in fields:
                yield f"Leave {field} unchanged."
        else:
            yield step


def _finish(steps, names, entry):
    values, actions, checks = [], [], []
    seen = set()
    for step in _separate_fields(steps):
        if not step.endswith(".") or re.match(
            r"(stop|pause|resume|let|the answer|return|now|fail|give|remove|repeat|require|continue)\b",
            step, re.IGNORECASE
        ):
            raise ValueError(f"Finish with needs straight-line updates and calls. Found {step}")
        setting = _SET.fullmatch(step)
        delta = _DELTA.fullmatch(step)
        leaving = _LEAVE.fullmatch(step)
        expect = _EXPECT.fullmatch(step)
        if setting:
            target, value = setting.groups()
        elif delta:
            verb, amount, direction, target = delta.groups()
            if (verb, direction) not in {("Add", "to"), ("Subtract", "from")}:
                raise ValueError(f"Use Add to or Subtract from in {step}")
            old = next(names)
            values.append(f"Let {old} be {target}.")
            operator = "+" if verb == "Add" else "-"
            value = f"{old} {operator} ({amount})"
        elif leaving:
            target = leaving[1]
        elif expect:
            condition = _check(expect["subject"], expect["test"], bool(expect["negative"]))
            checks.append((condition, expect["subject"]))
            continue
        elif re.match(r"(set|add|subtract|leave|expect)\b", step, re.IGNORECASE):
            raise ValueError(f"Unsupported Finish with statement: {step}")
        else:
            actions.append(step)
            continue
        key = " ".join(target.casefold().split()).removeprefix("the ")
        if key in seen:
            raise ValueError(f"Finish with names {target} twice.")
        seen.add(key)
        planned = next(names)
        if leaving:
            entry.append(f"  Let {planned} be {target}.")
        else:
            values.append(f"Let {planned} be {value}.")
            actions.append(f"Set {target} to {planned}.")
        checks.append((f"{target} is {planned}", target))
    if not seen:
        raise ValueError("Finish with needs a field to update or leave unchanged.")
    result = values + actions
    for condition, subject in checks:
        result.append(f"If not ({condition}):")
        label = subject.replace('"', "'").replace("{", "(").replace("}", ")")
        result.append(f'  Fail because "Finish with check failed for {label}.".')
    return result + ["Stop."]


def lower(source):
    if "Finish with:" not in source:
        return source
    lines = source.splitlines()
    names = _names(source)
    output = []
    start = None
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if line and not line.startswith(" "):
            start = None
            if line.startswith("To ") and line.endswith(":") and ", giving " not in line:
                start = len(output) + 1
                if i < len(lines) and lines[i].startswith("  This verb changes only "):
                    start += 1
        if line.strip() != "Finish with:":
            output.append(line)
            continue
        if start is None:
            raise ValueError("Finish with belongs in an action without a result.")
        indent = line.removesuffix("Finish with:")
        steps = []
        while i < len(lines) and lines[i].startswith(indent + " "):
            if not lines[i].startswith(indent + "  ") or lines[i].startswith(indent + "   "):
                raise ValueError("Indent each Finish with step by two spaces.")
            steps.append(lines[i].strip())
            i += 1
        entry = []
        body = _finish(steps, names, entry)
        output[start:start] = entry
        output.extend(indent + step for step in body)
    return "\n".join(output) + ("\n" if source.endswith("\n") else "")
