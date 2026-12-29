"""Which places need each sentence of a program that is built into a part for each place.

A sentence goes to a place only when that place needs it, and never to a place that may not have what it mentions.
A program may be made of several files: a word means what it means in the file that says it."""

import re
from collections import defaultdict
from dataclasses import dataclass, field

from .compiler import join_words
from .lexer import EnglishError
from .linter import _table
from .rename import FROM_COMPILER, Reading, occurrences

_USE = re.compile(r"use\s+the\b", re.I)
_SETTING = re.compile(r"use\s+(?!the\b)|englishscript\s+[\d.]+\.?$", re.I)
_SHARES = re.compile(r"this\s+chapter\s+shares\b", re.I)
_CHECK = re.compile(r"(?:for\s+example|example|expect|for\s+[\d,]+\s+generated\s+cases?)\b", re.I)
_CURRENCY = re.compile(r"([A-Z]{3})\b.*\bis\s+a\s+currency\b")
_WORD = re.compile(r"[^\W_]+(?:['’-][^\W_]+)*")
_OWNED = ("property", "adjective")
_ALWAYS_WHERE_IT_BEGINS = ("page", "service")


@dataclass(eq=False)
class Group:
    """A sentence at the top level, with the parts that go with it, such as "If that fails:"."""
    lines: list
    defines: list = field(default_factory=list)
    place: str | None = None

    @property
    def line(self):
        return self.lines[0]

    @property
    def text(self):
        return self.line.text.strip()

    @property
    def frames(self):
        """Is it about the file it stands in, and not about what the program does?"""
        return bool(_USE.match(self.text) or _SETTING.match(self.text) or _SHARES.match(self.text))


@dataclass(eq=False)
class Piece:
    """A sentence of a part: as written, or `said` in its place. The part may do without one that isn't `sure`."""
    unit: object
    at: int
    group: Group
    said: str | None = None
    sure: bool = True


class File:
    """One file of the program, its sentences, and the names it defines."""

    def __init__(self, unit, source, top_lines, compiler, entries):
        self.unit, self.source = unit, source
        self.reading = Reading(source)
        self.reading.adopt(entries)
        self.groups, at = [], 0
        while at < len(top_lines):
            after = compiler.past_sentence(top_lines, at)
            self.groups.append(Group(top_lines[at:after]))
            at = after
        self.group_at = {number: group for group in self.groups for line in group.lines
                         for _, number in spots(line)}
        self.names = defaultdict(list)
        self._read_names()
        self.local = [name for name in self.reading.names if not name.top and name.scope]

    def _read_names(self):
        for name in self.reading.names:
            group = self.group_of(name)
            if name.top and group is not None:
                group.defines.append(name)
                self.names[name.words].append(name)
        for words, name in self.reading.vocabulary().items():
            if name.top and name not in self.names[words]:
                self.names[words].append(name)

    def group_of(self, name):
        return self.group_at.get(self.reading.root(name.line) + 1)

    def used_on(self, line_number, what):
        """What `what`, "chapter" or "library", a sentence of this file says "Use" for."""
        return [key for (sort, key), line in self.unit.used.items() if sort == what and line.number == line_number]

    def said_alias(self, group, alias):
        words = [token.text for token in group.line.tokens]
        return next((text for before, text in zip(words, words[1:])
                     if before.lower() == "as" and text.lower() == alias), alias)


def spots(line):
    """The file and number of a line and of each line in its block."""
    yield line.unit, line.number
    for child in line.children:
        yield from spots(child)


def spot_of(line):
    return line.unit, line.number


def carried_out_steps(compiler, steps):
    """Every step of the program's files, those of a chapter in place of its "Use"."""
    for step in steps:
        unit, inside, _ = compiler.unit_steps.get(id(getattr(step, "sym", None)), (None, None, None))
        if inside is None:
            yield step
        elif unit.kind != "library":
            yield from carried_out_steps(compiler, inside)


def does_nothing(sym):
    """A rule about the program, which a chapter wraps in a sequence of its own."""
    if type(sym).__name__ == "SSeq":
        return all(does_nothing(step) for step in sym.steps)
    return type(sym).__name__ in ("SNoop", "SPromise")


