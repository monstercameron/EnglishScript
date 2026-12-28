"""compare-runs OLD.json NEW.json: the first thing two recorded runs did differently, and the sentence it came from.

Everything here was observed in one run of each version. It proves nothing about other inputs.
"""
from __future__ import annotations

import argparse
from collections import Counter
from difflib import SequenceMatcher
import json
import sys

from ._run_record import WITHHELD, read_run
from .compiler import join_words
from .lexer import EnglishError

EXITS = {"no difference seen": 0, "different": 1, "incomplete": 3}
SIDES = ("old", "new")
OUTSIDE = ("said", "asked")
SHOWN_CASES = 6


def _key(event):
    if event["what"] == "change":
        return "change", event["kind"], event["subject"], event["after"]
    return event["what"], event["text"]


def _about(event):
    """What two unlike events must share to be two versions of one thing."""
    if event["what"] == "change":
        return "change", event["kind"], event["subject"], event["put_back"]
    return event["what"], event["at"] and event["at"]["sentence"]


def _same_attempt(one, other):
    """Whether a problem in one run and something done in the other come from the same sentence."""
    if (one["what"] == "failed") == (other["what"] == "failed"):
        return False
    failed, done = (one, other) if one["what"] == "failed" else (other, one)
    return failed["at"] is not None and failed["at"]["sentence"] != WITHHELD and failed["at"]["sentence"] in [
        each["sentence"] for each in done["calls"]]


def _aligned(old, new):
    """Runs of events as (same, old start, old stop, new start, new stop)."""
    left, right = [_key(event) for event in old], [_key(event) for event in new]
    start = 0
    while start < min(len(left), len(right)) and left[start] == right[start]:
        start += 1
    end = 0
    while end < min(len(left), len(right)) - start and left[-1 - end] == right[-1 - end]:
        end += 1
    if start:
        yield True, 0, start, 0, start
    middle = SequenceMatcher(None, left[start:len(left) - end], right[start:len(right) - end], autojunk=False)
    for how, a, b, c, d in middle.get_opcodes():
        yield how == "equal", a + start, b + start, c + start, d + start
    if end:
        yield True, len(left) - end, len(left), len(right) - end, len(right)


def _differences(old, new):
    """[how they differ, the old event or None, the new event or None], in the order they happened."""
    found, seen_old, seen_new = [], 0, 0
    for same, a, b, c, d in _aligned(old, new):
        seen_old, seen_new = b, d
        if same:
            continue
        yours = list(new[c:d])
        for event in old[a:b]:
            value = next((each for each in yours if _about(each) == _about(event)), None)
            other = value or next((each for each in yours if _same_attempt(event, each)), None)
            if other is not None:
                yours.remove(other)
            found.append(["another value" if value else "another outcome" if other else "only in the old run", event, other])
        found += [["only in the new run", None, event] for event in yours]
    lost, gained = {}, {}
    for row in found:
        if row[0] == "only in the old run":
            lost.setdefault(_key(row[1]), []).append(row)
        elif row[0] == "only in the new run":
            gained.setdefault(_key(row[2]), []).append(row)
    for key in lost.keys() & gained.keys():
        for first, second in zip(lost[key], gained[key]):
            first[:] = ["in another order", first[1], second[2]]
            second[:] = [None, None, None]
    return [row for row in found if row[0]]


def _in_step(run, other):
    """The events of `run`, without those after the point where `other` stopped being recorded."""
    if other["complete"]:
        return run["events"]
    whole = list(_aligned(other["events"], run["events"]))
    last = max((d for same, _, _, _, d in whole if same), default=0)
    left = len(other["events"]) - max((b for same, _, b, _, _ in whole if same), default=0)
    return run["events"][:last + left]


