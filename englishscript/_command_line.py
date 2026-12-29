"""What every part of the command line shares: its commands, its rules for options, places and exit codes, and its help."""
import argparse
import json
import re
import sys
import textwrap
from importlib import import_module
from pathlib import Path

from .lexer import EnglishError

DONE = 0
NO = 1
MISUSED = 2
UNSETTLED = 3
WAITING = 4

COMMANDS = {
    "new": ("_starter", "main"),
    "help": ("_task_help", "main"),
    "doctor": ("_doctor", "main"),
    "targets": ("_targets", "main"),
    "debug": ("_debug", "main"),
    "reduce": ("_reduce", "main"),
    "try-verb": ("_try_verb", "main"),
    "check-tests": ("_check_tests", "main"),
    "review": ("_review", "main"),
    "check-merge": ("_merge_check", "main"),
    "check-upgrade": ("_upgrade_cli", "main"),
    "record-run": ("_run_record", "main"),
    "compare-runs": ("_compare_runs", "main"),
    "causes": ("_cause_cli", "main"),
    "improve": ("_evolution", "improvement_cli"),
    "discover": ("_discover", "main"),
    "extract": ("extract", "main"),
    "migrate": ("_migrate_cli", "main"),
    "native": ("native.cli", "main"),
    "rename": ("rename", "command"),
    "language-server": ("server", "command"),
}

GOES_WITH = {
    "--partial": ("--check",),
    "--new-name": ("--repair-name",),
    "--group-causes": ("--lint",),
    "--case": ("--test",),
    "--watch": ("--prove",),
    "--explain-proof": ("--prove",),
    "--explain-cache": ("--prove",),
    "--proof-profile": ("--prove",),
    "--proof-work-limit": ("--proof-profile",),
    "--write-cases": ("--prove",),
    "--as-examples": ("--recheck-cases",),
    "--change": ("--diff",),
    "--maintaining": ("--change",),
    "--accept": ("--change",),
    "--direction": ("--context",),
    "--depth": ("--context",),
    "--since": ("--context",),
    "--strict-guarantees": ("--prove", "--certificate"),
}

_ANALYSES = ("--diff", "--questions", "--why", "--what-if-removed", "--eval", "--challenge", "--concept-package")

NOT_WITH = {
    "--test": ("--check", "--prove", "--certificate", "--lint", "--explain", "--describe", "--decision", "--outline",
               "--emit-lean", *_ANALYSES),
    "--prove": ("--lint", *_ANALYSES),
    "--certificate": ("--lint", *_ANALYSES),
}

ALONE = {
    "--continue-at": (),
    "--read-at": (),
    "--scope-at": (),
    "--repair-name": ("--new-name",),
    "--apply-plan": (),
    "--context": ("--direction", "--depth", "--since"),
    "--recheck-cases": ("--as-examples",),
    "--check-revisions": ("--seed",),
    "--compare-revisions": ("--seed",),
}

WITH_JSON = ("--lint", "--partial", "--test", "--explain-proof", "--proof-profile", "--continue-at", "--read-at",
             "--scope-at", "--repair-name", "--recheck-cases", "--check-revisions", "--compare-revisions", "--diff",
             "--connect", "--simplify", "--questions", "--why", "--what-if-removed", "--eval", "--challenge", "--outline",
             "--describe", "--certificate", "--context", "--check", "--prove")

RUN_FLAGS = ("--model", "--web", "--web-key", "--seed", "--trace", "--show-private", "--write-referrals",
             "--revision-ledger", "--strict-a11y")

IN_PROJECTS = {
    "check": ("--partial", "--strict-a11y", "--json"),
    "test": ("--case", "--seed", "--json", "--show-private"),
    "prove": ("--explain-proof", "--write-case", "--write-cases", "--watch", "--proof-cache", "--no-proof-cache",
              "--explain-cache", "--proof-profile", "--proof-work-limit", "--prover", "--strict-guarantees",
              "--allow-assumptions", "--json"),
    "outline": ("--json",),
    "lint": ("--group-causes",),
    "describe": ("--ask", "--json"),
}

A_PLACE = "A place is LINE or LINE:COLUMN, both counted from 1"