class Needs:
    """`files` are the files of the program, in the order in which it first uses them, the program itself first."""

    def __init__(self, compiler, files, crossings, kind_places, private, entry, steps):
        self.compiler, self.crossings, self.entry = compiler, crossings, entry
        self.kind_places, self.private = kind_places, private
        self.files = {file.unit: file for file in files}
        self.main = files[0]
        self.unit_of = {id(name): file.unit for file in files for name in file.reading.names}
        self.groups, self.order, self.first_used_by = [], {}, {}
        self._order(self.main, None)
        self.views = {file.unit: self._view(file) for file in files}
        self.aliased = {file.unit: self._aliased(file) for file in files}
        self.library_words = self._library_words()
        self.currencies = self._currencies()
        self.carried_out = {spot_of(step.line): type(getattr(step, "sym", None)).__name__
                            for step in carried_out_steps(compiler, steps) if getattr(step, "line", None) is not None
                            and not does_nothing(getattr(step, "sym", None))}
        self.permissions = {spot_of(rule.line) for rules in compiler.authority_rules.values() for rule in rules
                            if rule.line is not None}
        self.for_the_build = {spot_of(choice.line) for choice in getattr(compiler, "choices", ())
                              if choice.shape == "reach"}
        self.crossed = {}
        for frame in sorted(crossings, key=lambda each: each.line.indent):
            for spot in spots(frame.line):
                self.crossed[spot] = frame
            self.crossed[spot_of(frame.line)] = self._around(frame)
        self.used = {(unit, number): self._names_on(file, number)
                     for unit, file in self.files.items() for number in file.group_at}
        self.needed = defaultdict(set)

    def _around(self, frame):
        return next((each for each in self.crossings if each.crossing_id == frame.parent_crossing_id), None)

    def _order(self, file, begun_by):
        """The sentences in the order they are carried out: those of a chapter come at its first "Use"."""
        self.first_used_by[file.unit] = begun_by
        for group in file.groups:
            for key in file.used_on(group.line.number, "chapter"):
                unit = self.compiler.chapters[key]
                if unit not in self.first_used_by:
                    self._order(self.files[unit], begun_by or group)
            self.order[id(group)] = len(self.groups)
            self.groups.append(group)

    def _view(self, file):
        """The names a file may say: its own, and those shared by the chapters it uses."""
        view = defaultdict(list, {words: list(names) for words, names in file.names.items()})
        for unit in sorted(file.unit.uses, key=lambda each: each.number):
            for words, names in self._shared(unit).items():
                view[words] += [name for name in names if name not in view[words]]
        for unit in sorted(set(file.unit.aliases.values()) - file.unit.uses, key=lambda each: each.number):
            for words, names in self._shared(unit).items():
                members = [name for name in names if name.what in (*_OWNED, "choice")]
                if members and not view.get(words):
                    view[words] += members
        return view

    def _aliased(self, file):
        return {alias: self._shared(unit) for alias, unit in file.unit.aliases.items()}

    def _shared(self, unit):
        file = self.files.get(unit)
        if file is None:
            return {}
        if unit.shares is None:
            return file.names
        kinds = {" ".join(name.words) for names in file.names.values() for name in names
                 if name.what == "kind" and " ".join(name.words) in unit.shares}
        shared = {words: [name for name in names if " ".join(name.words) in unit.shares
                          or name.what == "plural" and (name.owner or "").lower() in kinds
                          or name.what == "property" and not name.worked and (name.owner or "").lower() in kinds]
                  for words, names in file.names.items()}
        return {words: names for words, names in shared.items() if names}

    def _library_words(self):
        words = defaultdict(set)
        for entry in _table(self.compiler)["names"]:
            if entry["library"] and FROM_COMPILER.get(entry["what"]) not in ("role", "property", "adjective", None):
                words[entry["library"]].add(tuple(entry["name"].lower().split()))
        return words

    def _currencies(self):
        found = {}
        for group in self.groups:
            code = _CURRENCY.match(group.text)
            if code:
                symbol = self.compiler.currencies.get(code[1], (None,))[0]
                found[group] = [each for each in (code[1], symbol) if each]
        return found

    def group_of(self, name):
        return self.files[self.unit_of[id(name)]].group_of(name)

    def _names_on(self, file, number):
        at = number - 1
        view, aliases = self.views[file.unit], self.aliased[file.unit]
        hidden = {name.words for name in file.local if name.scope[0] <= at <= name.scope[1]}
        known = {words for words, names in view.items() if names} | hidden
        for shared in aliases.values():
            known |= set(shared)
        tokens = file.reading.lines[at].tokens if at < len(file.reading.lines) else []
        found = []
        for each in occurrences(file.reading, known, known, [at]):
            before = [token for token in tokens if token.end <= each.start][-2:]
            alias = before[0].low if len(before) == 2 and before[1].kind == "pos" else None
            if alias in aliases:
                found += aliases[alias].get(each.words, [])
            elif each.words not in hidden:
                found += self._meant(view.get(each.words, []), before, each, at)
        return found

    def _meant(self, names, before, each, at):
        """After "'s" or "whose" comes a property, not a variable of the same name."""
        here = [name for name in names if name.line == at and name.start == each.start]
        if here:
            return here
        if before and (before[-1].kind == "pos" or before[-1].low == "whose"):
            return [name for name in names if name.what not in ("variable", "thing", "verb")]
        return names

    def _names_said(self, unit, text):
        view = self.views[unit]
        words = [each.lower() for each in _WORD.findall(text)]
        found, at = [], 0
        while at < len(words):
            for length in range(len(words) - at, 0, -1):
                names = view.get(tuple(words[at:at + length]))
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
        unit = self.unit_of[id(name)]
        alike = [(key, K) for key, K in self.compiler.kinds.items() if word.lower() in (key.lower(), K.word.lower())]
        own = [key for key, K in alike if K.unit is unit]
        seen = [key for key, K in alike if K.unit in (*unit.uses, *unit.aliases.values()) and K.unit.shares_name(K.word)]
        return next(iter(own or seen or ([] if len(self.files) > 1 else [key for key, _ in alike])), None)

    def home_of(self, name):
        kind = None if name.what in _OWNED else self.kind_of(name)
        return self.kind_places.get(kind)

    def _mentions(self, group, header_only=False):
        where = [spot_of(group.line)] if header_only else [spot for line in group.lines for spot in spots(line)]
        return [name for spot in where for name in self.used[spot]]

    def _at_home(self, group):
        """The place of a sentence about things that live somewhere."""
        reaction = re.match(r"whenever\b", group.text, re.I)
        if re.match(r"whenever\s+everything\s+has\s+settled\b", group.text, re.I):
            raise EnglishError(
                "This block waits until everything has settled, in every place, and no single place can tell. So the "
                "program can't be built into parts.", group.line,
                hint='Name what to watch, such as "Whenever a lot becomes sold:". It is carried out where that lives.',
                stage="compile", teach="place_values")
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
            if group.frames or spot_of(group.line) in self.for_the_build:
                continue
            what, spot = {name.what for name in group.defines}, spot_of(group.line)
            if what & {"verb", "value"}:
                group.place = owned.get(spot)
            elif _CHECK.match(group.text):
                checks.append(group)
                continue
            elif spot not in self.carried_out or what & {"thing", "variable"}:
                group.place = self._at_home(group)
            else:
                group.place = self._where_it_happens(group, begun)
                begun = begun or any(name.what == "verb" for name in self._mentions(group))
            if group.place is not None:
                self.needed[group.place].add(group)
            elif not what and spot in self.carried_out:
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
                    self._refuse_a_question(group)
                    raise EnglishError(
                        "I can't tell which place needs this sentence, so the program can't be built into parts.",
                        group.line, hint="Put it in the verb that needs it.", stage="compile", teach="place_values")
                waiting.append(group)
                if re.match(r"whenever\b", group.text, re.I):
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
        return {place: self._pieces(place) for place in self._places()}

    @staticmethod
    def _refuse_a_question(group):
        if re.match(r"(?:it is (?:un)?decided|until decided)\b", group.text, re.I):
            raise EnglishError(
                "A program with a question to decide can't be built into parts: each place would need its answer.",
                group.line, hint='Write the answer as a value that never changes, such as "Let the weekend rule always '
                'be yes.", and ask "If the weekend rule is yes:".', stage="compile", teach="place_values")

    def left_out(self, parts):
        kept = {piece.group for pieces in parts.values() for piece in pieces}
        return [group.line for group in self.groups
                if group not in kept and spot_of(group.line) not in self.for_the_build]

    def _where_it_happens(self, group, begun):
        """A change that sets up the things of one place is made there, as long as no verb has run before it."""
        homes = {home for home in map(self.home_of, self._mentions(group)) if home is not None}
        if not homes - {self.entry}:
            return None
        if len(homes) == 1 and not begun and self.carried_out[spot_of(group.line)] in ("SSetAdj", "SAssign"):
            return next(iter(homes))
        raise EnglishError(
            f"This sentence uses something that lives on {join_words(sorted(homes - {self.entry}))}, and the program's own "
            f"sentences are carried out by {self.entry}.", group.line,
            hint=f'Put it in a verb, under "On the {min(homes - {self.entry})}:".', stage="compile", teach="place_values")

    def refuse_a_revision_made_elsewhere(self, steps):
        """The program's own sentences install a revision where the program begins, and only there."""
        for step in carried_out_steps(self.compiler, steps):
            change = getattr(step, "sym", None)
            if type(change).__name__ != "SRevisionAction":
                continue
            verbs = [group for group in self.groups for name in group.defines
                     if name.what == "verb" and " ".join(name.words) == str(change.target).lower()]
            places = {place for place in self._places() for group in verbs if group in self.needed[place]}
            if places == {self.entry}:
                continue
            if places:
                there = join_words([f"the {place}" for place in sorted(places - {self.entry})])
                raise EnglishError(
                    f'"{change.target}" is used at {there}, and this sentence is carried out by the {self.entry}, so the '
                    "old version would stay in use there.", change.line,
                    hint=f"Use the verb only at the {self.entry}, or keep what may change in a property of a thing that "
                         "lives where the verb is used.", stage="compile", teach="place_values")
            raise EnglishError(
                f'The parts can\'t follow this change of "{change.target}" yet.', change.line,
                hint="Only a verb that is used where the program begins can be revised in a program built into parts.",
                stage="compile", teach="place_values")

    def _places(self):
        return sorted(self.compiler.location_places)

    def _from_a_library(self, group):
        kinds = [self.kind_of(name) for name in group.defines if name.what == "thing"]
        return any(kind is None or getattr(self.compiler.kinds[kind].unit, "kind", "library") == "library"
                   for kind in kinds)

    def _spots_at(self, place):
        for group in self.needed[place]:
            for line in group.lines:
                for spot in spots(line):
                    if self.crossed.get(spot) is None:
                        yield spot
        for spot, frame in self.crossed.items():
            if frame is not None and frame.to_place == place:
                yield spot

    def _types_at(self, place):
        for frame in self.crossings:
            if place in (frame.from_place, frame.to_place):
                for _, _, type_ in (*frame.input_specs, *frame.output_specs):
                    yield frame.line.unit, self.compiler.type_text(type_)

    def _names_needed(self, place):
        """(the file that says it, the name) for each name the sentences of a place use."""
        for spot in self._spots_at(place):
            for name in self.used[spot]:
                yield spot[0], name
        for unit, text in self._types_at(place):
            for name in self._names_said(unit, text):
                yield unit, name

    def _wants(self, place, name):
        """Does a place that says this word need the sentence that defines it?"""
        if name.what not in _OWNED:
            return True
        kind = self.kind_of(name)
        return any(kind == self.kind_of(each) for group in self.needed[place] for each in group.defines
                   if each.what == "kind")

    def _raw(self, spot):
        return self.files[spot[0]].reading.lines[spot[1] - 1].raw

    def _spread(self, waiting):
        """Add what the sentences of each place use, until nothing is added."""
        for place in self._places():
            needed = self.needed[place]
            while True:
                before = len(needed)
                for _, name in list(self._names_needed(place)):
                    group = self.group_of(name)
                    if group is not None and group.place in (None, place) and self._wants(place, name):
                        needed.add(group)
                said = [self._raw(spot) for spot in self._spots_at(place)] + [text for _, text in self._types_at(place)]
                for group, signs in self.currencies.items():
                    if any(sign in text for sign in signs for text in said):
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
        mentioned = self._mentions(group, header_only=True)
        if spot_of(group.line) in self.permissions:
            return any(self.group_of(name) in self.needed[place] for name in mentioned if name.what == "verb")
        subjects = [self.group_of(name) for name in mentioned if name.what not in _OWNED]
        if not self._relates(group):
            subjects = subjects[:1]
        return bool(subjects) and all(subject in self.needed[place] for subject in subjects)

    def _relates(self, group):
        """Is it a sentence such as "A person owns a gadget when ...", which is about both?"""
        return bool(re.search(r"\bwhen\b", group.text, re.I)) and not re.match(r"(?:whenever|when)\b", group.text, re.I)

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
                own = {spot for line in group.lines for spot in spots(line)}
                if name.what == "variable":
                    changed = any(key[0] == "var" and key[1] is not None and key[1].name.lower() == name.text.lower()
                                  and key[1].unit in (None, group.line.unit) and spot_of(line) not in own
                                  for key, line in touched)
                    differs = changed or any(each.what == "verb" for each in self._mentions(group)) or re.search(
                        r"\brandom\b", group.line.text, re.I)
                else:
                    kind = self.kind_of(name)
                    alike = {each for each in self.compiler.kinds
                             if self.compiler.is_subkind(each, kind) or self.compiler.is_subkind(kind, each)}
                    differs = any(key[0] != "var" and len(key) > 1 and key[1] in alike and spot_of(line) not in own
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
                        group.defines or spot_of(group.line) in self.carried_out):
                    continue
                self._check_groups(place, kinds, [spot for line in group.lines for spot in spots(line)
                                                  if self.crossed.get(spot) is None])
            self._check_groups(place, kinds, [spot for spot, frame in self.crossed.items()
                                              if frame is not None and frame.to_place == place])

    def _check_groups(self, place, kinds, where):
        for spot in where:
            for name in self.used[spot]:
                kind = self.kind_of(name) if name.what in ("kind", "plural") else None
                elsewhere = kinds.get(kind, set()) - {place}
                if not elsewhere:
                    continue
                K, text = self.compiler.kinds[kind], self._raw(spot)
                if re.search(rf"\b(?:{re.escape(K.plural)}|(?:each|every|one|no|there is an?) {re.escape(K.word)})\b", text, re.I):
                    raise EnglishError(
                        f"The part for {place} would need this sentence, but some {K.plural} live elsewhere, on "
                        f"{join_words(sorted(elsewhere))}, so it would leave them out.", self._line(spot),
                        hint=f"Name the narrower kind that lives here, or do it on {join_words(sorted(elsewhere))}.",
                        stage="compile", teach="place_values")

    def _line(self, spot):
        return next((each for group in self.files[spot[0]].groups for top in group.lines for each in _every(top)
                     if each.number == spot[1]), None)

    def as_written(self, line):
        """The line as its file has it: compiling may have turned the compiler's own copy into another form."""
        return self._line(spot_of(line)) or line

    def _refuse_what_is_private(self):
        for place in self._places():
            for spot in self._spots_at(place):
                for name in self.used[spot]:
                    kind = self.kind_of(name)
                    home = self.private.get(kind)
                    if home not in (None, place) and self._wants(place, name):
                        raise EnglishError(
                            f'The part for {place} would need this sentence, but "{name.text}" may never leave {home}.',
                            self._line(spot), stage="compile", teach="privacy")

    def names_at(self, place, _=None):
        """The words, in lower case, that the part for a place defines for itself."""
        return {" ".join(name.words) for group in self.needed[place] for name in group.defines}

    def names_outside(self, owner):
        return set().union(*(self.names_at(place) for place in self._places() if place != owner))

    def refuse_other_names_for_kinds(self, place, part):
        """A crossing names a kind as the whole program does, so the part has to know it by the same name."""
        for group in self.needed[place]:
            for name in group.defines:
                unit = self.unit_of[id(name)]
                if name.what not in ("kind", "choices") or unit.kind != "chapter":
                    continue
                known = self.compiler.kinds if name.what == "kind" else self.compiler.choice_sets
                theirs = part.kinds if name.what == "kind" else part.choice_sets
                for key, meaning in known.items():
                    if meaning.unit is unit and meaning.word == " ".join(name.words) and key not in theirs:
                        raise EnglishError(
                            f'The part for {place} would know "{name.text}" by another name than the other parts, because '
                            f"{unit.title} is used with an alias in one file and without it in another.", group.line,
                            hint="Use the chapter in the same way in each file that uses it.", stage="compile", teach="chapter")

    def _pieces(self, place):
        """The part for a place, file by file. What a file says about itself is there only as far as the part needs it."""
        present = {self.main.unit} | {spot[0] for spot in self._spots_at(place)}
        pieces = [Piece(group.line.unit, self.order[id(group)], group) for group in self.needed[place]]
        links = defaultdict(set)
        for unit, name in self._names_needed(place):
            other = self.unit_of[id(name)]
            if other is not unit and other in present:
                links[unit].add((other, name.what not in _OWNED))
        reached = defaultdict(set)
        for unit in present:
            file = self.files[unit]
            for group in file.groups:
                if not group.frames:
                    continue
                at = self.order[id(group)]
                if _SETTING.match(group.text):
                    pieces.append(Piece(unit, at, group))
                elif _SHARES.match(group.text):
                    pieces.append(Piece(unit, at, group, self._sharing(place, file)))
                for library in file.used_on(group.line.number, "library"):
                    sure = self._says_words_of(place, unit, library) or (
                        unit is self.main.unit and place == self.entry and library in _ALWAYS_WHERE_IT_BEGINS)
                    pieces.append(Piece(unit, at, group, f"Use the {library} library.", sure))
                for key in file.used_on(group.line.number, "chapter"):
                    other = self.compiler.chapters[key]
                    if other in present:
                        sure = (other, True) in links[unit]
                        pieces.append(Piece(unit, at, group, self._use_of(file, group, other), sure))
                        if sure:
                            reached[unit].add(other)
        pieces = self._link_from_the_program(place, present, reached, pieces)
        return sorted(pieces, key=lambda piece: (piece.at, piece.said is None))

    def _link_from_the_program(self, place, present, reached, pieces):
        """A file that a part needs, though no sentence there names what is in it, is used by the program itself, at its
        start: where the whole program first uses it may depend on the files of another place."""
        main, seen = self.main.unit, set()

        def reach(unit):
            if unit not in seen:
                seen.add(unit)
                for other in reached[unit]:
                    reach(other)

        reach(main)
        leading = next((at for at, group in enumerate(self.main.groups)
                        if not (_SETTING.match(group.text) or _SHARES.match(group.text))), len(self.main.groups))
        for unit in sorted((unit for unit in present - {main}), key=lambda each: each.file):
            if unit not in seen and not any(unit in reached[other] for other in present):
                group = self.first_used_by[unit]
                self._refuse_what_an_earlier_use_would_change(place, unit)
                said = self._use_of(self.main, group, unit)
                pieces = [piece for piece in pieces if not (piece.unit is main and piece.said == said)]
                pieces.append(Piece(main, leading - 0.5, group, said))
                reach(unit)
        return pieces

    def _refuse_what_an_earlier_use_would_change(self, place, unit):
        for group in self.files[unit].groups:
            if group not in self.needed[place] or not (
                    {name.what for name in group.defines} & {"thing", "variable"} or spot_of(group.line) in self.carried_out):
                continue
            if any(name.what in ("thing", "variable", "verb") and self.unit_of[id(name)] is not unit
                   for name in self._mentions(group)):
                raise EnglishError(
                    f"The part for {place} would carry out this sentence earlier than the whole program does, so its "
                    "result could differ.", group.line, hint="Put it in the program's own file.", stage="compile",
                    teach="place_values")

    def _use_of(self, file, group, unit):
        """The sentence by which `file` uses `unit`."""
        base, folder = file.unit.folder, unit.folder
        book = ""
        if folder != base:
            if folder.parent not in (base, self.main.unit.folder):
                raise EnglishError(
                    f"The program can't be built into parts, because a part needs {unit.title}, and the program can't "
                    "use a chapter of a book that is inside another book.", group.line,
                    hint="Put the book beside the program.", stage="compile", teach="chapter")
            book = f" of the {folder.name.replace('_', ' ')} book"
        alias = next((alias for alias, other in file.unit.aliases.items() if other is unit), None)
        named = f" as {file.said_alias(group, alias)}" if alias else ""
        return f"Use the {unit.name} chapter{book}{named}."

    def _says_words_of(self, place, unit, library):
        words = self.library_words.get(library, set()) - set(self.views[unit])
        numbers = [number - 1 for other, number in self._spots_at(place) if other is unit]
        return bool(words) and bool(occurrences(self.files[unit].reading, words, words | set(self.views[unit]), numbers))

    def _sharing(self, place, file):
        """ "This chapter shares only ..." with the names that are left in this part."""
        left = self._defined_in(place, file)
        names = [written for name, (_, _, _, written) in file.unit.share_at.items() if name in left]
        return f"This chapter shares only {join_words(names)}." if names else "This chapter shares nothing."

    def _defined_in(self, place, file):
        return {" ".join(name.words) for group in file.groups if group in self.needed[place] for name in group.defines}


def _every(line):
    yield line
    for child in line.children:
        yield from _every(child)