def compare(old, new):
    runs = {"old": old, "new": new}
    reasons = [f"The {side} run is cut short: {run.get('why_incomplete') or 'it was not recorded to its end'}"
               for side, run in runs.items() if not run["complete"]]
    if old["seed"] != new["seed"]:
        reasons.append(f"The runs had different seeds for chance: {old['seed']} and {new['seed']}.")
    if old.get("answers") != new.get("answers"):
        reasons.append("The runs were given different recorded answers.")
    events = {"old": _in_step(old, new), "new": _in_step(new, old)}
    finals = {side: {(each["kind"], each["subject"]): each["value"] for each in run["final"]} for side, run in runs.items()}
    whole = old["complete"] and new["complete"]
    at_end = [{"kind": kind, "subject": subject, "old": finals["old"].get((kind, subject)),
               "new": finals["new"].get((kind, subject))}
              for kind, subject in sorted(finals["old"].keys() | finals["new"].keys())
              if finals["old"].get((kind, subject)) != finals["new"].get((kind, subject))] if whole else []
    counts = {side: Counter(map(_key, some)) for side, some in events.items()}
    ran = {side: {(each.get("file"), each["sentence"]) for each in run["ran"]} for side, run in runs.items()}
    groups = {}
    for how, before, after in _differences(events["old"], events["new"]):
        event = after or before
        group = how, event["what"], _said_at(event), event["reaction"] and event["reaction"]["sentence"]
        row = {"difference": how, "old": before, "new": after, "lasts": _lasts(event, finals, whole),
               "alike": _alike(how, event, counts), "reached": _reached(event, "new" if after else "old", ran)}
        groups.setdefault(group, []).append(row)
    made = [{"difference": rows[0]["difference"], "count": len(rows), "first": rows[0],
             "lasts": sorted({row["lasts"] for row in rows}),
             "cases": [{side: row[side] and row[side]["event"] for side in SIDES} for row in rows]}
            for rows in groups.values()]
    hidden = {side: run["withheld"] + sum(WITHHELD in (event.get("before"), event.get("after")) for event in run["events"]
                                          if event["what"] == "change") for side, run in runs.items()}
    return {
        "kind": "englishscript.run-comparison", "format": 1, "evidence": "observed",
        "verdict": "incomplete" if reasons else "different" if made or at_end else "no difference seen",
        "why_incomplete": reasons,
        "observed": {side: {"program": run["program"], "pin": run["pin"], "seed": run["seed"], "ended": run["ended"],
                            "sentences": run["sentences"], "events": len(run["events"]), "compared": len(events[side]),
                            "not_shown": hidden[side]} for side, run in runs.items()},
        "answers_given": old.get("answers") is not None,
        "groups": made, "at_the_end": at_end if whole else None,
    }


def _said_at(event):
    return event["at"] and (event["at"].get("file"), event["at"]["sentence"])


def _lasts(event, finals, whole):
    if event["what"] in OUTSIDE:
        return "can't be taken back"
    if event["what"] != "change":
        return "a problem"
    if not whole:
        return "unknown"
    subject = event["kind"], event["subject"]
    return "lasts to the end" if finals["old"].get(subject) != finals["new"].get(subject) else "gone before the end"


def _alike(how, event, counts):
    """How many events of the other run say the same, when it can't be told which one is extra."""
    if not how.startswith("only"):
        return 0
    return min(counts["old"][_key(event)], counts["new"][_key(event)])


def _reached(event, side, ran):
    """Whether the other run carried out the same sentence, by its words."""
    if event["at"] is None or event["at"]["sentence"] == WITHHELD:
        return None
    other = ran["old" if side == "new" else "new"]
    return (event["at"].get("file"), event["at"]["sentence"]) in other


def _did(event):
    if event["what"] == "change":
        subject, before, after = event["subject"], event["before"], event["after"]
        if after == "exists" or before == "exists" and after is None:
            told = f"{'made' if after else 'removed'} {subject}"
        elif " is " in subject and after in ("yes", None):
            told = f"{'made it so that' if after else 'ended that'} {subject}"
        else:
            told = f"set {subject} to {'nothing' if after is None else after}"
        return f"{told}, putting it back" if event["put_back"] else told
    return {"said": "said ", "asked": "asked the model ", "failed": "met the problem ",
            "stopped": "stopped with the problem "}[event["what"]] + f'"{event["text"]}"'


def _place(run, place):
    return f"{place.get('file') or run['program']}, line {place['line']}: {place['sentence']}"


