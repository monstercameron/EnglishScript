"""record-run: what one run of a program did, kept so that another version's run can be compared with it."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

from . import _shown
from ._command_line import recorded_answers
from ._debug_record import _MISSING, record as record_steps
from .lexer import EnglishError
from .runtime import Thing, said

KIND = "englishscript.run"
FORMAT = 1
MOST_SENTENCES = 10_000
WITHHELD = _shown.PRIVATE


class Privacy:
    """What a record may show of a program that has private information."""

    def __init__(self, compiler):
        self.fields = {(kind.name, name) for kind in compiler.kinds.values() for name in kind.private_fields}
        self.values = {name for name, binding in compiler.globals.names.items() if binding.protected}
        self.any = _shown.holds_private(compiler)
        self.words = {tuple(name.split()) for _, name in self.fields} | {tuple(name.split()) for name in self.values}
        self.withheld = 0

    def redacted(self, text):
        return re.sub(r'"[^"]*"|\d+(?:[,.]\d+)*', "...", text)

    def sentence(self, text):
        """The sentence without the values written in it, which may be private or become so."""
        return self.redacted(text) if self.any else text

    def names_private(self, text):
        words = [word.strip('.,:;"(){}').removesuffix("'s") for word in text.lower().split()]
        return any(tuple(words[at:at + len(name)]) == name for name in self.words for at in range(len(words)))

    def said(self, text, sentence):
        """In a program with private information, only words the sentence itself writes out are shown."""
        if not self.any or f'"{text}"' in sentence and "{" not in sentence and not self.names_private(sentence):
            return text
        return WITHHELD


class Telling:
    """Turns a recording of the debugger into events, each with the sentence and the reaction it came from."""

    def __init__(self, recording):
        self.privacy = Privacy(recording.compiler)
        if self.privacy.any:
            recording = _shown.public_run(recording)
        self.recording, self.compiler, self.sentences = recording, recording.compiler, recording.sentences
        self.state, self.names, self.headings = {}, {}, []
        latest, counts = {}, {}
        for each in self.sentences:
            self.headings.append(latest.get(each.parent))
            if each.cause is not None:
                latest[each.parent] = each
        for serial, (name, kind) in sorted(recording.things.items()):
            counts[kind, name] = counts.get((kind, name), 0) + 1
            self.names[serial] = kind, str(name) if counts[kind, name] == 1 else f"{name} ({counts[kind, name]})"

    def events(self):
        found = [(change.at, "change", change.sentence, change) for change in self.recording.changes]
        for each in self.sentences:
            found += [(at, "said", each.index, text) for at, text in each.said]
            found += [(at, "asked", each.index, question) for at, _, question, *_ in each.answers]
            if each.problem is not None:
                found.append((each.ended, "stopped" if each.problem is self.recording.error else "failed", each.index, each.problem.message))
        error = self.recording.error
        if error is not None and all(each.problem is not error for each in self.sentences) \
                and _shown.may_tell_whether_it_stopped(self.compiler):
            at = self.sentences[-1].index if self.sentences and not self.privacy.any else None
            found.append((float("inf"), "stopped", at, error.message))
        told = [self.event(*each) for each in sorted(found, key=lambda each: each[0])]
        return [{"event": number, **event} for number, event in enumerate(filter(None, told), 1)]

    def event(self, _at, what, sentence, said):
        text = self.sentences[sentence].text if sentence is not None else ""
        if what == "change":
            more = self.change(said, text)
            if more is None:
                return None
        elif what == "asked":
            more = {"text": str(said)}
        else:
            more = {"text": self.privacy.said(said, text if what == "said" else "")}
        return {"what": what, **more, **self.origin(sentence)}

    def change(self, change, sentence):
        key, binding = change.key, None
        if key[0] == "variable":
            binding = self.compiler.globals.names.get(key[1])
            if binding is None or change.after == WITHHELD or isinstance(change.after, Thing) and str(change.after.name) == key[1]:
                return None
            kind, subject, private, type_ = "", f"the {key[1]}", key[1] in self.privacy.values, binding.type
        else:
            kind, name = self.names[key[1]]
            described = self.compiler.kinds.get(kind)
            private, type_ = False, ""
            subject = name if key[0] == "thing" else f"{name} is {key[2]}"
            if key[0] == "field":
                subject, private = f"{name}'s {key[2]}", (kind, key[2]) in self.privacy.fields
                type_ = described.fields.get(key[2], "") if described is not None else ""
        before, after = (self.told(key[0], value, type_, private) for value in (change.before, change.after))
        if before == after and not private:
            return None
        self.state[kind, subject] = after
        return {"kind": kind, "subject": subject, "before": before, "after": after,
                "put_back": change.cause == "put back" or sentence.startswith("Undo the step")}

    @staticmethod
    def told(sort, value, type_, private):
        if value is _MISSING or sort in ("thing", "mark") and not value:
            return None
        if sort in ("thing", "mark"):
            return "exists" if sort == "thing" else "yes"
        if private:
            return WITHHELD
        try:
            return str(value.name) if isinstance(value, Thing) else said(value, str(type_ or ""))
        except Exception:
            return f"a {type(value).__name__} that can't be shown"

    def place(self, sentence):
        return {"file": sentence.file, "line": sentence.line, "sentence": self.privacy.sentence(sentence.text)}

    def origin(self, index):
        found = {"at": None, "reaction": None, "set_off_by": None, "calls": []}
        if index is None:
            return found
        here = self.sentences[index]
        found["at"] = self.place(here)
        while here is not None:
            outer = self.sentences[here.parent] if here.parent is not None else None
            heading = here if here.cause is not None else self.heading(here, outer)
            if heading is not None:
                found["reaction"] = {**self.place(heading), "cause": self.privacy.sentence(heading.cause)}
                found["set_off_by"] = self.place(outer) if outer is not None else None
                break
            if outer is not None:
                found["calls"].insert(0, self.place(outer))
            here = outer
        return found

    def heading(self, sentence, outer):
        """The "Whenever" or settled block that this sentence is directly inside."""
        if not (sentence.reactions > outer.reactions if outer is not None else sentence.level > 0):
            return None
        return self.headings[sentence.index]


def record(source, folder, name, *, seed=0, answers=None, limit=MOST_SENTENCES):
    """Run a closed program once and return what it did. Nothing outside the program is reached."""
    from ._memory import replay_safety_reason, separate_rule_metadata
    from .compiler import compile_source
    from .describe import compute_ast_sha256

    program = compile_source(separate_rule_metadata(source)[0], folder=folder, name=name, prove=False)
    unsafe = replay_safety_reason(program)
    if unsafe is not None:
        raise EnglishError(unsafe, hint="Only a program that stays by itself can be recorded.")
    try:
        recording = record_steps(program, seed=seed, replay=answers, limit=limit, stops=True)
    except ValueError as error:
        raise EnglishError(str(error)) from None
    telling, full = Telling(recording), recording.boundary
    events = telling.events()
    return {
        "kind": KIND, "format": FORMAT, "program": Path(name).name,
        "pin": "sha256:" + compute_ast_sha256(source, folder=folder, name=name),
        "seed": seed, "answers": hashlib.sha256(Path(answers).read_bytes()).hexdigest() if answers is not None else None,
        "ended": "cut short" if full else "not told" if not _shown.may_tell_whether_it_stopped(recording.compiler)
        else "stopped" if recording.error is not None else "finished",
        "complete": full is None,
        "why_incomplete": f"Only the first {len(recording.sentences):,} sentences were recorded: {full.reason}." if full else None,
        "sentences": len(telling.sentences), "withheld": telling.privacy.withheld, "private": telling.privacy.any,
        "ran": list({(each.file or "", each.line): telling.place(each) for each in telling.sentences}.values()),
        "events": events,
        "final": [{"kind": kind, "subject": subject, "value": value}
                  for (kind, subject), value in sorted(telling.state.items()) if value is not None],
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
    parser.add_argument("--model", type=recorded_answers, metavar="replay:FILE",
                        help="recorded answers to use, as --model record:FILE:MODEL keeps them")
    parser.add_argument("--limit", type=int, default=MOST_SENTENCES, metavar="N",
                        help=f"record at most N sentences (default: {MOST_SENTENCES})")
    parser.add_argument("--json", action="store_true", help="say a refusal as data")
    args = parser.parse_args(argv)
    if args.limit < 1:
        parser.error("--limit must be a positive whole number")
    path, target = Path(args.file), Path(args.run)
    try:
        if target.exists():
            read_run(target)
        source = path.read_text(encoding="utf-8")
        report = record(source, str(path.parent), str(path), seed=args.seed, answers=args.model, limit=args.limit)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    except EnglishError as error:
        print("\n" + error.render(args.file), file=sys.stderr)
        return 1
    except (OSError, UnicodeError) as error:
        print(f"I couldn't use {getattr(error, 'filename', None) or args.file}: {getattr(error, 'strerror', None) or error}.", file=sys.stderr)
        return 1
    many = len(report["events"])
    print(f"Recorded {report['sentences']:,} sentences and {many:,} event{'' if many == 1 else 's'} in {args.run}."
          + ("" if report["complete"] else f" {report['why_incomplete']}")
          + (" The program has private information, so what it said inside a verb, a reaction or a block is left out."
             if report["private"] else ""))
    return 0
