"""Which places need each sentence of a program that is built into a part for each place.

A sentence goes to a place only when that place needs it, and never to a place that may not have what it mentions."""

import re
from collections import defaultdict
from dataclasses import dataclass, field

from .compiler import join_words
from .lexer import EnglishError
from .linter import _table
from .rename import Reading, occurrences

_LIBRARY = re.compile(r"use\s+the\b.*\blibrary\b", re.I)
_SETTING = re.compile(r"use\s+(?!the\b)", re.I)
_CHECK = re.compile(r"(?:for\s+example|example|expect|for\s+[\d,]+\s+generated\s+cases?)\b", re.I)
_CURRENCY = re.compile(r"([A-Z]{3})\b.*\bis\s+a\s+currency\b")
_WORD = re.compile(r"[^\W_]+(?:['’-][^\W_]+)*")
_OWNED = ("property", "adjective")


@dataclass(eq=False)
class Group:
    """A sentence at the top level, with the parts that go with it, such as "If that fails:"."""
    lines: list
    defines: list = field(default_factory=list)
    place: str | None = None

    @property
    def line(self):
        return self.lines[0]


@dataclass
class Division:
    lines: dict
    left_out: list


def _numbers(line):
    yield line.number
    for child in line.children:
        yield from _numbers(child)


