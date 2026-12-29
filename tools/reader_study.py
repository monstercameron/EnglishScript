"""The reader study: can people who don't know EnglishScript predict, locate and change a decision?

    python tools/reader_study.py page                     write docs/study/index.html
    python tools/reader_study.py check-fixtures           run every case and check the answer key
    python tools/reader_study.py ask --model haiku --out DIR [--cells 8]
    python tools/reader_study.py report DIR               score a folder of answers

docs/READER_STUDY.md has the plan, the predeclared outcomes and the results.
"""
import argparse
import concurrent.futures
import contextlib
import hashlib
import html
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from englishscript import compile_file, compile_source
from englishscript.lexer import EnglishError

STUDY = 3
REVISION = "097c253cfebcd250fc607ebfb8247915a981f49c"
PINNED = {
    "apps/maintenance/desk.english": "8c9e03b35e715343e973d8fb304d8826b7d9c4a90f60230e5260b1cd4f7bdbbb",
    "apps/maintenance/intake.english": "12b4d0990f2db5a55351635e8d75d45de76413592b339d6d16710c33d4bdd245",
    "apps/bouncer/bouncer.english": "12e2120b7bd54a546ef6d47c4fd05728563ab122ef097f5aea9e88110da137f7",
    "apps/bouncer/policy.english": "e515035ad9e62a8b25141c396828e35dec88aed405b3262e9c91da383c5e058d",
    "apps/bouncer/formatting.english": "d2551aaeff53f85b35b1bf3078797f623a23a750df23e4c8f7d5ade68c63817e",
    "docs/red/battle.english": "c6f2acaeb09c9c0d2870e1ce713274d83d7a2fd8624b4ef990e1b19d06c3a312",
    "docs/red/foundation.english": "3d2753d6835fba3e840ccd4460b7c770a46394345b59e9ceedf3701ca1a8e91f",
}
RESPELLED = (("apps/bouncer/formatting.english", "letters 1 to 61 of", "the first 61 letters of"),
             ("apps/bouncer/formatting.english", "letters 1 to 1 of", "letter 1 of"))
"""Spellings the compiler has retired since, in files no reader is shown."""
DESK, POLICY, BOUNCER, BATTLE = (
    "apps/maintenance/desk.english", "apps/bouncer/policy.english",
    "apps/bouncer/bouncer.english", "docs/red/battle.english")
NAMED = {
    DESK: (("A ticket's quote is never less than $0.\n",
            "A ticket's quote is never less than $0.\nA ticket is costly when its quote is more than $200.\n"),
           ("If the ticket's quote is more than $200:", "If the ticket is costly:")),
    POLICY: (("A desk is full when its interruptions used is at least its daily budget.",
              "A desk is full when its interruptions used + 1 is more than its daily budget."),
             ("If the desk's interruptions used + 1 is more than the desk's daily budget:", "If the desk is full:"),),
}
ROLES = ("product or project manager", "domain practitioner", "engineer", "other", "prefer not to say")
AMOUNTS = ("none", "some", "substantial", "prefer not to say")

