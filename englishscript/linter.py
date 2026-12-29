"""The linter: every problem in a program at once, with advice, and warnings.

    from englishscript import lint
    for problem in lint(source):
        print(problem.render("my.english"))

`lint` only compiles; it never runs the program or asks for anything. It never
raises: whatever the text, it gives back a list of Problems, in order of line
and then column.

How it carries on after a problem
---------------------------------

* Layout. `read_source` is given a list to put its problems in instead of
  raising them. A line whose words can't be read is kept but marked `broken`
  and is not compiled; a line with no period is read as if it had one (or a
  colon, when the next line is indented further); a line indented under one
  that doesn't open a block is kept as that line's (never compiled) block.

* Sentences. The compiler's `block` catches a refused sentence, reports it
  here, and goes on with the next sentence of the same block, skipping the
  refused sentence's own block and any Otherwise / If that fails parts that
  belong to it. Nothing a refused sentence would have defined is registered.
  A library's own sentences are not recovered: a problem there is reported
  once, at the program's "Use" sentence.

* Floods. When a sentence is refused (or lost to a layout problem), the names
  it was trying to define are worked out from its words, and a later error
  that points at one of those names, or quotes it, is left out: it exists only
  because the first sentence was refused. At most one error is kept per line.

Warnings are never given for a line that has an error.
"""
from __future__ import annotations

import importlib
import re
from dataclasses import asdict, dataclass

from . import lexer
from ._articles import article_for
from ._source_map import SourceSpan
from .compiler import BORROWED, KEYWORDS, PREPOSITIONS, ROLE_WORDS, Compiler, check_program, pluralize
from .lexer import (
    CATEGORIES, NO_COLON, NO_PERIOD, RULES, EnglishError, _strip_comment, chapter_of, mark, mark_rewritten, own_words,
    read_source, swap,
)
from .runtime import no_digit_limit


@dataclass
class Problem:
    line: int  # counting from 1
    col: int | None  # counting from 0, or None when no place in the line is pointed at
    width: int  # at least 1
    kind: str  # "error" or "warning"
    message: str  # what is wrong here
    hint: str | None  # how to mend it
    sentence: str  # the line of the program, as written
    file: str | None = None  # the chapter's file, for a line of a chapter; None for the main file
    category: str | None = None  # "spelling", "punctuation", ... (lexer.CATEGORIES)
    rule: str | None = None  # the rule to remember, one sentence, the same each time it is broken
    see: str | None = None  # the section of docs/SYNTAX.md that teaches it: "1", "4.2"
    fix: dict | None = None  # {"line": number, "text": the line as it should be}, when certain
    code: str | None = None

    def as_dict(self):
        found = asdict(self)
        del found["code"]
        return found

    @property
    def later(self):
        """[(line, column, width, message)] of the later errors left out because this one may cause them."""
        return getattr(self, "_later", ())

    def render(self, filename=None):
        """The same layout as EnglishError.render: a teacher's mark."""
        if lexer.rendered is not None:
            lexer.rendered.append((self, filename))
        if getattr(self, "_language", None) == "es":
            from ._languages import render_problem_es
            return render_problem_es(self, filename=filename)
        where = f"line {self.line}"
        if self.file:
            where = f"{self.file}, {where}"
        elif filename:
            where = f"{filename}, {where}"
        fixed = self.fix["text"] if self.fix is not None and self.fix["line"] == self.line else None
        return mark(self.category, where, self.sentence, self.col, self.width, self.message, self.hint,
                    self.rule, self.see, fixed, warning=self.kind == "warning")


