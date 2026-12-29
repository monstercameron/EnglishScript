from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

from . import _reduce_tree as tree
from .lexer import EnglishError, sentence_on

VERSION = 1
MOST = 20
CHECKED = ("interpreter", "c11", "llvm", "web", "static")
USUAL = ("interpreter", "c11", "llvm", "web")
TITLES = {"interpreter": "Interpreter", "c11": "Native C11", "llvm": "Native LLVM", "web": "Web app", "static": "Static site"}
_PAGE_GAP = "What the page shows is known only by running the program, so private or hidden text on it is checked by the build."


class Sources:
    def __init__(self, program):
        self.program = program
        compiler = program.compiler
        self.main = compiler.main
        self.tops = {}
        self.order = []
        for unit in (compiler.main, *compiler.chapters.values()):
            for top in tree.parse(unit.file, unit.source or "", 1):
                if top.text and not top.text.startswith("#"):
                    self.order.append((unit.file, top))
                    self.tops.update({(unit.file, node.id): (unit.file, top) for node in top.every()})

    def file(self, line):
        return getattr(getattr(line, "unit", None), "file", None) or self.main.file

    def place(self, line):
        if line is None:
            return {"file": None, "line": None, "sentence": None, "used_from": []}
        number, text = line.number, line.text
        origin = line.original_at(None) if line.source_map is not None else None
        if origin is not None:
            number, text = origin.line, line.source_map.line_text(origin.line) or text
        used, unit = [], getattr(line, "unit", None)
        while unit is not None and unit.used_at is not None and len(used) < 50:
            used.append({"file": self.file(unit.used_at), "line": unit.used_at.number, "sentence": unit.used_at.text.strip()})
            unit = unit.used_at.unit
        return {"file": self.file(line), "line": number, "sentence": text.strip(), "used_from": used}

    def without(self, steps, place):
        blamed = self.tops.get((place["file"], place["line"]))
        if blamed is None:
            return None
        gone = {(blamed[0], blamed[1].id)}
        if place["used_from"]:
            entry = place["used_from"][-1]
            files = {place["file"], *(used["file"] for used in place["used_from"][:-1])}
            gone |= {(file, top.id) for file, top in self.order if file in files}
            gone.add((entry["file"], entry["line"]))
        names = set().union(*(tree.defined(node) for file, top in self.order if (file, top.id) in gone for node in top.every()))
        grown = True
        while grown:
            grown = False
            for file, top in self.order:
                if (file, top.id) not in gone and names & set().union(*(tree.words(node.text) for node in top.every())):
                    gone.add((file, top.id))
                    names |= set().union(*(tree.defined(node) for node in top.every()))
                    grown = True
        kept = []
        for step in steps:
            line = getattr(step, "line", None)
            where = self.place(line)
            top = self.tops.get((where["file"], where["line"]))
            if top is None or (top[0], top[1].id) not in gone:
                kept.append(step)
        return (kept, len(gone) > 1) if len(kept) < len(steps) else None


def blocker(sources, error):
    line = getattr(error, "line", None)
    message = getattr(error, "message", None) or str(error)
    return {**sources.place(line), "message": message, "hint": getattr(error, "hint", None)}


def collect(program, sources, build, kinds):
    from .compiler import Program
    found, steps, hidden = [], list(program.steps), False
    while len(found) < MOST:
        try:
            build(Program(steps, program.notes, program.compiler))
            return found, not hidden, None
        except kinds as error:
            item = blocker(sources, error)
        except Exception as error:
            return found, False, None if found else f"The check itself failed with {type(error).__name__}, so nothing is known."
        if item in found:
            return found, False, None
        found.append(item)
        rest = sources.without(steps, item) if item["line"] is not None else None
        if rest is None:
            return found, False, None
        steps, hidden = rest[0], hidden or rest[1]
    return found, False, None


def result(target, status, **more):
    return {"target": target, "source_check": status, "blockers": [], "more_blockers_possible": False, "unchecked": [],
            "configuration": [], "toolchain": {"status": "not needed", "tool": None, "message": None},
            "built": False, "ran": False, **more}