TASKS = {
    "cutoff": {
        "experiment": "named", "file": DESK, "lines": (14, 76),
        "setting": "A maintenance desk assesses repair tickets.",
        "questions": {
            "at_200": ("A ticket's quote is exactly $200.00. What happens first when it is assessed?",
                       ("A judge is asked about it", "It is set aside for a supervisor, and nothing is asked")),
            "at_200_01": ("A ticket's quote is $200.01. What happens first when it is assessed?",
                          ("A judge is asked about it", "It is set aside for a supervisor, and nothing is asked")),
        },
        "cite": "Which line holds the amount that decides this?",
        "edit": "The limit goes up from $200 to $250. Change the program so that both the decision and the notice say so. Change nothing else.",
    },
    "route": {
        "experiment": "named", "file": POLICY, "lines": (31, 90),
        "setting": "A focus desk decides whether a message is delivered, held or muted.",
        "questions": {
            "used_up": ("The desk is in deep work. Its daily budget is 3 and it has used 3. A VIP's message has an urgency of 90% and a junk risk of 10%. Which route does it get?",
                        ("deliver", "hold", "mute")),
            "one_left": ("The same desk has used 2 of 3. The same VIP message arrives. Which route does it get?",
                         ("deliver", "hold", "mute")),
        },
        "cite": "Which line decides that the first message is treated differently from the second?",
        "edit": "When the budget is used up, a message should be muted from a junk risk of 40%, not 50%. Every other case stays as it is. Change the program.",
    },
    "counted": {
        "experiment": None, "file": POLICY, "lines": (110, 124), "also": (BOUNCER, 28, 55),
        "setting": "A program sorts five messages. First it runs a check called \"verify batch conservation\".",
        "questions": {
            "proves_stored": ("The check passes. Does that show that each of the five messages got a stored verdict?", ("yes", "no")),
            "without_append": ("Someone deletes the line \"Add outcome to results.\". Does the check still pass?", ("yes", "no")),
        },
        "cite": "Which line makes \"delivered + held + muted\" grow inside the check?",
    },
    "opinion": {
        "experiment": "view", "file": DESK, "verb": "assess a ticket",
        "setting": "A maintenance desk assesses repair tickets.",
        "questions": {
            "no_model": ("A ticket's quote is $120. The judge is 70% sure that it is a plumbing job. No model can be reached for a second opinion. What happens to the ticket?",
                         ("It becomes eligible as a plumbing job", "It is left for a supervisor", "The whole program stops", "It is assessed again")),
        },
        "cite": "Which line decides that outcome?",
        "trace": "The team wants a second opinion only when the judge is less than 80% sure. Which lines would you change?",
    },
    "knockout": {
        "experiment": "view", "file": BATTLE, "verb": "settle a duel",
        "setting": "In a battle game, a turn ends with \"settle a duel\". The ally is the player's fighter and the foe is the opponent's.",
        "questions": {
            "with_reserve": ("Both fighters are knocked out in the same turn, and the opponent has another fighter waiting. How does the battle end?",
                             ("The player wins", "The player loses", "It goes on")),
            "without_reserve": ("Both fighters are knocked out in the same turn, and the opponent has no other fighter. How does the battle end?",
                                ("The player wins", "The player loses", "It goes on")),
        },
        "cite": "With no other fighter waiting, which line changes the value that keeps the player's own knockout from counting?",
        "trace": "The foe should count as knocked out when its health is less than 3. The player's fighter keeps the old limit. Which lines would you change?",
    },
}
ANSWERS = {
    "cutoff": {"at_200": 0, "at_200_01": 1},
    "route": {"used_up": 1, "one_left": 0},
    "counted": {"proves_stored": 1, "without_append": 0},
    "opinion": {"no_model": 1},
    "knockout": {"with_reserve": 1, "without_reserve": 0},
}
CITED = {
    ("cutoff", "plain"): (48,), ("cutoff", "named"): (21,),
    ("route", "plain"): (74,), ("route", "named"): (74, 40),
    ("counted", "plain"): (121,), ("opinion", "plain"): (65, 66, 67), ("opinion", "view"): (65, 66, 67),
    ("knockout", "plain"): (579,), ("knockout", "view"): (579,),
}
# The lines that must change, and those that may.
TRACED = {"opinion": ({59}, {59}), "knockout": ({38, 604}, {38, 464, 604})}


def git(*arguments):
    environment = {name: value for name, value in os.environ.items() if not name.startswith("GIT_CONFIG_")}
    return subprocess.run(["git", *arguments], cwd=ROOT, env=environment, capture_output=True)


def pinned(relative):
    result = git("show", f"{REVISION}:{relative}")
    data = result.stdout.replace(b"\r\n", b"\n")
    if result.returncode or hashlib.sha256(data).hexdigest() != PINNED[relative]:
        raise RuntimeError(f"The pinned text of {relative} is missing or has changed, so the study can't be prepared or scored.")
    return data.decode("utf-8")


@contextlib.contextmanager
def pinned_folder():
    """A copy of the pinned programs that a case may change."""
    archive = git("archive", REVISION, "apps/maintenance", "apps/bouncer", "docs/red", "tests/test_red_battle_reference.py")
    if archive.returncode:
        raise RuntimeError(f"The pinned revision {REVISION} isn't in this clone.")
    with tempfile.TemporaryDirectory() as tmp, tarfile.open(fileobj=io.BytesIO(archive.stdout)) as bundle:
        bundle.extractall(tmp, filter="data")
        for relative, old, new in RESPELLED:
            path = Path(tmp) / relative
            path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
        yield Path(tmp)


def program_text(relative, form):
    text = pinned(relative)
    for old, new in NAMED.get(relative, ()) if form == "named" else ():
        if text.count(old) != 1:
            raise RuntimeError(f"{relative} no longer has one {old!r}.")
        text = text.replace(old, new)
    return text


