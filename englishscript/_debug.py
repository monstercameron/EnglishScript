from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

from . import _reduce_tree as tree
from . import _shown, _why
from ._command_line import recorded_answers
from ._debug_record import _MISSING, HISTORY, record, settled
from ._run_record import Privacy
from .lexer import EnglishError, read_source, tokenize
from .runtime import TaggedValue, Thing, fmt

VERSION = 1
HIDDEN = _shown.PRIVATE
MOST = 8
_TESTS = (("is more than", lambda a, b: a > b), ("is less than", lambda a, b: a < b), ("is at least", lambda a, b: a >= b),
          ("is at most", lambda a, b: a <= b), ("is not", lambda a, b: a != b), ("is", lambda a, b: a == b))
HELP = """Step.  (or: Step into.)      Go to the next sentence, inside a verb or reaction if one starts here.
Step over.                    Go to the next sentence at this level.
Step out.                     Finish this verb or reaction.
Step into the next reaction.  Go to the next reaction that starts.
Back one sentence.            Look at the sentence before this one.
Continue.                     Go to the next breakpoint, or to the end.
Continue to the next failed expectation.
Stop at line 12.              Stop at line 12 of rates.english.
Stop when credit is used.     Stop at each sentence that uses the verb "credit".
Stop when the account's balance changes.   (or: Ada's balance, or the name of a variable)
Watch Ada's balance.          Watch Ada's balance is more than 5.
Why did Smaug become awake?   Why is Ada's balance not 15?   Why is the ruby "in the chest"?
    What made a value or an adjective what it is in this run. (--why LINE tells why a line is in the source.)
Show what changed.  Show the state.  Show the names here.  Show where I am.
Forget the stops.  Start again.  Quit."""


class Refused(Exception):
    pass


