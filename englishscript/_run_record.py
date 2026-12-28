"""record-run: what one run of a program did, kept so that another version's run can be compared with it."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import re
import sys

from ._sections import flat
from .lexer import EnglishError
from .runtime import Thing, said

KIND = "englishscript.run"
FORMAT = 1
MOST_SENTENCES = 10_000
WITHHELD = "(private)"
MARKED, MADE = "is", "exists"


class _Enough(Exception):
    pass


class Privacy:
    """What a record may show of a program that has private information."""

    def __init__(self, compiler):
        self.fields = {(kind.name, name) for kind in compiler.kinds.values() for name in kind.private_fields}
        self.values = {name for name, binding in compiler.globals.names.items() if binding.protected}
        self.any = bool(self.fields or self.values)
        self.words = {tuple(name.split()) for _, name in self.fields} | {tuple(name.split()) for name in self.values}
        self.withheld = 0

    def sentence(self, text):
        """A sentence that names something private may state its value, and any other may pass one on."""
        if not self.any:
            return text
        words = [word.strip('.,:;"(){}').removesuffix("'s") for word in text.lower().split()]
        named = any(tuple(words[at:at + len(name)]) == name for name in self.words for at in range(len(words)))
        return WITHHELD if named else re.sub(r'"[^"]*"|\d[\d,.]*(?=\d)|\d', "...", text)

    def said(self, text, sentence):
        """In a program with private information, only words the sentence itself writes out are shown."""
        if not self.any or f'"{text}"' in sentence and "{" not in sentence and self.sentence(sentence) != WITHHELD:
            return text
        self.withheld += 1
        return WITHHELD


class Recorder:
    """A trace that keeps each change, message, question and failure with the sentence and reaction it came from."""

    def __init__(self, compiler, limit=MOST_SENTENCES):
        self.compiler, self.limit = compiler, limit
        self.privacy = Privacy(compiler)
        self.world, self.state = None, {}
        self.events, self.ran, self.frames = [], {}, []
        self.sentences = 0
        self.only_answers = {_where(line) for item in compiler.workouts.values() if getattr(item, "line", None) is not None
                             for line in flat(item.line)}

    def bind(self, world):
        self.world = world
        plain = world.snapshot

        def snapshot(*args, **more):
            put_back = plain(*args, **more)

            def restore():
                error = sys.exc_info()[1]
                self.changes()
                if isinstance(error, EnglishError):
                    self.failed(error)
                put_back()
                self.changes(putting_back=True)
            return restore
        world.snapshot = snapshot

    def __call__(self, depth, file, line, sentence, cause):
        self.changes()
        self.sentences += 1
        if self.sentences > self.limit:
            raise _Enough
        here = len(self.world.chain), self.world.depth, depth
        self.frames = [frame for frame in self.frames if frame[0] < here]
        shown = self.privacy.sentence(sentence)
        place = {"file": file, "line": line, "sentence": shown}
        self.frames.append((here, place, None if cause is None else self.privacy.sentence(cause), sentence))
        self.ran.setdefault((file or "", line, shown), None)

    def add(self, what, **more):
        event = {"event": len(self.events) + 1, "what": what, **more, "at": None, "reaction": None, "set_off_by": None,
                 "calls": []}
        frames = self.changing() if what == "change" else self.frames
        if frames:
            event["at"] = frames[-1][1]
            outer = [index for index, frame in enumerate(frames) if frame[2] is not None]
            if outer:
                _, place, cause, _ = frames[outer[-1]]
                event["reaction"] = {**place, "cause": cause}
                event["set_off_by"] = frames[outer[-1] - 1][1] if outer[-1] else None
            event["calls"] = [frame[1] for frame in frames[outer[-1] + 1 if outer else 0:-1]]
        self.events.append(event)
        return event

    def changing(self):
        """The sentences being carried out, without a worked-out value that has already given its answer."""
        frames = list(self.frames)
        while len(frames) > 1 and ((frames[-1][1]["file"] or "", frames[-1][1]["line"]) in self.only_answers
                                   or frames[-1][1]["sentence"].lower().startswith("the answer is")):
            outer = [frame for frame in frames if frame[0][:2] < frames[-1][0][:2]]
            if not outer:
                break
            frames = outer
        return frames

    def out(self, text=""):
        self.changes()
        self.add("said", text=self.privacy.said(str(text), self.frames[-1][3] if self.frames else ""))

    def asked(self, listener):
        def ask(question, *rest, **more):
            self.changes()
            self.add("asked", text=str(question))
            return listener(question, *rest, **more)
        return ask

    def failed(self, error, stopped=False):
        event = self.add("stopped" if stopped else "failed", text=error.message)
        if self.privacy.any:
            event["text"] = WITHHELD
            self.privacy.withheld += 1
        if error.line is not None and event["at"] is not None and error.line.number != event["at"]["line"]:
            event["at"] = {"file": getattr(getattr(error.line, "unit", None), "file", None), "line": error.line.number,
                           "sentence": self.privacy.sentence(error.line.text.strip())}

    def changes(self, putting_back=False):
        if self.world is None:
            return
        now = self.look()
        putting_back = putting_back or bool(self.frames) and self.frames[-1][1]["sentence"].startswith("Undo the step")
        for key in dict.fromkeys((*self.state, *now)):
            before, after = self.state.get(key), now.get(key)
            if before == after:
                continue
            kind, subject, private = key
            shown = [WITHHELD if private and value is not None else value for value in (before, after)]
            self.add("change", kind=kind, subject=subject, before=shown[0], after=shown[1], put_back=putting_back)
        self.state = now

    def look(self):
        """{(kind, what, whether it is private): what it is}."""
        found = {}
        for kind_name, things in self.world.things.items():
            kind = self.compiler.kinds.get(kind_name)
            counts = {}
            for thing in things:
                if thing.kind != kind_name:
                    continue
                name = str(thing.name)
                counts[name] = counts.get(name, 0) + 1
                name = name if counts[name] == 1 else f"{name} ({counts[name]})"
                found[kind_name, name, False] = MADE
                for field, value in thing.fields.items():
                    type_ = kind.fields.get(field, "") if kind is not None else ""
                    found[kind_name, f"{name}'s {field}", (kind_name, field) in self.privacy.fields] = self.told(value, type_)
                declared = list(kind.adjectives) if kind is not None else []
                for mark in sorted(thing.marks, key=lambda mark: (mark not in declared, mark in declared and declared.index(mark), mark)):
                    found[kind_name, f"{name} {MARKED} {mark}", False] = "yes"
        for name, value in self.world.globals.vars.items():
            binding = self.compiler.globals.names.get(name)
            if binding is None or isinstance(value, Thing) and str(value.name) == name:
                continue
            found["", f"the {name}", name in self.privacy.values] = self.told(value, binding.type)
        return found

    @staticmethod
    def told(value, type_):
        try:
            return str(value.name) if isinstance(value, Thing) else said(value, str(type_ or ""))
        except Exception:
            return f"a {type(value).__name__} that can't be shown"

    def final(self):
        return [{"kind": kind, "subject": subject, "value": WITHHELD if private else value}
                for (kind, subject, private), value in sorted(self.state.items())]


def _where(line):
    unit = getattr(line, "unit", None)
    return (unit.file if getattr(unit, "kind", None) == "chapter" else None) or "", line.number


def record(source, folder, name, *, seed=0, answers=None, limit=MOST_SENTENCES):
    """Run a closed program once and return what it did. Nothing outside the program is reached."""
    from ._memory import replay_safety_reason, separate_rule_metadata
    from .compiler import compile_source, no_digit_limit
    from .describe import compute_ast_sha256

    program = compile_source(separate_rule_metadata(source)[0], folder=folder, name=name, prove=False)
    unsafe = replay_safety_reason(program)
    if unsafe is not None:
        raise EnglishError(unsafe, hint="Only a program that stays by itself can be recorded.")
    recorder, listeners, digest = Recorder(program.compiler, limit), {}, None
    if answers is not None:
        from .models import Transcript
        transcript = Transcript(answers)
        digest = hashlib.sha256(Path(answers).read_bytes()).hexdigest()
        listeners = {"model": recorder.asked(transcript.model), "judge": recorder.asked(transcript.judge)}
    ended, why = "finished", None

    async def run():
        return await program.run_async(out=recorder.out, err=lambda *_: None, ask=lambda _question: None, trace=recorder,
                                       on_world=recorder.bind, simulated=True, seed=seed, **listeners)

    with no_digit_limit():
        try:
            asyncio.run(run())
            recorder.changes()
        except _Enough:
            ended, why = "cut short", f"Only the first {limit:,} sentences were recorded."
        except EnglishError as error:
            recorder.changes()
            recorder.failed(error, stopped=True)
            ended = "stopped"
    return {
        "kind": KIND, "format": FORMAT, "program": Path(name).name,
        "pin": "sha256:" + compute_ast_sha256(source, folder=folder, name=name),
        "seed": seed, "answers": digest, "ended": ended, "complete": why is None, "why_incomplete": why,
        "sentences": min(recorder.sentences, limit), "withheld": recorder.privacy.withheld,
        "private": recorder.privacy.any,
        "ran": [{"file": file or None, "line": line, "sentence": sentence} for file, line, sentence in recorder.ran],
        "events": recorder.events, "final": recorder.final(),
    }


def read_run(path):
    """A recorded run, or an error that says why the file isn't one."""
    def refuse(why):
        return EnglishError(f"{path} isn't a recorded run: {why}.",
                            hint="Record one with: python -m englishscript record-run PROGRAM RUN.json")
    try:
        found = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as error:
        raise EnglishError(f"I couldn't open {path}: {error.strerror}.") from None
    except (ValueError, RecursionError):
        raise refuse("it isn't JSON") from None
    if not isinstance(found, dict) or found.get("kind") != KIND:
        raise refuse("something else wrote it")
    if found.get("format") != FORMAT:
        raise refuse(f"it has format {found.get('format')}, and this version reads format {FORMAT}")
    wanted = {"program": str, "pin": str, "seed": int, "complete": bool, "sentences": int, "withheld": int, "ran": list,
              "events": list, "final": list, "ended": str}
    for name, type_ in wanted.items():
        if not isinstance(found.get(name), type_):
            raise refuse(f'its "{name}" is missing or damaged')
    for event in found["events"]:
        good = isinstance(event, dict) and isinstance(event.get("event"), int) and isinstance(event.get("calls"), list)
        words = ("kind", "subject") if good and event.get("what") == "change" else ("text",)
        places = [] if not good else [each for each in (event.get("at"), event.get("reaction"), event.get("set_off_by"), *event["calls"]) if each is not None]
        if (not good or event.get("what") not in ("change", "said", "asked", "failed", "stopped")
                or not all(isinstance(event.get(word), str) for word in words) or not all(map(_a_place, places))):
            raise refuse("one of its events is damaged")
    if not all(map(_a_place, found["ran"])) or not all(
            isinstance(each, dict) and all(isinstance(each.get(word), str) for word in ("kind", "subject", "value"))
            for each in found["final"]):
        raise refuse("part of it is damaged")
    return found


