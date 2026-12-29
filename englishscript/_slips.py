"""The slip of the pen behind a refused sentence: a misspelt word, "a" for "the", two words changed round.

A slip is told only when the program, with that one slip mended, reads that sentence. A misspelt word
is often accepted as a new name, and the trouble shows later, so the slip may be on an earlier line."""
import re
from collections import Counter
from functools import lru_cache
from itertools import pairwise
from types import CodeType

from .compiler import KEYWORDS, PREPOSITIONS, Compiler, distance
from .lexer import NO_COLON, _indent_of, _strip_comment

WORD = re.compile(r"[^\W\d_]\w*")
MOST_PROBLEMS = 3
MOST_TRIALS = 6
LONG_PROGRAM = 400
MOST_ERRORS = 8
AFTER = {"divided": "by", "split": "by", "replaced": "by", "joined": "with", "starts": "with", "rounded": "to"}
BEFORE = {"least": "at", "most": "at"}
LINKS = PREPOSITIONS | {"of", "in"}
DECLARES = re.compile(r"\b(?:[Ll]et|called)\s+(?:the\s+)?([^\W\d_][\w ]*?)(?=\s*(?:\(|\.|,|$)|\s(?:be|whose|always|has|uses|and)\b)")


@lru_cache(None)
def language_words():
    """Every word the readers look for."""
    found, waiting = set(KEYWORDS), [value for value in vars(Compiler).values()]
    while waiting:
        value = waiting.pop()
        code = getattr(getattr(value, "__func__", value), "__code__", value)
        if isinstance(code, CodeType):
            waiting += code.co_consts
        elif isinstance(code, (tuple, frozenset)):
            waiting += code
        elif isinstance(code, str) and code.isalpha() and code.islower() and len(code) > 2:
            found.add(code)
    return frozenset(found)


def words_of(row):
    """(start, end, word) for each word of a line, outside quotes or in a fill-in."""
    quoted = filled = False
    masked = []
    for char in _strip_comment(row):
        if char == '"' and not filled:
            quoted = not quoted
        elif quoted and char in "{}":
            filled = char == "{"
        masked.append(char if (filled or not quoted) and char not in '"{}' else " ")
    return [(m.start(), m.end(), m[0]) for m in WORD.finditer("".join(masked))]


def near(word, candidates):
    """The nearest of the candidates that a slip could turn into `word`, most like it first."""
    if len(word) < 3:
        return []
    found = {}
    for other in candidates:
        if len(other) > 2 and other[0] == word[0] or len(other) > 3:
            far = distance(word, other)
            if far == 1 and (len(word) > 3 or len(other) != len(word)) or far == 2 and len(word) > 6:
                found[other] = far
    least = min(found.values(), default=0)
    return sorted((other for other, far in found.items() if far == least), key=lambda other: (other[0] != word[0], other))


def like(word, right):
    return right[0].upper() + right[1:] if word[0].isupper() else right


class Slip:
    def __init__(self, line, start, end, new, message, hint=None, category=None):
        self.line, self.start, self.end, self.new = line, start, end, new
        self.message, self.hint, self.category = message, hint, category