class Session:
    def __init__(self, recording, *, show_private=False, entry="the program"):
        self.entry, self.show_private = entry, show_private
        self.compiler = recording.compiler
        self.private = _shown.holds_private(self.compiler)
        self.whole = recording
        if self.private and not show_private:
            recording = _shown.public_run(recording)
        self.recording = recording
        units = [self.compiler.main, *self.compiler.chapters.values()]
        self.headings = {}
        for unit in units:
            file = unit.file if unit is not self.compiler.main else None
            tops = tree.parse(file, getattr(unit, "source", None) or "", 1)
            self.headings.update({(file, node.id): top.text for top in tops for node in top.every()})
        self.sentences = recording.sentences
        self.stops, self.watches = [], []
        self.place, self.seq, self.since = -1, 0, 0
        self.uses = {}
        for sentence in self.sentences:
            if sentence.parent is not None and sentence.cause is None:
                caller = self.sentences[sentence.parent]
                verb = re.match(r"(?:To|When asked to) ([\w-]+)", self.heading(sentence) or "", re.I)
                if verb and sentence.calls > caller.calls:
                    self.uses.setdefault(caller.index, set()).add(verb[1].casefold())
        self.last = max([0, *(sentence.ended or sentence.at for sentence in self.sentences),
                         *(change.at for change in recording.changes)])
        if recording.boundary is not None:
            self.last = min(self.last, recording.boundary.at)

    def heading(self, sentence):
        return self.headings.get((sentence.file, sentence.line))

    def hides(self, key):
        if self.show_private or not self.private:
            return False
        if key[0] == "variable" or key[0] == "name":
            return True
        kind = self.compiler.kinds.get(self.recording.things[key[1]][1])
        if key[0] != "field":
            return False
        return kind is None or key[2] in kind.private_fields or key[2] in self.compiler.forgettable_fields(kind.name) \
            or self.holds_private(kind.fields.get(key[2], ""))

    def holds_private(self, type_):
        plain = str(type_)
        names = [*(kind.word or name for name, kind in self.compiler.kinds.items() if kind.private_fields), *(
            key for key, choice in self.compiler.choice_sets.items() if any(getattr(choice, "private_fields", {}).values()))]
        return any(name in plain for name in names if name)

    def label(self, key):
        if key[0] in ("variable", "name"):
            binding = self.compiler.globals.names.get(key[1]) if key[0] == "variable" else None
            return binding.name if binding is not None else str(key[1])
        name = self.recording.things[key[1]][0]
        return f"{name}'s {key[2]}" if key[0] == "field" else f"{name} is {key[2]}" if key[0] == "mark" else str(name)

    def shown(self, key, value):
        if value is _MISSING:
            return "not there"
        if self.hides(key):
            return HIDDEN
        if key[0] in ("mark", "thing"):
            return "yes" if value else "no"
        type_ = ""
        if key[0] == "field":
            kind = self.compiler.kinds.get(self.recording.things[key[1]][1])
            type_ = kind.fields.get(key[2], "") if kind else ""
        elif key[0] == "variable":
            binding = self.compiler.globals.names.get(key[1])
            type_ = getattr(binding, "type", "") or ""
        try:
            if value is None:
                return "nothing"
            return value.name if isinstance(value, Thing) else fmt(value, type_)
        except Exception:
            return f"a {type(value).__name__}"

    def said(self, text):
        return HIDDEN if self.private and not self.show_private else text

    def said_problem(self, error):
        return error.message if getattr(error, "as_written", False) else self.said(error.message)

    def visible(self, key):
        return key[0] != "variable" or key[1] in self.compiler.globals.names and "\0" not in self.label(key)

    def blocks_of(self, change):
        return [settled(self.recording.blocks[number]) for number in change.within]

    def fate(self, change):
        blocks = self.blocks_of(change)
        if change.cause == "put back":
            return "put back"
        if any(block.imagined for block in blocks):
            return "imagined"
        if any(block.put_back is not None and block.put_back <= self.seq for block in blocks):
            return "put back later"
        return "tentative" if any(self.undecided(block) for block in blocks) else "kept"

    def undecided(self, block):
        if block.put_back is not None:
            return block.put_back > self.seq
        if block.held:
            return block.kept_at is None or block.kept_at > self.seq
        ended = self.sentences[block.sentence].ended if block.sentence is not None else None
        return block.sentence is not None and (ended is None or ended > self.seq)

    def change(self, change):
        shown = {"what": self.label(change.key), "before": self.shown(change.key, change.before),
                 "after": self.shown(change.key, change.after), "status": self.fate(change)}
        if change.sentence is not None:
            sentence = self.sentences[change.sentence]
            shown["by"] = self.where(sentence)
            shown["reaction"] = sentence.reactions > 0
        return shown

    def written(self, text):
        """The program's own words, without values they may state."""
        return Privacy(self.compiler).sentence(text) if text and self.private and not self.show_private else text

    def where(self, sentence):
        return {"file": sentence.file or self.entry, "line": sentence.line, "sentence": self.written(sentence.text)}

    def changes(self, start, end):
        return [self.change(change) for change in self.recording.changes if start < change.at <= end and self.visible(change.key)]

    def state(self):
        values, tentative, imagined = {}, {}, {}
        for change in self.recording.changes:
            if change.at > self.seq:
                break
            if not self.visible(change.key):
                continue
            blocks = self.blocks_of(change)
            unreal = any(block.imagined for block in blocks)
            if change.cause == "put back":
                imagined.pop(change.key, None)
                tentative.pop(change.key, None)
            if unreal:
                imagined[change.key] = change.after
            elif any(self.undecided(block) for block in blocks):
                if change.cause != "put back" or change.after != values.get(change.key, _MISSING):
                    tentative[change.key] = change.after
            elif change.after is _MISSING:
                values.pop(change.key, None)
            else:
                values[change.key] = change.after

        def listed(items):
            return {self.label(key): self.shown(key, value) for key, value in items
                    if key[0] != "thing" and not (key[0] == "mark" and not value)}
        if self.private and not self.show_private:
            for key, value in tuple(values.items()):
                if key[0] == "thing" and value:
                    kind = self.compiler.kinds.get(self.recording.things[key[1]][1])
                    for prop in kind.fields if kind else ():
                        if not _shown.public_field(self.compiler, kind.name, prop):
                            values["field", key[1], prop] = _shown.PRIVATE
        found = {"state": listed(values.items()), "tentative": listed(tentative.items()),
                 "imagined": listed(imagined.items()), "names": {}}
        if self.place >= 0:
            found["names"] = {name: self.shown(("name", name), value)
                              for name, value in self.sentences[self.place].names.items() if "\0" not in str(name)}
        return found

    def view(self, reason=None, start=None):
        if start is not None:
            self.since = start
        view = {"kind": "englishscript.debug", "version": VERSION, "reason": reason, "view": "recording"}
        if self.place < 0:
            view["at"] = None
        else:
            sentence = self.sentences[self.place]
            view["at"] = self.where(sentence)
            view["done"] = sentence.ended is not None and sentence.ended <= self.seq
            view["because"] = self.written(sentence.cause)
            view["imagined"] = sentence.imagined
            view["within"] = [self.where(self.sentences[index]) for index in self.callers(sentence)]
            view["queued"] = [{"reaction": self.written(text), "thing": name, "line": line}
                              for at, text, name, line in sentence.queued if at <= self.seq]
        window = [sentence for sentence in self.sentences if sentence.at <= self.seq]
        view["said"] = [self.said(text) for sentence in window for at, text in sentence.said if self.since < at <= self.seq]
        view["answers"] = [
            {"kind": kind, "question": self.said(question), "answer": self.said(str(answer)),
             "asked_again_because": self.said(complaint) if complaint else None}
            for sentence in window for at, kind, question, answer, complaint in sentence.answers if self.since < at <= self.seq]
        view["problems"] = [{**self.where(sentence), "problem": self.said_problem(sentence.problem)}
                            for sentence in window if sentence.problem is not None and self.since < sentence.ended <= self.seq]
        view["failed"] = [{**self.where(sentence), "fact": self.said(item.fact or "")}
                          for sentence in window if sentence.ended and self.since < sentence.ended <= self.seq
                          for item in sentence.examples if not item.held]
        view["changes"] = self.changes(self.since, self.seq)
        return view

    def callers(self, sentence):
        found, last = [], sentence
        while last.parent is not None:
            parent = self.sentences[last.parent]
            if last.calls > parent.calls or last.reactions > parent.reactions:
                found.append(parent.index)
            last = parent
        return found

    def go(self, index, reason=None):
        start = self.seq
        self.place, self.seq = index, self.sentences[index].at
        return self.view(reason, start)

    def finish(self):
        start, self.seq = self.seq, self.last
        boundary = self.recording.boundary
        if self.sentences:
            self.place = len(self.sentences) - 1
        if boundary is not None:
            return self.view(f"The recording stops here, because {boundary.reason}.", start)
        error = self.recording.error
        if error is not None:
            return self.view(f"The run stopped with a problem: {self.said_problem(error)}", start)
        return self.view("The run is over.", start)

    def after(self, wanted):
        return next((sentence.index for sentence in self.sentences[self.place + 1:] if sentence.at > self.seq and wanted(sentence)), None)

    def forward(self, wanted, reason=None):
        index = self.after(wanted)
        return self.finish() if index is None else self.go(index, reason)

    def step_over(self):
        if self.place < 0:
            return self.forward(lambda sentence: True)
        here = self.sentences[self.place]
        return self.forward(lambda sentence: (sentence.calls, sentence.reactions) <= (here.calls, here.reactions)
                            and sentence.calls <= here.calls and sentence.reactions <= here.reactions)

    def step_out(self):
        if self.place < 0:
            return self.finish()
        here = self.sentences[self.place]
        return self.forward(lambda sentence: sentence.calls + sentence.reactions < here.calls + here.reactions)

    def back(self):
        if self.place < 0:
            return self.view("This is the start of the run.")
        target = self.place if self.seq > self.sentences[self.place].at else self.place - 1
        crossed = [sentence for sentence in self.sentences if sentence.at <= self.seq]
        start = self.sentences[target].at if target >= 0 else 0
        outside = [text for sentence in crossed for at, text in sentence.said if start < at <= self.seq]
        asked = [item for sentence in crossed for item in sentence.answers if start < item[0] <= self.seq]
        self.place, self.seq = target, start
        before = self.sentences[target - 1].at if target > 0 else 0
        reason = "Looking back at the recording. Nothing is undone or run again."
        if outside or asked:
            reason += " What was " + " and ".join([*["said"] * bool(outside), *["asked"] * bool(asked)]) + " stays so."
        return self.view(reason, before)

    def proceed(self, failed=False):
        found = []
        for sentence in self.sentences:
            if failed:
                if sentence.ended and sentence.ended > self.seq and any(not item.held for item in sentence.examples):
                    found.append((sentence.ended, sentence.index, "This expectation does not hold."))
                continue
            if sentence.at > self.seq:
                for stop in self.stops:
                    if stop[0] == "line" and (sentence.file or self.entry, sentence.line) == stop[1:] \
                            or stop[0] == "verb" and stop[1] in self.uses.get(sentence.index, ()):
                        found.append((sentence.at, sentence.index, self.told(stop)))
        for change in () if failed else self.recording.changes:
            if change.at <= self.seq or change.sentence is None:
                continue
            for stop in self.stops:
                if stop[0] == "change" and change.key in stop[1]:
                    found.append((change.at, change.sentence, f"{self.label(change.key)} changed."))
        for number, watch in enumerate(self.watches) if not failed else ():
            was = self.value_of(watch, self.seq)
            for change in self.recording.changes:
                if change.at > self.seq and change.key == watch[1] and change.sentence is not None:
                    now = self.value_of(watch, change.at)
                    if now != was:
                        found.append((change.at, change.sentence, f"{watch[0]}: {self.watched(watch, change.at)}."))
                        break
        if not found:
            return self.finish()
        at, index, reason = min(found)
        start = self.seq
        self.place, self.seq = index, at
        if at != self.sentences[index].at:
            together = {change.at for change in self.recording.changes if change.sentence == index}
            together |= {entry[0] for entry in self.sentences[index].queued}
            while self.seq + 1 in together:
                self.seq += 1
        return self.view(reason, start)

    @staticmethod
    def told(stop):
        return f"{stop[1]}, line {stop[2]}." if stop[0] == "line" else f'"{stop[1]}" is used here.'

    def raw(self, key, at):
        value = _MISSING
        for change in self.recording.changes:
            if change.at > at:
                break
            if change.key == key:
                value = change.after
        return value

    def value_of(self, watch, at):
        value = self.raw(watch[1], at)
        if watch[2] is None or value is _MISSING:
            return value
        try:
            return watch[2](value, watch[3])
        except TypeError:
            return _MISSING

    def watched(self, watch, at=None):
        value = self.value_of(watch, self.seq if at is None else at)
        if self.hides(watch[1]):
            return HIDDEN
        return self.shown(watch[1], value) if watch[2] is None else "not there" if value is _MISSING else "yes" if value else "no"

    def keys(self, text, many=False):
        text = " ".join(text.split())
        owned = re.fullmatch(r"(.+?)(?:'s|’s|') (.+)", text)
        names = {}
        for serial, (name, kind) in self.recording.things.items():
            names.setdefault(str(name).casefold(), []).append((serial, kind))
        if owned:
            owner, prop = re.sub(r"^(?:the|an?|each|any) ", "", owned[1], flags=re.I).casefold(), owned[2].casefold()
            chosen = names.get(owner, [])
            if many and not chosen:
                chosen = [(serial, kind) for serial, (_, kind) in self.recording.things.items()
                          if (self.compiler.kinds[kind].word or kind).casefold() == owner]
            found = [("field", serial, prop) for serial, kind in chosen if prop in self.compiler.kinds[kind].fields]
            if chosen and not found:
                raise Refused(f'"{prop}" is not a stored property, so reading it could run part of the program. '
                              "Name a property that is written in its description.")
            if found:
                return found
        else:
            plain = re.sub(r"^the ", "", text, flags=re.I).casefold()
            found = [("variable", slot) for slot, binding in self.compiler.globals.names.items()
                     if binding.name.casefold() in (plain, text.casefold())]
            if found:
                return found
        raise Refused(f'I can only read a stored property, such as "Ada\'s balance", or a variable of the whole program, '
                      f'and "{text}" is neither. A watch never runs a verb, asks a model or changes anything.')

    def watch(self, text):
        for words, test in _TESTS:
            parts = re.split(rf" {words} ", text, maxsplit=1)
            if len(parts) == 2:
                line = read_source(f"Say {parts[1]}.")[0]
                tokens = [token for token in tokenize(line.text, line, 4, len(line.text)) if token.kind != "END" and token.text != "."]
                known = {"yes": True, "no": False, "nothing": None}
                if len(tokens) != 1 or tokens[0].value is None and tokens[0].text.casefold() not in known:
                    raise Refused("A watch can compare only with one number, amount, quoted text, yes, no or nothing.")
                value = tokens[0].value if tokens[0].value is not None else known[tokens[0].text.casefold()]
                return text, self.keys(parts[0])[0], test, value
        return text, self.keys(text)[0], None, None

    def command(self, text):
        said = " ".join(text.strip().rstrip(".").split())
        low = said.casefold()
        if low.startswith("why "):
            return _why.answer(self, said)
        if low in ("step", "s", "step into", "into", "i"):
            return self.forward(lambda sentence: True)
        if low in ("step over", "over", "next", "n", "o"):
            return self.step_over()
        if low in ("step out", "out", "u"):
            return self.step_out()
        if low in ("step into the next reaction", "next reaction", "r"):
            return self.forward(lambda sentence: sentence.cause is not None and sentence.text.casefold().startswith("whenever"))
        if low in ("back one sentence", "back", "step back", "b"):
            return self.back()
        if low in ("continue", "c"):
            return self.proceed()
        if low in ("continue to the next failed expectation", "next failure", "f"):
            return self.proceed(failed=True)
        if low in ("start again", "restart"):
            self.place, self.seq, self.since = -1, 0, 0
            return self.view("This is the start of the run.")
        if low in ("show what changed", "what changed", "changes"):
            return self.view()
        if low in ("show the state", "state", "show the names here", "names"):
            return {**self.view(), **self.state()}
        if low in ("show where i am", "where", "w"):
            return self.view()
        if low in ("forget the stops", "forget"):
            self.stops, self.watches = [], []
            return self.view("There are no stops or watches now.")
        match = re.fullmatch(r"stop at line (\d+)(?: of (.+))?", said, re.I)
        if match:
            file = match[2] or self.entry
            known = {name or self.entry for name, _ in self.headings}
            if file not in known:
                file = next((name for name in known if name.removesuffix(".english") == file), None)
            if file is None or (None if file == self.entry else file, int(match[1])) not in self.headings:
                raise Refused("The program has no such line.")
            return self.added(("line", file, int(match[1])))
        match = re.fullmatch(r"stop when (.+) changes", said, re.I)
        if match:
            return self.added(("change", tuple(self.keys(match[1], many=True))))
        match = re.fullmatch(r'stop (?:when|at) "?([\w-]+)"?(?: is used)?', said, re.I)
        if match:
            verb = match[1].casefold()
            verbs = {found[1].casefold() for heading in self.headings.values()
                     if (found := re.match(r"(?:To|When asked to) ([\w-]+)", heading, re.I))}
            if verb not in verbs:
                raise Refused(f'The program has no verb "{match[1]}".')
            return self.added(("verb", verb))
        match = re.fullmatch(r"watch (.+)", said, re.I)
        if match:
            watch = self.watch(match[1])
            self.watches.append(watch)
            return {**self.view(f"{watch[0]}: {self.watched(watch)}.")}
        raise Refused('I don\'t know that command. Write "Help." to see them.')

    def added(self, stop):
        self.stops.append(stop)
        return self.view("I will stop there. Continue when you are ready.")

    def shown_watches(self):
        return [{"watch": watch[0], "value": self.watched(watch)} for watch in self.watches]

    def exported(self):
        if self.private and self.show_private:
            return Session(self.whole, entry=self.entry).exported()
        place, seq, since = self.place, self.seq, self.since
        try:
            self.place, self.seq = -1, 0
            steps = []
            for sentence in self.sentences:
                steps.append(self.go(sentence.index))
            steps.append(self.finish())
        finally:
            self.place, self.seq, self.since = place, seq, since
        return {"kind": "englishscript.debug-trace", "version": VERSION, "entry": self.entry, "steps": steps}


