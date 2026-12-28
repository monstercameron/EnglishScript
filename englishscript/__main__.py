"""Command line:  python -m englishscript [FILE] [--explain | --check | --lint [--json] | --test | --trace]
[--model SPEC]"""
import argparse
from dataclasses import asdict
import json
import os
import sys
import unicodedata
from pathlib import Path

from . import EnglishError, __version__, build_app_file, build_app_html, compile_source, explain, lint, prove_source
from ._proof_profile import current_profile
from .app_builder import DEFAULT_PYODIDE_URL
from .linter import tally
from .tour import tour


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    raw_input = list(sys.argv[1:] if argv is None else argv)
    if raw_input and raw_input[0] == "causes":
        from ._cause_cli import main as causes_main
        return causes_main(raw_input[1:])
    if raw_input and raw_input[0] == "record-run":
        from ._run_record import main as record_main
        return record_main(raw_input[1:])
    if raw_input and raw_input[0] == "compare-runs":
        from ._compare_runs import main as compare_main
        return compare_main(raw_input[1:])
    if raw_input and raw_input[0] == "doctor":
        from ._doctor import main as doctor_main
        return doctor_main(raw_input[1:])
    if raw_input and raw_input[0] == "help":
        from ._task_help import main as help_main
        return help_main(raw_input[1:])
    if raw_input and raw_input[0] == "new":
        from ._starter import main as new_main
        return new_main(raw_input[1:])
    if raw_input and raw_input[0] == "check-upgrade":
        from ._upgrade_cli import main as upgrade_main
        return upgrade_main(raw_input[1:])
    if raw_input and raw_input[0] == "migrate":
        from ._migrate_cli import main as migrate_main
        return migrate_main(raw_input[1:])
    if raw_input and raw_input[0] == "try-verb":
        from ._try_verb import main as try_main
        return try_main(raw_input[1:])
    if raw_input and raw_input[0] == "reduce":
        from ._reduce import main as reduce_main
        return reduce_main(raw_input[1:])
    if raw_input and raw_input[0] == "debug":
        from ._debug import main as debug_main
        return debug_main(raw_input[1:])
    if raw_input and raw_input[0] == "targets":
        from ._targets import main as targets_main
        return targets_main(raw_input[1:])
    if raw_input and raw_input[0] == "native":
        from .native.cli import main as native_main
        return native_main(raw_input[1:])
    if raw_input and raw_input[0] == "improve":
        from ._evolution import improvement_cli
        return improvement_cli(raw_input[1:])
    from ._project_cli import COMMANDS, dispatch
    if raw_input and raw_input[0] in COMMANDS:
        return dispatch(raw_input, main)
    cli_input = raw_input[:raw_input.index("--")] if "--" in raw_input else raw_input
    from . import _report_cli
    report_option = _report_cli.wanted(cli_input)
    if report_option:
        return _report_cli.main(report_option, raw_input)
    if any(value == "--check-amendment" or value.startswith("--check-amendment=") for value in cli_input):
        amendment_parser = argparse.ArgumentParser(
            prog="python -m englishscript --check-amendment",
            description="Check that a proposed constitution preserves every rule in the current constitution.",
        )
        amendment_parser.add_argument("--check-amendment", nargs=2, required=True,
                                      metavar=("CURRENT", "PROPOSED"))
        amendment_parser.add_argument("--json", action="store_true")
        amendment_args = amendment_parser.parse_args(cli_input)
        if "--" in raw_input and raw_input[raw_input.index("--") + 1:]:
            amendment_parser.error("--check-amendment cannot be combined with program arguments after --")
        return check_amendment_files(*amendment_args.check_amendment, as_json=amendment_args.json)
    if any(value == "--mine-specs" or value.startswith("--mine-specs=") for value in cli_input):
        mining_parser = argparse.ArgumentParser(
            prog="python -m englishscript --mine-specs",
            description="Propose deterministic empirical patterns from a strict JSONL event trace. Read-only and offline.",
        )
        mining_parser.add_argument("--mine-specs", required=True, metavar="JSONL")
        mining_parser.add_argument("--min-support", type=int, default=3, metavar="N")
        mining_parser.add_argument("--json", action="store_true")
        mining_parser.add_argument("--against", metavar="FILE", help="check exact top-level numeric bindings against the program end state with the existing prover")
        mining_parser.add_argument("--draft", metavar="FILE", help="write the proposals to a new .english file for a person to review")
        mining_parser.add_argument("--model", metavar="SPEC", help="with --draft: ask a model to name the recurring patterns")
        mining_args = mining_parser.parse_args(cli_input)
        if "--" in raw_input and raw_input[raw_input.index("--") + 1:]:
            mining_parser.error("--mine-specs cannot be combined with program arguments after --")
        if mining_args.min_support < 1:
            mining_parser.error("--min-support must be a positive whole number")
        if mining_args.model and not mining_args.draft:
            mining_parser.error("--model names the patterns of a draft, so it needs --draft FILE")
        try:
            from ._mine_specs import MiningInputError, mine_specs, format_report
            namer = None
            if mining_args.model:
                from . import models
                namer = models.connect(mining_args.model)[0]
            report = mine_specs(mining_args.mine_specs, min_support=mining_args.min_support, against=mining_args.against,
                                draft=mining_args.draft, model=namer)
        except MiningInputError as error:
            print(f"Spec mining refused the input: {error}", file=sys.stderr)
            return 1
        except EnglishError as error:
            print(error.message, file=sys.stderr)
            return 1
        if mining_args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(format_report(report))
        return 0
    parser = argparse.ArgumentParser(
        prog="python -m englishscript",
        description="Run a program written in EnglishScript. With no file, takes you on a tour.",
        epilog="Start here: new, help, doctor. Project commands: run, check, test, prove, outline, install, update, add, build, build-hybrid, decision, describe, diff, questions, why, causes, check-upgrade, what-if-removed, eval, challenge, lint. Native compilation: python -m englishscript native --help.\nOffline trace analysis: python -m englishscript --mine-specs TRACE.jsonl [--min-support N] [--json] [--against FILE.english] [--draft FILE.english [--model SPEC]].",
    )
    parser.add_argument("--version", action="version", version=f"EnglishScript {__version__}")
    parser.add_argument("file", nargs="?", help="a .english file")
    parser.add_argument("--language", choices=("en", "es"), help="parse a deterministic controlled-English or controlled-Spanish program")
    parser.add_argument("--translate-to", choices=("en", "es"), help="render the controlled program in the other language")
    parser.add_argument("--glossary", metavar="PATH", help="JSON mapping canonical names to English and/or Spanish forms")
    parser.add_argument("--revision-ledger", metavar="PATH",
                        help="with a program run: persist its explicit revision history in PATH; unkeyed unless ENGLISHSCRIPT_REVISION_LEDGER_KEY is set")
    parser.add_argument("--synthesize", metavar="FILE", help="check and show an accepted indented body for an intended verb")
    parser.add_argument("--candidate", metavar="FILE", help="with --synthesize: indented body to check without changing the file")
    parser.add_argument("--target", metavar="VERB", help="with --synthesize: intended verb to check")
    parser.add_argument("--write", action="store_true",
                        help="with --synthesize: put the body into the file once every promise is proved")
    parser.add_argument("--explain", action="store_true", help="show how each sentence was read; don't run it")
    parser.add_argument("--check", action="store_true", help="compile only; don't run it")
    parser.add_argument("--partial", action="store_true",
                        help="with --check: prove what can be proved while some steps are still to be written, and "
                             "say what each result rests on; exit 3 when that is all that could be done; --json for tools")
    parser.add_argument("--continue-at", metavar="LINE[:COLUMN]",
                        help="say what may be written next there, each word checked by compiling; --json for tools")
    parser.add_argument("--complete", metavar="LINE[:COLUMN]", help="the same as --continue-at with --json")
    parser.add_argument("--read-at", metavar="LINE[:COLUMN]",
                        help="say how the sentence there was read, phrase by phrase, or where its reading stopped; --json for tools")
    parser.add_argument("--scope-at", metavar="LINE[:COLUMN]",
                        help="say what may be named there, what is known there and what is refused there; --json for tools")
    parser.add_argument("--repair-name", metavar="LINE",
                        help="plan another name for the refused name declared there, with every use that is certainly it; "
                             "writes nothing")
    parser.add_argument("--new-name", metavar="NAME", help="with --repair-name: the name you want")
    parser.add_argument("--apply-plan", metavar="PLAN",
                        help="make the changes of a plan saved from --repair-name --json, if the file is still the same")
    parser.add_argument("--outline", action="store_true", help="show files, sections, imports and action relationships as JSON without running")
    parser.add_argument("--pin", action="store_true",
                        help="print the content pin for a chapter file, ready for 'Use the ... chapter (pinned \"...\").'")
    parser.add_argument("--prove", action="store_true", help="check every promise and never/always rule; don't run it")
    parser.add_argument("--proof-cache", metavar="DIR",
                        help="keep proofs in this folder and reuse those that still fit the program")
    parser.add_argument("--no-proof-cache", action="store_true", help="prove everything from the start")
    parser.add_argument("--proof-profile", action="store_true",
                        help="with --prove: say which sentences the proof spends its work on; --json for tools")
    parser.add_argument("--proof-work-limit", type=int, metavar="N",
                        help="with --proof-profile: stop after this much work; what is left counts as \"can't tell\"")
    parser.add_argument("--watch", action="store_true",
                        help="with --prove: prove again after each change to the files, but only what the change can affect")
    parser.add_argument("--explain-cache", action="store_true",
                        help="with --prove: say which proofs were reused, and why each other one was made again")
    parser.add_argument("--report-perf", action="store_true",
                        help="say how each loop runs, what slows it and what to change; don't run the program")
    parser.add_argument("--prover", choices=("simplex", "lean", "auto"), default="simplex",
                        help="with --prove or --certificate: choose built-in simplex, Lean 4, or auto escalation")
    parser.add_argument("--emit-lean", metavar="FILE",
                        help="compile and emit a core Lean 4 module for the program's definitions and promises")
    parser.add_argument("--explain-proof", metavar="LINE",
                        help="with --prove: show the branches that establish the promise at LINE, or where a needed fact was lost; "
                             "name a chapter's line as rules.english:10")
    parser.add_argument("--write-case", metavar="FILE", help="with --prove: write the first failing counterexample transcript")
    parser.add_argument("--cases-json", metavar="FILE",
                        help="with --prove: write every failed or undecided promise to FILE, with typed inputs that can be run again")
    parser.add_argument("--recheck-cases", metavar="FILE",
                        help="run the cases --cases-json wrote against this program, and say which still fail; add --json for data")
    parser.add_argument("--check-tests", action="store_true",
                        help="make small wrong changes to a copy in memory, and say which ones the promises and examples notice")
    parser.add_argument("--max-changes", type=int, metavar="N", help="with --check-tests: try at most N changes (default 20)")
    parser.add_argument("--max-seconds", type=int, metavar="N", help="with --check-tests: stop after about N seconds (default 60)")
    parser.add_argument("--change-id", metavar="ID", help="with --check-tests: try only this change again")
    parser.add_argument("--as-examples", action="store_true",
                        help="with --recheck-cases: print each case that was seen to fail as an Example to review and keep")
    parser.add_argument("--lint", action="store_true",
                        help="list every problem, with advice and warnings; don't run it")
    parser.add_argument("--group-causes", action="store_true",
                        help="with --lint: put later errors under the sentence they may come from, and preview certain corrections")
    parser.add_argument("--json", action="store_true", help="with --lint: the problems as JSON")
    parser.add_argument("--replay", action="store_true",
                        help="report each 'Install ... only when, replaying ...' sentence, showing nothing, asking nothing and writing no file")
    parser.add_argument("--compare-revisions", action="store_true",
                        help="like --replay, but replay the same calls with every declared revision and install none")
    parser.add_argument("--test", action="store_true",
                        help="check every 'For example', saying nothing else, asking nothing and writing no file")
    parser.add_argument("--case", action="append", metavar="WORDS",
                        help="with --test: run only the cases with this id, choice or example title; give it again to narrow further")
    parser.add_argument("--trace", action="store_true", help="say each sentence as it is carried out")
    parser.add_argument("--referrals", metavar="FILE",
                        help="after a run, write as JSON each case an undecided question sent to \"Until decided\"")
    parser.add_argument("--seed", metavar="VALUE", help="seed for the random library (whole number or text)")
    parser.add_argument("--model", metavar="SPEC",
                        help="who answers 'Ask the model' and 'Judge' (see englishscript/models.py); "
                             "with --synthesize, proposes a body for proof checking; with --prover lean or auto, "
                             "suggests proof steps for Lean to check. --test never connects one")
    parser.add_argument("--web", nargs="*", metavar="HOST",
                        help="open the web to the program: named hosts, or every public address with no host given")
    parser.add_argument("--web-key", action="append", default=[], metavar="HOST=ENVVAR",
                        help="send the bearer key from ENVVAR with requests to HOST")
    parser.add_argument("--build-app", metavar="HTML",
                        help="compile, prove and package the program into a single HTML file backed by Pyodide WASM")
    parser.add_argument("--serve", type=int, metavar="PORT",
                        help="show the program's page on this computer; --model says who answers its questions")
    parser.add_argument("--build-static", metavar="DIR",
                        help="compile, prove and render a zero-JavaScript static site into DIR")
    parser.add_argument("--build-web", metavar="DIR",
                        help="compile, prove and emit a standalone HTML/CSS/JS web app into DIR")
    parser.add_argument("--build-hybrid", metavar="DIR",
                        help="compile, prove and emit prerendered routes with lazy Pyodide islands into DIR")
    parser.add_argument("--build-places", metavar="DIR",
                        help="compile and emit one program per declared place plus typed message schemas into DIR")
    parser.add_argument("--interactive-routes", metavar="PATHS",
                        help="with --build-hybrid: comma-separated routes to hydrate interactively")
    parser.add_argument("--decision", metavar="NAME",
                        help="render the read-only HTML decision view named NAME")
    parser.add_argument("--describe", action="store_true",
                        help="describe the program's compiled interface and effects without running it")
    parser.add_argument("--actor", "--role", dest="actor", metavar="KIND",
                        help="with --describe: describe the program as an actor or role of this kind")
    parser.add_argument("--ask", metavar="QUESTION",
                        help='with --describe: answer a question about roles, such as "What may a customer do?"')
    parser.add_argument("--eval-results", metavar="FILE",
                        help="with --certificate or --describe: include a report written by --eval --json")
    parser.add_argument("--connect", nargs=2, metavar=("SOURCE", "TARGET"),
                        help="compare two compiled interface contracts and optionally write a proved adapter chapter")
    parser.add_argument("--adapter", metavar="FILE",
                        help="with --connect: prove and write an ordinary-English adapter chapter to a new FILE")
    parser.add_argument("--choice", action="append", default=[], metavar="SENTENCE",
                        help="with --connect: state an explicit choice in an ordinary English sentence")
    parser.add_argument("--choices", metavar="FILE",
                        help="with --connect: read explicit choice sentences from FILE")
    parser.add_argument("--simplify", metavar="FILE",
                        help="suggest symbolically checked arithmetic simplifications without changing the source")
    parser.add_argument("--diff", nargs=2, metavar=("OLD", "NEW"),
                        help="compare the behavior and promises of two program versions")
    parser.add_argument("--baseline-pin", metavar="SHA256",
                        help="with --diff or --check-merge: require OLD or BASE and its imported chapters to match this "
                             "sha256 AST pin")
    parser.add_argument("--change", metavar="FILE",
                        help="with --diff and --baseline-pin: check NEW against what FILE says may differ")
    parser.add_argument("--maintaining", metavar="NAME",
                        help="with --change: require OLD to have the lists for an assistant maintaining NAME")
    parser.add_argument("--reviewed", metavar="CODE",
                        help="with --change or --check-merge: a person has checked the points of the report that gave "
                             "this code")
    parser.add_argument("--check-merge", nargs="+", metavar="FILE",
                        help="with --baseline-pin: check whether two changes still work together; give BASE LEFT RIGHT, "
                             "and COMBINED if it is already merged")
    parser.add_argument("--samples", type=int, default=500,
                        help="with --diff or --check-merge: empirical comparison samples (default: 500)")
    parser.add_argument("--questions", action="store_true",
                        help="audit the program for missing requirements and unresolved design questions")
    parser.add_argument("--critic", action="store_true",
                        help="with --questions: add read-only model review questions (requires --model)")
    parser.add_argument("--why", type=int, metavar="LINE",
                        help="explain recorded rationale and history for a source line")
    parser.add_argument("--what-if-removed", type=int, metavar="LINE",
                        help="simulate removing a source line and report affected promises and examples")
    parser.add_argument("--eval", action="store_true",
                        help="evaluate each semantic concept against its held-out cases (requires --model)")
    parser.add_argument("--replace-model", nargs=2, metavar=("OLD", "NEW"),
                        help="with --eval: compare an incumbent and candidate on public held-out cases")
    parser.add_argument("--public-synthetic", action="store_true",
                        help="attest that concept package/evaluation text is public and synthetic")
    parser.add_argument("--concept-package", metavar="PATH",
                        help="export a versioned, privacy-screened package of concepts and held-out cases")
    parser.add_argument("--challenge", action="store_true",
                        help="search for verified counterexamples with proofs and seeded action-sequence tests")
    parser.add_argument("--runs", type=int, default=500,
                        help="with --challenge: number of generated sequences (default: 500)")
    parser.add_argument("--max-depth", type=int, default=12,
                        help="with --challenge: maximum calls per generated sequence (default: 12)")
    parser.add_argument("--red-team", action="store_true",
                        help="with --challenge: request additional candidate attacks from --model")
    parser.add_argument("--replay-case", metavar="FILE",
                        help="with --challenge: run a case written by --write-case again")
    parser.add_argument("--style", choices=("mixed", "english-only", "ascii-only"), default=None,
                        help="with --lint: enforce notation style")
    parser.add_argument("--strict-a11y", action="store_true",
                        help="treat accessibility requirement warnings as errors; don't run the program")
    parser.add_argument("--ai-proxy", metavar="URL",
                        help="with --build-web or --build-app: server endpoint URL for browser AI calls")
    parser.add_argument("--certificate", action="store_true",
                        help="emit a tiered Guarantee Certificate (Tier 1/2/3) for the program")
    parser.add_argument("--format", default="markdown", metavar="FMT",
                        help="output format (markdown, json, openapi, mcp-tools)")
    parser.add_argument("--strict-guarantees", action="store_true",
                        help="with --prove or --certificate: exit non-zero if any guarantee relies on an assumption or declassification")
    parser.add_argument("--allow-assumptions", nargs="?", const="*", default=None, metavar="FILE",
                        help="with --strict-guarantees: allow all assumptions, or only those listed in FILE")
    parser.add_argument("--pyodide", default=DEFAULT_PYODIDE_URL, metavar="URL_OR_PATH",
                        help="with --build-app or --build-hybrid: Pyodide WASM base URL or local directory path")
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    program_args = []
    had_separator = "--" in raw_argv
    if had_separator:
        sep = raw_argv.index("--")
        program_args = raw_argv[sep + 1:]
        raw_argv = raw_argv[:sep]
    args = parser.parse_args(raw_argv)
    if args.proof_profile or args.proof_work_limit is not None:
        if current_profile() is None:
            return _with_proof_profile(parser, args, argv)
    if args.watch:
        from ._recheck import watch
        if not args.prove or not args.file:
            parser.error("--watch needs --prove and a program file")
        if args.proof_cache is not None or args.no_proof_cache or args.language or args.prover != "simplex":
            parser.error("--watch keeps its proofs in memory and uses the built-in prover, for an English program")
        return watch(args.file, explain=args.explain_cache)
    if args.proof_cache is not None or args.no_proof_cache or args.explain_cache:
        from ._proof_cache import is_chosen
        if not is_chosen():
            return _with_proof_cache(parser, args, argv)
    if args.complete is not None or args.continue_at is not None:
        from ._completion import cli as complete_cli
        return complete_cli(args.file, args.complete or args.continue_at,
                            as_json=args.json or args.complete is not None)
    if args.read_at is not None:
        from ._reading import cli as read_cli
        return read_cli(args.file, args.read_at, args.json)
    if args.scope_at is not None:
        from ._scope_at import cli as scope_cli
        return scope_cli(args.file, args.scope_at, args.json)
    if args.new_name is not None and args.repair_name is None:
        parser.error("--new-name goes with --repair-name LINE")
    if args.repair_name is not None:
        from ._name_repair import cli as repair_cli
        return repair_cli(args.file, args.repair_name, args.new_name, args.json)
    if args.apply_plan is not None:
        from ._name_repair import apply_cli
        return apply_cli(args.file, args.apply_plan)
    detected_header_language = None
    if not args.language and args.file and (args.translate_to or args.glossary):
        try:
            with open(args.file, encoding="utf-8") as handle:
                from ._languages import detect_language
                detected_header_language = detect_language(handle.read())
        except (OSError, UnicodeError):
            detected_header_language = None
    if args.translate_to and not args.language and not detected_header_language:
        parser.error("--translate-to requires an explicit --language")
    if args.glossary and not args.language and not detected_header_language:
        parser.error("--glossary requires an explicit --language")
    if detected_header_language and not args.language:
        args.language = detected_header_language
    if args.language:
        if not args.file:
            parser.error("--language needs a program file")
        controlled_options = {
            "--language", "--translate-to", "--glossary", "--check", "--prove", "--test",
            "--trace", "--seed", "--prover", "--write-case", "--strict-guarantees",
            "--allow-assumptions",
        }
        used_options = {option.partition("=")[0] for option in raw_argv if option.startswith("-")}
        unsupported = sorted(used_options - controlled_options)
        if unsupported:
            parser.error(f"controlled-language input does not support {', '.join(unsupported)}")
        if program_args:
            parser.error("controlled-language input does not accept arguments after --")
        if sum((args.check, args.prove, args.test)) > 1:
            parser.error("choose only one of --check, --prove, or --test with controlled-language input")
        if args.translate_to and (args.prove or args.test or args.trace or args.seed is not None
                                  or args.write_case or args.strict_guarantees or args.allow_assumptions):
            parser.error("--translate-to is an output-only mode and cannot be combined with execution or proof options")
    if args.simplify is not None or args.connect is not None:
        command = "--simplify" if args.simplify is not None else "--connect"
        allowed = {command, "--json"} if args.simplify is not None else {"--connect", "--json", "--adapter", "--choice", "--choices"}
        if program_args or args.file or any(arg.startswith("-") and arg.partition("=")[0] not in allowed
                                            for arg in raw_argv):
            if args.simplify is not None:
                parser.error(f"{command} accepts only its source paths and the optional --json flag")
            parser.error("--connect accepts only its two source paths and optional --json, --adapter, --choice, or --choices")
    if (args.adapter or args.choice or args.choices) and args.connect is None:
        parser.error("--adapter, --choice and --choices go with --connect")
    if args.simplify is not None:
        from ._compression import format_report, simplify_report
        path = os.path.abspath(args.simplify)
        try:
            report = simplify_report(_read_cli_source(path), folder=os.path.dirname(path), name=path)
        except EnglishError as error:
            print(error.render(path), file=sys.stderr)
            return 1
        except (OSError, ValueError) as error:
            print(f"I couldn't simplify {path}. {error}", file=sys.stderr)
            return 1
        print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else format_report(report))
        return 0
    if args.synthesize is not None:
        allowed = {"--synthesize", "--target", "--write"}
        if args.candidate is not None:
            allowed.add("--candidate")
        if args.model is not None:
            allowed.add("--model")
        option_counts = {}
        for argument in raw_argv:
            if argument.startswith("-"):
                option = argument.partition("=")[0]
                option_counts[option] = option_counts.get(option, 0) + 1
        if (args.file or program_args or had_separator
                or any(arg.startswith("-") and arg.partition("=")[0] not in allowed for arg in raw_argv)):
            parser.error("--synthesize accepts only --target, --write and exactly one of --candidate or --model")
        if (args.target is None or (args.candidate is None) == (args.model is None)
                or option_counts.get("--synthesize") != 1 or option_counts.get("--target") != 1
                or option_counts.get("--candidate", 0) + option_counts.get("--model", 0) != 1):
            parser.error("--synthesize needs --target VERB and exactly one of --candidate FILE or --model SPEC")
        try:
            intent_path = os.path.abspath(args.synthesize)
            with open(intent_path, encoding="utf-8", newline="") as handle:
                intent_source = handle.read()
            model_mode = args.candidate is None
            if args.candidate is not None:
                candidate_path = os.path.abspath(args.candidate)
                with open(candidate_path, encoding="utf-8", newline="") as handle:
                    review_body = handle.read()
                from ._intent import verify_candidate
                result = verify_candidate(intent_source, review_body, args.target,
                                          folder=os.path.dirname(intent_path), name=intent_path)
            else:
                from ._intent import synthesize_candidate
                proposed = []

                def proposer(context):
                    state = json.dumps(dict(context), ensure_ascii=False, sort_keys=True)
                    prompt = ("Write only an indented implementation body for the intended verb. "
                              "Use the purpose, signature and retained contracts in the supplied JSON state. "
                              "If the state lists rejected bodies, fix every reason given for them. "
                              "Return plain text statements only: no code fences, no explanation, no tools, "
                              "and no surrounding text. The body will be checked and will not be run.")
                    from . import models
                    listener = models.connect(args.model)[0]
                    answer = listener(prompt, state, {"type": "text"}, None)
                    if type(answer) is not str:
                        raise ValueError("The listener did not return plain text.")
                    proposed.append(answer)
                    return answer

                result = synthesize_candidate(intent_source, args.target, proposer,
                                              folder=os.path.dirname(intent_path), name=intent_path, tries=3)
                review_body = proposed[-1] if result.proofs_hold and proposed else ""
        except OSError:
            print("I couldn't read a synthesis input.", file=sys.stderr)
            return 1
        except Exception:
            print("The synthesis proposal could not be checked.", file=sys.stderr)
            return 1
        if result.proofs_hold:
            if model_mode:
                review_body = review_body.replace("\r\n", "\n")
                if not review_body or any(unicodedata.category(char) == "Cc" and char != "\n"
                                          or unicodedata.category(char) == "Cf" for char in review_body):
                    print("The checked body contains no safe text to display.", file=sys.stderr)
                    return 1
            if args.write:
                return write_synthesis(intent_path, intent_source, result.source, args.target, len(result.proofs))
            if model_mode:
                sys.stdout.write(review_body)
            else:
                print(f"Candidate checked: {len(result.proofs)} proof obligations hold for {args.target}. Source was not run.")
            return 0
        print("The synthesis body did not pass verification.", file=sys.stderr)
        for reason in () if model_mode else result.reasons:
            print(f"- {reason}", file=sys.stderr)
        return 1
    if args.candidate or args.target or args.write:
        parser.error("--candidate, --target and --write go with --synthesize")
    replay_flag = "--replay" if args.replay else "--compare-revisions" if args.compare_revisions else None
    if replay_flag:
        others = {option.partition("=")[0] for option in raw_argv if option.startswith("-")} - {replay_flag, "--json", "--seed"}
        if others:
            parser.error(f"{replay_flag} cannot be combined with {', '.join(sorted(others))}")
        if not args.file:
            parser.error(f"{replay_flag} needs a .english program file")
    if args.case and not args.test:
        parser.error("--case goes with --test")
    if args.partial and (not args.check or not args.file or args.prove or args.test or args.lint or args.language):
        parser.error("--partial goes with --check and a program file, and not with --prove, --test, --lint or --language")
    if args.json and not (args.partial or args.proof_profile or args.explain_proof is not None or args.test or args.recheck_cases or args.check_tests or replay_flag or args.lint or args.diff or args.check_merge or args.connect or args.questions or args.why or args.what_if_removed or args.eval or args.challenge):
        parser.error("--json goes with --test, --explain-proof, --lint, --diff, --check-merge, --connect, --questions, --why, --what-if-removed, --eval, or --challenge")
    if args.write_case and not (args.prove or args.challenge):
        parser.error("--write-case goes with --prove or --challenge")
    if args.cases_json and (not args.prove or args.explain_proof is not None or args.certificate):
        parser.error("--cases-json goes with --prove, and not with --explain-proof or --certificate")
    if args.recheck_cases and (not args.file or args.prove or args.test or args.lint):
        parser.error("--recheck-cases needs a program file, and doesn't go with --prove, --test or --lint")
    if args.check_tests and (not args.file or args.prove or args.test or args.lint or args.recheck_cases):
        parser.error("--check-tests needs a program file, and doesn't go with --prove, --test, --lint or --recheck-cases")
    if not args.check_tests and (args.max_changes is not None or args.max_seconds is not None or args.change_id is not None):
        parser.error("--max-changes, --max-seconds and --change-id go with --check-tests")
    if any(limit is not None and limit < 1 for limit in (args.max_changes, args.max_seconds)):
        parser.error("--max-changes and --max-seconds need a whole number of at least 1")
    if args.as_examples and (not args.recheck_cases or args.json):
        parser.error("--as-examples goes with --recheck-cases, and not with --json")
    if args.prover != "simplex" and not (args.prove or args.certificate):
        parser.error("--prover goes with --prove or --certificate")
    if args.interactive_routes and not args.build_hybrid:
        parser.error("--interactive-routes goes with --build-hybrid")
    if args.actor and not (args.describe or args.challenge):
        parser.error("--actor goes with --describe or --challenge")
    if args.critic and not args.questions:
        parser.error("--critic goes with --questions")
    if args.critic and not args.model:
        parser.error("--critic needs --model <spec> to ask for domain review questions.")
    if args.samples < 1:
        parser.error("--samples must be a positive whole number")
    analysis_modes = [args.diff is not None, args.connect is not None, args.questions, args.why is not None,
                      args.what_if_removed is not None, args.eval, args.challenge,
                      args.concept_package is not None]
    if sum(analysis_modes) > 1:
        parser.error("Choose only one of --diff, --connect, --questions, --why, --what-if-removed, --eval, --concept-package, or --challenge")
    if args.replace_model and not args.eval:
        parser.error("--replace-model goes with --eval")
    if args.replace_model and args.model:
        parser.error("Choose --replace-model or --model with --eval, not both")
    if args.replace_model and not args.public_synthetic:
        parser.error("--replace-model needs --public-synthetic to attest the evaluation data")
    if args.concept_package and not args.public_synthetic:
        parser.error("--concept-package needs --public-synthetic to attest the exported data")
    if args.public_synthetic and not (args.replace_model or args.concept_package):
        parser.error("--public-synthetic goes with --replace-model or --concept-package")
    if args.eval and not args.model and not args.replace_model:
        parser.error("--eval needs --model <spec> to evaluate semantic concepts.")
    if args.red_team and not args.challenge:
        parser.error("--red-team goes with --challenge")
    if args.red_team and not args.model:
        parser.error("--red-team needs --model <spec> to request candidate attacks.")
    if args.replay_case and not args.challenge:
        parser.error("--replay-case goes with --challenge.")
    if args.challenge and (args.runs < 0 or args.max_depth < 1):
        parser.error("--runs must be nonnegative and --max-depth must be positive with --challenge")
    if args.runs != 500 and not args.challenge:
        parser.error("--runs goes with --challenge")
    if args.max_depth != 12 and not args.challenge:
        parser.error("--max-depth goes with --challenge")
    if args.check_merge is not None and len(args.check_merge) not in (3, 4):
        parser.error("--check-merge needs BASE LEFT RIGHT, and COMBINED if it is already merged")
    if args.check_merge is not None and args.diff:
        parser.error("--check-merge and --diff are separate checks")
    if args.samples != 500 and not (args.diff or args.check_merge):
        parser.error("--samples goes with --diff or --check-merge")
    if (args.diff or args.check_merge) and args.samples < 1:
        parser.error("--samples must be a positive whole number")
    if args.baseline_pin is not None and not (args.diff or args.check_merge):
        parser.error("--baseline-pin goes with --diff or --check-merge")
    if args.change is not None and not args.diff:
        parser.error("--change goes with --diff")
    if args.maintaining is not None and args.change is None:
        parser.error("--maintaining goes with --change")
    if args.reviewed is not None and args.change is None and args.check_merge is None:
        parser.error("--reviewed goes with --change or --check-merge")
    if args.group_causes and not args.lint:
        parser.error("--group-causes goes with --lint")
    if args.style and not args.lint:
        parser.error("--style goes with --lint")
    if args.ask and not args.describe:
        parser.error("--ask goes with --describe")
    if args.ask and args.actor:
        parser.error("--ask answers the author, so it does not go with --actor")
    if args.eval_results and not (args.certificate or args.describe):
        parser.error("--eval-results goes with --certificate or --describe")
    eval_summary = None
    if args.eval_results:
        from ._teaching import load_eval_summary
        try:
            eval_summary = load_eval_summary(args.eval_results)
        except (OSError, ValueError) as error:
            parser.error(f"--eval-results can't be read: {error}")
    if args.revision_ledger and (not args.file or args.test or args.check or args.explain or args.lint or args.prove
                                 or args.certificate or args.emit_lean or args.outline or args.describe
                                 or args.decision or args.build_app or args.build_static or args.build_web
                                 or args.build_hybrid or args.diff or args.connect or args.questions
                                 or args.why is not None or args.what_if_removed is not None or args.eval
                                 or args.challenge or args.concept_package or args.simplify
                                 or args.synthesize):
        parser.error("--revision-ledger PATH goes with an actual program run")
    if args.strict_a11y and (args.diff or args.connect or args.questions or args.why is not None or
                             args.what_if_removed is not None or args.eval or args.challenge or args.describe or args.decision):
        parser.error("--strict-a11y goes with a program command, not a read-only analysis option")

    if args.connect:
        if args.file:
            parser.error("--connect takes its two source paths as arguments and does not take a positional file")
        left_path, right_path = (os.path.abspath(path) for path in args.connect)
        from ._connect import ConnectChoiceError, connect_sources, format_connect_report
        try:
            left_source = _read_cli_source(left_path)
            right_source = _read_cli_source(right_path)
            report = connect_sources(
                left_source, right_source,
                path_a=left_path, path_b=right_path,
                folder_a=os.path.dirname(left_path), folder_b=os.path.dirname(right_path),
                adapter_path=os.path.abspath(args.adapter) if args.adapter else None,
                choices=args.choice,
                choices_file=args.choices,
            )
        except (OSError, UnicodeError) as error:
            path = getattr(error, "filename", None) or left_path
            detail = getattr(error, "strerror", None) or str(error)
            print(f"I couldn't open {path}: {detail}.", file=sys.stderr)
            return 1
        except ConnectChoiceError as error:
            print(f"Choice refused: {error}", file=sys.stderr)
            return 1
        except EnglishError as error:
            print("\n" + error.render(right_path), file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(format_connect_report(report))
        return 0 if report["status"] == "compatible" else 1

    if args.change is not None:
        return check_change_files(*args.diff, args.change, args.baseline_pin, as_json=args.json, samples=args.samples,
                                  seed=_integer_seed(args.seed, parser) if args.seed is not None else 0,
                                  maintaining=args.maintaining, reviewed=args.reviewed)

    if args.check_merge is not None:
        return check_merge_files(args.check_merge, args.baseline_pin, as_json=args.json, samples=args.samples,
                                 seed=_integer_seed(args.seed, parser) if args.seed is not None else 0,
                                 reviewed=args.reviewed)

    if args.diff:
        old_path, new_path = args.diff
        try:
            old_source = _read_cli_source(old_path)
            new_source = _read_cli_source(new_path)
            try:
                comparison_args = dict(
                    old_folder=os.path.dirname(old_path) or ".",
                    new_folder=os.path.dirname(new_path) or ".",
                    old_name=os.path.basename(old_path),
                    new_name=os.path.basename(new_path),
                    samples=args.samples,
                    seed=_integer_seed(args.seed, parser) if args.seed is not None else 0,
                )
                if args.baseline_pin is not None:
                    from ._regression import compare_pinned_baseline
                    report = compare_pinned_baseline(old_source, new_source, args.baseline_pin,
                                                     **comparison_args)
                else:
                    from .describe import semantic_diff
                    report = semantic_diff(old_source, new_source, **comparison_args)
            except EnglishError as error:
                print("\n" + error.render(new_path), file=sys.stderr)
                return 1
        except (OSError, UnicodeError) as error:
            path = getattr(error, "filename", None) or old_path
            detail = getattr(error, "strerror", None) or str(error)
            print(f"I couldn't open {path}: {detail}.", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        elif args.baseline_pin is not None:
            print(f"Pinned baseline verified: {report['baseline_ast_sha256']}")
            print(f"Behavior comparison: {report['status']}")
            print(report["note"])
            _print_diff_report(report["behavior"])
        else:
            _print_diff_report(report)
        if args.baseline_pin is not None:
            return 0 if report["status"] == "no_behavior_change_found" else 1
        return int(report["verdict"] != "equivalent")

    if args.questions or args.why is not None or args.what_if_removed is not None or args.eval or args.challenge or args.concept_package:
        if not args.file:
            parser.error("This analysis option needs a .english program file.")
        try:
            source = _read_cli_source(args.file)
        except (OSError, UnicodeError) as error:
            detail = getattr(error, "strerror", None) or str(error)
            print(f"I couldn't open {args.file}: {detail}.", file=sys.stderr)
            return 1
        folder = os.path.dirname(args.file) or "."
        try:
            if args.concept_package:
                from ._concept_package import build_concept_package, serialize_concept_package
                package = build_concept_package(source, public_synthetic=True, folder=folder, name=args.file)
                with open(args.concept_package, "x", encoding="utf-8") as handle:
                    handle.write(serialize_concept_package(package))
                print(f"Wrote {len(package['concepts'])} concept(s) to {args.concept_package}.")
                print("Privacy screening is not proof of anonymity or absence of personal information.")
                return 0
            if args.challenge:
                from .eval_challenge import challenge_program, replay_challenge_case
                if args.replay_case:
                    replayed = replay_challenge_case(source, args.replay_case, folder=folder, name=args.file)
                    if args.json:
                        print(json.dumps(replayed, ensure_ascii=False, indent=2, default=str))
                    elif replayed["reproduced"]:
                        print(f"Reproduced: {replayed['message']}")
                    else:
                        print("Did not reproduce: every rule held.")
                    return 1 if replayed["reproduced"] else 0
                red_team_model = None
                if args.red_team:
                    from . import models
                    red_team_model = models.connect(args.model)[0]
                seed = _integer_seed(args.seed, parser) if args.seed is not None else 0
                report = challenge_program(source, folder=folder, name=args.file, actor=args.actor,
                                           runs=args.runs, max_depth=args.max_depth, seed=seed,
                                           red_team_model=red_team_model)
                payload = {
                    "immune_goals": report.immune_goals,
                    "exploits": report.exploits,
                    "survived_goals": report.survived_goals,
                    "unsupported_actions": report.unsupported_actions,
                    "interleaving_schedules": report.interleaving_schedules,
                    "interleaving_worker_depth": report.interleaving_worker_depth,
                    "seed": seed,
                }
                if args.json:
                    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
                else:
                    _print_challenge_report(payload)
                if args.write_case and report.exploits:
                    try:
                        with open(args.write_case, "w", encoding="utf-8") as handle:
                            for exploit in report.exploits:
                                handle.write(json.dumps(exploit, ensure_ascii=False, default=str) + "\n")
                    except OSError as error:
                        print(f"I couldn't write {args.write_case}: {error.strerror}.", file=sys.stderr)
                        return 1
                    print(f"Wrote {len(report.exploits)} verified challenge case(s) to {args.write_case}.",
                          file=sys.stderr if args.json else sys.stdout)
                return 1 if report.exploits else 0
            from . import describe as describe_api
            if args.questions:
                critic_model = None
                if args.critic:
                    from . import models
                    pair = models.connect(args.model)
                    critic_model = pair[0]
                report = describe_api.analyze_questions(source, folder=folder, name=args.file,
                                                        critic_model=critic_model)
                if args.json:
                    print(json.dumps(report, ensure_ascii=False, indent=2))
                else:
                    _print_question_report(report)
            elif args.why is not None:
                report = describe_api.explain_why(source, args.why, folder=folder, name=args.file,
                                                  repo_root=folder)
                if args.json:
                    print(json.dumps(report, ensure_ascii=False, indent=2))
                else:
                    _print_why_report(report)
            elif args.what_if_removed is not None:
                report = describe_api.simulate_removal(source, args.what_if_removed,
                                                       folder=folder, name=args.file)
                if args.json:
                    print(json.dumps(report, ensure_ascii=False, indent=2))
                else:
                    _print_removal_report(report)
            else:
                if args.replace_model:
                    from ._concept_package import compare_replacement
                    report = compare_replacement(
                        source, args.replace_model[0], args.replace_model[1],
                        public_synthetic=True, folder=folder, name=args.file,
                    )
                    if args.json:
                        payload = dict(report)
                        payload["old_report"] = asdict(report["old_report"])
                        payload["new_report"] = asdict(report["new_report"])
                        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
                    else:
                        _print_replacement_report(report)
                    return 0 if report["passed"] else 1
                from .eval_challenge import evaluate_concepts
                report = evaluate_concepts(source, folder=folder, name=args.file, listeners=args.model)
                if args.json:
                    print(json.dumps(asdict(report), ensure_ascii=False, indent=2, default=str))
                else:
                    _print_eval_report(report)
                return 0 if report.passed else 1
        except EnglishError as error:
            print("\n" + error.render(args.file), file=sys.stderr)
            return 1
        except Exception as error:
            print(f"Analysis failed: {error}", file=sys.stderr)
            return 1
        return 0

    if not args.file:
        if args.strict_a11y:
            parser.error("--strict-a11y needs a .english program file")
        tour()
        return 0
    try:
        with open(args.file, encoding="utf-8") as handle:
            source = handle.read()
    except UnicodeError:
        print(f"I couldn't read {args.file} as UTF-8.", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"I couldn't open {args.file}: {error.strerror}.", file=sys.stderr)
        return 1
    folder = os.path.dirname(args.file) or "."  # its chapters are beside it
    if args.language:
        from ._languages import (
            ControlledLanguageError,
            lower_with_map,
            parse_with_meta,
            translate_source,
        )
        from ._controlled_diagnostics import remap_compiler_error
        original_source = source
        glossary = None
        if args.glossary:
            try:
                with open(args.glossary, encoding="utf-8") as handle:
                    glossary = json.load(handle, object_pairs_hook=_unique_json_object)
            except (OSError, UnicodeError, ValueError, TypeError):
                print("I couldn't read a valid controlled-language glossary.", file=sys.stderr)
                return 1
        try:
            parsed = parse_with_meta(source, args.language, glossary, folder=folder)
            controlled_program = parsed.program
            if args.translate_to:
                lowered = lower_with_map(source, args.language, glossary, folder=folder)
                try:
                    compile_source(lowered.source, folder, args.file)
                except EnglishError as error:
                    print(remap_compiler_error(error, original_source, controlled_program, args.language, glossary), file=sys.stderr)
                    return 1
                translated = translate_source(
                    source,
                    args.translate_to,
                    source_language=args.language,
                    glossary=glossary,
                    header=parsed.had_header,
                    folder=folder,
                )
                sys.stdout.write(translated)
                return 0
            source = lower_with_map(source, args.language, glossary, folder=folder).source
        except ControlledLanguageError as error:
            print(str(error), file=sys.stderr)
            return 1
        except (ValueError, TypeError):
            print("The controlled-language glossary is invalid.", file=sys.stderr)
            return 1
    if args.strict_a11y:
        accessibility = [problem for problem in lint(source, folder, args.file)
                          if problem.kind == "warning" and problem.category == "accessibility"]
        for problem in accessibility:
            problem.kind = "error"
            print(problem.render(args.file), file=sys.stderr)
        if accessibility:
            return 1
    if args.lint and args.group_causes:
        from ._diagnosis import cli as grouped_cli
        return grouped_cli(args.file, source, folder, args.json,
                           style_items=_style_report_items(source, args.style or "mixed"))
    if args.lint:
        return lint_file(args.file, source, args.json, folder, style=args.style or "mixed")
    if args.emit_lean:
        from .lean_backend import emit_lean_source
        try:
            module_text, obligations = emit_lean_source(source, folder=folder, name=args.file)
            with open(args.emit_lean, "w", encoding="utf-8") as handle:
                handle.write(module_text)
        except EnglishError as error:
            print("\n" + error.render(args.file), file=sys.stderr)
            return 1
        except OSError as error:
            print(f"I couldn't write {args.emit_lean}: {error.strerror}.", file=sys.stderr)
            return 1
        noun = "obligation" if len(obligations) == 1 else "obligations"
        print(f"Wrote Lean 4 module to {args.emit_lean} ({len(obligations)} {noun}).")
        if not args.prove and not args.certificate:
            return 0
    proof_helper = None
    if args.model and args.prover != "simplex":
        try:
            proof_helper = proof_model(args.model)
        except EnglishError as error:
            print(f"I couldn't connect the model {args.model}: {error}", file=sys.stderr)
            return 1
    if args.certificate:
        from .describe import build_certificate, render_certificate
        rc = 0
        try:
            proved = prove_source(source, folder, args.file, prover=args.prover, proof_model=proof_helper)
            results, proved_rules, comp = proved
            if args.prove:
                rc = prove_file(args.file, source, folder, args.write_case,
                                strict_guarantees=args.strict_guarantees, allow_assumptions=args.allow_assumptions,
                                prover=args.prover, proved=proved)
            cert = build_certificate(source, folder=folder, name=args.file, prover=args.prover, proved=proved,
                                     eval_summary=eval_summary)
            print(render_certificate(cert, fmt=args.format))
        except EnglishError as error:
            print("\n" + error.render(args.file), file=sys.stderr)
            return 1
        bad_proofs = [r for r in results if r.rule_text is None and r.status in ("fails", "unknown")]
        if bad_proofs:
            for r in bad_proofs:
                where = _proof_place(r.line, args.file)
                print(f"{where}: {r.message}", file=sys.stderr)
            rc = 1
        if args.strict_guarantees and _strict_guarantee_violation(comp, cert.conditional, args.allow_assumptions):
            print("Strict guarantees refused conditional claims or declassifications.", file=sys.stderr)
            return 1
        return rc
    if args.explain_proof is not None:
        if not args.prove or args.write_case or args.strict_guarantees or args.language:
            parser.error("--explain-proof goes with --prove, and not with --write-case, --strict-guarantees or --language")
        from ._proof_explain import cli as explain_proof_cli
        return explain_proof_cli(source, args.explain_proof, folder, args.file, as_json=args.json,
                                 prover=args.prover, proof_model=proof_helper)
    if args.prove:
        proved = None
        if args.language:
            from ._controlled_diagnostics import remap_proof_lines
            try:
                proved = prove_source(source, folder, args.file, prover=args.prover, proof_model=proof_helper)
                proved = remap_proof_lines(proved, original_source, args.language, glossary)
            except EnglishError as error:
                print(remap_compiler_error(error, original_source, controlled_program, args.language, glossary), file=sys.stderr)
                return 1
        return prove_file(args.file, source, folder, args.write_case,
                          strict_guarantees=args.strict_guarantees, allow_assumptions=args.allow_assumptions,
                          prover=args.prover, proved=proved, model=proof_helper, cases_json=args.cases_json)
    if args.partial:
        from . import _placeholders
        report = _placeholders.check(source, folder, args.file)
        print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else _placeholders.written(report))
        return _placeholders.EXITS[report["verdict"]]
    if args.check_tests:
        from ._check_tests import main as check_tests
        return check_tests(source, args, folder)
    if args.recheck_cases:
        from ._cases import report as recheck_report
        try:
            return recheck_report(source, args.recheck_cases, folder=folder, name=args.file, as_json=args.json,
                                  as_examples=args.as_examples)
        except EnglishError as error:
            print("\n" + error.render(args.file), file=sys.stderr)
            return 2
    if args.report_perf:
        from .native._coaching import render_loop_report
        try:
            print(render_loop_report(compile_source(source, folder, args.file)))
        except EnglishError as error:
            print("\n" + error.render(args.file), file=sys.stderr)
            return 1
        return 0
    if args.build_static:
        from .web_targets import build_static_site, write_build_artifact
        try:
            artifact = build_static_site(source, folder=folder, name=args.file)
            written = write_build_artifact(artifact, args.build_static)
        except EnglishError as error:
            print("\n" + error.render(args.file), file=sys.stderr)
            return 1
        print(f"Built static site in {args.build_static} ({len(written)} files, {len(artifact.routes)} routes).")
        return 0
    if args.build_web:
        from .web_targets import build_web_app, write_build_artifact
        try:
            artifact = build_web_app(source, folder=folder, name=args.file, ai_proxy=args.ai_proxy)
            written = write_build_artifact(artifact, args.build_web)
        except EnglishError as error:
            print("\n" + error.render(args.file), file=sys.stderr)
            return 1
        print(f"Built web app in {args.build_web} ({len(written)} files).")
        return 0
    if args.build_hybrid:
        from .web_targets import build_hybrid_site, write_build_artifact
        try:
            routes = tuple(route.strip() for route in args.interactive_routes.split(",") if route.strip()) if args.interactive_routes else None
            artifact = build_hybrid_site(source, folder=folder, name=args.file,
                                         pyodide_url=args.pyodide, interactive_routes=routes,
                                         allow_hosts=None if args.web == [] else tuple(args.web or ()))
            written = write_build_artifact(artifact, args.build_hybrid)
        except EnglishError as error:
            print("\n" + error.render(args.file), file=sys.stderr)
            return 1
        print(f"Built hybrid site in {args.build_hybrid} ({len(written)} files, {len(artifact.routes)} routes).")
        for warning in artifact.warnings:
            print(f"Warning: {warning}", file=sys.stderr)
        return 0
    if args.build_places:
        from ._location_build import build_places
        from .web_targets import write_build_artifact
        try:
            artifact = build_places(source, folder=folder, name=args.file)
            written = write_build_artifact(artifact, args.build_places)
        except (EnglishError, OSError, ValueError) as error:
            print("\n" + error.render(args.file) if isinstance(error, EnglishError) else f"I couldn't build the places: {error}", file=sys.stderr)
            return 1
        print(f"Built places in {args.build_places} ({len(written)} files, {len(artifact.routes)} places).")
        for warning in artifact.warnings:
            print(f"Warning: {warning}", file=sys.stderr)
        return 0
    if args.serve is not None:
        return _serve_page(args, source, folder)
    if args.build_app:
        if args.model and not args.model.startswith("replay:"):
            parser.error("--build-app takes only --model replay:FILE, since a page can't hold a key. "
                         "Use --serve PORT, or --ai-proxy URL")
        try:
            answers = _recorded_answers(args.model)
            out_path = build_app_file(args.file, args.build_app, pyodide_url=args.pyodide,
                                      answers=answers, ai_proxy=args.ai_proxy)
        except EnglishError as error:
            print("\n" + error.render(args.file), file=sys.stderr)
            return 1
        print(f"Built {out_path} ({out_path.stat().st_size:,} bytes).")
        return 0
    try:
        if args.explain:
            print(explain(source, folder, args.file))
            return 0
        if args.describe:
            from .describe import describe_program
            try:
                rendered = describe_program(source, folder=folder, name=args.file,
                                            fmt=args.format, actor=args.actor, question=args.ask,
                                            eval_summary=eval_summary)
            except EnglishError as error:
                print("\n" + error.render(args.file), file=sys.stderr)
                return 1
            print(rendered)
            return 0
        if args.pin:
            from ._chapter_pin import canonical_chapter_pin
            print(canonical_chapter_pin(source))
            return 0
        program = compile_source(source, folder, args.file)
        if args.decision:
            from ._decision_view import render_decision
            try:
                rendered = render_decision(program, args.decision)
            except ValueError as error:
                print(f"Decision view: {error}", file=sys.stderr)
                return 1
            print(rendered)
            return 0
        if args.outline:
            print(json.dumps(program.outline(), ensure_ascii=False, indent=2))
            return 0
        if args.check:
            print("Every sentence reads one way. Nothing was run.")
            return 0
        seed_val = None
        if args.seed is not None:
            raw_s = args.seed.strip()
            seed_val = int(raw_s) if (raw_s.isdigit() or (raw_s.startswith("-") and raw_s[1:].isdigit())) else args.seed
        if args.test:
            return test_program(program, args.file, seed=seed_val, as_json=args.json, only=tuple(args.case or ()))
        if args.replay or args.compare_revisions:
            from ._replay import report_program
            return report_program(program, args.file, as_json=args.json, compare=args.compare_revisions,
                                  seed=seed_val, cli_args=program_args)
        model = judge = judges = None
        if args.model:
            # Only now: the compiler itself depends on no model, nor on this module.
            from . import models
            try:
                pair = models.connect(args.model)
                model, judge = pair
                judges = getattr(pair, "judges", None)
            except EnglishError:
                raise
            except Exception as error:  # noqa: BLE001 - reported in English
                print(f"I couldn't connect the model {args.model}: {error}", file=sys.stderr)
                return 1
        trace = None
        if args.trace:
            def trace(depth, file, line, sentence, cause):
                where = f"{file}, line {line}" if file else f"line {line}"
                because = f"   (because {cause})" if cause else ""
                print(f"{'  ' * depth}[{where}] {sentence}{because}", file=sys.stderr, flush=True)
        blocked_env = []
        web_handler = None
        if args.web is not None or args.web_key:
            from .libraries import web as web_lib
            keys = {}
            for spec in args.web_key:
                if "=" not in spec:
                    print(f'I couldn\'t read --web-key "{spec}": write HOST=ENVVAR.', file=sys.stderr)
                    return 1
                host, var = spec.split("=", 1)
                if not host or not var:
                    print(f'I couldn\'t read --web-key "{spec}": write HOST=ENVVAR.', file=sys.stderr)
                    return 1
                secret = os.environ.get(var)
                if secret is None:
                    print(f'The environment variable "{var}" for --web-key {host} is not set.', file=sys.stderr)
                    return 1
                keys[host] = secret
                blocked_env.append(var)
            if args.web is not None:
                policy = web_lib.WebPolicy(
                    allow_public=(len(args.web) == 0),
                    allowed_hosts=tuple(args.web),
                    keys=keys,
                )
                web_handler = web_lib.make_handler(policy)
        replaying = bool(args.model) and "replay:" in args.model
        revision_ledger = None
        revision_ledger_errors = ()
        if args.revision_ledger:
            from ._revision_ledger import RevisionLedger, RevisionLedgerError
            revision_ledger_errors = (RevisionLedgerError,)
            secret = os.environ.get("ENGLISHSCRIPT_REVISION_LEDGER_KEY")
            if secret == "":
                print("ENGLISHSCRIPT_REVISION_LEDGER_KEY must be nonempty when set.", file=sys.stderr)
                return 1
            minimum_epoch_text = os.environ.get("ENGLISHSCRIPT_REVISION_LEDGER_MINIMUM_EPOCH")
            if minimum_epoch_text is None:
                minimum_epoch = 0
            elif minimum_epoch_text.isascii() and minimum_epoch_text.isdigit():
                minimum_epoch = int(minimum_epoch_text)
            else:
                print("ENGLISHSCRIPT_REVISION_LEDGER_MINIMUM_EPOCH must be a nonnegative whole number.",
                      file=sys.stderr)
                return 1
            ledger_path = os.path.abspath(args.revision_ledger)
            source_paths = _compiled_source_paths(program, args.file)
            if any(_paths_collide(ledger_path, path) for path in source_paths):
                print("The revision ledger path must not replace the program or one of its chapters.", file=sys.stderr)
                return 1
            if _path_has_symlink_component(ledger_path):
                print("The revision ledger path cannot pass through a symbolic link or junction.", file=sys.stderr)
                return 1
            try:
                revision_ledger = RevisionLedger(ledger_path, secret=secret, minimum_epoch=minimum_epoch)
            except (OSError, ValueError) as error:
                print(f"I couldn't open revision ledger {ledger_path}: {error}.", file=sys.stderr)
                return 1
        try:
            world = program.run(
                trace=trace, model=model, judge=judge, judges=judges,
                simulated=replaying, web=web_handler,
                cli_args=program_args, blocked_env=blocked_env, seed=seed_val,
                revision_ledger=revision_ledger,
            )
        except revision_ledger_errors as error:
            print(f"The revision ledger refused this run: {error}", file=sys.stderr)
            return 1
        sys.stdout.flush()
        if world.examples:
            noun = "example" if world.examples == 1 else "examples"
            print(f"\n({world.examples} {noun} checked.)", file=sys.stderr)
        if args.referrals:
            Path(args.referrals).write_text(
                json.dumps({"referrals": getattr(world, "referrals", [])}, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8")
        return world.exit_status
    except EnglishError as error:
        sys.stdout.flush()
        if args.language:
            print(remap_compiler_error(error, original_source, controlled_program, args.language, glossary), file=sys.stderr)
            return 1
        print("\n" + error.render(args.file), file=sys.stderr)
        return 1
    except KeyboardInterrupt:  # Ctrl+C while the program waits for a reply
        print()
        return 130


def _recorded_answers(spec):
    if not spec:
        return None
    path = spec[len("replay:"):]
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        raise EnglishError(f"I couldn't read the recorded answers in {path}: {error}.") from None


def _serve_page(args, source, folder):
    from . import models
    from ._page_server import QUESTIONS, page_server
    try:
        def connect():
            return models.connect(args.model) if args.model else models.Listeners(None, None)
        page = build_app_html(source, folder=folder, name=Path(args.file).name, pyodide_url=args.pyodide, ai_proxy=QUESTIONS)
        server = page_server(page, connect, args.serve)
    except EnglishError as error:
        print("\n" + error.render(args.file), file=sys.stderr)
        return 1
    except (OSError, OverflowError) as error:
        print(f"I couldn't serve on port {args.serve}: {error}.", file=sys.stderr)
        return 1
    print(f"Open http://127.0.0.1:{server.server_port}/ and press Ctrl+C here to stop.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
    return 0


def _unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _read_cli_source(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def check_change_files(old_path, new_path, change_path, pin, *, as_json=False, samples=500, seed=0, maintaining=None,
                       reviewed=None):
    from ._change import EXITS, assess, format_assessment

    def check(sources):
        return assess(sources["old"], sources["new"], sources["change"], pin, samples=samples, seed=seed,
                      old_folder=os.path.dirname(old_path) or ".", new_folder=os.path.dirname(new_path) or ".",
                      old_name=os.path.basename(old_path), new_name=os.path.basename(new_path),
                      maintaining=maintaining, reviewed=reviewed)

    return _check_files({"old": old_path, "new": new_path, "change": change_path}, check, format_assessment, EXITS,
                        as_json)


def check_merge_files(files, pin, *, as_json=False, samples=500, seed=0, reviewed=None):
    from ._merge_check import EXITS, Tree, check_merge, format_merge
    paths = dict(zip(("base", "left", "right", "combined"), files))

    def check(sources):
        trees = {name: Tree(source, os.path.dirname(paths[name]) or ".", os.path.basename(paths[name]))
                 for name, source in sources.items()}
        return check_merge(**trees, pin=pin, samples=samples, seed=seed, reviewed=reviewed)

    return _check_files(paths, check, format_merge, EXITS, as_json)


def _check_files(paths, check, told, exits, as_json):
    sources = {}
    for origin, path in paths.items():
        try:
            sources[origin] = _read_cli_source(path)
        except (OSError, UnicodeError) as error:
            detail = getattr(error, "strerror", None) or str(error)
            print(f"I couldn't open {path}: {detail}.", file=sys.stderr)
            return 1
    try:
        report = check(sources)
    except EnglishError as error:
        path = paths.get(getattr(error, "origin", "new"), "the combined version")
        if as_json:
            print(json.dumps({"verdict": "not checked", "file": path, "problem": error.message, "hint": error.hint,
                              "line": error.line.number if error.line is not None else None},
                             ensure_ascii=False, indent=2))
        else:
            print("\n" + error.render(path), file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2) if as_json else told(report))
    return exits[report["verdict"]]


def check_amendment_files(current_path, proposed_path, *, as_json=False):
    paths = [os.path.abspath(current_path), os.path.abspath(proposed_path)]
    sources = []
    for path in paths:
        try:
            sources.append(_read_cli_source(path))
        except (OSError, UnicodeError) as error:
            detail = getattr(error, "strerror", None) or str(error)
            message = f"I couldn't read constitution {path}: {detail}. Check that it exists and is UTF-8 text."
            if as_json:
                print(json.dumps({"accepted": False, "status": "input_error", "reasons": [message],
                                  "current": paths[0], "proposed": paths[1]}, ensure_ascii=False, indent=2))
            else:
                print(message, file=sys.stderr)
            return 1
    from ._constitution import check_constitution_non_weakening
    accepted, reasons = check_constitution_non_weakening(*sources, tuple(map(os.path.dirname, paths)))
    report = {"accepted": bool(accepted), "status": "preserved" if accepted else "rejected",
              "current": paths[0], "proposed": paths[1], "reasons": list(reasons)}
    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif accepted:
        print(f"Amendment preserves the current constitution: {paths[0]} -> {paths[1]}.")
    else:
        print(f"Amendment rejected: {paths[1]} does not preserve {paths[0]}.", file=sys.stderr)
        for reason in reasons:
            print(f"  - {reason}", file=sys.stderr)
        print("Restore or strengthen the cited rule, then check the amendment again.", file=sys.stderr)
    return 0 if accepted else 1


def _compiled_source_paths(program, root_path):
    paths = {os.path.realpath(os.path.abspath(root_path))}
    compiler = getattr(program, "compiler", None)
    units = [getattr(compiler, "main", None), *getattr(compiler, "chapters", {}).values(),
             *getattr(compiler, "library_units", {}).values()]
    for unit in units:
        if unit is None:
            continue
        path = getattr(unit, "path", None) or getattr(unit, "name", None)
        if path and os.path.isfile(path):
            paths.add(os.path.realpath(os.path.abspath(path)))
    return paths


def _paths_collide(left, right):
    left_real = os.path.realpath(os.path.abspath(left))
    right_real = os.path.realpath(os.path.abspath(right))
    if left_real == right_real:
        return True
    try:
        return os.path.samefile(left_real, right_real)
    except OSError:
        return False


def _path_has_symlink_component(path):
    current = Path(os.path.abspath(path))
    for candidate in (current, *current.parents):
        if candidate.is_symlink() or (hasattr(candidate, "is_junction") and candidate.is_junction()):
            return True
    return False


def _integer_seed(value, parser):
    try:
        return int(value)
    except (TypeError, ValueError):
        parser.error("--diff needs --seed to be a whole number")


def _diff_case(case):
    given = " and ".join(f"{role} is {value}" for role, value in case["inputs"].items())
    return f"{'when ' + given if given else 'always'}: {case['old_value']} → {case['new_value']}"


_DIFF_CONCLUSIONS = {
    "equivalent": "equivalent. Everything that differs was proved to give the same results.",
    "changed": "changed.",
    "not_settled": "not settled. No changed result was found, but the sentences below differ or were not compared.",
}


def _print_sentence_change(item):
    where = item["file"] or "the main file"
    if item["sort"] == "project file":
        print(f"The project file {where} differs. What that changes was not compared.")
        return
    said = "a sentence" if item["sort"] == "sentence" else f'the {item["sort"]}' if item["sort"] == "opening" else (
        f'{"an" if item["sort"][0] in "aeiou" else "a"} {item["sort"]}')
    said += f' of {item["of"]}' if item.get("of") else ""
    if item["sort"] == "order":
        print(f'Different order in {where}: line {item["old_line"]} was "{item["old"]}", '
              f'and line {item["new_line"]} says "{item["new"]}" there now.')
        return
    line = item["old_line"] or item["new_line"]
    what = "Reworded" if item["old"] and item["new"] else "Removed" if item["old"] else "Added"
    print(f"{what}: {said}, line {line} of {where}. What that changes was not compared.")
    for mark, text in (("-", item["old"]), ("+", item["new"])):
        for each in (text or "").splitlines():
            print(f"  {mark} {each}")


def _print_diff_report(report):
    print("Semantic comparison")
    print(f"Old syntax hash: {report.get('old_ast_sha256', 'unavailable')}")
    print(f"New syntax hash: {report.get('new_ast_sha256', 'unavailable')}")
    print(f"Identical syntax: {'yes' if report.get('identical_ast') else 'no'}")
    if report["identical"]:
        print("Conclusion: equivalent. The two versions are identical, apart from any comments and spacing.")
        return
    print("Conclusion: " + _DIFF_CONCLUSIONS[report["verdict"]])
    if report["not_compared"]:
        print("Not compared for every input: " + ", ".join(item["name"] for item in report["not_compared"]) + ".")
    for item in report.get("compared", []):
        status = item.get("status", "unknown")
        method = item.get("method", "unknown")
        name = item.get("shown") or item.get("name", "unnamed behavior")
        if status == "changed" and method == "symbolic":
            only = {"higher": ", and is never lower", "lower": ", and is never higher"}.get(item.get("direction"), "")
            print(f"Changed: {name}{only}. Exact examples:")
            for case in item.get("cases") or [item["witness"]]:
                print("  " + _diff_case(case))
        elif status == "changed":
            print(f"Changed in sampled runs for {name}; this is empirical, not an exact guarantee.")
            print("  " + _diff_case(item["witness"]))
        elif status == "equivalent" and method == "symbolic":
            print(f"Equivalent under the checked symbolic conditions: {name}")
        elif status == "no_difference_found":
            print(f"No difference found in sampled runs for {name}; this is not an exact guarantee."
                  + (f" {item['note']}" if item.get("stopped_runs") else ""))
        else:
            print(f"{status.replace('_', ' ').capitalize()} for {name}: {item.get('note') or item.get('message', method)}")
    for item in report.get("signature_changes", []):
        print(f"Signature change: {item.get('message', item.get('name', 'unknown'))}")
    for item in report.get("description_changes", []):
        print(f'Description change: "{item["property"]}" of {item["kind"]} was {item["old_type"] or "not there"}, '
              f'and is {item["new_type"] or "not there"} now.')
    for value in report.get("added_values", []):
        print(f"Added worked-out value: {value}")
    for value in report.get("removed_values", []):
        print(f"Removed worked-out value: {value}")
    for verb in report.get("added_verbs", []):
        print(f"Added verb: {verb}")
    for verb in report.get("removed_verbs", []):
        print(f"Removed verb: {verb}")
    for promise in report.get("broken_promises", []):
        print(f"Promise no longer holds: {promise.get('claim')} ({promise.get('new_status')})")
        if promise.get("message"):
            print("  " + promise["message"])
    for claim in report.get("unstated_promises", []):
        print(f"Promise no longer written, but it still holds: {claim}")
    for item in report["moved"]:
        print(f'Moved: {item["name"]}, from {item["old_file"] or "the main file"} to {item["new_file"] or "the main file"}.')
    for item in report["sentence_changes"]:
        _print_sentence_change(item)
    print(f"Samples: {report.get('samples', 0)}; seed: {report.get('seed', 0)}")


def _print_question_report(questions):
    if not questions:
        print("No specification questions were found.")
        return
    for item in questions:
        location = item.get("file") or "<program>"
        if item.get("line") is not None:
            location += f":{item['line']}"
        severity = item.get("severity", "question")
        print(f"{location}: [{severity}] {item.get('question', 'Review this program.')}")
        detail = item.get("detail")
        if detail:
            print(f"  {detail}")


def _print_why_report(report):
    print(f"{report.get('file', '<program>')}:{report.get('line', '?')}: {report.get('text', '')}")
    print(report.get("summary") or "No recorded reason or incident explains why this rule was added.")
    replay = report.get("replay")
    if replay:
        print(f"Replay: {replay.get('status', 'unknown')}" +
              (f" — {replay['detail']}" if replay.get("detail") else ""))
    original = report.get("original")
    if original:
        _print_original_behavior(original)


def _print_original_behavior(original):
    print(f"Before this line was last changed (commit {original['commit'][:8]}):")
    if original["status"] == "unchecked":
        print(f"  Not compared: {original['detail']}")
        return
    examples = original["examples"]
    if examples["status"] == "unchecked":
        print(f"  Examples were not compared: {examples['historical_detail'] or examples['candidate_detail']}")
    else:
        for item in examples["examples"]["repairs"]:
            print(f"  This example did not hold, and holds now: {item['example']}")
        for item in examples["examples"]["regressions"]:
            print(f"  This example held, and does not hold now: {item['example']}")
    incident = original.get("incident")
    if incident and incident["change"]:
        print(f"  The recorded incident then {incident['change']['before']}")
        print(f"  The recorded incident now {incident['change']['after']}")
    elif incident:
        print(f"  The recorded incident showed no difference (then {incident['before']['status']}, "
              f"now {incident['after']['status']}).")


def _print_removal_report(report):
    print(report.get("summary", "Removal simulation completed."))
    for promise in report.get("flipped_promises", []):
        print(f"Promise at line {promise.get('line')}: {promise.get('new_status')} — {promise.get('claim')}")
    for rule in report.get("flipped_rules", []):
        print(f"Rule at line {rule.get('line')}: no longer established — {rule.get('rule')}")
    for test in report.get("broken_tests", []):
        where = f"line {test['line']}" if test.get("line") is not None else "program"
        print(f"Example no longer holds at {where}: {test.get('sentence') or test.get('detail', '')}")
    for item in report.get("loosened", []):
        what = f'"{item["verb"]}"' if item["verb"] else "Rule at line " + str(item["line"])
        print(f"{what} {item['effect']}: {item['limit']}")
    for item in report.get("changed_values", []):
        print(f'"{item["name"]}" gives a different answer {_diff_case(item["witness"])}')
    for incident in report.get("incidents", []):
        change = incident["change"]
        if change:
            print(f"Incident {incident['path']} with the lines {change['before']}")
            print(f"Incident {incident['path']} without them {change['after']}")
        elif "output" not in incident["before"]:
            print(f"Incident {incident['path']} was not replayed: {incident['before'].get('detail')}")
        else:
            print(f"Incident {incident['path']} goes the same way without them.")
    if report.get("compile_error"):
        print(f"Compilation after removal: {report['compile_error']}")


def _print_eval_report(report):
    for warning in report.warnings:
        print(warning)
    for concept in report.concepts:
        print(f"Concept: {concept['name']} — {concept['passed_count']}/{concept['total']} cases passed; "
              f"accuracy {concept['accuracy_percent']:.1f}%.")
        if not concept.get("has_test_cases"):
            print("  No held-out cases were declared for this concept.")
        for case in concept.get("cases", []):
            status = "passed" if case["passed"] else "did not pass"
            print(f"  {status}: expected {case['expected']}, score {case['score']}, subject {case['subject']}")
    print("Evaluation passed." if report.passed else "Evaluation did not pass.")


def _print_replacement_report(report):
    print("Model replacement: " + ("approved" if report["passed"] else "refused"))
    print(f"Incumbent: {report['old_spec']}; candidate: {report['new_spec']}.")
    print(f"Held-out exact agreement: {float(report['old_accuracy'] * 100):.1f}% → "
          f"{float(report['new_accuracy'] * 100):.1f}%.")
    print(f"Client-side p95 latency: {report['old_p95_ms']:.1f} ms → {report['new_p95_ms']:.1f} ms.")
    print(f"Configured average cost per case: ${float(report['old_avg_cost_usd']):.6f} → "
          f"${float(report['new_avg_cost_usd']):.6f}.")
    for reason in report["reasons"]:
        print("  " + reason)
    for limit in report["evidence_limits"]:
        print("  Evidence limit: " + limit)
    for item in report["regressions"]:
        print(f"  Regressed case {item['index'] + 1} for {item['concept']}: expected {item['expected']}.")


def _print_challenge_report(report):
    print(f"Challenge seed: {report.get('seed', 0)}")
    if "interleaving_schedules" in report:
        print(f"Two-worker interleavings checked: {report['interleaving_schedules']}; "
              f"at most {report['interleaving_worker_depth']} calls per worker, with calls atomic.")
    for item in report.get("unsupported_actions", []):
        if "verb" in item:
            print(f"[unsupported action] line {item.get('line')}: {item['verb']} — {item['reason']}")
        else:
            print(f"[unsupported scope] {item.get('reason')}")
    for goal in report.get("immune_goals", []):
        print(f"[proved immune] line {goal.get('line')}: {goal.get('text')}")
    for exploit in report.get("exploits", []):
        print(f"[verified exploit] stage {exploit.get('stage')}, line {exploit.get('line')}: {exploit.get('goal')}")
        if exploit.get("message"):
            print(f"  {exploit['message']}")
        for step in exploit.get("steps", []):
            print(f"  {step}")
    for goal in report.get("survived_goals", []):
        print(f"{goal.get('label', '[survived challenge runs — not universally proved]')} "
              f"line {goal.get('line')}: {goal.get('text')}")
    if not report.get("exploits"):
        print("No verified exploit was found in the reported analysis.")


def test_program(program, filename, seed=None, *, as_json=False, only=()):
    """--test: report every example; 1 if one did not hold or the program stopped."""
    from . import _examples
    report = program.test_report(seed=seed, only=only)
    unmatched = bool(only) and not report.runs and not report.refused
    if as_json:
        found = _examples.as_data(report, filename)
        found["passed"] = found["passed"] and not unmatched
        print(json.dumps(found, ensure_ascii=False, indent=2))
        return 1 if report.failed or unmatched else 0
    if report.base_problem is not None:
        print(report.base_problem.render(filename), file=sys.stderr)
        return 1
    if unmatched:
        print(f"No case matches {' and '.join(only)}.", file=sys.stderr)
        return 1
    results = []
    groups = []

    def is_property_case(example):
        return "generated cases" in example.sentence.casefold()

    def add_groups(prefix, examples):
        property_cases = [example for example in examples if is_property_case(example)]
        ordinary = [example for example in examples if not is_property_case(example)]
        if ordinary:
            groups.append((f"{prefix}Examples" if prefix else "Examples", ordinary))
        if property_cases:
            groups.append((f"{prefix}Property cases" if prefix else "Property cases", property_cases))

    add_groups("", report.base)
    problems = {}
    for run in report.runs:
        title = f"Scenario: {run.title}"
        groups.append((title, []))
        add_groups("  ", run.outcomes)
        if run.problem is not None:
            told = any(one.fact == run.problem.message for one in run.outcomes)
            problems[len(groups) - 1] = "The example ended there." if told else run.problem.render(filename)
        elif not run.started:
            problems[len(groups) - 1] = "The program ended before this example began."
    for number, (label, examples) in enumerate(groups):
        print(label + ":")
        results.extend(examples)
        for example in examples:
            where = f"{example.file}, line {example.line}" if example.file else f"line {example.line}"
            if example.held:
                print(f"  {where}: holds: {example.sentence}")
            else:
                if example.fact and example.fact.startswith(f"line {example.line}: DOES NOT HOLD"):
                    prefix = f"{example.file}, " if example.file else ""
                    print(f"  {prefix}{example.fact}")
                else:
                    print(f"  {where}: DOES NOT HOLD: {example.sentence}")
                    if example.fact:
                        print(f"      {example.fact}")
        if number in problems:
            print("  STOPPED: " + problems[number].replace("\n", "\n      "))
    for block, error in report.refused:
        print(f"Scenario: {block.title}:\n  NOT RUN: " + error.render(filename).replace("\n", "\n      "))
    for text in _examples.summary_lines(report):
        print(text)
    failed = sum(not example.held for example in results)
    count = len(results)
    noun = "example" if count == 1 else "examples"
    print(f"\n{count} {noun}: {count - failed} held, {failed} did not.")
    stopped = len(problems) + len(report.refused)
    if stopped:
        print(f"This is not a full result: {stopped} {'scenario' if stopped == 1 else 'scenarios'} did not finish.")
    if only:
        print(f"Only the cases matching {' and '.join(only)} were run; {report.skipped} were left out.")
    return 1 if report.failed else 0


def write_synthesis(path, original, checked, target, proofs):
    """Put a checked body into its file, unless the file changed while it was being checked."""
    if "\r\n" in original:
        checked = checked.replace("\r\n", "\n").replace("\n", "\r\n")
    try:
        with open(path, encoding="utf-8", newline="") as handle:
            if handle.read() != original:
                print("The file changed while the body was being checked, so nothing was written.", file=sys.stderr)
                return 1
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(checked)
    except OSError:
        print("I couldn't write the checked body.", file=sys.stderr)
        return 1
    print(f"Wrote the steps of {target} to {path}: {proofs} proof obligations hold. Review them before you commit.")
    return 0


def proof_model(spec):
    """The listener a --model names, asked for the steps Lean could not find."""
    from . import models
    from ._lean_search import proof_writer
    listener = models.connect(spec)[0]
    if listener is None:
        raise models.problem("It can't write proof steps. Choose a listener that answers 'Ask the model'.")

    def listen(*question):
        try:
            return listener(*question)
        except Exception as error:
            print(f"The model could not suggest proof steps: {error}", file=sys.stderr)
            raise
    return proof_writer(listen)


def _proof_place(line, filename):
    """The line of a proof result, naming its chapter when it is not in the file that was asked about."""
    from .lexer import chapter_of
    if line is None:
        return filename
    chapter = chapter_of(line)
    return f"line {line.number}" if chapter is None else f"{chapter.file}, line {line.number}"


def prove_file(filename, source, folder,write_case=None, *, strict_guarantees=False, allow_assumptions=False, prover="simplex", proved=None, model=None, cases_json=None):
    try:
        if proved is not None:
            results, proved_rules, compiler = proved
        else:
            results, proved_rules, compiler = prove_source(source, folder, filename, prover=prover, proof_model=model)
    except EnglishError as error:
        print("\n" + error.render(filename), file=sys.stderr)
        return 1
    if current_profile() is not None:
        current_profile().proved = results, proved_rules, compiler
    promises = [r for r in results if r.rule_text is None]
    held = [r for r in promises if r.status == "holds"]
    failed = [r for r in promises if r.status == "fails"]
    unknown = [r for r in promises if r.status == "unknown"]
    rule_warns = [r for r in results if r.rule_text is not None]
    printed = False
    for r in promises:
        where = _proof_place(r.line, filename)
        sentence = r.line.text.strip() if r.line is not None else ""
        tail = f": {sentence}" if sentence else ""
        printed = True
        if r.status == "holds":
            if "never reached" in r.message:
                print(f"{where}: holds (never reached){tail}")
                if r.hint:
                    print(f"    {r.hint}")
            else:
                print(f"{where}: holds{tail}")
        elif r.status == "fails":
            print(f"{where}: DOES NOT HOLD{tail}")
            print(f"    {r.message}")
            if r.hint:
                print(f"    {r.hint}")
        else:
            print(f"{where}: CAN'T TELL{tail}")
            print(f"    {r.message}")
            if r.hint:
                print(f"    {r.hint}")
    for r in rule_warns:
        where = _proof_place(r.line, filename)
        printed = True
        print(f"{where}: RULE MAY BREAK: {r.message}")
        if r.hint:
            print(f"    {r.hint}")
    for text in proved_rules:
        printed = True
        print(f'Proved rule: "{text}"')
    unsettled = compiler.unsettled_rules
    for text in unsettled:
        printed = True
        print(f'CAN\'T TELL for every change: "{text}"')
    if cases_json:
        from ._cases import write_file
        try:
            print(write_file(cases_json, source, promises, compiler, folder=folder, name=filename))
        except OSError as error:
            print(f"I couldn't write {cases_json}: {error.strerror}.", file=sys.stderr)
            return 2
        printed = True
    if write_case:
        target = next((r for r in failed if getattr(r, "replay_transcript", None) or r.transcript), None)
        if target is not None:
            entries = getattr(target, "replay_transcript", None) or target.transcript
            with open(write_case, "w", encoding="utf-8") as handle:
                for entry in entries:
                    handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
            printed = True
            print(f"(Case written to {write_case}; run with --model replay:{write_case} to see it happen.)")
        elif failed and failed[0].counterexample:
            target = failed[0]
            where = _proof_place(target.line, filename)
            lines_out = [f"# Counterexample for {filename}, {where}: {target.message}"]
            for label, val in target.counterexample.items():
                lines_out.append(f"# {label}: {val}")
            with open(write_case, "w", encoding="utf-8") as handle:
                handle.write("\n".join(lines_out) + "\n")
            printed = True
            print(f"(Case notes written to {write_case}.)")
        else:
            printed = True
            print("(No failing case to write.)")
    if not promises and not proved_rules and not rule_warns and not unsettled:
        print(("\n" if printed else "") + "No promises or rules to check.")
        return 0
    summary = f"{len(held)} held, {len(failed)} did not hold, {len(unknown) + len(unsettled)} couldn't tell."
    if proved_rules or rule_warns:
        rule_parts = []
        if proved_rules:
            noun = "rule" if len(proved_rules) == 1 else "rules"
            rule_parts.append(f"{len(proved_rules)} {noun} proved")
        if rule_warns:
            noun = "rule" if len(rule_warns) == 1 else "rules"
            rule_parts.append(f"{len(rule_warns)} {noun} may break")
        summary += " " + ", ".join(rule_parts) + "."
    print(("\n" if printed else "") + summary)
    if compiler.unfinished:
        print("Some steps are still to be written, so this is not a release certificate. "
              "--check --partial says which results rest on them.")
    decls = getattr(compiler, "declassifications", ())
    if decls:
        print("\nDeclassification Ledger:")
        for entry in decls:
            print(f'  line {entry["line"]}: released "{entry["name"]}" because "{entry["reason"]}"')
    has_conditional = any(getattr(r, "assumptions", ()) for r in promises)
    if has_conditional:
        print("\nAssumptions:")
        assump_map = getattr(compiler, "assumptions", {})
        for aname in sorted({a for r in promises for a in getattr(r, "assumptions", ())}):
            adef = assump_map.get(aname)
            detail = adef.prose if (adef and adef.prose) else (adef.cond_text if adef else "")
            print(f'  - {aname}: {detail}')
    if strict_guarantees and _strict_guarantee_violation(compiler, [r for r in promises if getattr(r, "assumptions", ())], allow_assumptions):
        print("Strict guarantees refused conditional proofs or declassifications.", file=sys.stderr)
        return 1
    return 1 if (failed or unknown) else 0


def _strict_guarantee_violation(compiler, conditional_items, allow_assumptions):
    decls = list(getattr(compiler, "declassifications", ()))
    assump_names = set()
    for item in conditional_items or ():
        if isinstance(item, dict):
            assump_names.update(item.get("assumptions") or ())
        else:
            assump_names.update(getattr(item, "assumptions", ()) or ())
    if not assump_names and not decls:
        return False
    if allow_assumptions is None:
        return True
    if allow_assumptions == "*":
        return False
    try:
        with open(allow_assumptions, encoding="utf-8") as handle:
            allowed = {line.strip().lower() for line in handle if line.strip() and not line.strip().startswith("#")}
    except OSError:
        return True
    for name in assump_names:
        if name.lower() not in allowed:
            return True
    for d in decls:
        if d.get("name", "").lower() not in allowed and d.get("reason", "").lower() not in allowed:
            return True
    return False


def lint_file(filename, source, as_json, folder=None, *, style="mixed"):
    """Print every problem in the program. 1 if there is an error, otherwise 0."""
    problems = lint(source, folder, filename)
    errors = sum(1 for p in problems if p.kind == "error")
    style_items = _style_report_items(source, style)
    if as_json:
        combined = [p.as_dict() for p in problems] + style_items
        combined.sort(key=lambda item: (item.get("line", 0), item.get("col") if item.get("col") is not None else -1))
        print(json.dumps(combined, ensure_ascii=False, indent=2))
        return 1 if errors else 0
    for problem in problems:
        print(problem.render(filename))
        print()
    for item in style_items:
        where = f"{filename}, line {item['line']}"
        print(f"{where}: [notation style] {item['message']}")
        if item.get("hint"):
            print(f"    {item['hint']}")
        print()
    from ._languages import detect_language
    print(tally(problems, language=detect_language(source)))
    return 1 if errors else 0


def _style_report_items(source, style):
    if style == "mixed":
        return []
    from ._math_notation import style_findings
    from .lexer import read_source
    parsed = read_source(source, problems=[], math_symbols=True)
    found = []

    def visit(line):
        for item in style_findings(line.tokens, style):
            replacement = f'Rewrite as "{item.replacement}".' if item.replacement else None
            found.append({
                "line": line.number,
                "col": item.start,
                "width": max(1, item.end - item.start),
                "kind": "warning",
                "message": item.message,
                "hint": replacement,
                "sentence": line.text,
                "spelling": item.spelling,
                "replacement": item.replacement,
                "file": None,
                "category": "style",
                "rule": None,
                "see": None,
                "fix": None,
            })
        for child in line.children:
            visit(child)

    for line in parsed:
        visit(line)
    return found


def _with_proof_profile(parser, args, argv):
    """Prove the program from the start while counting the work, then show the counts after the usual answer."""
    from contextlib import nullcontext, redirect_stdout
    from io import StringIO
    from ._proof_profile import profiling, render, report
    if not args.proof_profile:
        parser.error("--proof-work-limit needs --proof-profile")
    if not args.prove or not args.file or args.watch or args.proof_cache is not None or args.explain_cache:
        parser.error("--proof-profile needs --prove and a program file, and always proves from the start")
    if args.proof_work_limit is not None and args.proof_work_limit < 1:
        parser.error("--proof-work-limit needs a whole number of at least 1")
    with profiling(args.proof_work_limit) as profile:
        with redirect_stdout(StringIO()) if args.json else nullcontext():
            status = main(argv)
    if profile.proved is None:
        return status
    if profile.is_stopped:
        status = status or 1
    results, _, compiler = profile.proved
    told = report(profile, results, compiler.unsettled_rules, args.file)
    print(json.dumps(told, ensure_ascii=False, indent=2) if args.json else "\n" + render(told))
    return status


def _with_proof_cache(parser, args, argv):
    """Do the rest of the command with the chosen folder of proofs, or with none."""
    from ._proof_cache import chosen, explained
    if args.proof_cache is not None and args.no_proof_cache:
        parser.error("choose --proof-cache or --no-proof-cache, not both")
    if args.explain_cache and not args.prove:
        parser.error("--explain-cache needs --prove")
    with chosen(args.proof_cache, off=args.no_proof_cache) as kept:
        status = main(argv)
    if args.explain_cache:
        print("\nEvidence:")
        for sentence in explained(kept):
            print(f"  {sentence}")
    return status


def command():
    from ._proof_cache import kept_proofs
    with kept_proofs():
        return main()


if __name__ == "__main__":
    sys.exit(command())