def place(text):
    """The (line, column or None) that LINE[:COLUMN] names, or None."""
    found = re.fullmatch(r"([1-9]\d*)(?::([1-9]\d*))?", text or "")
    return None if found is None else (int(found[1]), int(found[2]) if found[2] else None)


def line_of(text):
    """An argparse type: the line of LINE[:COLUMN]."""
    found = place(text)
    return found[0] if found is not None else int(text)


def recorded_answers(text):
    """An argparse type: the file of --model replay:FILE, for a command that asks no live model."""
    if not text.startswith("replay:") or text == "replay:":
        raise argparse.ArgumentTypeError("only recorded answers can be used here: write replay:FILE")
    return text.partition(":")[2]


def cannot_open(path, error):
    detail = getattr(error, "strerror", None) or ("it is not UTF-8 text" if isinstance(error, UnicodeError) else str(error))
    return f"I couldn't open {path}: {detail}."


def cannot_write(path, error):
    return f"I couldn't write {path}: {getattr(error, 'strerror', None) or error}."


def source_at(path, where):
    """The text of a program and the (line, column) asked about, or an exit code once the reason has been told."""
    asked = place(where)
    if not path or asked is None:
        print(f"{A_PLACE}, not {where}." if path else "This needs a program file.", file=sys.stderr)
        return MISUSED
    try:
        return Path(path).read_text(encoding="utf-8-sig"), asked
    except (OSError, UnicodeError) as error:
        print(cannot_open(path, error), file=sys.stderr)
        return NO


def report_on_files(paths, check, told, exits, as_json):
    """Read files by their part in a comparison, check them together, and print what was found. The exit code."""
    sources = {}
    for origin, path in paths.items():
        try:
            sources[origin] = Path(path).read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            print(cannot_open(path, error), file=sys.stderr)
            return NO
    try:
        report = check(sources)
    except EnglishError as error:
        path = paths.get(getattr(error, "origin", "new"), "the combined version")
        if as_json:
            print(json.dumps({"verdict": "not checked", "file": path, "problem": error.message, "hint": error.hint,
                              "line": error.line.number if error.line is not None else None,
                              "problems": [error.as_dict()]},
                             ensure_ascii=False, indent=2))
        else:
            print("\n" + error.render(path), file=sys.stderr)
        return NO
    print(json.dumps(report, ensure_ascii=False, indent=2) if as_json else told(report))
    return exits[report["verdict"]]


def _one_of(options):
    return options[0] if len(options) == 1 else ", ".join(options[:-1]) + f" or {options[-1]}"


def given(parser, args):
    return {action.option_strings[0] for action in parser._actions
            if action.option_strings and getattr(args, action.dest, action.default) != action.default}


def refusal(parser, args):
    """Why these options can't be used together, or None."""
    used = given(parser, args)
    if "--ask" in used and "--describe" not in used:
        if not args.ask.strip().casefold().startswith("why "):
            return '--ask goes with --describe, or asks about a run with a question that starts "Why"'
        others = sorted(used - {"--ask", "--json", "--seed", "--show-private", "--model"})
        if others:
            return f"--ask doesn't go with {', '.join(others)}"
        if not args.file:
            return "--ask needs a program file"
        return None
    for option, hosts in GOES_WITH.items():
        if option in used and not used & set(hosts):
            return f"{option} goes with {_one_of(hosts)}"
    for option, others in NOT_WITH.items():
        if option in used and used & set(others):
            return f"{option} doesn't go with {', '.join(sorted(used & set(others)))}"
    for option, own in ALONE.items():
        if option in used:
            others = sorted(used - {option, "--json", *own})
            if others:
                return f"{option} doesn't go with {', '.join(others)}"
            if not args.file:
                return f"{option} needs a program file"
    plain_run = args.file and not used - {"--json", *RUN_FLAGS}
    if "--json" in used and not used & set(WITH_JSON) and not plain_run:
        return f"--json goes with {_one_of(WITH_JSON)}, or with running a program"
    if "--json" in used and "--format" in used and args.format != "json":
        return f"--json doesn't go with --format {args.format}"
    return None


def share_flags(command, parser, whole):
    """Give a project command the flags that its question takes for one file."""
    for action in whole._actions:
        if action.option_strings and action.option_strings[0] in IN_PROJECTS.get(command, ()):
            parser._add_action(action)


