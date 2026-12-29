"""Trials of a program with another sentence at one line: compiled from the start, or from a saved state."""
import gc
import json
import os
import re
import select
import signal
import threading
import time
from contextlib import contextmanager

from . import _layer_forms, _structured
from ._defer import lower_lines
from ._listening import PROBE, Heard, listen, plant
from .compiler import Compiler, no_digit_limit
from .lexer import EnglishError, chapter_of
from .linter import _table

STAND_IN = 'Say "".'
TRIAL_LIMIT = 10.0
_ORDINARY = {"say", "set", "add", "subtract", "multiply", "divide", "let", "if", "for", "repeat", "while", "try",
             "stop", "skip", "end", "now", "remove", "ask", "write", "fail", "the", "there", "wait", "send", "perform",
             "transfer"}
_JOINS_THE_ONE_BEFORE = ("otherwise", "either way", "if that fails", "if none ", "carry out", "guided by")
_HEADS_A_BLOCK = {"this", "at", "in", "each", "on", "by", "works", "changes", "never", "give", "gives", "takes",
                  "uses", "needs", "decreases"}


def _indent(text):
    return len(text) - len(text.lstrip(" "))


def block_end(rows, at):
    depth = _indent(rows[at])
    end = at + 1
    while end < len(rows) and (not rows[end].strip() or _indent(rows[end]) > depth):
        end += 1
    while end > at + 1 and not rows[end - 1].strip():
        end -= 1
    return end


def with_sentence(source, line, lines, skipped=()):
    """`source` with line `line` (from 1) replaced by `lines`, and the `skipped` lines left blank."""
    old = source.split("\n")
    while len(old) < line:
        old.append("")
    for number in skipped:
        old[number - 1] = ""
    at = line - 1
    body = list(lines)
    if len(body) > 1:
        children = [text for text in old[at + 1:block_end(old, at)] if text.strip()]
        if children and _indent(children[0]) > _indent(body[0]):
            body = body[:1]
    return "\n".join(old[:at] + body + old[at + 1:])


def _names(compiler):
    try:
        entries = _table(compiler)["names"]
    except Exception:
        return []
    return [{"name": entry["name"], "what": entry["what"], "line": entry["line"], "library": bool(entry.get("library")),
             "scope": entry.get("scope") is not None,
             "type": entry["type"] if isinstance(entry.get("type"), str) else None} for entry in entries]


def _outcome(error=None):
    if error is None:
        return {"ok": True, "col": None, "row": None, "message": "", "hint": ""}
    row = None
    line = error.line
    if line is not None and not line.library and chapter_of(line) is None:
        row = line.physical_at(0)[0]
    return {"ok": False, "col": error.col, "row": row, "message": error.message, "hint": error.hint or ""}


def _with_heard(outcome, heard, names):
    outcome.update(words=heard.words, marks=heard.marks, names=names)
    return outcome


class _TooLong(BaseException):
    pass


@contextmanager
def _limited(seconds):
    """Give up work that runs for more than `seconds`, where the system can interrupt it."""
    if not hasattr(signal, "setitimer") or threading.current_thread() is not threading.main_thread():
        yield
        return

    def stop(signum, frame):
        raise _TooLong

    before = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before)


class Recompile:
    """Every trial compiles the whole program."""

    mode = "recompile"

    def __init__(self, source, line, folder=None, name=None, read=None, skipped=()):
        self.source, self.line, self.skipped = source, line, tuple(skipped)
        self.folder, self.name, self.read = folder, name, read
        self.trials = 0
        self.abandoned = 0

    def trial(self, lines, probe=False):
        try:
            with _limited(TRIAL_LIMIT):
                return self.compiled(lines, probe)
        except _TooLong:
            self.abandoned += 1
            outcome = {"ok": False, "col": 0, "row": self.line, "message": "That took too long to check.", "hint": ""}
            return _with_heard(outcome, Heard(), []) if probe else outcome

    def compiled(self, lines, probe):
        self.trials += 1
        source = with_sentence(self.source, self.line, lines, self.skipped)
        if probe:
            heard, error, compiler = listen(source, self.folder, self.name, self.read)
            return _with_heard(_outcome(error), heard, _names(compiler) if compiler is not None else [])
        compiler = None
        try:
            with no_digit_limit():
                compiler = Compiler(self.folder, self.name, self.read)
                steps = compiler.program(compiler.read_main(source))
            _finish(compiler, steps)
        except EnglishError as error:
            return _outcome(error)
        except RecursionError:
            return _outcome(EnglishError("This program nests more deeply than I can follow."))
        except Exception as error:
            return _outcome(EnglishError(str(error) or type(error).__name__))
        return _outcome()

    def session(self, search):
        return search(self)

    def gave_up(self):
        """How many trials were given up as too slow: what they would have shown is not known."""
        return self.abandoned


