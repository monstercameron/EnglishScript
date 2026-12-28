from __future__ import annotations

import json
import os
import select
import signal
import sys
import time
import traceback
from pathlib import Path

_FILE_CHANGES = {"os.remove", "os.rename", "os.rmdir", "os.mkdir", "os.link", "os.symlink", "os.truncate",
                 "os.chmod", "os.chown", "os.utime", "shutil.rmtree", "shutil.move", "shutil.copyfile"}
_REFUSED = ("socket.", "subprocess.", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.startfile",
            "os.fork", "os.forkpty", "os.kill", "pty.", "webbrowser.", "urllib.", "http.", "ftplib.", "smtplib.",
            "ctypes.dlopen")
_WRITES = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND


class _Guard:
    def __init__(self, workspace, writable):
        self.workspace = os.path.realpath(workspace)
        self.writable = writable
        self.code = (os.path.dirname(os.path.realpath(__file__)), os.path.realpath(sys.prefix),
                     os.path.realpath(sys.base_prefix), os.path.dirname(os.path.realpath(os.__file__)))
        self.opened = []
        self.blocked = []
        self.checking = False

    def _inside(self, path):
        return self.writable and _within(os.path.realpath(path), self.workspace)

    def __call__(self, event, args):
        if self.checking:
            return
        if event == "open":
            path, _, flags = (*args, None, None)[:3]
            if not isinstance(path, (str, bytes)):
                return
            self.checking = True
            try:
                full = os.path.abspath(os.fsdecode(path))
                if isinstance(flags, int) and flags & _WRITES:
                    if not self._inside(full):
                        self._refuse(f"writing {full}")
                elif not any(_within(os.path.realpath(full), root) for root in self.code) and full not in self.opened:
                    self.opened.append(full)
            finally:
                self.checking = False
        elif event in _FILE_CHANGES:
            self.checking = True
            try:
                for path in args[:2]:
                    if isinstance(path, (str, bytes)) and not self._inside(os.fsdecode(path)):
                        self._refuse(event)
            finally:
                self.checking = False
        elif event.startswith(_REFUSED):
            self._refuse(event)

    def _refuse(self, what):
        if what not in self.blocked:
            self.blocked.append(what)
        raise PermissionError(f"A reduction does not allow {what}.")


def _within(path, root):
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _position(line, col=None, width=1):
    if line is None or getattr(line, "library", None):
        return None
    unit = getattr(line, "unit", None)
    file = getattr(unit, "file", None)
    if line.source_map is not None:
        origin = line.original_at(col, width)
        if origin is None and col is not None:
            origin = line.original_at(None)
        number = origin.line if origin is not None else line.number
        text = line.source_map.line_text(number) or line.text
        column = origin.column if origin is not None and col is not None else None
        width = origin.width if origin is not None else width
    else:
        number, text, column, width = line.physical_at(col, width)
    return {"file": file, "line": number, "sentence": text.strip(),
            "span": text[column:column + max(1, width or 1)] if column is not None else None}


def _error(error, phase, scenario=None):
    return {"kind": "diagnostic", "phase": phase, "code": error.key, "category": error.category,
            "message": error.message, "hint": error.hint, "at": _position(error.line, error.col, error.width),
            "callers": [_position(line) for line in error.trace], "scenario": scenario}


def _crash(error, phase, scenario=None):
    frames = [frame for frame in traceback.extract_tb(error.__traceback__)
              if f"{os.sep}englishscript{os.sep}" in frame.filename and not frame.filename.endswith("_reduce_worker.py")]
    frame = frames[-1] if frames else None
    return {"kind": "crash", "phase": phase, "code": type(error).__name__, "message": str(error)[:2000],
            "where": f"{Path(frame.filename).name}, {frame.name}" if frame else None,
            "code_line": frame.line if frame else None, "at": None, "callers": [], "scenario": scenario}


def _example(example, scenario):
    return {"kind": "example", "phase": "test", "code": "example", "message": example.fact or "",
            "at": {"file": example.file, "line": example.line, "sentence": example.sentence, "span": None},
            "callers": [], "scenario": scenario}


class _Listener:
    def __init__(self, request, note):
        self.reply = request.get("reply")
        self.note = note
        self.transcript = None
        if request.get("replay"):
            from .models import Transcript
            self.transcript = Transcript(request["replay"])

    def pair(self):
        if self.transcript is None and self.reply is None:
            return {}
        if self.transcript is None:
            return {"model": self.model}
        return {"model": self.transcript.model, "judge": self.transcript.judge, "judges": self.transcript.judges}

    def model(self, question, state, shape, complaint):
        self.note("asks", str(question))
        return self.reply


def _attempt(found, phase, scenario, action):
    from .lexer import EnglishError
    try:
        return action()
    except EnglishError as error:
        found.append(_error(error, phase, scenario))
    except KeyboardInterrupt:
        raise
    except Exception as error:
        found.append(_crash(error, phase, scenario))
    return None