class Needs:
    def __init__(self, compiler, source, top_lines, crossings, kind_places, private, entry, steps):
        self.compiler, self.crossings, self.entry = compiler, crossings, entry
        self.kind_places, self.private = kind_places, private
        self.reading = Reading(source)
        self.reading.adopt([each for each in _table(compiler)["names"] if not each["file"]])
        self.groups = self._groups(top_lines)
        self.group_at = {number: group for group in self.groups for line in group.lines for number in _numbers(line)}
        self.names = defaultdict(list)
        self._read_names()
        self.carried_out = {step.line.number: type(getattr(step, "sym", None)).__name__ for step in steps
                            if getattr(step, "line", None) is not None
                            and type(getattr(step, "sym", None)).__name__ not in ("SNoop", "SPromise")}
        self.crossed = {}
        for frame in sorted(crossings, key=lambda each: each.line.indent):
            for number in _numbers(frame.line):
                self.crossed[number] = frame
            self.crossed[frame.line.number] = self._around(frame)
        self.used = {number: self._names_on(number) for number in self.group_at}
        self.needed = defaultdict(set)

    def _around(self, frame):
        return next((each for each in self.crossings if each.crossing_id == frame.parent_crossing_id), None)

    def _groups(self, top_lines):
        groups, at = [], 0
        while at < len(top_lines):
            after = self.compiler.past_sentence(top_lines, at)
            groups.append(Group(top_lines[at:after]))
            at = after
        return groups

    def _read_names(self):
        for name in self.reading.names:
            group = self.group_at.get(self.reading.root(name.line) + 1)
            if name.top and group is not None:
                group.defines.append(name)
                self.names[name.words].append(name)
        for words, name in self.reading.vocabulary().items():
            if name.top and name not in self.names[words]:
                self.names[words].append(name)
        self.local = [name for name in self.reading.names if not name.top and name.scope]
        self.currencies = {}
        for group in self.groups:
            code = _CURRENCY.match(group.line.text.strip())
            if code:
                symbol = self.compiler.currencies.get(code[1], (None,))[0]
                self.currencies[group] = [each for each in (code[1], symbol) if each]

    def group_of(self, name):
        return self.group_at.get(self.reading.root(name.line) + 1)

    def _names_on(self, number):
        at = number - 1
        hidden = {name.words for name in self.local if name.scope[0] <= at <= name.scope[1]}
        known = {words for words, names in self.names.items() if names} | hidden
        found = [each.words for each in occurrences(self.reading, known, known, [at])]
        return [name for words in found if words not in hidden for name in self.names[words]]

    def _names_said(self, text):
        words = [each.lower() for each in _WORD.findall(text)]
        found, at = [], 0
        while at < len(words):
            for length in range(len(words) - at, 0, -1):
                names = self.names.get(tuple(words[at:at + length]))
                if names:
                    found.extend(names)
                    break
            else:
                length = 1
            at += length
        return found

    def kind_of(self, name):
        owner = name.owner if name.what in ("property", "adjective", "thing", "plural") else None
        word = owner or (" ".join(name.words) if name.what == "kind" else None)
        if word is None:
            return None
        return next((key for key, K in self.compiler.kinds.items()
                     if word.lower() in (key.lower(), K.word.lower())), None)

    def home_of(self, name):
        kind = None if name.what in _OWNED else self.kind_of(name)
        return self.kind_places.get(kind)

    def _mentions(self, group, header_only=False):
        numbers = [group.line.number] if header_only else [n for line in group.lines for n in _numbers(line)]
        return [name for number in numbers for name in self.used[number]]

    def _at_home(self, group):
        """The place of a sentence about things that live somewhere."""
        reaction = re.match(r"whenever\b", group.line.text.strip(), re.I)
        own = [self.kind_places.get(self.kind_of(name)) for name in group.defines]
        own = {place for place in own if place is not None}
        mentioned = self._mentions(group, header_only=bool(reaction))
        homes = own or {home for home in map(self.home_of, mentioned) if home is not None}
        if len(homes) > 1:
            raise EnglishError(
                f"This sentence is about things that live in different places: {join_words(sorted(homes))}. "
                "No single place could check it, so the program can't be built into parts.", group.line,
                hint="Say it about the things of one place.", stage="compile", teach="place_values")
        return next(iter(homes), None)

    def settle(self, owned):
        """`owned` gives the place of a verb or worked-out value that only one place can carry out."""
        waiting, checks, begun = [], [], False
        for group in self.groups:
            text, what = group.line.text.strip(), {name.what for name in group.defines}
            verb = bool(what & {"verb", "value"})
            if verb:
                group.place = owned.get(group.line.number)
            elif _CHECK.match(text):
                checks.append(group)
                continue
            elif _SETTING.match(text):
                for place in self._places():
                    self.needed[place].add(group)
                continue
            elif group.line.number not in self.carried_out or what & {"thing", "variable"}:
                group.place = self._at_home(group)
            elif not _LIBRARY.match(text):
                group.place = self._where_it_happens(group, begun)
                begun = begun or any(name.what == "verb" for name in self._mentions(group))
            if group.place is not None:
                self.needed[group.place].add(group)
            elif _LIBRARY.match(text) or not what and group.line.number in self.carried_out:
                self.needed[self.entry].add(group)
            elif "thing" in what:
                waiting.append(group)
                if self._from_a_library(group):
                    self.needed[self.entry].add(group)
            elif what == {"variable"}:
                if any(name.what == "verb" for name in self._mentions(group)):
                    self.needed[self.entry].add(group)
            elif not what and group not in self.currencies:
                if not self._mentions(group):
                    raise EnglishError(
                        "I can't tell which place needs this sentence, so the program can't be built into parts.",
                        group.line, hint="Put it in the verb that needs it.", stage="compile", teach="place_values")
                waiting.append(group)
                if re.match(r"whenever\b", text, re.I):
                    self.needed[self.entry].add(group)
        self._spread(waiting)
        for group in checks:
            if any(name.what in ("thing", "variable", "verb") for name in self._mentions(group)):
                continue
            wanted = {self.group_of(name) for name in self._mentions(group) if name.what not in _OWNED}
            for place in self._places():
                if wanted <= self.needed[place] and (wanted or place == self.entry):
                    self.needed[place].add(group)
        self._refuse_what_would_differ()
        self._refuse_groups_it_would_lack()
        self._refuse_what_is_private()
        order = {id(group): at for at, group in enumerate(self.groups)}
        return Division(
            {place: sorted(self.needed[place], key=lambda group: order[id(group)]) for place in self._places()},
            [group.line for group in self.groups if not any(group in self.needed[place] for place in self._places())])

    def _where_it_happens(self, group, begun):
        """A change that sets up the things of one place is made there, as long as no verb has run before it."""
        homes = {home for home in map(self.home_of, self._mentions(group)) if home is not None}
        if not homes - {self.entry}:
            return None
        if len(homes) == 1 and not begun and self.carried_out[group.line.number] in ("SSetAdj", "SAssign"):
            return next(iter(homes))
        raise EnglishError(
            f"This sentence uses something that lives on {join_words(sorted(homes - {self.entry}))}, and the program's own "
            f"sentences are carried out by {self.entry}.", group.line,
            hint=f'Put it in a verb, under "On the {min(homes - {self.entry})}:".', stage="compile", teach="place_values")

    def _places(self):
        return sorted(self.compiler.location_places)

    def _from_a_library(self, group):
        kinds = [self.kind_of(name) for name in group.defines if name.what == "thing"]
        return any(kind is None or self.compiler.kinds[kind].unit is not self.compiler.main for kind in kinds)

    def _lines_at(self, place):
        for group in self.needed[place]:
            for line in group.lines:
                for number in _numbers(line):
                    if self.crossed.get(number) is None:
                        yield number
        for number, frame in self.crossed.items():
            if frame is not None and frame.to_place == place:
                yield number

    def _names_needed(self, place):
        for number in self._lines_at(place):
            yield from self.used[number]
        for frame in self.crossings:
            if place in (frame.from_place, frame.to_place):
                for _, _, type_ in (*frame.input_specs, *frame.output_specs):
                    yield from self._names_said(self.compiler.type_text(type_))

    def _wants(self, place, name):
        """Does a place that says this word need the sentence that defines it?"""
        if name.what not in _OWNED:
            return True
        kind = self.kind_of(name)
        return any(kind == self.kind_of(each) for group in self.needed[place] for each in group.defines
                   if each.what == "kind")

    def _spread(self, waiting):
        """Add what the sentences of each place use, until nothing is added."""
        for place in self._places():
            needed = self.needed[place]
            while True:
                before = len(needed)
                for name in list(self._names_needed(place)):
                    group = self.group_of(name)
                    if group is not None and group.place in (None, place) and self._wants(place, name):
                        needed.add(group)
                said = [self.reading.lines[number - 1].raw for number in self._lines_at(place)]
                types = [self.compiler.type_text(type_) for frame in self.crossings
                         if place in (frame.from_place, frame.to_place)
                         for _, _, type_ in (*frame.input_specs, *frame.output_specs)]
                for group, signs in self.currencies.items():
                    if any(sign in text for sign in signs for text in said + types):
                        needed.add(group)
                for group in waiting:
                    if self._protects(group, place):
                        needed.add(group)
                if len(needed) == before:
                    break

    def _protects(self, group, place):
        things = [self.kind_of(name) for name in group.defines if name.what == "thing"]
        if things:
            return any(self._kind_group(each) in self.needed[place]
                       for kind in things if kind is not None for each in self.compiler.ancestors(kind))
        subjects = [self.group_of(name) for name in self._mentions(group, header_only=True) if name.what not in _OWNED]
        if not self._relates(group):
            subjects = subjects[:1]
        return bool(subjects) and all(subject in self.needed[place] for subject in subjects)

    def _relates(self, group):
        """Is it a sentence such as "A person owns a gadget when ...", which is about both?"""
        text = group.line.text.strip()
        return bool(re.search(r"\bwhen\b", text, re.I)) and not re.match(r"(?:whenever|when)\b", text, re.I)

    def _kind_group(self, kind):
        return next((group for group in self.groups for name in group.defines
                     if name.what == "kind" and self.kind_of(name) == kind), None)

    def _refuse_what_would_differ(self):
        """A value that changes can't be kept in two places: neither would see what the other does."""
        touched = [(key, line) for how, key, line in self.compiler.dependencies.touched if how is not None]
        for group in self.groups:
            places = [place for place in self._places() if group in self.needed[place]]
            for name in group.defines:
                if len(places) < 2 or name.what not in ("variable", "thing"):
                    continue
                own = {number for line in group.lines for number in _numbers(line)}
                if name.what == "variable":
                    changed = any(key[0] == "var" and key[1] is not None and key[1].name.lower() == name.text.lower()
                                  and line.number not in own for key, line in touched)
                    differs = changed or any(each.what == "verb" for each in self._mentions(group)) or re.search(
                        r"\brandom\b", group.line.text, re.I)
                else:
                    kind = self.kind_of(name)
                    alike = {each for each in self.compiler.kinds
                             if self.compiler.is_subkind(each, kind) or self.compiler.is_subkind(kind, each)}
                    differs = any(key[0] != "var" and len(key) > 1 and key[1] in alike and line.number not in own
                                  for key, line in touched)
                if differs:
                    raise EnglishError(
                        f'"{name.text}" can change and is needed in two places, {join_words(places)}. Each would have '
                        "its own, and neither would see what the other does.", group.line,
                        hint=f"Keep it in a property of a thing that lives in one place, or send its value from one "
                             f"place to the other.", stage="compile", teach="place_values")

    def _refuse_groups_it_would_lack(self):
        """A sentence about every clerk can't leave out the senior clerks that live in another place."""
        kinds = {kind: {self.kind_places[each] for each in self.kind_places if self.compiler.is_subkind(each, kind)}
                 for kind in self.compiler.kinds if kind not in self.kind_places}
        for place in self._places():
            for group in self.needed[place]:
                if any(name.what == "kind" for name in group.defines) or not (
                        group.defines or group.line.number in self.carried_out):
                    continue
                self._check_groups(place, kinds, [number for line in group.lines for number in _numbers(line)
                                                  if self.crossed.get(number) is None])
            self._check_groups(place, kinds, [number for number, frame in self.crossed.items()
                                              if frame is not None and frame.to_place == place])

    def _check_groups(self, place, kinds, numbers):
        for number in numbers:
            for name in self.used[number]:
                kind = self.kind_of(name) if name.what in ("kind", "plural") else None
                elsewhere = kinds.get(kind, set()) - {place}
                if not elsewhere:
                    continue
                K, text = self.compiler.kinds[kind], self.reading.lines[number - 1].raw
                if re.search(rf"\b(?:{re.escape(K.plural)}|(?:each|every|one|no|there is an?) {re.escape(K.word)})\b", text, re.I):
                    raise EnglishError(
                        f"The part for {place} would need this sentence, but some {K.plural} live elsewhere, on "
                        f"{join_words(sorted(elsewhere))}, so it would leave them out.", self._line(number),
                        hint=f"Name the narrower kind that lives here, or do it on {join_words(sorted(elsewhere))}.",
                        stage="compile", teach="place_values")

    def _line(self, number):
        return next((each for group in self.groups for top in group.lines for each in _every(top)
                     if each.number == number), None)

    def _refuse_what_is_private(self):
        for place in self._places():
            for number in self._lines_at(place):
                for name in self.used[number]:
                    kind = self.kind_of(name)
                    home = self.private.get(kind)
                    if home not in (None, place) and self._wants(place, name):
                        raise EnglishError(
                            f'The part for {place} would need this sentence, but "{name.text}" may never leave {home}.',
                            self._line(number), stage="compile", teach="privacy")


def _every(line):
    yield line
    for child in line.children:
        yield from _every(child)