def shared_flags(command, args, whole):
    """The flags of `share_flags` as they were given, to be handed to the file's own command."""
    passed = []
    for action in whole._actions:
        flag = action.option_strings[0] if action.option_strings else None
        value = getattr(args, action.dest, action.default)
        if flag not in IN_PROJECTS.get(command, ()) or value == action.default:
            continue
        if action.nargs == 0 or value == action.const:
            passed.append(flag)
        else:
            passed += [part for one in (value if isinstance(value, list) else [value]) for part in (flag, str(one))]
    return passed


def run(name, argv):
    module, function = COMMANDS[name]
    return getattr(import_module(f".{module}", __package__), function)(argv)


HELP = (
    ("Start", (
        ("new FOLDER", "make a small project that runs"),
        ("help TASK", "find an example or a command by saying what you want to do"),
        ("doctor [PATH]", "say which compiler, project and chapters are in use"),
    )),
    ("Run", (
        ("FILE", "run a program; what follows -- is given to it"),
        ("FILE --model SPEC", "say who answers its questions to a model"),
        ("FILE --web [HOST ...]", "open the web to it"),
        ("FILE --revision-ledger PATH", "keep its verb changes; unkeyed unless ENGLISHSCRIPT_REVISION_LEDGER_KEY is set"),
        ("debug FILE", "record a run and step through it"),
    )),
    ("Check", (
        ("FILE --check", "compile only"),
        ("FILE --lint", "list every problem"),
        ("FILE --test", "check the examples"),
        ("discover FILE", "find calculations that fit a value's examples, and ask where they differ"),
        ("FILE --prove", "check every promise and rule for all cases"),
        ("FILE --challenge", "look for calls that break a promise"),
        ("check-tests FILE", "find mistakes that the promises and examples would miss"),
        ("try-verb FILE", "try one verb on inputs you give"),
        ("reduce FILE", "make a small program that still fails the same way"),
        ("extract FILE LINES", "move calculations into a verb, if they are proved the same"),
        ("rename FILE OLD NEW", "rename a word wherever it is used, or say why not"),
        ("language-server", "serve an editor: marks, hover, completion and rename"),
    )),
    ("Understand", (
        ("FILE --explain", "show how each sentence was read"),
        ("FILE --describe", "say what the program can do"),
        ("FILE --questions", "list what it leaves open"),
        ("review FILE", "decide what it leaves open, one choice at a time"),
        ("FILE --why PLACE", "say why a line is there"),
        ("FILE --read-at PLACE", "show how one sentence was read, or why not"),
        ("FILE --scope-at PLACE", "list what can be named there"),
        ("FILE --continue-at PLACE", "list what can be written there"),
    )),
    ("Compare", (
        ("--diff OLD NEW", "compare the behavior of two versions"),
        ("check-merge BASE LEFT RIGHT", "check that two changes still work together"),
        ("record-run FILE RUN", "keep what one run did, for compare-runs OLD NEW"),
    )),
    ("Build", (
        ("native FILE -o PROGRAM", "build an executable"),
        ("FILE --build-web DIR", "build a web app"),
        ("targets [PATH]", "say what a program can be built for"),
    )),
)

IN_FULL = (
    ("Run", "--model --web --web-key --seed --trace --show-private --write-referrals --revision-ledger --serve --strict-a11y"),
    ("Check", "--check --partial --lint --group-causes --style --test --case --report-perf --pin"),
    ("Prove", "--prove --explain-proof --write-case --write-cases --recheck-cases --as-examples --watch --proof-cache "
              "--no-proof-cache --explain-cache --proof-profile --proof-work-limit --prover --emit-lean --certificate "
              "--strict-guarantees --allow-assumptions"),
    ("Challenge", "--challenge --runs --max-depth --red-team --replay-case --check-revisions --compare-revisions"),
    ("Understand", "--explain --outline --context --direction --depth --since --describe --actor --ask --format "
                   "--decision --questions --critic --why --what-if-removed"),
    ("Write and repair", "--read-at --scope-at --continue-at --repair-name --new-name --apply-plan --simplify --synthesize "
                         "--target --candidate --write"),
    ("Compare", "--diff --baseline-pin --samples --change --maintaining --accept --connect --adapter --choice --choices"),
    ("Concepts", "--eval --replace-model --eval-results --concept-package --public-synthetic"),
    ("Build", "--build-app --build-web --build-static --build-hybrid --build-places --interactive-routes --pyodide --ai-proxy"),
    ("Spanish and controlled English", "--language --translate-to --glossary"),
    ("Everywhere", "--json --version --help"),
)