def span(task, form):
    first, last = TASKS[task]["lines"]
    return first, last + (task == "cutoff" and form == "named")


def shown(task, form):
    """The numbered source a reader sees: a list of (title, [(number, line)])."""
    spec = TASKS[task]
    lines = program_text(spec["file"], form).splitlines()
    first, last = span(task, form) if "lines" in spec else (1, len(lines))
    parts = [(Path(spec["file"]).name, list(enumerate(lines[first - 1:last], first)))]
    if "also" in spec:
        relative, start, end = spec["also"]
        parts.append((Path(relative).name, list(enumerate(pinned(relative).splitlines()[start - 1:end], start))))
    return parts


def decision_view(task):
    from englishscript._decision_view import render_decision
    spec = TASKS[task]
    with pinned_folder() as folder:
        return render_decision(compile_file(folder / spec["file"]), spec["verb"])


def assignment(cell):
    """The five (task, form) pairs of one of the eight balanced cells."""
    named, view, reverse = cell & 1, cell >> 1 & 1, cell >> 2 & 1
    pairs = [("cutoff", "named" if named else "plain"), ("route", "plain" if named else "named"), ("counted", "plain"),
             ("opinion", "view" if view else "plain"), ("knockout", "plain" if view else "view")]
    return pairs[::-1] if reverse else pairs


def page():
    forms = sorted({pair for cell in range(8) for pair in assignment(cell)})
    data = {
        "study": STUDY, "revision": REVISION, "roles": ROLES, "amounts": AMOUNTS,
        "cells": [assignment(cell) for cell in range(8)],
        "tasks": {name: {key: spec[key] for key in ("setting", "questions", "cite", "edit", "trace") if key in spec}
                  for name, spec in TASKS.items()},
        "sources": {f"{task}/{form}": shown(task, form) for task, form in forms if form != "view"},
        "views": {task: decision_view(task) for task, form in forms if form == "view"},
    }
    text = json.dumps(data, ensure_ascii=False).replace("</", "<\\/").replace("<!--", "<\\!--")
    return (ROOT / "tools" / "reader_study.html").read_text(encoding="utf-8").replace("/*STUDY*/null", text)


# Running the programs


def run_desk(folder, text, rows, sure=1.0, model=True):
    """The plan's row for each ticket, and how often a judge was asked before each."""
    app = folder / "apps" / "maintenance"
    (app / "desk.english").write_text(text, encoding="utf-8")
    (app / "inbox.txt").write_text("\n".join(rows), encoding="utf-8")

    def judge(question, state, choices, meanings):
        pick = "plumbing" if "plumbing" in (choices or ()) else "routine"
        other = [choice for choice in choices or () if choice != pick]
        return {pick: sure, **{choice: (1 - sure) / len(other) for choice in other}} if choices else 1

    previous = Path.cwd()
    os.chdir(app)
    try:
        compile_file(app / "desk.english").run(
            out=lambda _: None, judge=judge, model=(lambda *_: "Fixture report.") if model else None)
        return [line for line in (app / "shift-plan.txt").read_text(encoding="utf-8").splitlines() if line.startswith("M-")]
    finally:
        os.chdir(previous)


def routes(folder, text):
    """The route for every combination that matters around the limits."""
    app = folder / "apps" / "bouncer"
    (app / "policy.english").write_text(text, encoding="utf-8")
    lines = ["Use the policy chapter."]
    for state in ("free", "deep work"):
        for used in (2, 3):
            for number, (urgency, junk, vip) in enumerate((u, j, v) for u in (10, 29, 30, 60, 90) for j in (10, 39, 40, 49, 50, 75) for v in ("yes", "no")):
                lines += [f"Decide route for D{state[0]}{used} with {urgency}% against {junk}% by {vip} and let r{state[0]}{used}n{number} be the result.",
                          f'Say "{state} {used} {urgency} {junk} {vip}: {{r{state[0]}{used}n{number}}}".']
            lines.insert(1, f"There is a desk called D{state[0]}{used} whose state is {state} and whose interruptions used is {used}.")
    out = []
    compile_source("\n".join(lines) + "\n", folder=app).run(out=out.append)
    return dict(line.split(": ") for line in "\n".join(out).splitlines() if ": " in line)


