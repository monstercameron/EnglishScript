from __future__ import annotations

import json
import os
import sys

from .lexer import EnglishError
from ._settle import CHECK_LIMIT

REPORTS = {
    "--missing-guarantees": "missing_guarantees",
    "--unprotected-state": "unprotected_state",
    "--suggest-invariants": "suggest_invariants",
    "--semantic-coverage": "semantic_coverage",
    "--prove-changes-only": "prove_changes_only",
}


def wanted(argv):
    return next((arg.partition("=")[0] for arg in argv if arg.partition("=")[0] in REPORTS), None)


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _folder(path):
    return os.path.dirname(path) or "."


def build(option, path, *, older=None, limit=CHECK_LIMIT):
    source = _read(path)
    where = {"folder": _folder(path), "name": path}
    if option == "--semantic-coverage":
        from ._coverage import semantic_coverage
        return semantic_coverage(source, **where)
    if option == "--prove-changes-only":
        from ._reprove import prove_changes_only
        return prove_changes_only(_read(older), source, old_folder=_folder(older), new_folder=_folder(path),
                                  old_name=older, new_name=path)
    from . import _gaps
    return getattr(_gaps, REPORTS[option])(source, limit=limit, **where)


def _verdict(answer):
    if answer.get("settles_with_those"):
        return "compiles and settles it once the lines below are changed too"
    if not answer.get("checked"):
        return "not tried"
    if not answer.get("compiles"):
        return "refused by the compiler"
    return "compiles and settles it" if answer.get("settles") else "compiles but does not settle it"


def _missing(report):
    out = [f'{report["file"]}: {len(report["questions"])} thing(s) not said, '
           f'about {report["verbs_looked_at"]} verb(s) that change something.']
    for item in report["questions"]:
        out += ["", f'{item["file"]}:{item["line"]}: {item["question"]}']
        for answer in item["answers"]:
            out.append(f'  {answer["means"]} ({_verdict(answer)})')
            out += [f'    {add["sentence"]}    [{add["where"]}]' for add in answer["add"]]
            if "proof" in answer:
                out.append(f'    proof of the rule: {answer["proof"]}')
            for add in answer.get("to_prove_it_also_add", ()):
                out.append(f'    To have it proved, also add: {add["sentence"]}    [{add["where"]}]')
            also = answer.get("also_needed")
            if also:
                out += [f"    Also add: {sentence}" for sentence in also["add_first"]]
                out.append(f'    Put these calls inside "{also["put_inside"]}": {" ".join(also["these_calls"])}')
            if answer.get("note") and not also:
                out.append(f'    {answer["note"]}')
    if report["said_but_not_proved"]:
        out += ["", "Said, but not proved:"]
        out += [f'  {e["file"]}:{e["line"]}: {e["claim"]} ({e["status"]}; {e["evidence"]})'
                for e in report["said_but_not_proved"]]
    return out


def _unprotected(report):
    out = [f'{report["file"]}: {len(report["unprotected"])} of {report["changeable"]} piece(s) of changeable '
           "state have no rule."]
    for entry in report["unprotected"]:
        out += ["", f'{entry["state"].capitalize()} is changed by: {", ".join(entry["changed_by"])}.']
        if entry["open_to_anyone"]:
            out.append(f'  Anyone may: {", ".join(entry["open_to_anyone"])}.')
        add = entry["add"]
        if add:
            proof = add.get("proof", "not tried")
            out.append(f'  Could protect it: {add["sentence"]} ({add["where"]}, line {add["line"]} of {add["file"]}; '
                       f'proof: {proof})')
            if add.get("note"):
                out.append(f'    {add["note"]}')
        else:
            out.append(f'  {entry["note"]}')
    return out


def _invariants(report):
    out = [f'{report["file"]}: {len(report["proved"])} suggested rule(s) proved, '
           f'{len(report["not_proved"])} not proved, {len(report["not_tried"])} not tried.']
    if report["proved"]:
        out += ["", "Proved. Each holds if added by itself where shown:"]
        out += [f'  {e["sentence"]}    [{e["where"]}, line {e["line"]} of {e["file"]}]' for e in report["proved"]]
    if report["not_proved"]:
        out += ["", "Not proved. These are not claims about the program:"]
        for entry in report["not_proved"]:
            out += [f'  {entry["sentence"]}', f'    {entry["reason"]}']
    from ._loop_suggestions import written
    return out + written(report["loops"])