def slips(problem, rows, counts):
    """The slips that may be behind a problem, the likeliest first, in groups: one group is tried whole."""
    words = words_of(rows[problem.line - 1])
    col = problem.col or 0
    words.sort(key=lambda word: abs(word[0] - col))
    known = language_words()
    seen, here, before, declared = set(), [], [], []
    names = [(number, m.start(1) + at, m.start(1) + stop, word) for number, row in enumerate(rows, 1)
             for m in DECLARES.finditer(row) for at, stop, word in words_of(m[1])]
    for start, end, word in words:
        low = word.lower()
        if low in seen or low in KEYWORDS:
            continue
        seen.add(low)
        if counts[low] == 1 and low not in known:
            others = [other for other in {*known, *counts} if other != low]
            here.append([Slip(problem.line, start, end, like(word, right),
                              f'I don\'t know the word "{word}". Did you mean "{like(word, right)}"?', category="spelling")
                         for right in near(low, others)[:3]])
        for number, at, stop, written in [*rare(rows, counts, known, low), *names]:
            usual = written.lower() in known and (counts[low] < 2 or counts[written.lower()] > 1)
            if number != problem.line and near(low, [written.lower()]) and not usual:
                slip = Slip(number, at, stop, like(written, low),
                            f'This says "{written}", but line {problem.line} says "{word}". '
                            f'Did you mean "{like(written, low)}"?', category="spelling")
                if all((slip.line, slip.start) != (one.line, one.start) for one in before):
                    before.append(slip)
                    if counts[low] > 1:
                        declared.append(slip)
    if problem.fix is not None:
        return [declared]
    if not any(here):
        here = beside(problem, rows, words, counts, known)
    marked = [word for word in sorted(words) if word[0] <= col < word[1]] + [
        word for word in sorted(words) if word[0] > col and word[2].lower() in ("a", "an")][:2]
    article = [Slip(problem.line, start, end, like(word, "the"),
                    f'Write "{like(word, "the")}" here, not "{word}": this is something the program already knows.',
                    category="grammar")
               for start, end, word in marked if word.lower() in ("a", "an")]
    shown = (problem.hint or "").startswith("Write: ")
    order = [] if shown or len(rows) > LONG_PROGRAM else swapped(problem, rows, sorted(words), col)
    return [line_end(problem, rows), equals(problem, rows), links(problem, sorted(words)), comma(problem, rows), *here,
            before, article, order]


def beside(problem, rows, words, counts, known):
    """Words that are used elsewhere, but not after the word before them here ("battle move"), and the
    misspelt words of the next sentence of the same block, which may be the part that seems to be missing."""
    row, found = rows[problem.line - 1], []
    ordered = sorted(words)
    said = Counter(f"{first[2]} {second[2]}".lower() for one in rows for first, second in pairwise(words_of(one)))
    for (_, stop, before), (start, end, word) in zip(ordered, ordered[1:]):
        low, pair = word.lower(), f"{before} {word}".lower()
        if before.lower() in KEYWORDS or low in KEYWORDS or row[stop:start] != " ":
            continue
        if said[pair] == 1:
            others = [other for other in counts if said[f"{before.lower()} {other}"]]
            found.append([Slip(problem.line, start, end, like(word, right),
                               f'I don\'t know "{before} {word}". Did you mean "{before} {like(word, right)}"?',
                               category="spelling") for right in near(low, [one for one in others if one != low])[:2]])
    after = next((k for k in range(problem.line, len(rows))
                  if rows[k].strip() and _indent_of(rows[k]) <= _indent_of(row)), None)
    if after is not None and _indent_of(rows[after]) == _indent_of(row):
        for start, end, word in words_of(rows[after]):
            low = word.lower()
            if counts[low] == 1 and low not in known:
                found.append([Slip(after + 1, start, end, like(word, right),
                                   f'I don\'t know the word "{word}". Did you mean "{like(word, right)}"?',
                                   category="spelling") for right in near(low, {*known, *counts} - {low})[:3]])
    return found


def rare(rows, counts, known, low):
    """(line, start, end, word) of the words like this one that the program says once."""
    if not near(low, [other for other, times in counts.items() if times == 1 and other not in known]):
        return []
    return [(number, *word) for number, row in enumerate(rows, 1) for word in words_of(row) if counts[word[2].lower()] == 1]


def line_end(problem, rows):
    """A line with others indented under it that does not end with a colon."""
    code = _strip_comment(rows[problem.line - 1]).rstrip()
    under = next((row for row in rows[problem.line:] if _strip_comment(row).strip()), "")
    if code.endswith((":", ",")) or _indent_of(under) <= _indent_of(code):
        return []
    end = len(code) - code.endswith(".")
    message = "This sentence opens a block, so it ends with a colon, not a period." if code.endswith(".") else NO_COLON
    return [Slip(problem.line, end, len(code), ":", message, category="punctuation")]


def equals(problem, rows):
    """"=" or "==" where the sentence says "is" or "be"."""
    return [Slip(problem.line, m.start(1), m.end(1), word, f'Write "{word}" here, not "{m[1]}".', category="grammar")
            for m in re.finditer(r"(?<= )(==?)(?= )", re.sub(r'"[^"]*"', lambda text: "_" * len(text[0]), rows[problem.line - 1]))
            for word in ("is", "be")][:4]