def toolchain():
    from .native.build import NativeBuildError, _find_compiler
    try:
        return {"status": "found", "tool": " ".join(_find_compiler(None)), "message": "Found, but not run."}
    except NativeBuildError as error:
        return {"status": "unavailable", "tool": None, "message": str(error)}


def native(target, program, sources, path):
    from .native import cli
    from .native.c11 import C11EmissionError
    from .native.ir import IRValidationError, UnsupportedSemanticsError
    from .native.llvm import LLVMEmissionError
    options = SimpleNamespace(backend=target, workers=0, optimize="O0", emit_object=None, report_perf=False)

    def build(program):
        module = cli._lower(options, program, path)
        if module is None:
            cli._whole_program(program, str(path))
        else:
            cli._emit(module, target)
    found, whole, unknown = collect(program, sources, build, (UnsupportedSemanticsError, C11EmissionError, LLVMEmissionError,
                                                              IRValidationError))
    for item in found:
        item["message"] = item["message"].replace(f" at {path}:{item['line']}", "")
    return result(target, "unknown" if unknown else "blocked" if found else "passed", blockers=found,
                  more_blockers_possible=bool(found) and not whole, unchecked=[unknown] if unknown else [],
                  toolchain=toolchain())


def browser(target, program, sources, source, ai_proxy):
    from . import web_targets
    from .runtime import World
    texts = web_targets._all_source_texts(program, source)
    if target == "static":
        errors = list(web_targets.static_blockers(program, texts))
    else:
        errors = list(web_targets.web_app_blockers(program, texts, ai_proxy or "/provider"))
    found = []
    for error in errors:
        item = blocker(sources, error)
        if item not in found:
            found.append(item)
    configuration, unknown, whole = [], None, True
    if target == "web":
        if not ai_proxy and web_targets._has_ai_calls(program, texts)[0]:
            configuration.append({**sources.place(web_targets._ai_line(program, texts)),
                                  "message": "A page never holds a model's key, so this needs the address of a provider: --ai-proxy URL."})
        if not found:
            found, whole, unknown = collect(
                program, sources, lambda program: web_targets._compile_web_app_js(
                    program, World(out=lambda text: None, seed=0), ai_proxy=ai_proxy or "/provider"), EnglishError)
        else:
            whole = False
    status = "unknown" if unknown else "blocked" if found else "passed"
    return result(target, status, blockers=found[:MOST], more_blockers_possible=bool(found) and not whole,
                  unchecked=[*([unknown] if unknown else []), *([_PAGE_GAP] if status == "passed" else [])],
                  configuration=configuration)


def refused(source, folder, name, error, read=None):
    from .linter import lint
    problems = [problem for problem in lint(source, folder, name, read=read) if problem.kind == "error"]
    if not problems:
        line = error.line
        return [{"file": getattr(getattr(line, "unit", None), "file", None) or Path(name).name, "line": line.number if line else None,
                 "sentence": sentence_on(line) if line else None, "used_from": [], "message": error.message, "hint": error.hint}]
    return [{"file": data["file"] or Path(name).name, "line": data["line"], "sentence": (data["sentence"] or "").strip(),
             "used_from": [], "message": data["message"], "hint": data["hint"]}
            for data in (problem.as_dict() for problem in problems[:MOST])]


def entry_of(path):
    path = Path(path)
    if path.is_dir() or path.name.casefold() == "project.english":
        from .project import ProjectError, load_project
        project = load_project(path if path.is_dir() else path.parent)
        if "main" not in project.programs:
            raise ProjectError("The project has no main program.")
        return project.programs["main"]
    return path