def _story(report, row):
    lines = []
    for side in SIDES:
        event = row[side]
        if event is None:
            lines.append(f"  The {side} run didn't.")
            continue
        run = report["observed"][side]
        lines.append(f"  The {side} run {_did(event)}.")
        lines.append(f"    {_place(run, event['at'])}" if event["at"] else "    The recording doesn't show the sentence.")
        if event["reaction"]:
            lines.append(f"    in a reaction, because {event['reaction']['cause']}: {_place(run, event['reaction'])}")
            if event["set_off_by"]:
                lines.append(f"    set off by {_place(run, event['set_off_by'])}")
        for place in event["calls"]:
            lines.append(f"    inside {_place(run, place)}")
    if row["old"] is None:
        lines = [*lines[1:], lines[0]]
    if row["difference"] == "in another order":
        lines.append("  Both runs did this, in another order.")
    other = "old" if row["new"] else "new"
    if row["reached"] is False and row["difference"].startswith("only"):
        lines.append(f"  The {other} run never carried out that sentence.")
    if row["alike"]:
        lines.append(f"  {row['alike']} alike {'event is' if row['alike'] == 1 else 'events are'} in both runs, so which "
                     "one is extra can't be told.")
    ending = {"can't be taken back": "It can't be taken back.", "gone before the end": "It makes no difference at the end.",
              "lasts to the end": "It still differs at the end."}.get(row["lasts"])
    return [*lines, *([f"  {ending}"] if ending else [])]


def format_comparison(report, explain=False):
    runs = report["observed"]
    given = "the same recorded answers" if report["answers_given"] else "no recorded answers"
    out = [{"different": "The runs differ.", "incomplete": "These runs can't be fully compared.",
            "no difference seen": "No difference was seen in these runs."}[report["verdict"]],
           "Observed in one run of each version, not proved: "
           + join_words([f"{runs[side]['sentences']:,} sentences and {runs[side]['events']:,} events in the {side} run"
                         for side in SIDES]) + ".",
           *report["why_incomplete"]]
    if not report["why_incomplete"]:
        out.append(f"Both had seed {runs['old']['seed']} and {given}. Other inputs weren't tried.")
    private = max(runs[side]["not_shown"] for side in SIDES)
    if private:
        out.append(f"{private} private {'value isn' if private == 1 else 'values aren'}'t shown, and a difference in one can't be seen here.")
    groups = report["groups"]
    if groups:
        out += ["", "The first difference:", *_story(report, groups[0]["first"])]
    if len(groups) > 1 or groups and groups[0]["count"] > 1:
        total = sum(group["count"] for group in groups)
        out += ["", f"All {total} differences, by the sentence they came from:"]
        for group in groups:
            row = group["first"]
            event = row["new"] or row["old"]
            times = "once" if group["count"] == 1 else f"{group['count']} times"
            out.append(f"  {group['difference']}, {times}: {_did(event)}")
            out.append(f"    {join_words(group['lasts'])}; {_cases(group['cases'])}")
            if explain and group is not groups[0]:
                out += [f"  {line}" for line in _story(report, row)]
    if report["at_the_end"]:
        out += ["", "At the end:"]
        out += [f"  {row['subject']}: {_end(row['old'])} in the old run, {_end(row['new'])} in the new run"
                for row in report["at_the_end"]]
    elif report["at_the_end"] is not None and groups:
        out += ["", "At the end, everything shown is the same in both runs."]
    return "\n".join(out)


def _end(value):
    return "not there" if value is None else value


def _cases(cases):
    told = []
    for side in SIDES:
        numbers = [str(case[side]) for case in cases if case[side] is not None]
        if numbers:
            more = len(numbers) - SHOWN_CASES
            shown = [*numbers[:SHOWN_CASES], f"{more} more"] if more > 0 else numbers
            told.append(f"{side} event{'s' if len(numbers) > 1 else ''} {join_words(shown)}")
    return ", ".join(told)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m englishscript compare-runs",
                                     description="Find the first thing two recorded runs did differently.")
    parser.add_argument("old", metavar="OLD.json")
    parser.add_argument("new", metavar="NEW.json")
    parser.add_argument("--explain", action="store_true", help="tell where every kind of difference came from")
    parser.add_argument("--json", action="store_true", help="write the report as JSON")
    args = parser.parse_args(argv)
    try:
        report = compare(read_run(args.old), read_run(args.new))
    except EnglishError as error:
        print(" ".join(part for part in (error.message, error.hint) if part), file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else format_comparison(report, args.explain))
    return EXITS[report["verdict"]]