def links(problem, words):
    """A small word that does not go with the word beside it: "divided to", "in least"."""
    found = []
    for (first, stop, before), (start, end, after) in zip(words, words[1:]):
        right = AFTER.get(before.lower())
        if right and after.lower() in LINKS and after.lower() != right:
            found.append(Slip(problem.line, start, end, right, f'After "{before}" comes "{right}", not "{after}".',
                              category="grammar"))
        right = BEFORE.get(after.lower())
        if right and before.lower() in LINKS and before.lower() != right:
            found.append(Slip(problem.line, first, stop, right, f'Before "{after}" comes "{right}", not "{before}".',
                              category="grammar"))
    return found


def comma(problem, rows):
    """A comma where two things are joined with "and"."""
    row, col = rows[problem.line - 1], problem.col or 0
    words = [word[0] for word in words_of(row)]
    commas = sorted((m for m in re.finditer(r"\s*,\s*", row) if m.end() in words), key=lambda m: abs(m.start() - col))
    return [Slip(problem.line, m.start(), m.end(), " and ", 'A comma alone doesn\'t join these two: write "and".',
                 'Write "or" if one of them is enough.', category="grammar")
            for m in commas[:2]]


def swapped(problem, rows, words, col):
    row = rows[problem.line - 1]
    at = next((k for k, word in enumerate(words) if word[1] > col), len(words))
    found = []
    for k in (at - 1, at, at - 2):
        if 0 <= k < len(words) - 1 and row[words[k][1]:words[k + 1][0]] == " ":
            (start, _, first), (_, end, second) = words[k], words[k + 1]
            starts_the_sentence = k == 0 and first[:1].isupper() and second[:1].islower()
            if first.lower() != second.lower() and not starts_the_sentence:
                found.append(Slip(problem.line, start, end, f"{second} {first}",
                                  f'These two words are the wrong way round: write "{second} {first}".', category="grammar"))
    return found


def explain(source, problems, errors_of):
    """Tell the first problems by the slip that causes them, where one is certain. `errors_of` gives
    the errors of another version of the program."""
    rows = source.splitlines()
    errors = [problem for problem in problems if problem.kind == "error"]
    if len(errors) > MOST_ERRORS:
        return
    counts = Counter(word.lower() for row in rows for _, _, word in words_of(row))
    trials = MOST_TRIALS if len(rows) <= LONG_PROGRAM and len(errors) <= MOST_PROBLEMS else MOST_TRIALS // 2
    told = set()
    for problem in errors[:MOST_PROBLEMS]:
        if problem.file is not None or not 0 < problem.line <= len(rows) or problem.category in ("layout", "punctuation"):
            continue
        for group in slips(problem, rows, counts):
            group = group[:trials]
            trials -= len(group)
            good = [slip for slip in group if mends(slip, problem, rows, errors, errors_of)]
            if len(good) == 1:
                slip = (good[0].line, good[0].start, good[0].new)
                if slip in told:
                    problems.remove(problem)
                else:
                    tell(problem, good[0], rows)
                told.add(slip)
            if good:
                break


def mended(slip, rows):
    row = rows[slip.line - 1]
    return row[:slip.start] + slip.new + row[slip.end:]


def mends(slip, problem, rows, errors, errors_of):
    changed = list(rows)
    changed[slip.line - 1] = mended(slip, rows)
    left = errors_of("\n".join(changed) + "\n")
    before = {(p.file, p.line) for p in errors} - {(None, problem.line), (None, slip.line)}
    return len(left) < len(errors) and all((p.file, p.line) in before for p in left)


def tell(problem, slip, rows):
    problem.line, problem.col, problem.width = slip.line, slip.start, slip.end - slip.start
    problem.sentence, problem.message, problem.hint = rows[slip.line - 1], slip.message, slip.hint
    problem.category = slip.category
    problem.fix = {"line": slip.line, "text": mended(slip, rows)}
    problem.rule = problem.see = None