def rendered(view, watches=(), every=False):
    lines = []
    at = view["at"]
    if view["reason"]:
        lines.append(view["reason"])
    if at:
        where = f"{at['file']}, line {at['line']}"
        lines.append(f"{'After' if view['done'] else 'At'} {where}: {at['sentence']}")
        if view["because"]:
            lines.append(f"  Because {view['because']}.")
        if view["imagined"]:
            lines.append("  This is only imagined.")
        lines += [f"  Used from {each['file']}, line {each['line']}: {each['sentence']}" for each in view["within"]]
    elif not view["reason"]:
        lines.append("Before the first sentence.")
    status = {"kept": "", "tentative": " (tentative: a later failure could put it back)", "imagined": " (only imagined)",
              "put back": " (put back)", "put back later": " (it was put back afterwards)"}
    shown = view["changes"] if every else view["changes"][-MOST:]
    if len(shown) < len(view["changes"]):
        lines.append(f"  {len(view['changes']) - len(shown)} earlier changes. Write \"Show what changed.\" to see them.")
    for change in shown:
        by = change.get("by")
        source = f"  line {by['line']}{' of ' + by['file'] if by['file'] != (at or by)['file'] else ''}" if by else "  "
        reaction = ", in a reaction" if change.get("reaction") else ""
        lines.append(f"{source}{reaction}: {change['what']}: {change['before']} → {change['after']}{status[change['status']]}")
    lines += [f"  Queued: {item['reaction']} ({item['thing']})" for item in view.get("queued", ())]
    lines += [f"  Said: {text}" for text in view["said"]]
    for item in view["answers"]:
        if item["asked_again_because"]:
            lines.append(f"  Asked again: {item['asked_again_because']}")
        lines.append(f"  Recorded answer to \"{item['question']}\": {item['answer']}")
    lines += [f"  Problem at line {item['line']}: {item['problem']}" for item in view["problems"]]
    lines += [f"  Does not hold, line {item['line']}: {item['sentence']} {item['fact']}".rstrip() for item in view["failed"]]
    for title, key in (("Names here", "names"), ("State", "state"), ("Tentative, until the block ends", "tentative"),
                       ("Imagined", "imagined_state")):
        values = view.get(key)
        if values:
            lines.append(f"{title}:")
            lines += [f"  {name}: {value}" for name, value in values.items()]
    lines += [f"  Watching {item['watch']}: {item['value']}" for item in watches]
    return "\n".join(lines)


