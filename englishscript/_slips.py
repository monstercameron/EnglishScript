"""The slip of the pen behind a refused sentence: a misspelt word, "a" for "the", two words changed round.

A slip is told only when the program, with that one slip mended, reads that sentence. A misspelt word
is often accepted as a new name, and the trouble shows later, so the slip may be on an earlier line."""
import re
from collections import Counter
from functools import lru_cache
from types import CodeType

from .compiler import KEYWORDS, Compiler, distance
from .lexer import _strip_comment

WORD = re.compile(r"[^\W\d_]\w*")
MOST_PROBLEMS = 3
MOST_TRIALS = 6
LONG_PROGRAM = 400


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
        for other in near(low, [other for other, times in counts.items() if times == 1 and other not in known]):
            for number, row in enumerate(rows, 1):
                if number == problem.line:
                    continue
                for at, stop, written in words_of(row):
                    if written.lower() == other:
                        before.append(Slip(number, at, stop, like(written, low),
                                           f'This says "{written}", but line {problem.line} says "{word}". '
                                           f'Did you mean "{like(written, low)}"?', category="spelling"))
                        if counts[low] > 1:
                            declared.append(before[-1])
    if problem.fix is not None:
        return [declared]
    marked = [word for word in sorted(words) if word[0] <= col < word[1]]
    article = [Slip(problem.line, start, end, like(word, "the"),
                    f'Write "{like(word, "the")}" here, not "{word}": this is something the program already knows.',
                    category="grammar")
               for start, end, word in marked if word.lower() in ("a", "an")]
    return [*here, before, article, [] if len(rows) > LONG_PROGRAM else swapped(problem, rows, sorted(words), col)]


def swapped(problem, rows, words, col):
    row = rows[problem.line - 1]
    at = next((k for k, word in enumerate(words) if word[1] > col), len(words))
    found = []
    for k in (at - 1, at, at - 2):
        if 0 <= k < len(words) - 1 and row[words[k][1]:words[k + 1][0]] == " ":
            (start, _, first), (_, end, second) = words[k], words[k + 1]
            if first.lower() != second.lower():
                found.append(Slip(problem.line, start, end, f"{second} {first}",
                                  f'These two words are the wrong way round: write "{second} {first}".', category="grammar"))
    return found


def explain(source, problems, errors_of):
    """Tell the first problems by the slip that causes them, where one is certain. `errors_of` gives
    the errors of another version of the program."""
    rows = source.splitlines()
    errors = [problem for problem in problems if problem.kind == "error"]
    counts = Counter(word.lower() for row in rows for _, _, word in words_of(row))
    trials = MOST_TRIALS if len(rows) <= LONG_PROGRAM else MOST_TRIALS // 2
    for problem in errors[:MOST_PROBLEMS]:
        if problem.file is not None or not 0 < problem.line <= len(rows) or problem.category in ("layout", "punctuation"):
            continue
        for group in slips(problem, rows, counts):
            group = group[:trials]
            trials -= len(group)
            good = [slip for slip in group if mends(slip, problem, rows, len(errors), errors_of)]
            if len(good) == 1:
                tell(problem, good[0], rows)
            if good:
                break


def mended(slip, rows):
    row = rows[slip.line - 1]
    return row[:slip.start] + slip.new + row[slip.end:]


def mends(slip, problem, rows, count, errors_of):
    changed = list(rows)
    changed[slip.line - 1] = mended(slip, rows)
    left = errors_of("\n".join(changed) + "\n")
    return len(left) < count and not any(p.file is None and p.line in (problem.line, slip.line) for p in left)


def tell(problem, slip, rows):
    problem.line, problem.col, problem.width = slip.line, slip.start, slip.end - slip.start
    problem.sentence, problem.message, problem.hint = rows[slip.line - 1], slip.message, slip.hint
    problem.category = slip.category
    problem.fix = {"line": slip.line, "text": mended(slip, rows)}
    problem.rule = problem.see = None