def _finish(compiler, steps):
    compiler.check_conflicts()
    if compiler.unfinished:
        from ._intent import unfinished_error
        raise unfinished_error(compiler.unfinished[0])
    compiler.check_promises(steps)


class _Child(BaseException):
    def __init__(self, lines, probe, pipe):
        super().__init__()
        self.lines, self.probe, self.pipe = lines, probe, pipe


class _Done(BaseException):
    pass


class Checkpoint(Recompile):
    """The program is compiled once, up to the sentence at `line`. Each trial is a forked copy of that
    state, so nothing one trial does can be seen by another."""

    mode = "checkpoint"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.full = Recompile(self.source, self.line, self.folder, self.name, self.read, self.skipped)
        self.reached = False
        self.forked = 0

    def gave_up(self):
        return self.abandoned + self.full.abandoned

    @staticmethod
    def possible():
        return hasattr(os, "fork") and threading.active_count() == 1

    def has_block(self):
        rows = self.source.split("\n")
        below = range(self.line, block_end(rows, self.line - 1) if self.line <= len(rows) else 0)
        return any(rows[at].strip() and at + 1 not in self.skipped for at in below)

    def session(self, search):
        if not self.possible() or self.has_block():
            return self.without(search)
        base = with_sentence(self.source, self.line, [self.place()], self.skipped)
        child = None
        found = []
        compiler = None
        try:
            with no_digit_limit():
                compiler = Compiler(self.folder, self.name, self.read)
                original = compiler.sentence

                def sentence(rows, index):
                    nonlocal child
                    row = rows[index]
                    if (self.reached or compiler.unit is not compiler.main or row.library or row.number != self.line
                            or row.text.strip() != STAND_IN or not self.suits(compiler, row)):
                        return original(rows, index)
                    self.reached = True
                    self.names = _names(compiler)
                    self.verbs = {entry["name"].split()[0].lower() for entry in self.names if entry["what"] == "verb"}
                    self.math = row.math_symbols
                    gc.freeze()
                    try:
                        found.append(search(self))
                    except _Child as started:
                        child = started
                        gc.disable()
                        heard = self.enter(rows, index, started)
                        if not started.probe:
                            return original(rows, index)
                        try:
                            original(rows, index)
                        except EnglishError as error:
                            self.report(started, _with_heard(_outcome(error), heard, []))
                        self.report(started, _with_heard(_outcome(), heard, []))
                    finally:
                        if child is None:
                            gc.unfreeze()
                    raise _Done

                compiler.sentence = sentence
                rows = compiler.read_main(base)
                steps = compiler.program(rows)
            if child is not None:
                _finish(compiler, steps)
                self.report(child, _outcome())
        except _Done:
            pass
        except EnglishError as error:
            if child is not None:
                self.report(child, _outcome(error))
        except BaseException as error:
            if child is not None:
                self.report(child, _outcome(EnglishError(str(error) or type(error).__name__)))
            if not isinstance(error, Exception):
                raise
        finally:
            if child is not None:
                os._exit(1)
        if found:
            return found[0]
        return self.without(search)

    def without(self, search):
        found = search(self.full)
        self.trials += self.full.trials
        self.mode = self.full.mode
        return found

    def place(self):
        rows = self.source.split("\n")
        text = rows[self.line - 1] if self.line <= len(rows) else ""
        return " " * _indent(text) + STAND_IN

    def suits(self, compiler, row):
        return (compiler.structured is None and compiler.main.source_map is None
                and not getattr(compiler.main, "source_language", None) and not row.math_symbols)

    def ancestors(self):
        rows = self.source.split("\n")
        depth = _indent(self.place())
        found = []
        for text in reversed(rows[:self.line - 1]):
            if text.strip() and not text.lstrip().startswith("#") and _indent(text) < depth:
                depth = _indent(text)
                found.append(text)
        return found[::-1]

    def unseen(self, lines):
        """Would the passes that run before the saved state have treated this sentence as the stand-in?

        Only an ordinary sentence qualifies: one of the usual statements, or one of the program's verbs.
        Definitions, promises, "Otherwise" and the rest are read earlier, so they are compiled in full."""
        text = lines[0].strip()
        low = text.lower()
        words = re.findall(r"[^\W\d_]+", low)
        first = words[0] if words else ""
        if low.startswith(_JOINS_THE_ONE_BEFORE) or first == PROBE and self.heads_block():
            return False
        if _indent(lines[0]):
            if first in _HEADS_A_BLOCK and self.heads_block():
                return False
        elif first not in _ORDINARY and first not in self.verbs:
            return False
        if not _indent(lines[0]) and (len(lines) > 1 and "judge" in low or "because" in low):
            return False
        if "only one of the" in low or "single-use" in low or "consuming" in low or "depend" in low:
            return False
        if low.endswith(("these lines:", "with their positions:", "must never:", "requires:")):
            return False
        if _layer_forms._QUEUE.search(text) or first == "if" and _structured.SHORT_EXIT.fullmatch(text):
            return False
        return not any(row.strip().startswith(mark) for row in lines for mark in _layer_forms._BLOCK)

    def heads_block(self):
        rows = self.source.split("\n")
        depth = _indent(self.place())
        for text in reversed(rows[:self.line - 1]):
            if not text.strip() or text.lstrip().startswith("#") or _indent(text) > depth:
                continue
            if _indent(text) < depth:
                return True
            if not text.split()[0].lower().rstrip(",") in _HEADS_A_BLOCK:
                return False
        return False

    def lex(self, lines):
        headers = self.ancestors()
        above = self.line - 1 - len(headers)
        if above < 0:
            return None
        written = [""] * above + [" " * _indent(row) + "If yes is yes:" for row in headers] + list(lines)
        compiler = Compiler(self.folder, self.name, self.read)
        rows = compiler.read_main("\n".join(written))
        for _ in headers:
            rows = rows[-1].children
        if len(rows) != 1 or rows[0].number != self.line or lower_lines(rows) is not rows:
            return None
        return rows[0]

    def enter(self, rows, index, child):
        row = rows[index]
        heard = Heard()
        try:
            new = self.lex(child.lines)
        except EnglishError as error:
            self.report(child, _with_heard(_outcome(error), heard, []) if child.probe else _outcome(error))
        if new is None:
            self.report(child, None)
        if child.probe:
            plant([new], heard)

        def adopt(line):
            line.unit = row.unit
            for below in line.children:
                adopt(below)

        adopt(new)
        row.__dict__.update({key: value for key, value in new.__dict__.items() if key not in ("unit", "level", "after")})
        return heard

    @staticmethod
    def report(child, outcome):
        try:
            data = json.dumps(outcome).encode("utf-8")
            while data:
                data = data[os.write(child.pipe, data):]
        finally:
            os._exit(0)

    def trial(self, lines, probe=False):
        if not self.unseen(lines):
            return self.full_trial(lines, probe)
        self.trials += 1
        read_end, write_end = os.pipe()
        pid = os.fork()
        if pid == 0:
            os.close(read_end)
            raise _Child(list(lines), probe, write_end)
        os.close(write_end)
        data = bytearray()
        until = time.monotonic() + TRIAL_LIMIT
        try:
            while True:
                ready, _, _ = select.select([read_end], [], [], max(0.0, until - time.monotonic()))
                if not ready:
                    os.kill(pid, signal.SIGKILL)
                    self.abandoned += 1
                    outcome = {"ok": False, "col": 0, "row": self.line, "message": "That took too long to check.",
                               "hint": "", "words": {}, "marks": {}}
                    data = bytearray(json.dumps(outcome).encode("utf-8"))
                    break
                chunk = os.read(read_end, 65536)
                if not chunk:
                    break
                data += chunk
        finally:
            os.close(read_end)
            os.waitpid(pid, 0)
        try:
            outcome = json.loads(data.decode("utf-8"))
        except ValueError:
            outcome = None
        if outcome is None:
            return self.full_trial(lines, probe)
        self.forked += 1
        if probe:
            outcome["names"] = self.names
        return outcome

    def full_trial(self, lines, probe):
        self.trials += 1
        return self.full.trial(lines, probe)