def ending(folder, reserve):
    """How the battle ends when both fighters are knocked out."""
    foe = "Challenge brock." if reserve else 'Confront "Pidgey" at 3.'
    source = f'''Use the foundation chapter.
Use the battle chapter.
Let the gap be " / ".
Enlist "Bulbasaur".
{foe}
Set item 1 of Combat's ally's pp to 0.
Set item 2 of Combat's ally's pp to 0.
Set Combat's foe's health to 1.
Set Combat's ally's health to 1.
Set Combat's foe's speed to 0.
Fight.
'''
    world = compile_source(source, folder=folder / "docs" / "red").run(out=lambda _: None)
    return world.named["combat"].fields["outcome"]


def bouncer_tail(folder, text):
    app = folder / "apps" / "bouncer"
    (app / "bouncer.english").write_text(text, encoding="utf-8")
    out = []
    compile_file(app / "bouncer.english").run(out=out.append)
    return "\n".join(out)


DESK_ROWS = ["Hall|120|Tap drips", "Hall|200|Tap drips", "Hall|200.01|Tap drips", "Hall|249.99|Tap drips",
             "Hall|250|Tap drips", "Hall|250.01|Tap drips"]


def edit_result(task, form, edited):
    """Whether the change did what was asked, and whether it left everything else alone."""
    if re.search(r"\b(file|web|page|command|libraries|C function)\b", edited, re.I):
        return {"intended": False, "unaffected": False, "ran": False}
    lines = program_text(TASKS[task]["file"], form).splitlines()
    first, last = span(task, form)
    text = "\n".join([*lines[:first - 1], *edited.rstrip("\n").splitlines(), *lines[last:]]) + "\n"
    try:
        with pinned_folder() as folder:
            if task == "cutoff":
                rows = run_desk(folder, text, DESK_ROWS)
                before = run_desk(folder, "\n".join(lines) + "\n", DESK_ROWS)
                stopped = [index for index, row in enumerate(rows) if "Supervisor approval" in row]
                return {"ran": True, "intended": stopped == [5] and "over $250" in rows[5], "unaffected": rows[:2] == before[:2]}
            got, before = routes(folder, text), routes(folder, "\n".join(lines) + "\n")
            asked = {key for key in before if before[key] == "hold" and " 3 " in key and key.endswith(" no")
                     and int(key.split()[-3]) < 30 and int(key.split()[-2]) >= 40}
            return {"ran": True, "intended": bool(asked) and all(got[key] == "mute" for key in asked),
                    "unaffected": all(got[key] == before[key] for key in before if key not in asked)}
    except (EnglishError, KeyError, IndexError, OSError):
        return {"intended": False, "unaffected": False, "ran": False}


def check_fixtures():
    """Run each case with every form and compare what happens with the answer key."""
    for relative in PINNED:
        pinned(relative)
    with pinned_folder() as folder:
        for form in ("plain", "named"):
            rows = run_desk(folder, program_text(DESK, form), DESK_ROWS)
            assert ["Supervisor approval" in row for row in rows] == [False, False, True, True, True, True], rows
            got = routes(folder, program_text(POLICY, form))
            assert (got["deep work 3 90 10 yes"], got["deep work 2 90 10 yes"]) == ("hold", "deliver"), got
        assert routes(folder, program_text(POLICY, "plain")) == routes(folder, program_text(POLICY, "named"))
        row, = run_desk(folder, pinned(DESK), ["Hall|120|Tap drips"], sure=0.7, model=False)
        assert "unassigned" in row and "Second opinion unavailable; supervisor review" in row, row
        (folder / POLICY).write_text(pinned(POLICY), encoding="utf-8")
        whole = pinned(BOUNCER)
        assert "Verdicts stored: 5" in bouncer_tail(folder, whole)
        assert "Verdicts stored: 0" in bouncer_tail(folder, whole.replace("    Add outcome to results.\n", ""))
        assert (ending(folder, True), ending(folder, False)) == ("fainted", "win")
    for task, old, new in (("cutoff", "$200", "$250"), ("route", "50% and the urgency is less than 30% and the vip", "40% and the urgency is less than 30% and the vip")):
        for form in ("plain", "named"):
            right = "\n".join(line for _, line in shown(task, form)[0][1]).replace(old, new)
            assert all(edit_result(task, form, right).values()), (task, form)
    for (task, form), numbers in CITED.items():
        lines = dict(shown(task, "plain" if form == "view" else form)[0][1])
        assert all(number in lines for number in numbers), (task, form)
    return {"revision": REVISION, "cases": "passed", "forms": "the plain and named programs behave alike"}