APART = (
    ("--missing-guarantees", "ask what has not been said about each verb that changes something; --limit N"),
    ("--unprotected-state", "list what changes and has no rule; --limit N"),
    ("--suggest-invariants", "suggest rules and \"Each time round\" sentences, and say which are proved; --limit N"),
    ("--semantic-coverage", "say what is promised about each action and each piece of state"),
    ("--prove-changes-only OLD", "prove again only what the change from OLD can affect"),
    ("--check-amendment CURRENT PROPOSED", "check that a new constitution keeps every rule of the current one"),
    ("--mine-specs JSONL", "suggest patterns seen in a trace; --min-support N, --against FILE, --draft FILE"),
)

RULES = (
    "A project has the same questions as commands: run, check, test, prove, lint, outline, describe, questions, why, "
    "what-if-removed, decision, diff, eval, challenge and build-hybrid take a project folder. "
    "install, update, add and build look after the project itself.",
    f"{A_PLACE}. --json gives the answer as data.",
    "Exit codes: 0 done and nothing is wrong, 1 no or it could not be done, 2 the command was not understood, "
    "3 not settled either way, 4 a person has to decide.",
)


def _rows(rows, width):
    for left, told in rows:
        first, *rest = textwrap.wrap(told, 100 - width - 4) or [""]
        if len(left) > width:
            yield f"  {left}"
            yield f"  {'':{width}}  {first}"
        else:
            yield f"  {left:<{width}}  {first}"
        yield from (f"  {'':{width}}  {more}" for more in rest)


def _rules():
    return [line for rule in RULES for line in ("", *textwrap.wrap(rule, 100, break_on_hyphens=False))]


def short_help():
    out = ["Usage: python -m englishscript FILE [--FLAG]", "       python -m englishscript COMMAND ...", "",
           "Runs a program written in EnglishScript. With no file, takes you on a tour."]
    width = max(len(left) for _, rows in HELP for left, _ in rows)
    for title, rows in HELP:
        out += ["", title, *_rows(rows, width)]
    out += [*_rules(), "", "Every flag: python -m englishscript help --all.  One command: python -m englishscript COMMAND --help."]
    return "\n".join(out)


def full_help(parser):
    """Every flag of a program file under its task, then the reports with a parser of their own and the commands."""
    actions = {action.option_strings[0]: action for action in parser._actions if action.option_strings}
    actions["--help"] = actions.pop("-h", None) or actions.get("--help")
    groups = [(title, flags.split()) for title, flags in IN_FULL]
    listed = {flag for _, flags in groups for flag in flags}
    groups.append(("Other", [flag for flag in actions if flag not in listed]))
    out = ["python -m englishscript FILE FLAG ..."]
    for title, flags in groups:
        rows = [(_usage(actions[flag]), actions[flag].help or "") for flag in flags if flag in actions]
        if rows:
            out += ["", title, *_rows(rows, 28)]
    out += ["", "Reports that take no other flags than --json and those named", *_rows(APART, 28)]
    out += ["", "Commands, each with its own --help", *textwrap.wrap(", ".join(sorted(COMMANDS)), 96, initial_indent="  ",
                                                                    subsequent_indent="  ", break_on_hyphens=False)]
    return "\n".join([*out, *_rules()])


def _usage(action):
    shown = ", ".join(option for option in action.option_strings if option.startswith("--"))
    if action.nargs == 0:
        return shown
    metavar = action.metavar or ("{" + ",".join(action.choices) + "}" if action.choices else action.dest.upper())
    said = " ".join(metavar) if isinstance(metavar, tuple) else metavar
    return f"{shown} [{said}]" if action.nargs in ("?", "*") else f"{shown} {said}"


class ShowHelp(argparse.Action):
    def __init__(self, option_strings, dest, **more):
        super().__init__(option_strings, dest, nargs=0, default=argparse.SUPPRESS, help="show the commands, by task")

    def __call__(self, parser, namespace, values, option_string=None):
        print(short_help())
        parser.exit()
