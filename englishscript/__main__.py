"""Command line:  python -m englishscript [FILE] [--explain | --check | --lint [--json] | --test | --trace]
[--model SPEC]"""
import argparse
import json
import os
import sys

from . import EnglishError, __version__, build_app_file, compile_source, explain, lint, prove_source
from .app_builder import DEFAULT_PYODIDE_URL
from .linter import tally
from .tour import tour


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(
        prog="python -m englishscript",
        description="Run a program written in EnglishScript. With no file, takes you on a tour.",
    )
    parser.add_argument("--version", action="version", version=f"EnglishScript {__version__}")
    parser.add_argument("file", nargs="?", help="a .english file")
    parser.add_argument("--explain", action="store_true", help="show how each sentence was read; don't run it")
    parser.add_argument("--check", action="store_true", help="compile only; don't run it")
    parser.add_argument("--prove", action="store_true", help="check every promise and never/always rule; don't run it")
    parser.add_argument("--prover", choices=("simplex", "lean", "auto"), default="simplex",
                        help="with --prove or --certificate: choose built-in simplex, Lean 4, or auto escalation")
    parser.add_argument("--emit-lean", metavar="FILE",
                        help="compile and emit a core Lean 4 module for the program's definitions and promises")
    parser.add_argument("--write-case", metavar="FILE", help="with --prove: write the first failing counterexample transcript")
    parser.add_argument("--lint", action="store_true",
                        help="list every problem, with advice and warnings; don't run it")
    parser.add_argument("--json", action="store_true", help="with --lint: the problems as JSON")
    parser.add_argument("--test", action="store_true",
                        help="check every 'For example', saying nothing else, asking nothing and writing no file")
    parser.add_argument("--trace", action="store_true", help="say each sentence as it is carried out")
    parser.add_argument("--seed", metavar="VALUE", help="seed for the random library (whole number or text)")
    parser.add_argument("--model", metavar="SPEC",
                        help="who answers 'Ask the model' and 'Judge' (see englishscript/models.py); "
                             "without it, nothing is listening. --test never connects one")
    parser.add_argument("--web", nargs="*", metavar="HOST",
                        help="open the web to the program: named hosts, or every public address with no host given")
    parser.add_argument("--web-key", action="append", default=[], metavar="HOST=ENVVAR",
                        help="send the bearer key from ENVVAR with requests to HOST")
    parser.add_argument("--build-app", metavar="HTML",
                        help="compile, prove and package the program into a single HTML file backed by Pyodide WASM")
    parser.add_argument("--build-static", metavar="DIR",
                        help="compile, prove and render a zero-JavaScript static site into DIR")
    parser.add_argument("--build-web", metavar="DIR",
                        help="compile, prove and emit a standalone HTML/CSS/JS web app into DIR")
    parser.add_argument("--ai-proxy", metavar="URL",
                        help="with --build-web: server endpoint URL for browser AI calls")
    parser.add_argument("--certificate", action="store_true",
                        help="emit a tiered Guarantee Certificate (Tier 1/2/3) for the program")
    parser.add_argument("--format", default="markdown", metavar="FMT",
                        help="output format (markdown, json, openapi, mcp-tools)")
    parser.add_argument("--strict-guarantees", action="store_true",
                        help="with --prove or --certificate: exit non-zero if any guarantee relies on an assumption or declassification")
    parser.add_argument("--allow-assumptions", nargs="?", const="*", default=None, metavar="FILE",
                        help="with --strict-guarantees: allow all assumptions, or only those listed in FILE")
    parser.add_argument("--pyodide", default=DEFAULT_PYODIDE_URL, metavar="URL_OR_PATH",
                        help="with --build-app: Pyodide WASM base URL or local directory path")
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    program_args = []
    if "--" in raw_argv:
        sep = raw_argv.index("--")
        program_args = raw_argv[sep + 1:]
        raw_argv = raw_argv[:sep]
    args = parser.parse_args(raw_argv)
    if args.json and not args.lint:
        parser.error("--json goes with --lint")
    if args.write_case and not args.prove:
        parser.error("--write-case goes with --prove")
    if args.prover != "simplex" and not (args.prove or args.certificate):
        parser.error("--prover goes with --prove or --certificate")

    if not args.file:
        tour()
        return 0
    try:
        with open(args.file, encoding="utf-8") as handle:
            source = handle.read()
    except OSError as error:
        print(f"I couldn't open {args.file}: {error.strerror}.", file=sys.stderr)
        return 1
    folder = os.path.dirname(args.file) or "."  # its chapters are beside it
    if args.lint:
        return lint_file(args.file, source, args.json, folder)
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
    if args.certificate:
        from .describe import build_certificate, render_certificate
        rc = 0
        try:
            proved = prove_source(source, folder, args.file, prover=args.prover)
            results, proved_rules, comp = proved
            if args.prove:
                rc = prove_file(args.file, source, folder, args.write_case,
                                strict_guarantees=args.strict_guarantees, allow_assumptions=args.allow_assumptions,
                                prover=args.prover, proved=proved)
            cert = build_certificate(source, folder=folder, name=args.file, prover=args.prover, proved=proved)
            print(render_certificate(cert, fmt=args.format))
        except EnglishError as error:
            print("\n" + error.render(args.file), file=sys.stderr)
            return 1
        bad_proofs = [r for r in results if r.rule_text is None and r.status in ("fails", "unknown")]
        if bad_proofs:
            for r in bad_proofs:
                where = f"line {r.line.number}" if r.line is not None else args.file
                print(f"{where}: {r.message}", file=sys.stderr)
            rc = 1
        if args.strict_guarantees and _strict_guarantee_violation(comp, cert.conditional, args.allow_assumptions):
            print("Strict guarantees refused conditional claims or declassifications.", file=sys.stderr)
            return 1
        return rc
    if args.prove:
        return prove_file(args.file, source, folder, args.write_case,
                          strict_guarantees=args.strict_guarantees, allow_assumptions=args.allow_assumptions,
                          prover=args.prover)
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
    if args.build_app:
        try:
            out_path = build_app_file(args.file, args.build_app, pyodide_url=args.pyodide)
        except EnglishError as error:
            print("\n" + error.render(args.file), file=sys.stderr)
            return 1
        print(f"Built {out_path} ({out_path.stat().st_size:,} bytes).")
        return 0
    try:
        if args.explain:
            print(explain(source, folder, args.file))
            return 0
        program = compile_source(source, folder, args.file)
        if args.check:
            print("Every sentence reads one way. Nothing was run.")
            return 0
        seed_val = None
        if args.seed is not None:
            raw_s = args.seed.strip()
            seed_val = int(raw_s) if (raw_s.isdigit() or (raw_s.startswith("-") and raw_s[1:].isdigit())) else args.seed
        if args.test:
            return test_program(program, args.file, seed=seed_val)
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
        world = program.run(
            trace=trace, model=model, judge=judge, judges=judges,
            simulated=replaying, web=web_handler,
            cli_args=program_args, blocked_env=blocked_env, seed=seed_val,
        )
        sys.stdout.flush()
        if world.examples:
            noun = "example" if world.examples == 1 else "examples"
            print(f"\n({world.examples} {noun} checked.)", file=sys.stderr)
        return world.exit_status
    except EnglishError as error:
        sys.stdout.flush()
        print("\n" + error.render(args.file), file=sys.stderr)
        return 1
    except KeyboardInterrupt:  # Ctrl+C while the program waits for a reply
        print()
        return 130


