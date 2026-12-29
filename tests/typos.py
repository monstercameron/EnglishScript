"""Makes the mistakes people make in valid programs, and scores what the compiler says about each.

`python -m tests.typos` prints a score for every kind of mistake.
`python -m tests.typos --kind "wrong preposition" --show` prints each mistake of a kind with its message.
`--worst` shows only those that lost points, `--changed` only those that were accepted with another meaning.
"""

from __future__ import annotations

import argparse
import hashlib
import random
import re
import sys
import types
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript._source_map import SourceMap
from englishscript.compiler import KEYWORDS, PREPOSITIONS, Compiler, Unit, pluralize
from englishscript.lexer import Line, Token
from englishscript.linter import lint, names

ROOT = Path(__file__).resolve().parent.parent
LONGEST = 90
ARTICLES = ("the", "a", "an")
WORD = re.compile(r"[^\W\d_][^\W\d_]*(?:['’-][^\W\d_]+)*")
BLOCK_ONLY = re.compile(r"^(The answer is|Stop repeating|Skip this|This verb|On success|By the end|This value) ?")
DECLARES = re.compile(r"^(?:Let (?:the |a |an )?(?P<name>[a-z][a-z ]*?) (?:\(|be )|There is an? [a-z ]+? called (?P<thing>[A-Z]\w*))")


@dataclass(frozen=True)
class Program:
    name: str
    source: str
    folder: str


@dataclass(frozen=True)
class Mistake:
    kind: str
    program: Program
    source: str
    line: int
    start: int
    end: int
    said: tuple
    right: str
    at_name: str | None = None
    around: tuple = ()


@dataclass
class Verdict:
    mistake: Mistake
    outcome: str
    place: bool = False
    named: bool = False
    mended: bool = False
    wrong_fix: bool = False
    problem: object = None

    @property
    def score(self):
        if self.outcome != "refused":
            return float(self.outcome == "same")
        return 0.0 if self.wrong_fix else (self.place + self.named + self.mended) / 3


class _Digest:
    """A digest of what a compiled program does: its steps, with everything they hold, but no places or wording.

    Whole numbers held by a step are places in its sentence: the numbers of a program are Fractions."""

    SKIPPED = {"line", "col", "width", "notes", "defined", "sentence", "lint", "loop_id"}
    PLACES = (Line, Compiler, types.ModuleType, type, Token, Unit, SourceMap)
    WORKED_OUT = {"Marks", "Summary", "Cause"}
    MADE_UP = re.compile(r"\x00([\w ]*?):?\d+|\b\d{10,}\b")

    def __init__(self):
        self.seen = {}
        self.made_up = {}
        self.out = hashlib.sha256()

    def name(self, text):
        text = re.sub(r"\b(?:the|an?|and)\b|,|\s|\b[0-9a-f]{64}\b", "", text.lower())
        return (self.MADE_UP.sub(lambda found: f"#{self.made_up.setdefault(found[0], len(self.made_up))}", text))

    def put(self, *parts):
        self.out.update(repr(parts).encode())

    def walk(self, root):
        waiting = [root]
        while waiting:
            node = waiting.pop()
            if type(node) is int:
                continue
            if node is None or isinstance(node, (bool, int, float, str, Fraction, bytes)):
                self.put(type(node).__name__, self.name(node) if isinstance(node, str) else node)
                continue
            if isinstance(node, self.PLACES):
                self.put(type(node).__name__)
                continue
            if type(node).__name__ in self.WORKED_OUT:
                continue
            if id(node) in self.seen:
                self.put("again", self.seen[id(node)])
                continue
            self.seen[id(node)] = len(self.seen)
            waiting.extend(reversed(self.parts(node)))

    def parts(self, node):
        if isinstance(node, types.MethodType):
            self.put("method", node.__func__.__qualname__)
            return [node.__self__]
        if isinstance(node, types.FunctionType):
            code = node.__code__
            self.put("function", code.co_qualname, code.co_firstlineno)
            held = [(name, cell) for name, cell in zip(code.co_freevars, node.__closure__ or ())
                    if name not in self.SKIPPED]
            found = []
            for name, cell in held:
                try:
                    found.append(cell.cell_contents)
                except ValueError:
                    self.put("empty", name)
            return found + list(node.__defaults__ or ())
        if isinstance(node, dict):
            self.put("dict", len(node))
            return [part for pair in node.items() for part in pair]
        if isinstance(node, (list, tuple)):
            self.put(type(node).__name__, len(node))
            return list(node)
        if isinstance(node, (set, frozenset)):
            self.put("set", sorted(self.MADE_UP.sub("#", str(one)) for one in node)
                     if all(isinstance(one, (str, int)) for one in node) else len(node))
            return []
        self.put(type(node).__name__)
        held = dict(getattr(node, "__dict__", {}))
        for owner in type(node).__mro__:
            slots = getattr(owner, "__slots__", ())
            for slot in (slots,) if isinstance(slots, str) else slots:
                if hasattr(node, slot):
                    held[slot] = getattr(node, slot)
        return [held[name] for name in sorted(held) if name not in self.SKIPPED]


