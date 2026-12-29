from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import _reduce_tree as tree
from . import _shown
from ._command_line import line_of, recorded_answers

FAILURE = "englishscript.failure"
REDUCTION = "englishscript.reduction"
VERSION = 1
_LINES = re.compile(r"(?:([\w./ -]+?\.english), )?\blines? (\d+(?:(?:, and |, | and )\d+)*)")
_DIGITS = re.compile(r"\d+(?:[,.]\d+)*")
_EXACT = ("example", "says", "asks")
_REFUSED = ("diagnostic", "proof")
_MAYBE_RIGHT = ("What was kept is a refusal, and it may be right about this smaller program. If it was wrong about yours, "
                "check that it still is, and use --keep LINE for each line that makes the program right.")
_CREDENTIAL = re.compile(r"\b(?:sk|pk|ghp|gho|xox[abp])[-_][A-Za-z0-9_-]{12,}|\bAKIA[0-9A-Z]{16}\b|\bgithub_pat_\w{20,}|"
                         r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
_SYSTEM = ("/dev/", "/etc/", "/usr/", "/System/", "/Library/", "/private/etc/", "/private/var/db/", "/proc/", "/sys/")
_RUNNER = ("import sys; sys.path[0] = sys.argv[1]; from englishscript import _reduce_worker as worker; "
           "getattr(worker, sys.argv[2])()")


class ReductionError(Exception):
    pass


@dataclass
class Options:
    phase: str
    seed: object = None
    replay: str | None = None
    reply: str | None = None
    seconds: float = 30

    def shown(self):
        return {"phase": self.phase, "seed": self.seed, "replay": self.replay, "reply": self.reply}


@dataclass
class Reduction:
    program: tree.Program
    trials: int = 0
    status: str = "complete"
    kept: tuple = ()
    opened: list = field(default_factory=list)


def compiler_build(package):
    digest = hashlib.sha256()
    for path in sorted(package.rglob("*.py")):
        digest.update(str(path.relative_to(package)).encode() + b"\0" + path.read_bytes() + b"\0")
    from . import __version__
    return {"version": __version__, "sha256": digest.hexdigest()}


class Bench:
    def __init__(self, entry, options, package=None):
        self.entry, self.options = entry, options
        self.home = Path(os.path.realpath(tempfile.mkdtemp(prefix="englishscript-reduce-")))
        self.server = None
        self.count = itertools.count(1)
        try:
            source = Path(package) if package else Path(__file__).parent
            root = self.home / "compiler"
            shutil.copytree(source, root / "englishscript")
            for name in ("runtime", "lean"):
                if (source.parent / name).is_dir():
                    shutil.copytree(source.parent / name, root / name, ignore=shutil.ignore_patterns("__pycache__"))
            self.root = root
            self.build = compiler_build(root / "englishscript")
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        self._stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def _stop(self):
        if self.server is not None:
            self.server.kill()
            self.server.communicate()
            self.server = None

    def _start(self, how, seed="0"):
        environment = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "LANG", "LC_ALL") if key in os.environ}
        environment |= {"HOME": str(self.home), "TMPDIR": str(self.home), "TEMP": str(self.home), "TMP": str(self.home),
                        "PYTHONHASHSEED": seed, "PYTHONUTF8": "1"}
        return subprocess.Popen([sys.executable, "-c", _RUNNER, str(self.root), how], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=self.root, env=environment,
                                text=True, encoding="utf-8")

    def request(self, folder, writable=True, phase=None):
        return {"folder": str(folder), "entry": self.entry, "writable": writable, "seconds": self.options.seconds,
                **self.options.shown(), **({"phase": phase} if phase else {})}

    def clean(self, folder, *, writable=True, phase=None, hash_seed="0"):
        process = self._start("once", hash_seed)
        try:
            answer, _ = process.communicate(json.dumps(self.request(folder, writable, phase)) + "\n",
                                            timeout=self.options.seconds + 15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            return {"stopped": "timeout"}
        if process.returncode < 0:
            return {"stopped": f"signal {-process.returncode}"}
        return json.loads(answer) if answer else {"stopped": "no result"}

    def write(self, program, folder=None):
        if folder is None:
            folder = self.home / f"trial-{next(self.count)}"
        folder.mkdir()
        texts = {name: text.encode() for name, text in program.render().items()}
        for name, data in {**texts, **program.others}.items():
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return folder

    def trial(self, program, *, clean=False, hash_seed="0"):
        folder = self.write(program)
        try:
            if clean or not hasattr(os, "fork"):
                result = self.clean(folder, hash_seed=hash_seed)
            else:
                if self.server is None:
                    self.server = self._start("serve")
                try:
                    self.server.stdin.write(json.dumps(self.request(folder)) + "\n")
                    self.server.stdin.flush()
                    answer = self.server.stdout.readline()
                except BrokenPipeError:
                    answer = ""
                if not answer:
                    self._stop()
                    raise ReductionError("The compiler could not be started for a trial.")
                result = json.loads(answer)
            for key in ("opened", "missing"):
                result[key] = [os.path.relpath(path, folder).replace(os.sep, "/")
                               if tree_inside(path, folder) else path for path in result.get(key, ())]
            return result
        finally:
            shutil.rmtree(folder, ignore_errors=True)


def tree_inside(path, folder):
    return os.path.realpath(path).startswith(os.path.realpath(folder) + os.sep)


def observations(result):
    if "stopped" in result:
        return [{"kind": "crash", "phase": "any", "code": result["stopped"], "message": "", "where": None, "at": None,
                 "callers": [], "scenario": None}]
    return result["found"]


def signature(found, program, entry):
    at = found["at"]
    here = at["file"] or entry if at else entry

    def place(position):
        return program.at({**position, "file": position["file"] or entry}) if position else None

    def lines(match):
        file = match[1] or here
        return "<" + " ".join(str(program.at({"file": file, "line": int(number)}))
                              for number in re.findall(r"\d+", match[2])) + ">"
    message = found["message"]
    if found["kind"] not in _EXACT:
        pieces, last = [], 0
        for match in _LINES.finditer(message):
            pieces += [_DIGITS.sub("#", message[last:match.start()]), lines(match)]
            last = match.end()
        message = "".join([*pieces, _DIGITS.sub("#", message[last:])])
    return (found["kind"], found["phase"], found["code"], message, place(at),
            at["span"] if at and found["phase"] == "check" else None, found.get("where"), found["scenario"],
            tuple(place(caller) for caller in found["callers"]))


class Reducer:
    def __init__(self, bench, program, target, *, limit, keep=(), guarded=()):
        self.bench, self.target, self.limit = bench, target, limit
        self.best = program
        self.trials = 0
        self.exhausted = False
        self.seen = {self._key(program)}
        self.opened = []
        self.anchor = {target[4], *target[8]} - {None}
        self.unchanged = self.anchor | set(keep) | set(guarded)
        named = {node.id for node in program.every() if re.match(r"There (?:is|are)\b", node.text, re.I)}
        self.fixed = self.anchor | set(keep) | set(guarded) - named
        self.guarded = frozenset(guarded)
        self.last = None

    @staticmethod
    def _key(program):
        return json.dumps([program.render(), sorted(program.others)])

    def holds(self, result, program):
        return any(signature(found, program, self.bench.entry) == self.target for found in observations(result))

    def attempt(self, program):
        key = self._key(program)
        if key in self.seen:
            return False
        if self.trials >= self.limit:
            self.exhausted = True
            return False
        self.seen.add(key)
        self.trials += 1
        self.last = self.bench.trial(program)
        if not self.holds(self.last, program):
            return False
        self.best, self.opened = program, self.last["opened"] if "opened" in self.last else []
        return True

    def attempt_removing(self, ids, repairs):
        ids = set(ids)
        while True:
            candidate = self.best.without(ids)
            if self.attempt(candidate):
                return True
            if self.exhausted or not repairs or self.last is None:
                return False
            blamed = next((signature(found, candidate, self.bench.entry)[4] for found in observations(self.last)
                           if found["kind"] == "diagnostic"), None)
            self.last = None
            if blamed is None or self.protects(blamed):
                return False
            ids.add(blamed)
            repairs -= 1

    def protects(self, id_):
        node = next((node for node in self.best.every() if node.id == id_), None)
        return node is None or any(child.id in self.fixed for child in node.every())

    def level(self, depth):
        parents = self.best.parents()
        return [node.id for node in self.best.every() if len(parents[node.id]) == depth and not self.protects(node.id)]

    def remove_level(self, depth):
        changed = False
        size = max(1, len(self.level(depth)) // 2)
        while not self.exhausted:
            nodes = self.level(depth)
            end = len(nodes)
            while end > 0 and not self.exhausted:
                chunk = nodes[max(0, end - size):end]
                present = {node.id for node in self.best.every()}
                chunk = [id_ for id_ in chunk if id_ in present]
                if chunk and self.attempt_removing(chunk, 8 if len(chunk) < 3 else 3):
                    changed = True
                end -= size
            if size == 1:
                return changed
            size = max(1, size // 2)
        return changed

    def unwrap(self):
        changed = False
        layout = self.target[0] == "diagnostic" and self.target[5] is None and self.target[1] == "check"
        for node in [node for node in self.best.every() if node.children]:
            if self.exhausted:
                break
            if node.id in self.fixed or any(child.id in self.guarded for child in node.every()) or layout and any(child.id in self.anchor for child in node.every()):
                continue
            changed |= self.attempt(self.best.unwrapped(node.id))
        return changed

    def prune_files(self):
        unused = {file for file in (*self.best.files, *self.best.others)
                  if file != self.bench.entry and self.opened and file not in self.opened}
        changed = bool(unused) and self.attempt(self.best.without_files(unused))
        for file in list(self.best.others):
            changed |= self.attempt(self.best.without_files({file}))
        return changed

    def simplify(self):
        changed = False
        for old in tree.literals(self.best, self.unchanged):
            for new in ('"a"', '"b"') if old.startswith('"') else ("1", "2"):
                if new != old and self.attempt(tree.with_literal(self.best, old, new, self.unchanged)):
                    changed = True
                    break
            if self.exhausted:
                break
        return changed

    def run(self):
        blank = {node.id for node in self.best.every() if not node.text or node.text.startswith("#")}
        if blank - self.fixed:
            self.attempt(self.best.without(blank - self.fixed))
        unneeded = {id_ for id_ in tree.needed(self.best, self.fixed)} - self.fixed if self.fixed else set()
        if unneeded:
            self.attempt_removing(unneeded, 3)
        changed = True
        while changed and not self.exhausted:
            changed = self.prune_files()
            depth = 0
            while depth <= max((len(above) for above in self.best.parents().values()), default=0) and not self.exhausted:
                changed |= self.remove_level(depth)
                depth += 1
            changed |= self.unwrap()
            changed |= self.simplify()
        return Reduction(self.best, self.trials, "incomplete" if self.exhausted else "complete", (), self.opened)


def gather(entry_path, options, package=None, bench=None):
    entry_path = Path(os.path.abspath(entry_path))
    folder = entry_path.parent
    try:
        entry_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as error:
        raise ReductionError(f"I couldn't read {entry_path.name}: {getattr(error, 'strerror', None) or 'it is not UTF-8 text'}.") from None
    others, replay = {}, options.replay
    if replay:
        path = Path(os.path.abspath(replay))
        try:
            others[path.name] = path.read_bytes()
        except OSError as error:
            raise ReductionError(f"I couldn't read the recorded answers: {error.strerror}.") from None
        options = replace(options, replay=path.name)
    bench = bench or Bench(entry_path.name, options, package)
    bench.options = options
    try:
        opened = bench.clean(folder, writable=False, phase="check").get("opened", [])
        names = {entry_path.name}
        for path in opened:
            if tree_inside(path, folder) and os.path.isfile(path):
                names.add(os.path.relpath(os.path.realpath(path), os.path.realpath(folder)).replace(os.sep, "/"))
        sources = {}

        def add(name):
            data = (folder / name).read_bytes()
            if name.endswith(".english") and Path(name).name != "project.english":
                try:
                    sources[name] = data.decode("utf-8-sig")
                    return
                except UnicodeError:
                    pass
            others[name] = data
        for name in sorted(names, key=lambda name: (name != entry_path.name, name)):
            add(name)
        while True:
            program, origins = tree.Program.read(sources, others)
            result = bench.trial(program, clean=True)
            fresh = [name for name in result.get("missing", ()) if not os.path.isabs(name) and name not in sources
                     and name not in others and (folder / name).is_file() and tree_inside(folder / name, folder)]
            if not fresh:
                return bench, program, origins, result, sources
            for name in fresh:
                add(name)
    except BaseException:
        bench.close()
        raise


def baseline(bench, program, target):
    with ThreadPoolExecutor(2) as pool:
        runs = [pool.submit(bench.trial, program, clean=True, hash_seed=hash_seed) for hash_seed in ("1", "7")]
    for run in runs:
        found = observations(run.result())
        if target in [signature(item, program, bench.entry) for item in found]:
            continue
        other = next((item for item in found if item["kind"] not in ("says", "asks")), None)
        raise ReductionError("The same program did not fail the same way when it was run again, so there is nothing steady "
                             "to reduce. " + (f"The other run gave: {described(other, bench.entry)} " if other else "")
                             + "If the program uses randomness, choose a --seed. If it asks a model, give recorded answers "
                             "with --model replay:FILE. If neither, the compiler's own answer changes from run to run.")


def choose(found, choice):
    def fits(item):
        if choice.crash:
            if item["kind"] != "crash":
                return False
        elif item["kind"] == "crash":
            return False
        if choice.prints is not None or choice.sends is not None:
            kind, text = ("says", choice.prints) if choice.prints is not None else ("asks", choice.sends)
            if item["kind"] != kind or text not in item["message"]:
                return False
        elif item["kind"] in ("says", "asks"):
            return False
        if choice.example is not None and (item["scenario"] or "").casefold() != choice.example.casefold():
            return False
        return choice.line is None or bool(item["at"]) and item["at"]["line"] == choice.line
    return [item for item in found if fits(item)]


def described(item, entry):
    at = item["at"]
    where = f"{at['file'] or entry}, line {at['line']}" if at else item.get("where") or "no line"
    scenario = f' in "{item["scenario"]}"' if item["scenario"] else ""
    text = item["message"] or (at["sentence"] if at else item["code"])
    return f"{item['kind']} during {item['phase']}{scenario} ({where}): {text}"


def capture(bench, program, item, options, dependencies):
    def owner(position):
        id_ = program.at({**position, "file": position["file"] or bench.entry}) if position else None
        texts = {node.id: node.text for node in program.every()}
        return [texts[above] for above in program.parents().get(id_, ())]
    return {"kind": FAILURE, "version": VERSION, "compiler": bench.build, "entry": bench.entry,
            "options": options.shown(), "dependencies": dependencies,
            "sources": {name: hashlib.sha256(text.encode()).hexdigest() for name, text in program.render().items()},
            "failure": {**item, "owner": owner(item["at"])}}


def recorded(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data["kind"] != FAILURE or data["version"] != VERSION:
            raise ValueError
        for key in ("kind", "phase", "code", "message", "at", "callers", "scenario"):
            data["failure"][key]
        data["options"]["phase"], data["sources"], data["compiler"], data["entry"]
        return data
    except OSError as error:
        raise ReductionError(f"I couldn't read {path}: {error.strerror}.") from None
    except (ValueError, KeyError, TypeError):
        raise ReductionError(f"{path} is not a failure captured by this command.") from None


def dependencies_of(result, program):
    absent = [name for name in result.get("missing", ()) if name not in program.files and name not in program.others]
    outside = [path for path in result.get("opened", ()) if os.path.isabs(path) and path not in absent
               and not path.startswith(_SYSTEM)]
    return {"bundled": sorted([*program.files, *program.others]), "missing": absent, "not_bundled": outside,
            "refused": result.get("blocked", [])}


def redact(program, target, values):
    values = sorted(set(values), key=len, reverse=True)

    def clean(text):
        for value in values:
            text = text.replace(value, "1" if value.replace(".", "").isdigit() else "redacted")
        return text
    changed = program.rewritten(lambda node: clean(node.text))
    changed.others = {}
    for name, data in program.others.items():
        try:
            changed.others[name] = clean(data.decode()).encode()
        except UnicodeError:
            raise ReductionError(f"I can't redact {name}, because it is not text.") from None
    return changed, tuple(clean(part) if isinstance(part, str) else part for part in target)


def secrets(program):
    texts = [*program.render().values(), *(data.decode("utf-8", "replace") for data in program.others.values())]
    return [match[0] for text in texts for match in _CREDENTIAL.finditer(text)]


def ordinary_command(bench, options):
    if options.reply is not None:
        return None
    command = ["python", "-m", "englishscript", bench.entry]
    if options.phase in ("check", "prove", "test"):
        command.append("--" + options.phase)
    if options.phase != "check" and options.seed is not None:
        command += ["--seed", str(options.seed)]
    if options.phase == "run" and options.replay:
        command += ["--model", "replay:" + options.replay]
    return " ".join(command)


def finish(bench, reduction, origins, target, options, output, redactions, original_size):
    program = reduction.program
    values = [*redactions, *secrets(program)]
    if values:
        program, target = redact(program, target, values)
    result = bench.trial(program, clean=True)
    item = next((found for found in observations(result) if signature(found, program, bench.entry) == target), None)
    if item is None:
        raise ReductionError("The failure no longer happens after the sensitive values are redacted, so nothing was written."
                             if values else "The reduced program did not fail the same way in a clean run, so nothing was written.")
    dependencies = dependencies_of(result, program)
    spans = []
    for file, text in program.render().items():
        for number, (node, line) in enumerate(zip(program.lines(file), text.splitlines()), 1):
            old_file, old_line, old_text = origins[node.id]
            spans.append({"file": file, "line": number, "original_file": old_file, "original_line": old_line,
                          "changed": line != old_text.rstrip()})
    report = {"kind": REDUCTION, "version": VERSION, "status": reduction.status,
              "label": "best found within the limit" if reduction.status == "incomplete" else "nothing more could be removed",
              "trials": reduction.trials, "sentences": {"before": original_size, "after": program.size()},
              "dependencies": dependencies, "redacted": len(set(values)), "verified_in_clean_run": True,
              "command": ordinary_command(bench, options), "spans": spans}
    if item["kind"] in _REFUSED:
        report["note"] = _MAYBE_RIGHT
    captured = capture(bench, program, item, options, dependencies)
    output = Path(os.path.abspath(output))
    draft = Path(tempfile.mkdtemp(prefix="." + output.name + "-", dir=output.parent))
    try:
        bench.write(program, draft / "made")
        made = draft / "made"
        names = {"failure.json": captured, "reduction.json": report}
        for name, data in names.items():
            if (made / name).exists():
                raise ReductionError(f"The program needs a file called {name}, which this command writes.")
            (made / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if output.exists() or output.is_symlink():
            raise ReductionError(f"{output} already exists.")
        os.rename(made, output)
    finally:
        shutil.rmtree(draft, ignore_errors=True)
    return report, item


_SORTS = ((r"For example|Expect|Example", "example"), (r"To |When asked to", "verb"), (r"Whenever", "reaction"),
          (r"Use .*(?:chapter|library|book)", "chapter or library"), (r"(?:An?|The) .*\b(?:has|is|are)\b", "description"),
          (r"There (?:is|are)", "named thing"))


def removed(origins, program):
    left = {node.id for node in program.every()}
    counts = {}
    for id_, (_, _, text) in origins.items():
        text = text.strip()
        if id_ in left or not text or text.startswith("#"):
            continue
        sort = next((name for pattern, name in _SORTS if re.match(pattern, text, re.I)), "other sentence")
        counts[sort] = counts.get(sort, 0) + 1
    return ", ".join(f"{count} {name.replace('chapter or library', 'chapters or libraries') if count > 1 and name.startswith('chapter') else name + 's' * (count > 1)}"
                     for name, count in counts.items())


def replayed(folder, package=None):
    folder = Path(folder)
    data = recorded(folder / "failure.json")
    options = Options(**{key: data["options"].get(key) for key in ("phase", "seed", "replay", "reply")})
    if options.replay:
        options.replay = str(folder / options.replay)
    bench, program, _, result, _ = gather(folder / data["entry"], options, package)
    with bench:
        wanted = signature(data["failure"], program, bench.entry)
        same = any(signature(found, program, bench.entry) == wanted for found in observations(result))
        return same, data["compiler"]["sha256"] == bench.build["sha256"], data


def arguments():
    parser = argparse.ArgumentParser(
        prog="python -m englishscript reduce",
        description="Find a small program that still fails the same way. The original files are never changed, and nothing "
                    "reaches the network, a live model or a file outside a temporary folder.")
    parser.add_argument("file", nargs="?", metavar="FILE")
    parser.add_argument("--failure", metavar="JSON", help="reduce the failure written by --write-failure")
    parser.add_argument("--output", metavar="FOLDER", help="a new folder for the reduced program")
    parser.add_argument("--write-failure", metavar="JSON", help="write the chosen failure to a new file and stop")
    parser.add_argument("--list", action="store_true", help="list the failures seen, and stop")
    parser.add_argument("--replay-folder", metavar="FOLDER", help="check that a reduced program still fails the same way")
    parser.add_argument("--limit", type=int, default=150, metavar="N", help="the most trials to run (150)")
    parser.add_argument("--timeout", type=float, default=30, metavar="SECONDS", help="the longest one trial may take (30)")
    parser.add_argument("--phase", choices=("check", "prove", "test", "run"),
                        help="where to look; without it, check, then test, then run")
    parser.add_argument("--crash", action="store_true", help="reduce a crash of the compiler or the runtime itself")
    parser.add_argument("--prints", metavar="TEXT", help="reduce a wrong line of output that contains this text")
    parser.add_argument("--sends", metavar="TEXT", help="reduce a wrong question to a model that contains this text")
    parser.add_argument("--example", metavar="NAME", help="choose a failure in this named example")
    parser.add_argument("--line", type=line_of, metavar="PLACE", help="choose the failure at this line")
    parser.add_argument("--keep", type=line_of, action="append", default=[], metavar="PLACE",
                        help="never remove or change this line of FILE; when the refusal itself is wrong, "
                             "keep the lines that make the program right")
    parser.add_argument("--drop-related", action="store_true",
                        help="with a wrong result: also try removing sentences that name what it shows")
    parser.add_argument("--redact", action="append", default=[], metavar="TEXT", help="replace this text in what is written")
    parser.add_argument("--seed", help="the seed for random choices")
    parser.add_argument("--model", type=recorded_answers, metavar="replay:FILE", help="recorded answers for a model or judge")
    parser.add_argument("--reply", metavar="TEXT", help="a fixed answer to every question to a model")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--show-private", action="store_true",
                        help="run a program with private information; what is shown and written may hold or tell private values")
    return parser


_RUNNING = ("This program has private information, so reduce only looks at what the compiler says about it without running "
            "it. A run could put private values, or what they decide, into what is shown and written. "
            "Add --show-private to reduce a failure of a run.")


def must_not_run(args, phase, sources, bench):
    """Refuse to look at what a run did when the program's words speak of private information."""
    if phase not in ("check", "prove") and not args.show_private and any(map(_shown.names_private, sources.values())):
        bench.close()
        raise ReductionError(_RUNNING)


def find_failure(args, options, package):
    phases = [options.phase] if options.phase else ["run"] if args.prints is not None or args.sends is not None \
        else ["check", "test", "run"]
    crashed = bench = None
    for phase in phases:
        gathered = gather(args.file, replace(options, phase=phase), package, bench)
        bench, result = gathered[0], gathered[3]
        must_not_run(args, phase, gathered[4], bench)
        found = observations(result)
        if result.get("stopped") == "timeout":
            bench.close()
            raise ReductionError(f"The program did not finish in {options.seconds:g} seconds. Give a longer --timeout.")
        chosen = choose(found, args)
        if chosen:
            return (*gathered, chosen)
        crashed = crashed or next((item for item in found if item["kind"] == "crash"), None)
    bench.close()
    if crashed is not None and not args.crash:
        raise ReductionError(f"The compiler itself crashed: {described(crashed, Path(args.file).name)}. Add --crash to reduce that.")
    raise ReductionError("I found no such failure.")


def main(argv=None, package=None):
    parser = arguments()
    args = parser.parse_args(argv)
    say = (lambda text: print(text, file=sys.stderr)) if args.json else print
    try:
        if args.replay_folder:
            same, build, data = replayed(args.replay_folder, package)
            if args.json:
                print(json.dumps({"kind": "englishscript.replayed-failure", "version": VERSION, "reproduced": same,
                                  "same_compiler": build}, indent=2))
            else:
                print(("Reproduced: " if same else "Not reproduced: ") + described(data["failure"], data["entry"]))
                if not build:
                    print("The compiler has changed since this was captured.")
            return 0 if same else 1
        if not args.file:
            parser.error("name the program to reduce")
        if args.limit < 1 or args.timeout <= 0:
            parser.error("--limit and --timeout must be more than 0")
        if not (args.output or args.write_failure or args.list):
            parser.error("reduce needs --output FOLDER, --write-failure JSON or --list")
        for path in (args.output, args.write_failure):
            if path and os.path.lexists(path):
                raise ReductionError(f"{path} already exists. Name a new one.")
            if path and not Path(os.path.abspath(path)).parent.is_dir():
                raise ReductionError(f"The folder for {path} does not exist.")
        return _reduce(args, say, package)
    except ReductionError as error:
        if args.json:
            print(json.dumps({"kind": REDUCTION, "version": VERSION, "status": "refused", "reason": str(error)},
                             ensure_ascii=False, indent=2))
        else:
            print(f"Reduce: {error}", file=sys.stderr)
        return 1


def _reduce(args, say, package):
    seed = int(args.seed) if args.seed and re.fullmatch(r"-?\d+", args.seed) else args.seed
    options = Options(args.phase, seed, args.model, args.reply, args.timeout)
    if args.failure:
        data = recorded(args.failure)
        saved = data["options"]
        options = Options(saved["phase"], saved.get("seed"), args.model, saved.get("reply"), args.timeout)
        if saved.get("replay") and not args.model:
            raise ReductionError(f"This failure needs its recorded answers: give --model replay:{saved['replay']}.")
        if data["failure"]["kind"] == "crash" and not args.crash:
            raise ReductionError("This failure is a crash of the compiler itself. Add --crash to reduce it.")
        bench, program, origins, result, sources = gather(args.file, options, package)
        must_not_run(args, saved["phase"], sources, bench)
        chosen = [data["failure"]]
    else:
        bench, program, origins, result, sources, chosen = find_failure(args, options, package)
    with bench:
        options = replace(bench.options, seconds=args.timeout)
        if args.failure:
            now = {name: hashlib.sha256(text.encode()).hexdigest() for name, text in program.render().items()}
            changed = sorted(name for name in {*now, *data["sources"]} if now.get(name) != data["sources"].get(name))
            if changed:
                raise ReductionError(f"The failure was captured from another version of {', '.join(changed)}. Capture it again.")
            if data["compiler"]["sha256"] != bench.build["sha256"]:
                say("The compiler has changed since this failure was captured.")
        if args.list:
            listed = [capture(bench, program, item, options, dependencies_of(result, program)) for item in chosen]
            if args.json:
                print(json.dumps(listed, ensure_ascii=False, indent=2))
            else:
                for item in chosen:
                    print(described(item, bench.entry))
            return 0
        item = chosen[0]
        target = signature(item, program, bench.entry)
        if target not in [signature(found, program, bench.entry) for found in observations(result)]:
            raise ReductionError("The failure in the file does not happen now.")
        say(f"Reducing: {described(item, bench.entry)}")
        if len(chosen) > 1:
            say(f"{len(chosen) - 1} other failures were seen. Choose one with --line or --example, or see them with --list.")
        baseline(bench, program, target)
        if args.write_failure:
            with open(args.write_failure, "x", encoding="utf-8") as handle:
                json.dump(capture(bench, program, item, options, dependencies_of(result, program)), handle,
                          ensure_ascii=False, indent=2)
            say(f"Wrote {args.write_failure}.")
            if not args.output:
                return 0
        keep = {program.at({"file": bench.entry, "line": number}) for number in args.keep}
        if None in keep:
            raise ReductionError("--keep names a line that the program does not have.")
        guarded = set()
        if item["kind"] in _EXACT and not args.drop_related and item["at"]:
            guarded = tree.related(program, target[4], item["at"]["sentence"])
        size = program.size()
        reducer = Reducer(bench, program, target, limit=args.limit, keep=keep, guarded=guarded)
        reduction = reducer.run()
        report, item = finish(bench, reduction, origins, target, options, args.output, args.redact, size)
    if args.json:
        print(json.dumps({**report, "output": str(Path(args.output).absolute())}, ensure_ascii=False, indent=2))
        return 0
    print(f"Kept {report['sentences']['after']} of {size} sentences in {reduction.trials} trials.")
    gone = removed(origins, reduction.program)
    if gone:
        print(f"Removed {gone}.")
    if guarded:
        print("A wrong result can't show which sentence matters, so every sentence that names what it shows was kept. "
              "Add --drop-related to try removing those too.")
    if "note" in report:
        print(report["note"])
    if reduction.status == "incomplete":
        print(f"Incomplete: the limit of {args.limit} trials ended the search. This is the best found so far.")
    for name in report["dependencies"]["missing"]:
        print(f"Missing: the program looks for {name}, which was not there.")
    for name in report["dependencies"]["not_bundled"]:
        print(f"Not bundled: the program reads {name}, outside its folder.")
    print("The same failure happened in a clean run.")
    print(f"See it again: python -m englishscript reduce --replay-folder {args.output}")
    return 0