def tally(problems, language=None):
    """What a teacher writes at the foot of the page:
    "3 things to mend: 2 of spelling, 1 of punctuation. 1 suggestion." """
    if language == "es" or any(getattr(p, "_language", None) == "es" for p in problems):
        from ._languages import spanish_tally
        return spanish_tally(problems)
    cant_tell = [p for p in problems if p.category == "promises" and p.message.startswith("I can't tell")]
    errors = [p for p in problems if p.kind == "error" and p not in cant_tell]
    suggestions = sum(1 for p in problems if p.kind == "warning" and p not in cant_tell)
    if not errors:
        if cant_tell:
            noun = "promise" if len(cant_tell) == 1 else "promises"
            stopping = sum(problem.kind == "error" for problem in cant_tell)
            which = ("it" if len(cant_tell) == 1 else "they") if stopping == len(cant_tell) else f"{stopping} of them"
            out = f"{len(cant_tell)} {noun} I can't tell about" + (
                f" (the program won't run until {which} can be proved)." if stopping else ".")
        else:
            out = "Nothing to mend: every sentence reads one way."
    else:
        counts = {}
        for problem in errors:
            counts[problem.category] = counts.get(problem.category, 0) + 1
        order = list(CATEGORIES)
        parts = [f"{n} {CATEGORIES.get(c, CATEGORIES['grammar'])[1]}"
                 for c, n in sorted(counts.items(), key=lambda item: (-item[1], order.index(item[0])
                                                                        if item[0] in order else len(order)))]
        things = "1 thing" if len(errors) == 1 else f"{len(errors)} things"
        out = f"{things} to mend: " + ", ".join(parts) + "."
        if cant_tell:
            noun = "promise" if len(cant_tell) == 1 else "promises"
            out += f" {len(cant_tell)} {noun} I can't tell about."
    if suggestions:
        out += f" {suggestions} suggestion{'' if suggestions == 1 else 's'}."
    return out


def lint(source, folder=None, name=None, notes=False, read=None):
    """Every problem in `source`: errors the compiler refuses, and warnings.

    `folder` is where the chapters it uses are looked for (by default the
    current directory). The problems of a chapter it uses are given as one
    error at the "Use" sentence; `name` is what to call the file. `read`, if
    given, takes a chapter's path and gives its text, or None to read the disk.

    With `notes=True`, gives back (problems, notes) instead: the notes are
    (line, text), how each sentence that could be read was read, as --explain
    shows them, for every line that has no error."""
    problems, compiler = examine(source, folder, name, read)
    if any(p.kind == "error" for p in problems) and compiler is not None and compiler.lint.language is None:
        from ._slips import explain
        explain(source, problems, lambda text: [p for p in examine(text, folder, name, read)[0] if p.kind == "error"])
        problems.sort(key=lambda p: (p.line, -1 if p.col is None else p.col, p.kind != "error"))
    if not notes:
        return problems
    wrong = {p.line for p in problems if p.kind == "error" and p.file is None}
    source_map = getattr(getattr(compiler, "main", None), "source_map", None) if compiler is not None else None
    found = []
    for line_num, text in (compiler.notes if compiler is not None else ()):
        mapped_num = line_num
        if source_map is not None:
            mapped = _map_note_line(source_map, line_num)
            if mapped is not None:
                mapped_num = mapped
        if mapped_num not in wrong:
            found.append((mapped_num, text))
    return problems, found


def examine(source, folder=None, name=None, read=None, compiler=None):
    """(every problem, the compiler that found them, or None if it could not finish). Never raises."""
    try:
        with no_digit_limit():
            return _lint(source, folder, name, read, compiler)
    except RecursionError:
        return [_whole("This program nests more deeply than I can follow.", source)], None
    except EnglishError as error:
        from ._languages import detect_language, localize_error
        lang = getattr(error, "source_language", None) or detect_language(source)
        if lang:
            localize_error(error, lang)
        collector = Collector(source, language=lang)
        collector.add(error, "error")
        return collector.problems or [_whole(error.message, source)], None
    except Exception as error:  # noqa: BLE001 - the linter must never raise
        return [_whole(f"The linter could not read this program: {type(error).__name__}: {error}", source)], None


def names(source, folder=None, name=None, read=None):
    """The table of names of a program, as far as it can be read (through the linter,
    so a program with errors gives what its good sentences define).

    Returns {"names": [...], "chapters": [...]}. Each name is a dict with "name" (as
    written), "what" ("kind", "plural of a kind", "property", "worked-out property",
    "thing", "adjective", "verb", "worked-out value", "variable", "role", "reaction",
    "set of choices" or "choice"), "of" (the kind an adjective, property or thing
    belongs to, or the set of a choice, else None), "file" (a chapter's file, or None
    for the program's own), "line", "col" (from 0) and "width". Each chapter is a dict
    with "file", "name" and "shares": the names it shares, or None for everything."""
    compiler = None
    try:
        with no_digit_limit():
            compiler = Compiler(folder, name, read)
            _lint(source, folder, name, read, compiler)
    except Exception as error:  # noqa: BLE001 - like the linter, never raises; but says it failed
        table = _table(compiler, source) if compiler is not None else {"names": [], "chapters": []}
        table["error"] = f"The table of names could not be finished: {type(error).__name__}: {error}"
        return table
    return _table(compiler, source)


