from __future__ import annotations

import math
import re

from ._debug_record import _MISSING, Label, _place, reads_only_stored
from ._shown import may_tell_whether_it_stopped

VERSION = 1
MOST = 10
PRIVATE = ("That depends on private data, so I can't answer it, whatever happened. "
           "Add --show-private to see it.")
_SHORT = re.compile(r"\b\w+n['’]t\b", re.I)


class NotAsked(Exception):
    def __init__(self, message, tries=()):
        if tries:
            message += " Write " + " or ".join(f'"{each}"' for each in tries) + "."
        super().__init__(message)
        self.tries = list(tries)


def answer(session, question):
    said = " ".join(question.replace("’", "'").split()).rstrip("?. ")
    before = session.seq
    if session.place < 0 or before >= session.last:
        session.seq = math.inf
    try:
        why = _Why(session)
        lines = why.ask(said)
        lines += why.cut_short()
        return {"kind": "englishscript.why", "version": VERSION, "question": question.strip(), "answer": lines,
                "changes": [why.data(change) for change in why.told]}
    finally:
        session.seq = before


def _short_form(said):
    return _SHORT.search(re.sub(r'"[^"]*"', '""', said))


class _Why:
    def __init__(self, session):
        self.session = session
        self.recording = session.recording
        self.compiler = session.compiler
        self.public = session.private and not session.show_private
        self.told = []
        self.things = {}
        for serial, (name, kind) in self.recording.things.items():
            self.things.setdefault(str(name).casefold(), []).append((serial, str(name), kind))

    def ask(self, said):
        if not _short_form(said):
            found = re.fullmatch(r"why did (.+?) become (not )?([\w-]+)", said, re.I)
            if found:
                return self.became(found[1], found[3], not found[2])
            found = re.fullmatch(r"why is (.+)", said, re.I)
            if found:
                return self.is_(found[1])
        self.teach(said)

    def cut_short(self):
        boundary, error = self.recording.boundary, self.recording.error
        if self.session.seq != math.inf:
            return []
        if boundary is not None:
            return [f"The recording stops before the run does, because {boundary.reason}."]
        if error is not None and (not self.public or may_tell_whether_it_stopped(self.compiler)):
            return [f"The run stopped with a problem: {self.session.said_problem(error)}"]
        return []

    def real(self, key, log=None):
        session = self.session
        return [change for change in (self.recording.changes if log is None else log)
                if change.key == key and change.at <= session.seq and session.fate(change) in ("kept", "tentative")]

    def unreal(self, key, log=None):
        session = self.session
        return [change for change in (self.recording.changes if log is None else log)
                if change.key == key and change.at <= session.seq
                and session.fate(change) in ("imagined", "put back later")]

    def subject(self, rest):
        candidates = []
        for named in self.things.values():
            for serial, name, kind in named:
                candidates.append((name, ("thing", serial)))
                candidates += [(f"{name}'s {prop}", ("field", serial, prop)) for prop in self.compiler.kinds[kind].fields]
        candidates += [(binding.name, ("variable", slot)) for slot, binding in self.compiler.globals.names.items()
                       if "\0" not in binding.name]
        low = rest.casefold()
        found = None
        for text, key in candidates:
            for written in (text, f"the {text}"):
                wanted = written.casefold()
                if (low == wanted or low.startswith(wanted + " ")) and (found is None or len(wanted) > found[0]):
                    found = len(wanted), text, key
        if found is None:
            return None
        length, text, key = found
        if key[0] != "variable" and len(self.things[str(self.recording.things[key[1]][0]).casefold()]) > 1:
            raise NotAsked(f'There is more than one thing called "{self.recording.things[key[1]][0]}", '
                           "so I can't tell which you mean.")
        return key, rest[length:].strip()

    def adjective(self, serial, word):
        name, kind = self.recording.things[serial]
        adjective = self.compiler.kinds[kind].adjectives.get(word.casefold())
        if adjective is None:
            known = self.adjectives(kind)
            raise NotAsked(f'I don\'t know "{word}" for {name}.',
                           [f"Why did {name} become {each}?" for each in known[:3]])
        if self.public and adjective.protected:
            raise NotAsked(PRIVATE)
        if adjective.roles:
            raise NotAsked(f'"{adjective.name}" is asked with a {adjective.roles[0].name}, so there is no moment when '
                           f"{name} becomes {adjective.name}.")
        if not (adjective.stored or reads_only_stored(adjective)):
            raise NotAsked(f'Working out "{adjective.name}" runs a part of the program or asks outside it, so I '
                           "can't say when it changed. A question never runs a verb, asks a model or changes anything.")
        return adjective

    def adjectives(self, kind):
        return [adjective.name for _, adjective in self.compiler.kinds[kind].adjectives.every()
                if not adjective.roles and (adjective.stored or reads_only_stored(adjective))
                and not (self.public and adjective.protected)]

    def became(self, subject, word, target):
        found = self.subject(subject)
        if found is None or found[0][0] != "thing" or found[1]:
            self.teach(f"why did {subject} become {word}")
        serial = found[0][1]
        adjective = self.adjective(serial, word)
        return self.adjective_answer(serial, adjective, target, None)

    def is_(self, rest):
        found = self.subject(rest)
        if found is None:
            self.teach(f"why is {rest}")
        key, tail = found
        negated = tail.casefold() == "not" or tail.casefold().startswith("not ")
        if negated:
            tail = tail[3:].strip()
        if not tail:
            self.teach(f"why is {rest}")
        if key[0] == "thing":
            if not re.fullmatch(r"[\w-]+", tail):
                self.teach(f"why is {rest}")
            adjective = self.adjective(key[1], tail)
            return self.adjective_answer(key[1], adjective, None, not negated)
        if self.session.hides(key):
            raise NotAsked(PRIVATE)
        place = self.place(key)
        try:
            watch = self.session.watch(f"{place} is {tail}")
        except Exception as error:
            number = re.match(r"(\$?\d+(?:\.\d+)?) \S", tail)
            if number:
                raise NotAsked("A value is written alone.",
                               [f"Why is {place} {'not ' if negated else ''}{number[1]}?"]) from None
            if type(error).__name__ != "Refused":
                raise
            raise NotAsked("A question can compare only with one number, amount, quoted text, yes, no or "
                           "nothing.") from None
        return self.value_answer(key, tail, watch[2], watch[3], negated)

    def place(self, key):
        if key[0] == "variable":
            return f"the {self.compiler.globals.names[key[1]].name}"
        return f"{self.recording.things[key[1]][0]}'s {key[2]}"

    def name(self, key):
        if key[0] == "variable":
            return f"the {self.session.label(key)}"
        return self.session.label(key)

    def value(self, key, value):
        shown = self.session.shown(key, value)
        if isinstance(value, str) and not self.session.hides(key):
            type_ = ""
            if key[0] == "field":
                type_ = self.compiler.kinds[self.recording.things[key[1]][1]].fields.get(key[2], "")
            elif key[0] == "variable":
                type_ = getattr(self.compiler.globals.names.get(key[1]), "type", "")
            if str(type_).endswith("text"):
                return f'"{shown}"'
        return shown

    def line(self, sentence):
        return f"line {sentence.line}" + (f" of {sentence.file}" if sentence.file else "")

    def text(self, sentence):
        return self.session.written(sentence.text)

    def by(self, change):
        return None if change.sentence is None else self.session.sentences[change.sentence]

    def outer(self, sentence):
        while sentence.parent is not None and (sentence.calls or sentence.reactions):
            sentence = self.session.sentences[sentence.parent]
        return sentence

    def moment(self, change):
        return "the end of the run" if change.sentence is None else self.line(self.outer(self.by(change)))

    def context(self, change):
        sentence, parts = self.by(change), []
        for label in change.labels:
            started = None if label.sentence is None else self.session.sentences[label.sentence]
            where = "" if started is None else self.line(started)
            if label.kind == "step":
                called = "" if self.public else f' called "{label.value}"'
                parts.append(f"in the step{called} ({where})")
            else:
                parts.append(f"on attempt {label.value} of {where}")
        if not parts and sentence is not None:
            if sentence.reactions:
                parts.append("in a reaction")
            elif sentence.calls:
                caller = self.outer(sentence)
                parts.append(f'in "{self.text(caller).removesuffix(".")}" ({self.line(caller)})')
        return "".join(f", {part}" for part in parts)

    def data(self, change):
        found = self.session.change(change)
        for label in change.labels:
            if label.kind == "attempt" or not self.public:
                found[label.kind] = label.value
        return found

    def history(self, key, changes):
        groups, left = [], len(changes) - MOST
        chosen = changes if left <= 0 else [*changes[:MOST // 2], None, *changes[-(MOST // 2):]]
        for change in chosen:
            if change is None:
                groups.append(None)
                continue
            self.told.append(change)
            sentence = self.by(change)
            mark = None if sentence is None else (sentence.file, sentence.line, self.context(change))
            if groups and groups[-1] is not None and groups[-1][0] == mark:
                groups[-1][1].append(change)
            else:
                groups.append((mark, [change]))
        lines = []
        for group in groups:
            if group is None:
                lines.append(f"  ({left} changes left out)")
                continue
            mark, same = group
            steps = [f"{self.value(key, each.before)} to {self.value(key, each.after)}" for each in same]
            if mark is None:
                lines.append(f"  {', '.join(steps)}.")
                continue
            sentence = self.by(same[0])
            said = f'"{self.text(sentence)}"'
            if len(same) == 1:
                lines.append(f"  {steps[0]}: {self.line(sentence)}, {said}{mark[2]}." + self.also(key, same[0]))
            else:
                lines.append(f"  {self.line(sentence).capitalize()}, {said}, {self.direction(same)} it "
                             f"{len(same)} times{mark[2]}:")
                lines.append(f"    {', '.join(steps)}.")
            lines += self.put_back_before(same[0])
        return lines

    def direction(self, changes):
        try:
            if all(each.after > each.before for each in changes):
                return "raised"
            if all(each.after < each.before for each in changes):
                return "lowered"
        except TypeError:
            pass
        return "changed"

    def also(self, key, change):
        if not self.by(change).text.startswith("Undo "):
            return ""
        others = [each for each in self.recording.changes
                  if each.sentence == change.sentence and each.key != key and each.key[0] in ("field", "variable")
                  and each.at <= self.session.seq and self.session.visible(each.key)
                  and self.session.fate(each) in ("kept", "tentative")]
        if not others:
            return ""
        self.told += others
        return " It also put " + " and ".join(
            f"{self.name(each.key)} back from {self.value(each.key, each.before)} to "
            f"{self.value(each.key, each.after)}" for each in others) + "."

    def put_back_before(self, change):
        lines = []
        for label in change.labels:
            if label.kind != "attempt":
                continue
            runs = []
            for number in range(1, label.value):
                failure = self.recording.failures.get(Label("attempt", number, label.sentence))
                if failure is None:
                    continue
                error, place = failure
                why = f'"{self.session.said_problem(error)}"' + (f" (line {place[1]})" if place else "")
                if runs and runs[-1][0] == why:
                    runs[-1][1].append(str(number))
                else:
                    runs.append((why, [str(number)]))
            for why, numbers in runs:
                which = f"Attempt {numbers[0]} was" if len(numbers) == 1 else \
                    f"Attempts {', '.join(numbers[:-1])} and {numbers[-1]} were"
                lines.append(f"    {which} put back: {why}.")
        return lines

    def value_answer(self, key, asked, test, wanted, negated):
        changes = self.real(key)
        place = self.place(key)
        place = place[0].upper() + place[1:]
        if not changes or changes[-1].after is _MISSING:
            return [f"{place} is not there."]

        def holds(value):
            try:
                return value is not _MISSING and bool(test(value, wanted))
            except TypeError:
                return False
        current = changes[-1].after
        first = f"{place} is {self.value(key, current)}."
        if holds(current):
            lines = [first]
        else:
            if not negated:
                first = f"{place} is not {asked}. It is {self.value(key, current)}."
            spans, began = [], None
            for change in changes:
                if holds(change.after) and began is None:
                    began = change
                elif not holds(change.after) and began is not None:
                    spans.append((began, change))
                    began = None
            if spans:
                first += f" It was {asked} " + ", and ".join(
                    f"from {self.moment(start)} until {self.moment(end)}" for start, end in spans) + "."
                lines = [first]
            else:
                lines = [first + " " + self.never(key, asked, holds)]
                stopped = self.stopped(key, asked)
                if stopped:
                    self.told += changes[1:]
                    return lines + stopped
        later = [change for change in changes if change.before is not _MISSING]
        if later:
            return lines + self.history(key, later)
        created = self.by(changes[0])
        where = "" if created is None else f" ({self.line(created)})"
        return [*lines, f"It started at {self.value(key, changes[0].after)}{where} and never changed."]

    def never(self, key, asked, holds):
        for change in self.unreal(key):
            if holds(change.after) and change.sentence is not None:
                how = "only imagined" if self.session.fate(change) == "imagined" else "and that was put back"
                return f"It was never {asked} to stay: {self.line(self.by(change))} made it so, {how}."
        return f"It was never {asked}."

    def stopped(self, key, asked):
        if self.public:
            return []
        session, sentences = self.session, self.session.sentences
        found = []
        for stop in self.recording.stopped:
            if stop.waiting is None or stop.at > session.seq:
                continue
            waiting = sentences[stop.waiting]
            body = session.heading(waiting)
            for change in self.recording.changes:
                if change.key != key or change.sentence is None:
                    continue
                would = sentences[change.sentence]
                if body is not None and would.file == waiting.file and would.line > waiting.line \
                        and session.heading(would) == body:
                    found.append((stop, would, waiting))
                    break
        names = [rf"\b{re.escape(str(name))}\b" for name, _ in self.recording.things.values()]
        named = [each for each in found if any(re.search(name, asked, re.I) and re.search(name, each[0].branch[2], re.I)
                                               for name in names)]
        lines = []
        for stop, would, waiting in named or found:
            file, line, branch = stop.branch
            lines.append(f'{self.line(would).capitalize()} would have set it in "{session.written(branch)}" '
                         f"(line {line}), which was stopped while waiting at {self.line(waiting)}"
                         + (":" if stop.by else "."))
            if stop.by:
                group = None if stop.sentence is None else sentences[stop.sentence]
                lead = "" if group is None else f' ({self.line(group)}, "{self.text(group)}")'
                lines.append(f'"{session.written(stop.by[2])}" (line {stop.by[1]}) succeeded first{lead}.')
        return lines

    def creation(self, serial):
        return next((change for change in self.recording.changes if change.key == ("thing", serial)), None)

    def adjective_answer(self, serial, adjective, target, asked):
        name, kind = self.recording.things[serial]
        stored = adjective.stored
        key = ("mark" if stored else "adjective", serial, adjective.mark)
        log = self.recording.changes if stored else self.recording.flips
        changes = self.real(key, log)
        current = bool(changes[-1].after) if changes else False
        lines = []
        if asked is not None:
            target = current
            lines.append(f"{name} is {'' if current else 'not '}{adjective.name}.")
        word = adjective.name if target else f"not {adjective.name}"
        became = f"became {adjective.name}" if target else f"stopped being {adjective.name}"
        if adjective.line is not None:
            file = adjective.line.unit.file if getattr(adjective.line, "unit", None) is not None \
                and adjective.line.unit.kind == "chapter" else None
            where = f"line {_place(adjective.line)[1]}" + (f" of {file}" if file else "")
            lines.append(f"{self.session.written(adjective.line.text.strip()).removesuffix('.')} ({where}).")
        made = self.creation(serial)
        first = changes[0] if changes and made is not None and changes[0].sentence == made.sentence else None
        turns = [change for change in changes if bool(change.after) == target and change is not first]
        if not turns:
            from_start = made is not None and (bool(first.after) if first is not None else False) == target
            if from_start:
                where = "" if made.sentence is None else f" ({self.line(self.by(made))})"
                lines.append(f"{name} was {word} from the start{where}.")
                return lines + self.stopped_being(changes, made, name, adjective, target)
            imagined = next((change for change in self.unreal(key, log) if bool(change.after) == target), None)
            if imagined is not None and imagined.sentence is not None:
                how = "only imagined" if self.session.fate(imagined) == "imagined" else "and that was put back"
                lines.append(f"{name} never {became} to stay: {self.line(self.by(imagined))} made it so, {how}.")
            else:
                lines.append(f"{name} never {became}.")
            return lines + self.values_read(serial, adjective)
        turn = turns[-1]
        because, causes = self.because(turn, serial, stored)
        times = "once," if len(turns) == 1 else f"{len(turns)} times, the last time"
        lines.append(f"{name} {became} {times} {because}.")
        if len(causes) == 1 and causes[0].key[0] == "field":
            lines += self.how_it_got_there(causes[0])
        else:
            self.told += causes
        lines += self.set_off(turn, changes, name, word)
        return lines + self.stopped_being(changes, turn, name, adjective, target)

    def because(self, turn, serial, stored):
        sentence = self.by(turn)
        causes = []
        if not stored:
            by_at = {change.at: change for change in self.recording.changes}
            flips = {change.at for change in self.recording.flips}
            at = turn.at - 1
            while at in flips:
                at -= 1
            while at in by_at and by_at[at].sentence == turn.sentence:
                causes.insert(0, by_at[at])
                at -= 1
            causes = [change for change in causes if change.before is not _MISSING
                      and change.key[0] in ("field", "mark", "variable") and self.session.visible(change.key)]
            causes = [change for change in causes if change.key[0] != "variable" and change.key[1] == serial] or causes
        if causes:
            return "when " + " and ".join(
                (f"its {change.key[2]}" if change.key[0] == "field" and change.key[1] == serial
                 else self.name(change.key)) + f" went from {self.value(change.key, change.before)} to "
                f"{self.value(change.key, change.after)}" for change in causes), causes
        if sentence is None:
            return "during the run", causes
        return f'at {self.line(sentence)}, "{self.text(sentence)}"{self.context(turn)}', causes

    def how_it_got_there(self, cause):
        key = cause.key
        changes = [change for change in self.real(key) if change.at <= cause.at]
        if not changes or changes[0].before is not _MISSING:
            return self.history(key, changes)
        created = self.by(changes[0])
        where = "" if created is None else f" ({self.line(created)})"
        start = f"{self.name(key)} started at {self.value(key, changes[0].after)}{where}."
        start = start[0].upper() + start[1:]
        rest = self.history(key, changes[1:])
        if rest and rest[0].startswith("  Line "):
            return [f"{start} {rest[0].strip()}", rest[1][2:], *rest[2:]]
        return [start, *rest]

    def set_off(self, turn, changes, name, word):
        sentences = self.session.sentences
        following = next((change.at for change in changes if change.at > turn.at), math.inf)
        lines = []
        for heading in sentences:
            if heading.cause is None or heading.cause.casefold() != f"{name} became {word}".casefold() \
                    or not turn.at < heading.at < following or heading.at > self.session.seq:
                continue
            body = {heading.index}
            for later in sentences[heading.index + 1:]:
                if later.cause is not None or later.reactions < heading.reactions:
                    break
                body.add(later.index)
            made = [change for change in self.recording.changes
                    if change.sentence in body and change.key[0] in ("field", "variable")
                    and change.before is not _MISSING and self.session.visible(change.key)
                    and self.session.fate(change) in ("kept", "tentative")]
            self.told += made
            did = ": " + " and ".join(
                f"{self.name(change.key)} went from {self.value(change.key, change.before)} to "
                f"{self.value(change.key, change.after)}" for change in made) if made else ""
            lines.append(f'That set off {self.line(heading)}, "{self.text(heading)}"{did}.')
        return lines

    def stopped_being(self, changes, since, name, adjective, target):
        stop = next((change for change in changes if change.at > since.at and bool(change.after) != target), None)
        if stop is None or stop.sentence is None:
            return []
        sentence = self.by(stop)
        what = f"stopped being {adjective.name}" if target else f"became {adjective.name} again"
        return [f'{name} {what} at {self.line(sentence)}, "{self.text(sentence)}"{self.context(stop)}.']

    def values_read(self, serial, adjective):
        name, kind = self.recording.things[serial]
        definition = "" if adjective.line is None else adjective.line.text
        lines = []
        for prop in self.compiler.kinds[kind].fields:
            key = ("field", serial, prop)
            changes = self.real(key)
            if changes and re.search(rf"\b{re.escape(prop)}\b", definition) and not self.session.hides(key):
                lines.append(f"{name}'s {prop} is {self.value(key, changes[-1].after)}.")
        return lines

    def teach(self, said):
        words = [word.casefold() for word in re.findall(r"[\w'-]+", said)]
        short = _short_form(said)
        reason = f'A question is written without short forms such as "{short[0]}".' if short \
            else "I don't know that question."
        negated = bool(short) or "not" in words
        opened = re.fullmatch(r"why isn't (.+)", said, re.I)
        if opened:
            found = self.subject(opened[1])
            if found and found[1]:
                place = self.place(found[0]) if found[0][0] != "thing" else self.recording.things[found[0][1]][0]
                raise NotAsked(reason, [f"Why is {place} not {found[1]}?"])
        named = next((each[0] for word in words for name, each in self.things.items()
                      if word in (name, f"{name}'s")), None)
        if named is None:
            raise NotAsked(reason + ' A question is "Why did <thing> become <adjective>?" or '
                           '"Why is <a thing\'s property> <value>?", with "not" before the value if you like.')
        serial, name, kind = named
        number = re.search(r"(?<![\w.])\$?\d+(?:\.\d+)?", said)
        adjectives = self.adjectives(kind)
        others = [word for word in words if len(word) > 2 and word not in (name.casefold(), "why", "did", "the")]
        close = [each for each in adjectives if any(word in each or each in word for word in others)]
        keys = [("field", serial, prop) for prop in self.compiler.kinds[kind].fields]
        keys = [key for key in keys if not self.session.hides(key) and self.real(key)]
        if number:
            numbers = [key for key in keys if hasattr(self.real(key)[-1].after, "denominator")]
            chosen = [key for key in numbers if key[2] in words] \
                or [key for key in numbers if len(self.real(key)) > 1] or numbers
            tries = [f"Why is {self.place(key)} {'not ' if negated else ''}{number[0]}?" for key in chosen[:3]]
        elif close:
            tries = [f"Why did {name} become {each}?" for each in close[:2]]
        else:
            tries = [f"Why did {name} become {each}?" for each in adjectives[:2]] \
                + [f"Why is {self.place(key)} {self.value(key, self.real(key)[-1].after)}?" for key in keys[:1]]
        raise NotAsked(reason, tries)