def _a_place(place):
    return isinstance(place, dict) and isinstance(place.get("line"), int) and isinstance(place.get("sentence"), str)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m englishscript record-run",
                                     description="Run a program by itself and keep what it did in a file.")
    parser.add_argument("file", metavar="PROGRAM")
    parser.add_argument("run", metavar="RUN.json")
    parser.add_argument("--seed", type=int, default=0, help="the seed for chance (default: 0)")
    parser.add_argument("--answers", metavar="FILE", help="recorded model answers to use, as --model record:FILE:MODEL keeps them")
    parser.add_argument("--limit", type=int, default=MOST_SENTENCES, metavar="N",
                        help=f"record at most N sentences (default: {MOST_SENTENCES})")
    args = parser.parse_args(argv)
    if args.limit < 1:
        parser.error("--limit must be a positive whole number")
    path, target = Path(args.file), Path(args.run)
    try:
        if target.exists():
            read_run(target)
        source = path.read_text(encoding="utf-8")
        report = record(source, str(path.parent), str(path), seed=args.seed, answers=args.answers, limit=args.limit)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    except EnglishError as error:
        print("\n" + error.render(args.file), file=sys.stderr)
        return 1
    except (OSError, UnicodeError) as error:
        print(f"I couldn't use {getattr(error, 'filename', None) or args.file}: {getattr(error, 'strerror', None) or error}.", file=sys.stderr)
        return 1
    many = len(report["events"])
    print(f"Recorded {report['sentences']:,} sentences and {many:,} event{'' if many == 1 else 's'} in {args.run}."
          + ("" if report["complete"] else f" {report['why_incomplete']}"))
    return 0