def _coverage(report):
    totals = report["totals"]
    out = [f'{report["file"]}',
           f'Actions that change state: {totals["actions_that_change_state"]} of {totals["actions"]}. '
           f'With a proved promise: {totals["changing_actions_with_a_proved_promise"]}. '
           f'With nothing said: {totals["changing_actions_with_nothing_said"]}.',
           f'Pieces of changeable state: {totals["changeable_state"]}. '
           f'With a proved rule: {totals["state_with_a_proved_rule"]}. '
           f'With only unproved rules: {totals["state_with_only_unproved_rules"]}. '
           f'With no rule: {totals["state_with_no_rule"]}.']
    for action in report["actions"]:
        out += ["", f'{action["file"]}:{action["line"]}: {action["name"]} ({action["sort"]})']
        if action["changes"]:
            out.append(f'  changes: {", ".join(action["changes"])}')
        out += [f'  [{g["evidence"]}] {g["sentence"]}' for g in action["guarantees"]]
        if not action["guarantees"]:
            out.append("  nothing is said about it")
        if action["not_fully_followed"]:
            out.append("  part of it can't be followed, so the list of what it changes may be incomplete")
    if report["state"]:
        out += ["", "State:"]
        for entry in report["state"]:
            out.append(f'  {entry["state"]} (changed by {", ".join(entry["changed_by"])})')
            out += [f'    [{r["status"]}] {r["rule"]}' for r in entry["rules"]] or ["    no rule"]
    out += ["", report["note"]]
    return out


def _reproved(report):
    totals = report["totals"]
    out = [f'{report["old"]} -> {report["new"]}',
           f'{totals["proved_again"]} guarantee(s) proved again, {totals["taken_from_an_earlier_proof"]} taken from '
           f'an earlier proof. {totals["affected_by_change"]} affected by the change; {totals["got_worse"]} got worse.']
    out += [f'Changed: {b["file"]}:{b["line"]}: {b["sentence"]}' for b in report["changed_blocks"]]
    out += [f'Removed or earlier form: {b["file"]}:{b["line"]}: {b["sentence"]}'
            for b in report["removed_or_earlier_blocks"]]
    for entry in report["guarantees"]:
        before = entry["before"] or "not there"
        out += ["", f'{entry["file"]}:{entry["line"]}: {entry["claim"]}',
                f'  before: {before}; now: {entry["now"]}', f'  {entry["how"]}: {entry["why"]}']
        if entry.get("detail"):
            out.append(f'  {entry["detail"]}')
    if report["no_longer_stated"]:
        out += ["", "No longer stated:"]
        out += [f'  {e["claim"]} (was: {e["was"]})' for e in report["no_longer_stated"]]
    return out


_RENDER = {"--missing-guarantees": _missing, "--unprotected-state": _unprotected,
           "--suggest-invariants": _invariants, "--semantic-coverage": _coverage,
           "--prove-changes-only": _reproved}


def render(option, report):
    return "\n".join(_RENDER[option](report))


def main(option, argv):
    import argparse
    parser = argparse.ArgumentParser(prog=f"python -m englishscript FILE {option}")
    parser.add_argument("file")
    if option == "--prove-changes-only":
        parser.add_argument(option, metavar="OLD", required=True, dest="older",
                            help="the earlier version of FILE")
    else:
        parser.add_argument(option, action="store_true", required=True)
    parser.add_argument("--json", action="store_true")
    if option in ("--missing-guarantees", "--unprotected-state", "--suggest-invariants"):
        parser.add_argument("--limit", type=int, default=CHECK_LIMIT, metavar="N",
                            help="how many suggested sentences to compile (default: %(default)s)")
    args = parser.parse_args(argv)
    path = args.file
    try:
        report = build(option, path, older=getattr(args, "older", None), limit=getattr(args, "limit", CHECK_LIMIT))
    except (OSError, UnicodeError) as error:
        print(f"I couldn't open {getattr(error, 'filename', None) or path}: "
              f"{getattr(error, 'strerror', None) or error}.", file=sys.stderr)
        return 1
    except EnglishError as error:
        print("\n" + error.render(path), file=sys.stderr)
        return 1
    except RecursionError:
        print("This program nests more deeply than I can follow.", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str) if args.json else render(option, report))
    if option == "--prove-changes-only":
        return int(any(e["now"] == "fails" for e in report["guarantees"]) or report["totals"]["got_worse"] > 0)
    return 0