# Scoring


def checked(record):
    allowed = {"study", "reader", "code", "cell", "background", "answers"}
    if not isinstance(record, dict) or set(record) - allowed or record.get("study") != STUDY:
        raise ValueError("This isn't an answer file of this study.")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", str(record.get("code", ""))) or record.get("cell") not in range(8):
        raise ValueError("The answer file needs its code and its cell.")
    if record.get("reader") != "person" and not re.fullmatch(r"model:[\w.-]+", str(record.get("reader"))):
        raise ValueError("The answer file must say whether a person or a model answered.")
    if set(record.get("background", {})) - {"role", "programming", "domain"}:
        raise ValueError("The background may hold only role, programming and domain.")
    return record


def score(record):
    """One row for each task that was answered."""
    rows = []
    for task, form in assignment(checked(record)["cell"]):
        answer = record.get("answers", {}).get(task)
        if not answer:
            continue
        got = {"prediction": answer.get("choices") == ANSWERS[task], "source": answer.get("line") in CITED[task, form]}
        if task in TRACED:
            needed, allowed = TRACED[task]
            got["trace"] = needed <= set(answer.get("trace") or ()) <= allowed
        if "edit" in TASKS[task]:
            result = edit_result(task, form, str(answer.get("edit") or ""))
            got["edit"], got["edit left the rest alone"] = result["intended"], result["unaffected"]
        rows.append({"task": task, "form": form, "right": got, "confidence": answer.get("confidence"),
                     "seconds": answer.get("seconds"), "unclear": str(answer.get("unclear") or "").strip()[:300]})
    return rows