def meaning(source, folder):
    """A digest of what a program does, or None when it is refused."""
    try:
        program = compile_source(source, folder=folder)
    except EnglishError:
        return None
    found = _Digest()
    found.walk(program.steps)
    compiler = program.compiler
    for held in ("kinds", "verbs", "procedures", "workouts", "reactions", "rules", "globals"):
        found.put(held)
        found.walk(getattr(compiler, held, None))
    return found.out.hexdigest()


@lru_cache(None)
def programs():
    """The valid programs that mistakes are made in: the short ones of examples/ and apps/, and those in the guide."""
    found = []
    for path in sorted([*ROOT.glob("examples/*.english"), *ROOT.glob("apps/*/*.english")]):
        source = path.read_text(encoding="utf-8")
        if source.count("\n") <= LONGEST and "español" not in source and path.parent.name != "red-syntax":
            found.append(Program(str(path.relative_to(ROOT)), source, str(path.parent)))
    for page in ("SYNTAX.md", "PAGE.md"):
        text = (ROOT / "docs" / page).read_text(encoding="utf-8")
        for block in re.finditer(r"^```(\w*)\n(.*?)^```$", text, re.S | re.M):
            line = text.count("\n", 0, block.start()) + 2
            if block[1] in ("", "englishscript") and block[2].count("\n") >= 3:
                found.append(Program(f"docs/{page}:{line}", block[2], str(ROOT / "docs")))
    return tuple(found)


@lru_cache(None)
def original(program):
    first, second = meaning(program.source, program.folder), meaning(program.source, program.folder)
    return first if first == second else None


@lru_cache(None)
def known_words(program):
    table = names(program.source, folder=program.folder)["names"]
    return frozenset(word.lower() for entry in table for word in entry["name"].split() if word.lower() not in KEYWORDS)


def pieces(row):
    """(the words of a line outside quotes and its comment, where its code ends)."""
    quoted, end = False, len(row)
    masked = []
    for at, char in enumerate(row):
        if char == '"':
            quoted = not quoted
            masked.append(" ")
        elif char == "#" and not quoted:
            end = at
            break
        else:
            masked.append(" " if quoted else char)
    text = "".join(masked)
    return list(WORD.finditer(text)), len(row[:end].rstrip())


KINDS = {}


def kind(name):
    def keep(make):
        KINDS[name] = make
        return make
    return keep


def swap(row, start, end, new):
    return row[:start] + new + row[end:]


def used(program, word):
    """How many times a program says a word."""
    return len(re.findall(rf"(?<!\w){re.escape(word)}(?!\w)", program.source, re.I))


def replaced(row, word, new):
    return swap(row, word.start(), word.end(), new), word.start(), word.start() + len(new), (new,), word[0]


@kind("dropped article")
def _(row, words, end, rng, program):
    for word, after in zip(words, words[1:]):
        if word[0].lower() in ARTICLES and word.start() > 0 and row[word.end():after.start()] == " ":
            yield swap(row, word.start(), after.start(), ""), word.start(), word.start() + len(after[0]), \
                (after[0], word[0]), f"{word[0]} {after[0]}"


@kind("a for an")
def _(row, words, end, rng, program):
    for word in words:
        if word[0] in ("a", "an"):
            yield replaced(row, word, "an" if word[0] == "a" else "a")


@kind("a for the")
def _(row, words, end, rng, program):
    for word, after in zip(words, words[1:]):
        if word[0] == "the":
            yield replaced(row, word, "an" if after[0][0].lower() in "aeiou" else "a")


@kind("wrong preposition")
def _(row, words, end, rng, program):
    for word in words[1:]:
        if word[0] in PREPOSITIONS and word[0] in ("to", "from", "in", "on", "with", "for", "of", "into", "by", "at"):
            yield replaced(row, word, rng.choice([one for one in ("to", "from", "in", "on", "with", "for", "of", "at")
                                                  if one != word[0]]))