def _table(compiler, source=None):
    """The table of names (see `names`) of what the compiler has read so far. Without the source, the
    places are those in the sentences as the compiler read them, not as they were written."""
    table, own = [], (source or "").splitlines()
    for what, written, of, line, col, width, more in compiler.defined:
        if written in compiler.stand_ins:
            continue
        library = more["library"]
        number, col, width = (
            (None if library else line.number, col, width) if library or source is None
            else _written_at(line, col, width, written, own))
        entry = {"name": written, "what": what, "of": of, "file": chapter_file(line),
                 "line": number, "col": col, "width": width,
                 "type": more["type"], "by_kind": more["by_kind"], "library": library,
                 "scope": None if more["scope"] is None else {"from": more["scope"][0], "to": more["scope"][1]}}
        if "roles" in more:
            entry["roles"] = more["roles"]
        table.append(entry)
    chapters = [{"file": unit.file, "name": unit.name,
                 "shares": None if unit.shares is None else [entry[3] for entry in unit.share_at.values()]}
                for unit in compiler.chapters.values() if unit is not compiler.main]
    return {"names": table, "chapters": chapters}


def _written_at(line, col, width, name, own):
    """Where a name stands in the text as its author wrote it, which a front end may have rewritten."""
    if col is None:
        return line.number, col, width
    if line.source_map is None:
        number, _, col, width = line.physical_at(col, width)
        if chapter_file(line) is not None:
            return number, col, width
        found = SourceSpan(number, col, width)
    else:
        found = line.original_at(col, width) or line.marked_at(col, width)
        if found is None:
            return line.number, col, width

    def rows(number):
        if line.source_map is not None:
            return line.source_map.line_text(number)
        return own[number - 1] if 0 < number <= len(own) else None
    word = re.compile(r"(?<!\w)" + r"\s+".join(map(re.escape, name.split())) + r"(?!\w)", re.I)
    if word.match(rows(found.line) or "", found.column):
        return found.line, found.column, found.width
    first = last = found.line
    while first > 1 and (rows(first) or " ")[:1].isspace():
        first -= 1
    while (rows(last + 1) or " ")[:1].isspace() and rows(last + 1) is not None:
        last += 1
    for number in sorted(range(first, last + 1), key=lambda number: (number < found.line, abs(number - found.line))):
        there = word.search(QUOTED.sub(lambda text: " " * len(text[0]), rows(number) or ""))
        if there:
            return number, there.start(), there.end() - there.start()
    return found.line, found.column, found.width


def _whole(message, source):
    first = (source.splitlines() or [""])[0]
    category, rule, see = RULES["sentence_form"]
    return Problem(1, None, 1, "error", message, None, first, None, category, rule, see)


def _map_note_line(source_map, generated_line):
    offset = 0
    for index, raw in enumerate(source_map.text.splitlines(keepends=True), 1):
        if index == generated_line:
            origin = source_map.locate(offset, max(1, len(raw.rstrip("\r\n"))))
            return origin.line if origin is not None else None
        offset += len(raw)
    return None


def _lint(source, folder=None, name=None, read=None, compiler=None):
    compiler = compiler if compiler is not None else Compiler(folder, name, read)
    prepared = compiler.prepare_source(source, compiler.main)
    language = getattr(compiler.main, "source_language", None)
    collector = Collector(source, language=language, historical=compiler.historical)
    layout = []
    lines = read_source(prepared, problems=layout, unit=compiler.main, source_map=compiler.main.source_map)
    mark_rewritten(lines, source, prepared)
    for error in layout:
        collector.add(error, "error")
        if error.line is not None:
            collector.unmade.add((chapter_file(error.line), error.line.number, error.line.text))
    compiler.lint = collector
    steps = compiler.program(lines)
    check_program(compiler, steps, source, folder, name, read)
    collector.never_used(compiler)
    problems = collector.result()
    collector.tell_causes()
    return problems, compiler


def chapter_file(line):
    chapter = chapter_of(line)
    return chapter.file if chapter is not None else None