def _observe(request):
    from . import compiler as compiling
    found = []
    phase = request["phase"]
    entry = Path(request["entry"])
    source = entry.read_text(encoding="utf-8-sig")
    if phase == "prove":
        proved = _attempt(found, phase, None, lambda: compiling.prove_source(source, entry.parent, str(entry)))
        for result in proved[0] if proved else ():
            if result.status != "holds":
                found.append({"kind": "proof", "phase": phase, "code": result.status, "message": result.message,
                              "at": _position(result.line), "callers": [], "scenario": None})
        return found
    program = _attempt(found, "check", None, lambda: compiling.compile_source(source, entry.parent, str(entry)))
    if program is None or phase == "check":
        return found
    seed = request.get("seed")
    spoken = []
    last = [None]

    def trace(depth, file, line, sentence, cause):
        last[0] = {"file": file or entry.name, "line": line, "sentence": sentence.strip(), "span": None}

    def note(kind, text):
        for each in str(text).splitlines() or [""]:
            spoken.append({"kind": kind, "phase": "run", "code": kind, "message": each, "at": last[0],
                           "callers": [], "scenario": None})
    if phase == "run":
        listener = _attempt(found, phase, None, lambda: _Listener(request, note))
        if listener is not None:
            _attempt(found, phase, None, lambda: program.run(
                out=lambda text: note("says", text), err=lambda text: None, ask=lambda question: None,
                simulated=True, seed=seed, trace=trace, **listener.pair()))
        return found + spoken

    def test(steps, scenario):
        def action():
            listener = _Listener(request, note)
            tested = compiling.Program(steps, program.notes, program.compiler)
            tested.run(out=lambda text: None, err=lambda text: None, ask=lambda question: None, testing=True,
                       simulated=True, seed=seed, **listener.pair())
        return _attempt(found, phase, scenario, action)
    worlds = []
    original = compiling.World

    class Watched(original):
        def __init__(self, *args, **options):
            super().__init__(*args, **options)
            worlds.append(self)
    compiling.World = Watched
    try:
        test(program.steps, None)
        base = list(worlds[-1].testing or ()) if worlds else []
        found += [_example(item, None) for item in base if not item.held]
        structured = program.compiler.structured
        if structured and not any(item["kind"] in ("diagnostic", "crash") for item in found):
            for key, steps in structured.scenarios.items():
                title = key[-1] if isinstance(key, tuple) else key
                del worlds[:]
                test([*program.steps, *steps], title)
                reached = (worlds[-1].testing or ())[len(base):] if worlds else ()
                found += [_example(item, title) for item in reached if not item.held]
    finally:
        compiling.World = original
    return found


def observe(request):
    sys.dont_write_bytecode = True
    guard = _Guard(request["folder"], request.get("writable", False))
    os.chdir(request["folder"])
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 10000))
    sys.addaudithook(guard)
    result = {"found": _observe(request)}
    guard.checking = True
    result["opened"] = guard.opened
    result["missing"] = [path for path in guard.opened if not os.path.exists(path)]
    result["blocked"] = guard.blocked
    return result


def _quiet():
    empty = os.open(os.devnull, os.O_RDWR)
    for stream in (0, 1, 2):
        os.dup2(empty, stream)


def _forked(request, seconds):
    reader, writer = os.pipe()
    child = os.fork()
    if not child:
        status = 1
        try:
            os.close(reader)
            _quiet()
            data = json.dumps(observe(request)).encode()
            with os.fdopen(writer, "wb") as handle:
                handle.write(data)
            status = 0
        finally:
            os._exit(status)
    os.close(writer)
    data = bytearray()
    until = time.monotonic() + seconds
    timed_out = False
    while True:
        ready = select.select([reader], [], [], max(0, until - time.monotonic()))[0]
        if not ready:
            timed_out = True
            os.kill(child, signal.SIGKILL)
            break
        piece = os.read(reader, 65536)
        if not piece:
            break
        data += piece
    os.close(reader)
    _, status = os.waitpid(child, 0)
    if timed_out:
        return {"stopped": "timeout"}
    if os.WIFSIGNALED(status):
        return {"stopped": f"signal {os.WTERMSIG(status)}"}
    return json.loads(data) if data else {"stopped": "no result"}


def serve():
    answers = os.fdopen(os.dup(1), "w", encoding="utf-8")
    from . import compiler, models
    for line in sys.stdin:
        request = json.loads(line)
        answers.write(json.dumps(_forked(request, request["seconds"])) + "\n")
        answers.flush()


def once():
    request = json.loads(sys.stdin.readline())
    answers = os.dup(1)
    _quiet()
    data = json.dumps(observe(request)).encode()
    with os.fdopen(answers, "wb") as handle:
        handle.write(data)