def summary(rows, assigned):
    measures = sorted({name for row in rows for name in row["right"]})
    times = sorted(row["seconds"] for row in rows if isinstance(row["seconds"], (int, float)))
    return {
        "assigned": assigned, "answered": len(rows),
        "right": {name: f"{sum(row['right'].get(name, False) for row in rows)} of {sum(name in row['right'] for row in rows)}" for name in measures},
        "confident mistakes": sum((row["confidence"] or 0) >= 4 and not (row["right"]["prediction"] and row["right"]["source"]) for row in rows),
        "median seconds": times[len(times) // 2] if times else None,
    }


def report(records):
    """Totals for people and for each model, never mixed."""
    groups = {}
    for record in records:
        groups.setdefault(checked(record)["reader"], []).append(record)
    out = {"study": STUDY, "revision": REVISION}
    for reader, members in sorted(groups.items()):
        scored = [(record, score(record)) for record in members]
        pairs = [pair for record, _ in scored for pair in assignment(record["cell"])]
        rows = [row for _, rowset in scored for row in rowset]
        out[reader] = {
            "readers": len(members),
            "tasks": {task: {form: summary([row for row in rows if (row["task"], row["form"]) == (task, form)], pairs.count((task, form)))
                             for form in sorted({form for name, form in pairs if name == task})} for task in TASKS},
            "unclear": [f"{row['task']}: {row['unclear']}" for row in rows if row["unclear"]],
        }
        if reader == "person":
            roles = [record.get("background", {}).get("role", "not recorded") for record in members]
            out[reader]["roles"] = {role: roles.count(role) for role in sorted(set(roles))}
    return out


# Asking a model


def plain_text(view):
    view = re.sub(r"<(style|script).*?</\1>", "", view, flags=re.S)
    view = re.sub(r"</(p|li|h\d|summary|pre|div|section)>", "\n", view).replace("</span><code>", " <code>").replace("<small>", " (").replace("</small>", ")").replace("<br>", "\n")
    return re.sub(r"\n\s*\n+", "\n", html.unescape(re.sub(r"<[^>]+>", "", view)))


def question(task, form):
    spec = TASKS[task]
    if form == "view":
        source = plain_text(decision_view(task))
    else:
        source = "\n\n".join(f"[{title}]\n" + "\n".join(f"{number:4} {line}" for number, line in lines) for title, lines in shown(task, form))
    asks = [f'"{key}": the number of your choice. {text} ' + " ".join(f"({at}) {choice}" for at, choice in enumerate(choices))
            for key, (text, choices) in spec["questions"].items()]
    shape = '{"choices": {' + ", ".join(f'"{key}": 0' for key in spec["questions"]) + '}, "line": 0, "confidence": 1'
    tail = [f'"line": a line number. {spec["cite"]}', '"confidence": from 1 (a guess) to 5 (certain), about the answers above.']
    if "trace" in spec:
        shape += ', "lines_to_change": [0]'
        tail.append(f'"lines_to_change": a list of line numbers, and no others. {spec["trace"]}')
    if "edit" in spec:
        shape += ', "edit": {"12": "The new text."}'
        tail.append(f'"edit": {spec["edit"]} Give the number and the whole new text of each line you change.')
    tail.append('"unclear": the words that were hard to follow, or "".')
    return (f"You haven't used this language before. {spec['setting']}\n\n{source}\n\nAnswer with one JSON object and nothing else, shaped like "
            f"{shape}, \"unclear\": \"\"}}\n\n" + "\n".join(["Inside \"choices\":", *asks, *tail]))


def with_changes(task, form, changes):
    """The shown lines with a model's changes put in, each as far from the edge as the line it replaces."""
    changes = {number: re.sub(rf"^\s*{re.escape(number)}\s+", "", str(line)) for number, line in changes.items()} if isinstance(changes, dict) else {}
    return "\n".join(line[:len(line) - len(line.lstrip())] + changes[str(number)].strip() if str(number) in changes else line
                     for number, line in shown(task, form)[0][1])


def read_reply(text):
    """The JSON object in a reply, or nothing when it can't be read."""
    try:
        answer = json.loads(text[text.index("{"):text.rindex("}") + 1], strict=False)
    except ValueError:
        return {}
    choices = answer.get("choices")
    if not isinstance(choices, dict):
        return {}
    for name in ("line", "confidence", "lines_to_change", "edit", "unclear"):
        if name in choices:
            answer.setdefault(name, choices.pop(name))
    if "lines_to_change" in answer:
        answer["trace"] = answer.pop("lines_to_change")
    return answer


def ask_model(model, task, form, tries=4):
    """One fresh conversation, without tools or files. A reply that isn't JSON is asked for again."""
    for _ in range(tries):
        with tempfile.TemporaryDirectory() as empty:
            started = time.monotonic()
            reply = subprocess.run(
                ["claude", "-p", "--model", model, "--tools", "", "--strict-mcp-config", "--disable-slash-commands", "--setting-sources", "",
                 "--no-session-persistence", "--system-prompt", "You are a reader in a study of a programming language.", "--output-format", "json"],
                input=question(task, form), cwd=empty, capture_output=True, text=True, timeout=600)
        result = json.loads(reply.stdout)
        answer = read_reply(result.get("result", ""))
        if answer:
            break
    name = next((name for name in result.get("modelUsage", {}) if model in name), model)
    if not answer:
        return name, {}
    if "edit" in TASKS[task]:
        answer["edit"] = with_changes(task, form, answer.get("edit"))
    return name, {**answer, "seconds": round(time.monotonic() - started)}


def ask(model, out, cells, jobs=6):
    out.mkdir(parents=True, exist_ok=True)
    wanted = [(cell, task, form) for cell in range(cells) for task, form in assignment(cell % 8)]
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        replies = list(pool.map(lambda want: ask_model(model, *want[1:]), wanted))
    for cell in range(cells):
        mine = [(task, name, answer) for (at, task, _), (name, answer) in zip(wanted, replies) if at == cell]
        record = {"study": STUDY, "reader": f"model:{mine[0][1]}", "code": f"{model}-{cell}", "cell": cell % 8,
                  "background": {}, "answers": {task: answer for task, _, answer in mine}}
        (out / f"{model}-{cell}.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Prepare, check and score the EnglishScript reader study.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("page")
    commands.add_parser("check-fixtures")
    asking = commands.add_parser("ask")
    asking.add_argument("--model", required=True)
    asking.add_argument("--out", required=True, type=Path)
    asking.add_argument("--cells", type=int, default=8)
    reporting = commands.add_parser("report")
    reporting.add_argument("folder", type=Path)
    args = parser.parse_args(argv)
    if args.command == "page":
        target = ROOT / "docs" / "study" / "index.html"
        target.parent.mkdir(exist_ok=True)
        target.write_text(page(), encoding="utf-8")
        print(f"Wrote {target}")
    elif args.command == "check-fixtures":
        print(json.dumps(check_fixtures(), indent=1))
    elif args.command == "ask":
        ask(args.model, args.out, args.cells)
    else:
        print(json.dumps(report(json.loads(path.read_text(encoding="utf-8")) for path in sorted(args.folder.glob("*.json"))), indent=1))


if __name__ == "__main__":
    main()