WORD = re.compile(r"[^\W\d_]\w*")
QUOTED = re.compile(r'"([^"]+)"')
ARTICLES = ("the", "a", "an")
NO_ENDING = (NO_PERIOD, NO_COLON)
# The rules of problems that come from a word with no meaning: after a library or
# chapter that could not be used, these are left out (its words are unknown).
UNKNOWN_RULES = {"unknown", "unknown_kind", "unknown_property", "unknown_adjective", "unknown_verb",
                 "unknown_variable", "the_noun", "pronoun", "types"}



class Collector:
    """What the compiler reports to while linting (Compiler.lint)."""

    def __init__(self, source, language=None, historical=()):
        self.raw = source.splitlines()
        self.historical = historical
        self.language = language
        self.problems = []
        self.hidden = set()  # names (tuples of words) whose definitions were refused
        self.unknown_library = False  # a library that doesn't exist was used
        self.refused_words = set()  # every word of a refused or lost sentence
        self.unmade = set()  # the refused and lost sentences: (file, line, text)
        self.hidden_by = {}
        self.unread = []
        self.left_out = []
        self.unchecked = {}

    # Recording ------------------------------------------------------------

    def failed(self):
        return any(p.kind == "error" for p in self.problems)

    def add(self, error, kind, line=None, into=None):
        where = error.line if error.line is not None and not error.line.library else line
        if where is None:
            return
        col = error.col if where is error.line else None
        fix = error.fix if where is error.line else None
        if where.source_map is not None:
            origin = where.marked_at(col, error.width)
            if origin is not None:
                phys_num, phys_col, phys_w = origin.line, origin.column, origin.width
            else:
                phys_num, _, phys_col, phys_w = where.physical_at(col, error.width)
        else:
            phys_num, _, phys_col, phys_w = where.physical_at(col, error.width)
        from ._bitemporal import plainly
        return self.record(kind, phys_num, phys_col, phys_w, plainly(error.message, self.historical),
                           plainly(error.hint, self.historical), chapter_file(where),
                           error.key, error.category, fix, where.written_row(), into)

    def record(self, kind, number, col, width, message, hint, file=None, teach=None, category=None, fix=None, text=None,
               into=None):
        if kind == "warning" and self.language:
            from ._languages import should_suppress_warning
            if should_suppress_warning(teach, self.language):
                return
        sentence = self.raw[number - 1] if 0 < number <= len(self.raw) else ""
        if file is not None and text is not None:
            sentence = text
        code = teach or ("unused" if kind == "warning" else "sentence_form")
        found, rule, see = RULES[code]
        problem = Problem(number, col, max(1, width or 1), kind, message, hint, sentence, file,
                          category or found, rule, see, fix, code)
        if self.language:
            from ._languages import localize_problem
            localize_problem(problem, self.language, teach)
        (self.problems if into is None else into).append(problem)
        return problem

    def warn(self, line, col, width, message, hint=None, teach="unused", fix=None):
        if not line.library:
            message, hint = own_words(message, line.unit), own_words(hint, line.unit)
            if line.source_map is not None:
                origin = line.original_at(col, width)
                if origin is not None:
                    phys_num, phys_col, phys_w = origin.line, origin.column, origin.width
                    fix = None
                else:
                    phys_num, _, phys_col, phys_w = line.physical_at(col, width)
                    fix = None
            else:
                phys_num, _, phys_col, phys_w = line.physical_at(col, width)
                fix = {"line": phys_num, "text": fix} if fix is not None and not line.segments else None
            self.record("warning", phys_num, phys_col, phys_w, message, hint, chapter_file(line), teach, None, fix, line.written_row())

    def capital(self, line):
        """Sentences start with a capital letter, and "a" or "an" goes with the sound
        of the word after it."""
        first = line.tokens[0] if line.tokens else None
        if (first is not None and first.kind == "WORD" and first.text[0].islower() and not line.text[:first.col].strip()
                and not (line.split and first.col > line.indent)):
            word = first.text[0].upper() + first.text[1:]
            self.warn(line, first.col, len(first.text), "A sentence starts with a capital letter.",
                      None, "capital", swap(line, first.col, first.end, word))
        self.articles(line)

    def articles(self, line):
        for tok, after in zip(line.tokens, line.tokens[1:]):
            if not tok.is_word("a", "an") or after.kind != "WORD":
                continue
            wanted = article_for(after.text)
            if wanted is None or wanted == tok.low:
                continue
            written = wanted.capitalize() if tok.text[0].isupper() else wanted
            sound = "a vowel sound" if wanted == "an" else "the sound of a consonant"
            self.warn(line, tok.col, len(tok.text),
                      f'Write "{written} {after.text}": "{after.text}" starts with {sound}.',
                      None, "a_an", swap(line, tok.col, tok.end, written))

    def are_after_one(self, line, tok, subject):
        """'If Gawain's purse are $300:': "is" after one thing."""
        self.warn(line, tok.col, len(tok.text),
                  f'Write "is" after one thing: "{subject} is", not "{subject} {tok.text}".', None, "is_are",
                  swap(line, tok.col, tok.end, "Is" if tok.text[0].isupper() else "is"))

    # A refused sentence ---------------------------------------------------

    def refused(self, error, line, compiler):
        """The compiler refused `line` (and its block) with `error`."""
        if not self.caused_by_hidden(error):
            problem = self.add(error, "error", line)
        else:
            found = []
            problem = self.add(error, "error", line, found)
            self.left_out += [(left, self.causes_of(error)) for left in found]
        self.lost(line, compiler, problem)

    def lost(self, line, compiler, problem=None):
        """`line` will not be compiled: what it defines is unknown from now on."""
        self.unmade.add((chapter_file(line), line.number, line.text))
        problem = problem or next((p for p in reversed(self.problems)
                                   if p.kind == "error" and p.line == line.number and p.file == chapter_file(line)), None)
        knew_every_library = not self.unknown_library
        for name in self.defined_names(line):
            if not self.known(compiler, name):
                self.hidden.add(name)
                if problem is not None:
                    self.hidden_by.setdefault(name, []).append(problem)
        first = line.tokens[0] if line.tokens else None
        if problem is not None:
            if self.unknown_library and (knew_every_library or first is not None and first.is_word("use")):
                self.unread.append(problem)
            if line.children:
                self.unchecked[id(problem)] = (line.children[0].number, self.last_number(line))
        self.remember_words(line)

    def refused_inside(self, line):
        """Was a sentence of this line's block refused? What the block does is then not known in full."""
        return any((chapter_file(child), child.number, child.text) in self.unmade or self.refused_inside(child)
                   for child in line.children)

    def last_number(self, line):
        while line.children:
            line = line.children[-1]
        return max(line.number, line.end_number)

    def causes_of(self, error):
        """[(the problem of an earlier refused sentence, how it is related, is that certain?)]"""
        found = []
        written = ()
        if error.line is not None and error.col is not None:
            written = tuple(WORD.findall(error.line.text[error.col:].lower()))
        quoted = [tuple(WORD.findall(text.lower())) for text in QUOTED.findall(error.message)]
        for name, problems in self.hidden_by.items():
            related = self.names_it(error, name)
            if not related:
                continue
            whole = written[:len(name)] == name or any(
                words[k:k + len(name)] == name for words in quoted for k in range(len(words)))
            found += [(problem, "refused name", whole, " ".join(name)) for problem in problems]
        if any(certain for _, _, certain, _ in found):
            found = [entry for entry in found if entry[2]]
        if not found and self.unknown_library:
            found = [(problem, "unread file", False, None) for problem in self.unread]
        if len({id(problem) for problem, _, _, _ in found}) > 1:
            found = [(problem, how, False, name) for problem, how, _, name in found]
        return found

    def remember_words(self, line):
        self.refused_words.update(WORD.findall(line.text.lower()))
        for child in line.children:
            self.remember_words(child)

    @staticmethod
    def known(compiler, name):
        """Does the name still have a meaning, from an earlier definition?"""
        text = " ".join(name)
        return (
            text in compiler.nouns or text in compiler.names or text in compiler.procs
            or text in compiler.workouts or text in compiler.adjective_names
            or text in compiler.member_names or compiler.scope.find(text) is not None
        )

    def caused_by_hidden(self, error):
        """Does the error only exist because an earlier definition was refused?"""
        if self.unknown_library and error.key in UNKNOWN_RULES:
            return True
        return any(self.names_it(error, name) for name in self.hidden)

    @staticmethod
    def names_it(error, name):
        candidates = [WORD.findall(quoted.lower()) for quoted in QUOTED.findall(error.message)]
        if error.line is not None and error.col is not None:
            span = error.line.text[error.col:error.col + max(1, error.width)]
            candidates.append(WORD.findall(span.lower()))
        for words in candidates:
            while words and words[0] in ARTICLES:
                words = words[1:]
            if not words:
                continue
            if name[:len(words)] == tuple(words):
                return True
            if any(tuple(words[k:k + len(name)]) == name for k in range(len(words))):
                return True
        return False

    def defined_names(self, line):
        """The names a sentence was trying to define, worked out from its words."""
        words = [t for t in line.tokens if t.kind != "END"]
        low = [t.low if t.kind == "WORD" else t.text for t in words]

        def run_of_words(start, stops=()):
            name = []
            for tok in words[start:]:
                if tok.kind != "WORD" or tok.low in stops:
                    break
                name.append(tok.low)
            return tuple(name)

        if not low:
            return []
        first = low[0]
        if first in ("a", "an") and len(low) > 2:
            if low[1] in ("palette", "font", "look") and low[2] == "called":
                stop = ("uses",) if low[1] == "font" else ("has",)
                found = run_of_words(3, stop)
                return [found] if found else []
            if low[2] == "(" and len(low) > 6 and low[3] == "plural" and low[6] == "has":
                # "A person (plural people) has ...": the stated plural instead of the one by rule.
                names = [(low[1],), (low[4],)]
                names += [run_of_words(k + 1) for k in range(7, len(words)) if low[k] in ("a", "an")]
                return [name for name in names if name]
            if low[2] == "has":
                # The kind, its plural, and each property: "a hoard (money)", "an owner (dragon)".
                names = [(low[1],), (pluralize(low[1]),)]
                names += [run_of_words(k + 1) for k in range(3, len(words)) if low[k] in ("a", "an", "some")]
                return [name for name in names if name]
            if low[2:4] == ["also", "has"]:
                names = [run_of_words(k + 1) for k in range(4, len(words)) if low[k] in ("a", "an", "some")]
                return [name for name in names if name]
            if low[2:6] == ["is", "a", "kind", "of"] or low[2:6] == ["is", "an", "kind", "of"]:
                return [(low[1],), (pluralize(low[1]),)]
            if low[2] in ("is", "can"):
                at = 3 if low[2] == "is" else 4  # "A knight is <adjective>", "A knight can be <adjective>"
                adjective = low[at] if len(low) > at else None
                return [(adjective,)] if adjective and adjective != "be" else []
            return []
        if first == "the" and ("give" in low or "gives" in low) and "for" in low:
            return [run_of_words(1, ("give", "gives"))]
        if first == "the" and "of" in low:
            return [run_of_words(1, ("of",))]
        if first == "there" and "called" in low:
            return [run_of_words(low.index("called") + 1, ("whose", "dressed"))]
        if first == "to" and len(low) > 1:
            if low[1:4] == ["work", "out", "the"]:
                return [run_of_words(4, ROLE_WORDS)]
            return [run_of_words(1, PREPOSITIONS | {"a", "an"})]
        if first == "let":
            start = 2 if len(low) > 1 and low[1] == "the" else 1
            return [run_of_words(start, ("be", "always"))]
        if first == "ask" and "let" in low:
            start = low.index("let") + 1
            if start < len(low) and low[start] == "the":
                start += 1
            return [run_of_words(start, ("be",))]
        if first == "use" and ("chapter" in low or "chapters" in low):
            # A chapter that couldn't be used: what it shares is unknown, so leave out
            # the errors about unknown names that follow, as for an unknown library.
            self.unknown_library = True
            return []
        if first == "use" and len(low) > 2:
            if "libraries" in low:
                return [name for token in words[2:low.index("libraries")]
                        if token.kind == "WORD" and token.low != "and"
                        for name in self.library_names(token.low)]
            return self.library_names(low[2])
        return self.assigned_name(words)

    @staticmethod
    def assigned_name(words):
        """An assignment borrowed from another language names a variable it meant to make:
        "x = 5", "x is 5", "the total is 5", "var x = 5", "int x = 5"."""
        if not words or (words[0].low in KEYWORDS and not words[0].is_word("the")):
            return []  # a sentence of EnglishScript's own, such as "If x is 1:"
        j = 0
        while j < len(words) and words[j].kind == "WORD" and not words[j].is_word("is"):
            j += 1
        if j == 0 or j >= len(words):
            return []
        op, after = words[j], words[j + 1] if j + 1 < len(words) else None
        if not (op.is_word("is") or (op.is_punct("=") and not (after and after.is_punct("=")))):
            return []
        name = [t.low for t in words[:j]]
        if len(name) > 1 and BORROWED.get(name[0]) == "variable":
            name = name[1:]
        if name and name[0] in ARTICLES:
            name = name[1:]
        return [tuple(name)] if name else []

    def library_names(self, name):
        """What a library that couldn't be used would have defined, if it can be told."""
        if name not in Compiler.library_names():
            self.unknown_library = True
            return []
        try:
            module = importlib.import_module(f"englishscript.libraries.{name}")
            lines = read_source(getattr(module, "SOURCE", ""), library=name, problems=[])
        except Exception:  # noqa: BLE001 - a library that can't even be read defines nothing
            return []
        names = []
        for line in lines:
            names.extend(self.defined_names(line))
        return names

    # Never used -----------------------------------------------------------

    def never_used(self, compiler):
        """Variables, roles, verbs, worked-out values and adjectives nothing uses."""
        seen = {}
        for what, name, line, col, width, used in compiler.declared:
            key = (line.number, col)
            entry = seen.setdefault(key, [what, name, line, col, width, False])
            entry[5] = entry[5] or used()
        messages = {
            "variable": ('"{name}" is never used after it is made.', "Use it, or take this sentence out."),
            "role": ('The role "{name}" is never used in this block.',
                     'Use "the {name}" in the block, or take the role out.'),
            "verb": ('The verb "{name}" is never used.', "Use it, or take its definition out."),
            "value": ('"The {name}" is never worked out anywhere.', "Use it, or take its definition out."),
            "adjective": ('The adjective "{name}" is never used.', "Use it, or take its definition out."),
        }
        shared = compiler.main.shares or set()  # what the file shares is there for other files to use
        for what, name, line, col, width, used in seen.values():
            if used or set(name.split(" ")) & self.refused_words:
                continue
            if what != "role" and name in shared:
                continue
            message, hint = messages[what]
            self.warn(line, col, width, message.format(name=name), hint.format(name=name), "unused")

    # The result -----------------------------------------------------------

    def tell_causes(self):
        for left, causes in self.left_out:
            for cause, how, _, _ in causes:
                if how != "same line" and left.file is None:
                    cause._later = (*cause.later, (left.line, left.col, left.width, left.message))

    def result(self):
        """At most one error per line; no warning on a line with an error; in order."""
        errors, kept = {}, []
        for problem in self.problems:
            if problem.kind != "error":
                continue
            first = errors.get(problem.line)
            if first is None:
                errors[problem.line] = problem
                kept.append(problem)
            elif first.message in NO_ENDING and first in kept:
                # A missing period is easily seen; what else is wrong matters more.
                self.left_out.append((first, [(problem, "same line", True, None)]))
                kept[kept.index(first)] = errors[problem.line] = problem
                ending = "a colon" if first.message == NO_COLON else "a period"
                problem.hint = (problem.hint + "\n" if problem.hint else "") + \
                    f"The sentence also needs {ending} at the end."
                if problem.fix is not None and first.fix is not None and problem.fix["line"] == problem.line:
                    # The correction mends both: put the missing mark on it too.
                    mark_ = ":" if first.message == NO_COLON else "."
                    text = problem.fix["text"]
                    code = len(_strip_comment(text).rstrip())
                    if not text[:code].endswith((".", ":", '"')):  # the correction may end the sentence itself
                        problem.fix = {"line": problem.line, "text": text[:code] + mark_ + text[code:]}
            elif problem != first:
                self.left_out.append((problem, [(first, "same line", True, None)]))
        seen = set()
        for problem in self.problems:
            key = (problem.line, problem.col, problem.message)
            if problem.kind == "warning" and problem.line not in errors and key not in seen:
                seen.add(key)
                kept.append(problem)
        kept.sort(key=lambda p: (p.line, -1 if p.col is None else p.col, p.kind != "error"))
        return kept