def check(path, targets=USUAL, *, ai_proxy=None, triple=None, read=None):
    from . import compile_source
    from ._proof_cache import no_kept_proofs
    entry = entry_of(path)
    source = read(entry) if read else None
    if source is None:
        source = entry.read_text(encoding="utf-8")
    folder = str(entry.parent)
    report = {"kind": "englishscript.targets", "version": VERSION, "entry": entry.name, "cross_target": triple, "targets": []}
    with no_kept_proofs():
        try:
            program, problems = compile_source(source, folder, str(entry), read=read), []
        except EnglishError as error:
            program, problems = None, refused(source, folder, str(entry), error, read)
        sources = Sources(program) if program else None
        for target in targets:
            if target not in CHECKED:
                found = result(target, "unknown", unchecked=["There is no check for this target, so nothing is known about it."])
            elif program is None:
                found = result(target, "blocked", blockers=problems, toolchain=toolchain() if target in ("c11", "llvm") else
                               result(target, "")["toolchain"])
            elif target == "interpreter":
                found = result(target, "passed")
            elif target in ("c11", "llvm"):
                found = native(target, program, sources, entry)
                if triple:
                    found["unchecked"].append(f"Nothing was built for {triple} or run on it. Only the source was checked.")
            else:
                found = browser(target, program, sources, source, ai_proxy)
            report["targets"].append(found)
    if program is not None:
        report["needs"] = needs(program, source)
        report["permissions"] = dict(getattr(program.compiler.project, "permissions", None) or {})
    return report


def needs(program, source):
    from . import prover, web_targets
    compiler = program.compiler
    asked = web_targets._has_ai_calls(program, web_targets._all_source_texts(program, source))
    person = any(isinstance(sym, prover.SAsk) and getattr(sym, "source", "") != "model"
                 for sym in web_targets._all_program_syms(program))
    found = [("a model or judge", asked[0]), ("someone to answer questions", person),
             ("web access", bool(compiler.uses_web()))]
    return [name for name, wanted in found if wanted] + [f"the {name} library" for name in compiler.libraries]


def rendered(report):
    lines = [f"Source check of {report['entry']}. Nothing was built or run."]
    shown = next((item["blockers"] for item in report["targets"] if item["target"] == "interpreter"), None)
    for item in report["targets"]:
        title = TITLES.get(item["target"], item["target"])
        status = {"passed": "source check passed", "unknown": "unknown",
                  "blocked": f"{len(item['blockers'])} blocker{'s' * (len(item['blockers']) != 1)} in the source"}[item["source_check"]]
        if item["configuration"]:
            status += " · needs a provider"
        if item["toolchain"]["status"] == "unavailable":
            status += " · local toolchain unavailable"
        lines.append(f"{title:<13} {status}")
        if item["target"] != "interpreter" and shown == item["blockers"] != []:
            lines.append("  These are the interpreter's, given above.")
            continue
        for each in (*item["blockers"], *item["configuration"]):
            where = f"{each['file']}, line {each['line']}: {each['sentence']}" if each["line"] is not None else "The whole program"
            lines += [f"  {where}", f"    {each['message']}"]
            if each.get("hint"):
                lines += [f"    {line}" for line in each["hint"].splitlines()]
            lines += [f"    Used from {used['file']}, line {used['line']}: {used['sentence']}" for used in each["used_from"]]
        if item["more_blockers_possible"]:
            lines.append("  There may be more, which these hide.")
        if item["toolchain"]["status"] == "unavailable":
            lines.append(f"  {item['toolchain']['message']}")
        lines += [f"  Not checked: {gap}" for gap in item["unchecked"]]
    if report.get("needs"):
        lines.append("To run, it also needs " + ", ".join(report["needs"]) + ".")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m englishscript targets",
        description="Say which build targets the source of a program fits, without building or running anything.")
    parser.add_argument("source", nargs="?", default=".", help="a .english file, a project folder, or project.english")
    parser.add_argument("--for", dest="targets", default=",".join(USUAL), metavar="NAMES",
                        help=f"targets, with commas between them: {', '.join(CHECKED)}")
    parser.add_argument("--ai-proxy", metavar="URL", help="the provider address a web app would use")
    parser.add_argument("--target", metavar="TRIPLE", help="the machine a native build would be for")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    names = tuple(dict.fromkeys(re.split(r"[,\s]+", args.targets.strip().casefold())))
    try:
        report = check(args.source, names, ai_proxy=args.ai_proxy, triple=args.target)
    except (OSError, UnicodeError, ValueError) as error:
        print(f"I couldn't check {args.source}: {getattr(error, 'strerror', None) or error}", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else rendered(report))
    return 1 if any(item["source_check"] == "blocked" for item in report["targets"]) else 0