def main(argv=None, echo=True):
    parser = argparse.ArgumentParser(
        prog="python -m englishscript debug",
        description="Run a program once as --test does, record it, and look through the recording sentence by sentence. "
                    "It writes no files, and asks no live model.")
    parser.add_argument("file", metavar="FILE")
    parser.add_argument("--example", metavar="NAME", help="record this named example")
    parser.add_argument("--seed", help="the seed for random choices")
    parser.add_argument("--model", type=recorded_answers, metavar="replay:FILE", help="recorded answers for a model or judge")
    parser.add_argument("--command", action="append", metavar="SENTENCE", help="a command to carry out; may be repeated")
    parser.add_argument("--limit", type=int, default=HISTORY, metavar="N", help=f"the most sentences to keep ({HISTORY})")
    parser.add_argument("--show-private", action="store_true", help="show private values here; --output never writes them")
    parser.add_argument("--output", metavar="FILE", help="write the whole recording to a new file")
    parser.add_argument("--json", action="store_true", help="answer each command with one line of JSON")
    args = parser.parse_args(argv)
    if args.limit < 1:
        parser.error("--limit must be a positive whole number")
    from . import compile_source
    path = Path(args.file)
    try:
        source = path.read_text(encoding="utf-8-sig")
        program = compile_source(source, os.path.dirname(args.file) or ".", args.file)
        seed = int(args.seed) if args.seed and re.fullmatch(r"-?\d+", args.seed) else args.seed
        program.compiler.show_private = args.show_private
        recording = record(program, args.example, seed=seed, replay=args.model, limit=args.limit)
        session = Session(recording, show_private=args.show_private, entry=path.name)
        if args.output:
            with open(args.output, "x", encoding="utf-8") as handle:
                json.dump(session.exported(), handle, ensure_ascii=False, indent=2)
    except EnglishError as error:
        print("\n" + error.render(args.file), file=sys.stderr)
        return 1
    except FileExistsError:
        print(f"{args.output} already exists. Name a new one.", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"I couldn't open {error.filename}: {error.strerror}.", file=sys.stderr)
        return 1
    except (ValueError, UnicodeError) as error:
        print(str(error), file=sys.stderr)
        return 1
    asked = iter(args.command) if args.command else None
    if asked is None and not args.json:
        print(f"Recorded {len(recording.sentences):,} sentences. Write \"Help.\" to see the commands.")
    status = 0
    while True:
        if asked is not None:
            text = next(asked, None)
        else:
            try:
                text = input("" if args.json else "> ")
            except (EOFError, KeyboardInterrupt):
                text = None
        if text is None or text.strip().rstrip(".").casefold() in ("quit", "q"):
            return status
        if not text.strip():
            continue
        if text.strip().rstrip(".").casefold() in ("help", "h", "?"):
            print(json.dumps({"help": HELP.splitlines()}) if args.json else HELP)
            continue
        if asked is not None and not args.json and echo:
            print(f"> {text}")
        try:
            view = session.command(text)
            if view["kind"] == "englishscript.why":
                print(json.dumps(view, ensure_ascii=False) if args.json else "\n".join(view["answer"]))
                continue
            if "imagined" in view and isinstance(view["imagined"], dict):
                view["imagined_state"] = view.pop("imagined")
                view["imagined"] = session.sentences[session.place].imagined if session.place >= 0 else False
            view["watches"] = session.shown_watches()
            print(json.dumps(view, ensure_ascii=False) if args.json else rendered(view, view["watches"], "change" in text.casefold() and text.casefold().startswith(("show", "what", "change"))))
        except (Refused, _why.NotAsked, EnglishError) as error:
            status = 1
            message = getattr(error, "message", None) or str(error)
            refused = {"kind": "englishscript.debug", "version": VERSION, "refused": message}
            if isinstance(error, _why.NotAsked):
                refused.update(kind="englishscript.why", version=_why.VERSION, **{"try": error.tries})
            print(json.dumps(refused, ensure_ascii=False) if args.json else message)