@kind("missing full stop")
def _(row, words, end, rng, program):
    if row[end - 1:end] == ".":
        yield swap(row, end - 1, end, ""), end - 2, end, ("period", "full stop"), "."


@kind("missing colon")
def _(row, words, end, rng, program):
    if row[end - 1:end] == ":":
        yield swap(row, end - 1, end, ""), end - 2, end, ("colon",), ":"


@kind("full stop for colon")
def _(row, words, end, rng, program):
    if row[end - 1:end] == ":":
        yield swap(row, end - 1, end, "."), end - 2, end, ("colon",), ":"


@kind("wrong indent")
def _(row, words, end, rng, program):
    indent = len(row) - len(row.lstrip())
    said = ("indented", "spaces", "line up")
    yield " " + row, 0, indent + 1 + (len(words[0][0]) if words else 1), said, row.strip()
    if indent > 1:
        yield row[1:], 0, indent - 1 + (len(words[0][0]) if words else 1), said, row.strip()


@kind("tab for spaces")
def _(row, words, end, rng, program):
    indent = len(row) - len(row.lstrip())
    if indent:
        yield "\t" * max(1, indent // 2) + row.lstrip(), 0, max(1, indent // 2), ("tab",), row.strip()


@kind("singular for plural")
def _(row, words, end, rng, program):
    for word in words:
        low = word[0].lower()
        if low in known_words(program) or low.endswith("s"):
            for one in known_words(program):
                if pluralize(one) == low and one != low and used(program, one) + used(program, low) > 1:
                    yield replaced(row, word, word[0][0] + one[1:])
                    break


@kind("plural for singular")
def _(row, words, end, rng, program):
    for word in words[1:]:
        if word[0] in known_words(program) and pluralize(word[0]) != word[0] and used(program, word[0]) > 1:
            yield replaced(row, word, pluralize(word[0]))


def misspelt(word, rng):
    at = rng.randrange(1, len(word) - 1)
    new = rng.choice((word[:at] + word[at + 1:], word[:at] + word[at] + word[at:],
                      word[:at] + word[at + 1] + word[at] + word[at + 2:]))
    return new if new != word else word[:at] + word[at + 1:]


@kind("misspelt name")
def _(row, words, end, rng, program):
    for word in words:
        if len(word[0]) > 3 and word[0].isalpha() and word[0].lower() in known_words(program) \
                and used(program, word[0]) > 1:
            yield replaced(row, word, misspelt(word[0], rng))


@kind("misspelt keyword")
def _(row, words, end, rng, program):
    for word in words:
        if len(word[0]) > 3 and word[0].isalpha() and word[0].lower() not in known_words(program):
            yield replaced(row, word, misspelt(word[0], rng))


@kind("comma for and")
def _(row, words, end, rng, program):
    for word in words[1:]:
        if word[0] == "and" and row[word.start() - 1] == " ":
            yield swap(row, word.start() - 1, word.end(), ","), word.start() - 1, word.start(), (",", "comma", "and"), "and"


@kind("swapped words")
def _(row, words, end, rng, program):
    for word, after in zip(words[1:], words[2:]):
        if row[word.end():after.start()] == " " and word[0].lower() != after[0].lower():
            yield swap(row, word.start(), after.end(), f"{after[0]} {word[0]}"), word.start(), after.end(), \
                (word[0], after[0]), f"{word[0]} {after[0]}"


@kind("= for is or be")
def _(row, words, end, rng, program):
    for word in words[1:]:
        if word[0] in ("is", "be"):
            yield replaced(row, word, rng.choice(("=", "==")) if word[0] == "is" else "=")


@kind("brackets of other languages")
def _(row, words, end, rng, program):
    masked = re.sub(r'"[^"]*"', lambda found: '"' * len(found[0]), row[:end])
    for found in re.finditer(r"\(([^()\"]+)\)", masked):
        left, right = rng.choice(("[]", "{}", "<>"))
        yield swap(row, found.start(), found.end(), f"{left}{found[1]}{right}"), found.start(), found.end(), \
            (left, right, "bracket"), found[0]


@kind("missing quote")
def _(row, words, end, rng, program):
    marks = [at for at, char in enumerate(row[:end]) if char == '"']
    if len(marks) == 2:
        at = rng.choice(marks)
        yield swap(row, at, at + 1, ""), marks[0], end, ("quote", "quotation"), \
            "opening quote" if at == marks[0] else "closing quote"


@kind("smart quotes")
def _(row, words, end, rng, program):
    marks = [at for at, char in enumerate(row[:end]) if char == '"']
    if len(marks) == 2:
        yield row[:marks[0]] + "“" + row[marks[0] + 1:marks[1]] + "”" + row[marks[1] + 1:], marks[0], marks[1] + 1, \
            ("quote", "quotation", "“"), row[marks[0]:marks[1] + 1]


@kind("doubled the")
def _(row, words, end, rng, program):
    for word in words:
        if word[0].lower() == "the":
            yield swap(row, word.end(), word.end(), " the"), word.start(), word.end() + 4, ("the",), word[0]


@kind("nothing declared")
def _(row, words, end, rng, program):
    found = DECLARES.match(row)
    name = found and (found["name"] or found["thing"])
    if name and row[end - 1:end] == "." and used(program, name) > 1:
        yield "", 0, 0, (name,), name


@kind("in the wrong block")
def _(row, words, end, rng, program):
    if row[:1] == " " and BLOCK_ONLY.match(row.strip()) and row[end - 1:end] == ".":
        yield None, 0, len(row.strip()), (words[0][0], words[1][0] if len(words) > 1 else "block", "only", "inside"), row.strip()


def headings(rows, at):
    """The lines, from 1, of the blocks a line stands in."""
    found, indent = [], len(rows[at]) - len(rows[at].lstrip())
    for number in range(at, 0, -1):
        row = rows[number - 1]
        if row.strip() and len(row) - len(row.lstrip()) < indent:
            indent = len(row) - len(row.lstrip())
            found.append(number)
    return tuple(found)


GUIDANCE = {
    "wrong indent": ("take away the spaces", "in the same column"),
    "tab for spaces": ("with spaces instead",),
    "nothing declared": ("make it first", "define it first"),
    "in the wrong block": ('"the answer is', "belongs inside", "indent the sentences"),
}


def mistakes(name, program, rng):
    """Every mistake of one kind that can be made in a program, one at a time."""
    rows = program.source.split("\n")
    for at, row in enumerate(rows):
        words, end = pieces(row)
        if not row[:end].strip():
            continue
        for new, start, stop, said, right in KINDS[name](row, words, end, rng, program):
            changed, line, at_name = list(rows), at + 1, None
            if new is None:
                changed[at] = ""
                while changed and not changed[-1].strip():
                    changed.pop()
                changed.append(row.strip())
                line = len(changed)
                changed.append("")
            else:
                changed[at] = new
                if name == "nothing declared":
                    at_name = right
            around = headings(rows, at) if new is None else ()
            yield Mistake(name, program, "\n".join(changed), line, start, stop, said, right, at_name, around)


def judge(mistake):
    program = mistake.program
    found = meaning(mistake.source, program.folder)
    if found is not None:
        return Verdict(mistake, "same" if found == original(program) else "changed")
    problems = lint(mistake.source, folder=program.folder)
    errors = [problem for problem in problems if problem.kind == "error"]
    if not errors:
        return Verdict(mistake, "refused")
    problem = errors[0]
    said = f"{problem.message} {problem.hint or ''}"
    verdict = Verdict(mistake, "refused", problem=problem)
    col = problem.col
    if mistake.at_name is not None:
        verdict.place = col is not None and mistake.at_name.split()[-1].lower() in problem.sentence[
            max(0, col - 4):col + problem.width + 1].lower()
    elif problem.line in mistake.around and problem.file is None:
        verdict.place = True
    else:
        verdict.place = problem.line == mistake.line and col is not None and problem.file is None \
            and col <= mistake.end and col + problem.width >= mistake.start \
            and problem.width <= max(24, 2 * (mistake.end - mistake.start) + 8)
    low = said.lower()
    verdict.named = any(re.search(r"(?<!\w)" + re.escape(word.lower()) + r"(?!\w)" if word[:1].isalpha()
                                  else re.escape(word), low) for word in mistake.said)
    verdict.named = verdict.named or f'"{mistake.right.lower()}"' in low
    if problem.fix is not None:
        rows = mistake.source.split("\n")
        rows[problem.fix["line"] - 1] = problem.fix["text"]
        fixed = "\n".join(rows)
        renamed = re.sub(rf"(?<!\w){re.escape(mistake.said[0])}(?!\w)", lambda _: mistake.right, fixed)
        verdict.mended = program.source in (fixed, renamed) or meaning(fixed, program.folder) == original(program)
        verdict.wrong_fix = not verdict.mended and meaning(fixed, program.folder) is not None
    if not verdict.mended and not verdict.wrong_fix:
        verdict.mended = f'"{mistake.right.lower()}' in low or f'{mistake.right.lower()}"' in low \
            or mistake.right in (".", ":") and mistake.said[0] in low or mistake.kind == "missing quote" and mistake.right in low \
            or any(words in low for words in GUIDANCE.get(mistake.kind, ()))
    return verdict


def sample(seed=0, each=40, kinds=None, only=None):
    """At most `each` mistakes of every kind, spread over the programs."""
    for name in kinds or KINDS:
        rng = random.Random(f"{seed}/{name}")
        pool = [program for program in programs() if only is None or only in program.name]
        rng.shuffle(pool)
        taken = 0
        for _ in range(3):
            for program in pool:
                if taken == each:
                    break
                found = list(mistakes(name, program, rng))
                if found and original(program) is not None:
                    yield rng.choice(found)
                    taken += 1


def table(verdicts):
    rows = defaultdict(list)
    for verdict in verdicts:
        rows[verdict.mistake.kind].append(verdict)
    out = [f"{'mistake':<28} {'n':>4} {'score':>6} {'same':>5} {'changed':>8} {'place':>6} {'named':>6} {'mended':>7} {'bad fix':>8}"]
    for name, found in sorted(rows.items(), key=lambda item: sum(v.score for v in item[1]) / len(item[1])):
        refused = [verdict for verdict in found if verdict.outcome == "refused"]
        share = lambda key: f"{100 * sum(getattr(v, key) for v in refused) / len(refused):.0f}%" if refused else "-"
        out.append(f"{name:<28} {len(found):>4} {100 * sum(v.score for v in found) / len(found):>5.0f}% "
                   f"{sum(v.outcome == 'same' for v in found):>5} {sum(v.outcome == 'changed' for v in found):>8} "
                   f"{share('place'):>6} {share('named'):>6} {share('mended'):>7} {sum(v.wrong_fix for v in found):>8}")
    if verdicts:
        out.append(f"{'all':<28} {len(verdicts):>4} {100 * sum(v.score for v in verdicts) / len(verdicts):>5.0f}%")
    return "\n".join(out)


def shown(verdict):
    mistake = verdict.mistake
    was = mistake.program.source.split("\n")
    now = mistake.source.split("\n")[mistake.line - 1]
    out = [f"[{mistake.kind}] {mistake.program.name}:{mistake.line} {verdict.outcome} {verdict.score:.2f}"]
    if mistake.line <= len(was) and was[mistake.line - 1] != now:
        out.append(f"  was  {was[mistake.line - 1]}")
    out.append(f"  now  {now}")
    problem = verdict.problem
    if problem is not None:
        out.append(f"  says {problem.line}: {problem.message}" + (f" | {problem.hint}" if problem.hint else ""))
        if problem.col is not None:
            out.append(f"  at   {problem.sentence[problem.col:problem.col + problem.width]!r}")
        if problem.fix is not None:
            out.append(f"  fix  {problem.fix['text']}{'   WRONG' if verdict.wrong_fix else ''}")
        missed = [name for name in ("place", "named", "mended") if not getattr(verdict, name)]
        if missed:
            out.append(f"  lost {', '.join(missed)}")
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m tests.typos", description=__doc__)
    parser.add_argument("--seed", default="0")
    parser.add_argument("--each", type=int, default=40)
    parser.add_argument("--kind", action="append", choices=list(KINDS))
    parser.add_argument("--program", metavar="TEXT", help="only programs with this in their name")
    parser.add_argument("--part", metavar="K/N", help="only every Nth kind, starting at the Kth")
    parser.add_argument("--show", action="store_true")
    parser.add_argument("--worst", action="store_true")
    parser.add_argument("--changed", action="store_true")
    args = parser.parse_args(argv)
    kinds = args.kind or list(KINDS)
    if args.part:
        first, every = map(int, args.part.split("/"))
        kinds = kinds[first - 1::every]
    verdicts = []
    for mistake in sample(args.seed, args.each, kinds, args.program):
        verdict = judge(mistake)
        verdicts.append(verdict)
        if args.show or args.worst and verdict.score < 1 or args.changed and (verdict.outcome == "changed" or verdict.wrong_fix):
            print(shown(verdict), flush=True)
    print(table(verdicts))


if __name__ == "__main__":
    sys.exit(main())