def test_program(program, filename, seed=None):
    """--test: report every example; 1 if one did not hold or the program stopped."""
    try:
        results = program.test(seed=seed)
    except EnglishError as error:
        print(error.render(filename), file=sys.stderr)
        return 1
    failed = 0
    for example in results:
        where = f"{example.file}, line {example.line}" if example.file else f"line {example.line}"
        if example.held:
            print(f"{where}: holds: {example.sentence}")
        else:
            failed += 1
            if example.fact and example.fact.startswith(f"line {example.line}: DOES NOT HOLD"):
                prefix = f"{example.file}, " if example.file else ""
                print(f"{prefix}{example.fact}")
            else:
                print(f"{where}: DOES NOT HOLD: {example.sentence}")
                if example.fact:
                    print(f"    {example.fact}")
    count = len(results)
    noun = "example" if count == 1 else "examples"
    print(f"\n{count} {noun}: {count - failed} held, {failed} did not.")
    return 1 if failed else 0


def prove_file(filename, source, folder, write_case=None, *, strict_guarantees=False, allow_assumptions=False, prover="simplex", proved=None):
    try:
        if proved is not None:
            results, proved_rules, compiler = proved
        else:
            results, proved_rules, compiler = prove_source(source, folder, filename, prover=prover)
    except EnglishError as error:
        print("\n" + error.render(filename), file=sys.stderr)
        return 1
    promises = [r for r in results if r.rule_text is None]
    held = [r for r in promises if r.status == "holds"]
    failed = [r for r in promises if r.status == "fails"]
    unknown = [r for r in promises if r.status == "unknown"]
    rule_warns = [r for r in results if r.rule_text is not None]
    printed = False
    for r in promises:
        where = f"line {r.line.number}" if r.line is not None else filename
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
        where = f"line {r.line.number}" if r.line is not None else filename
        printed = True
        print(f"{where}: RULE MAY BREAK: {r.message}")
        if r.hint:
            print(f"    {r.hint}")
    for text in proved_rules:
        printed = True
        print(f'Proved rule: "{text}"')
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
            where = f"line {target.line.number}" if target.line is not None else filename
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
    if not promises and not proved_rules and not rule_warns:
        print(("\n" if printed else "") + "No promises or rules to check.")
        return 0
    summary = f"{len(held)} held, {len(failed)} did not hold, {len(unknown)} couldn't tell."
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


def lint_file(filename, source, as_json, folder=None):
    """Print every problem in the program. 1 if there is an error, otherwise 0."""
    problems = lint(source, folder, filename)
    errors = sum(1 for p in problems if p.kind == "error")
    if as_json:
        print(json.dumps([p.as_dict() for p in problems], ensure_ascii=False, indent=2))
        return 1 if errors else 0
    for problem in problems:
        print(problem.render(filename))
        print()
    print(tally(problems))  # at the foot, as a teacher writes it
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
