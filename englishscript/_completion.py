"""The words and slots that can come next in a sentence, each checked by compiling a whole sentence."""
import heapq
import json
import re
import sys
import time
from pathlib import Path

from . import lexer
from .compiler import Compiler, compile_source, no_digit_limit, pluralize
from .lexer import EnglishError
from .linter import _table

PROBE = "qzxprobe"
NEW_NAME = "gadget"
LITERALS = (("number", "7"), ("text", '"a"'), ("money", "$1"), ("percent", "10%"), ("new name", NEW_NAME))
BODIES = (('Say "".',), ("The answer is 0.",), ('The answer is "a".',))
FAILS = ("If that fails:", '  Say "".')
MAX_DEPTH = 7
ROOT_COMPILES = 60
SEEDS = 3
EAGER = 8
STUCK = 12
CHILDREN = 30
SKIPS = 20
COMPILES = 2000
_DEFINING = {"a", "an", "the", "there", "to", "let", "use", "whenever", "keep", "this", "no", "for", "when",
             "provably", "englishscript"}
_STRAIGHT = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})
_QUOTED = re.compile(r'"([A-Za-z]+)"')
_NAMED = {"reaction", "verb"}


class _Heard:
    def __init__(self):
        self.words = {}
        self.marks = {}
        self.named = set()
        self.clock = 0

    def add(self, table, value):
        self.clock += 1
        table[value] = self.clock


class _Asked(str):
    heard = None

    def __eq__(self, other):
        if isinstance(other, str) and other.isalpha() and other != PROBE:
            self.heard.add(self.heard.words, other.lower())
        return str.__eq__(self, other)

    def __ne__(self, other):
        return not self.__eq__(other)

    __hash__ = str.__hash__

    def lower(self):
        return self


class _ProbeToken(lexer.Token):
    heard = None

    @property
    def low(self):
        asked = _Asked(PROBE)
        asked.heard = self.heard
        return asked

    def is_word(self, *words):
        for word in words:
            self.heard.add(self.heard.words, word)
        return False

    def is_punct(self, *marks):
        for mark in marks:
            self.heard.add(self.heard.marks, mark)
        return False


def context(prefix):
    """Where the cursor is, given the line up to it: "code", "comment", "text" (in quotes) or "fill"."""
    text = prefix.translate(_STRAIGHT)
    state, i = "code", 0
    while i < len(text):
        ch = text[i]
        if state == "code":
            if ch == "#":
                return "comment"
            if ch == '"':
                state = "text"
        elif state == "text":
            if text[i:i + 2] in ('""', "{{", "}}"):
                i += 2
                continue
            if ch == '"':
                state = "code"
            elif ch == "{":
                state = "fill"
        elif ch == "}":
            state = "text"
        elif ch == '"':
            state = "code"
        i += 1
    return state


def _indent(text):
    return len(text) - len(text.lstrip(" "))


def _block_end(lines, at):
    depth = _indent(lines[at])
    end = at + 1
    while end < len(lines) and (not lines[end].strip() or _indent(lines[end]) > depth):
        end += 1
    while end > at + 1 and not lines[end - 1].strip():
        end -= 1
    return end


def with_sentence(source, line, lines, skipped=()):
    """`source` with line `line` (from 1) replaced by `lines`, and the `skipped` lines left blank."""
    old = source.split("\n")
    while len(old) < line:
        old.append("")
    for number in skipped:
        old[number - 1] = ""
    at = line - 1
    body = list(lines)
    if len(body) > 1 and _block_end(old, at) > at + 1 and old[at + 1:]:
        children = [text for text in old[at + 1:_block_end(old, at)] if text.strip()]
        if children and _indent(children[0]) > _indent(body[0]):
            body = body[:1]
    return "\n".join(old[:at] + body + old[at + 1:])


class _Search:
    def __init__(self, source, line, column, folder, name, read, seconds, compiles=COMPILES):
        self.folder, self.name, self.read = folder, name, read
        self.deadline = time.monotonic() + seconds
        self.budget = compiles
        self.source = source.replace("\r\n", "\n")
        rows = self.source.split("\n")
        self.line = line
        text = rows[line - 1] if line <= len(rows) else ""
        cursor = len(text) if column is None else max(0, min(column - 1, len(text)))
        if column is not None and column - 1 > len(text):
            text = text + " " * (column - 1 - len(text))
            cursor = column - 1
        head = text[:cursor]
        self.indent = " " * _indent(head)
        head = head[len(self.indent):]
        self.where = context(head)
        self.suffix = '}"' if self.where == "fill" else ""
        self.base, self.partial = self.split(head)
        self.original = rows[line - 1].strip() if line <= len(rows) else ""
        self.skipped = []
        self.compiles = 0
        self.cut = False
        self.cache = {}
        self.probes = {}
        self.onward = set()
        self.tails = {}
        self.seeds = self.sentences()

    @staticmethod
    def split(head):
        found = re.search(r"(?:^|(?<=[\s{(]))[^\W\d_][\w-]*$", head)
        if found:
            return head[:found.start()], head[found.start():]
        return head, ""

    def sentences(self):
        from .server import OPENERS, plain_snippet
        rows = [row.strip() for row in self.source.split("\n")]
        rows += [plain_snippet(snippet).split("\n")[0] for _, snippet, _, _ in OPENERS]
        return list(dict.fromkeys(row[:-1] for row in rows if row.endswith((".", ":")) and "#" not in row))

    def late(self):
        if time.monotonic() > self.deadline or self.compiles >= self.budget:
            self.cut = True
        return self.cut

    def problem(self, source, prove=False):
        self.compiles += 1
        try:
            compile_source(source, self.folder, self.name, self.read, prove=prove)
        except EnglishError as error:
            return error
        except Exception as error:
            return EnglishError(str(error) or type(error).__name__)
        return None

    def put(self, lines):
        return with_sentence(self.screen, self.line, lines, self.skipped)

    def narrow(self):
        rows = self.source.split("\n")
        at = 0
        kept = list(rows)
        while at < len(rows):
            end = _block_end(rows, at) if rows[at].strip() else at + 1
            words = rows[at].split()
            if words and not at < self.line <= end and words[0].lower().rstrip(",:") not in _DEFINING:
                kept[at:end] = [""] * (end - at)
            at = end
        screen = "\n".join(kept)
        if screen != self.source and self.problem(with_sentence(screen, self.line, [self.indent + 'Say "".'],
                                                              self.skipped)) is None:
            self.screen = screen

    def settle(self):
        stand_ins = [[self.indent + 'Say "".'], [""]]
        if self.original.endswith((".", ":")):
            stand_ins.insert(0, [self.indent + self.original])
        for cut in (False, True):
            if cut:
                self.source = "\n".join(self.source.split("\n")[:self.line])
            self.skipped = []
            for stand_in in stand_ins:
                while len(self.skipped) <= SKIPS:
                    error = self.problem(with_sentence(self.source, self.line, stand_in, self.skipped))
                    if error is None:
                        self.screen = self.source
                        self.narrow()
                        return None
                    number = self.line_of(error)
                    if number is None or number == self.line or number in self.skipped:
                        break
                    rows = self.source.split("\n")
                    if number > len(rows):
                        break
                    self.skipped.extend(n for n in range(number, _block_end(rows, number - 1) + 1) if n != self.line)
        return error

    @staticmethod
    def line_of(error):
        line = error.line
        if line is None or line.library or getattr(line.unit, "file", None):
            return None
        return line.physical_at(0)[0]

    def forms(self, prefix):
        text = self.indent + prefix + self.suffix
        yield [text + "."]
        if not self.suffix:
            for body in BODIES:
                yield [text + ":"] + [self.indent + "  " + row for row in body]
            if prefix.lower().startswith("try"):
                yield [text + ":", self.indent + '  Say "".'] + [self.indent + row for row in FAILS]

    def accepts(self, prefix, spent):
        if prefix in self.cache:
            return self.cache[prefix]
        found = None
        for index, lines in enumerate(self.forms(prefix)):
            if index and lines[0].endswith(":") and not self.blockish(prefix):
                break
            error = self.problem(self.put(lines))
            spent[0] += 1
            if error is None:
                error = self.problem(with_sentence(self.source, self.line, lines, self.skipped), prove=True)
                spent[0] += 1
            if error is None:
                found = lines
                break
            if error.col is not None and error.col >= len(self.indent) + len(prefix):
                self.onward.add(prefix)
            self.clues(prefix, error)
        self.cache[prefix] = found
        return found

    @staticmethod
    def blockish(prefix):
        words = prefix.lower().split()
        return bool(words) and words[0].rstrip(":,") in (
            lexer._BLOCK_OPENER_SINGLE | {a for a, _ in lexer._BLOCK_OPENER_PAIR}
            | {"there", "a", "an", "at", "when", "keep", "either", "consider"})

    def clues(self, prefix, error):
        heard = self.probes.get(prefix)
        if heard:
            self.expect(heard[0], error)

    @staticmethod
    def expect(heard, error):
        for word in _QUOTED.findall(error.message):
            if word != PROBE:
                heard.named.add(word.lower())
                heard.add(heard.words, word.lower())

    def probe(self, prefix, spent):
        if prefix in self.probes:
            return self.probes[prefix]
        heard = _Heard()
        names = []
        alive = False
        ends = [".", ":"] if not self.suffix and (not prefix or self.blockish(prefix)) else ["."]
        for end in ends:
            lines = [self.indent + (prefix + " " if prefix and not prefix.endswith(("(", "{")) else prefix)
                     + PROBE + self.suffix + end]
            if end == ":":
                lines.append(self.indent + '  Say "".')
            source = self.put(lines)
            self.compiles += 1
            spent[0] += 1
            compiler = None
            try:
                with no_digit_limit():
                    compiler = Compiler(self.folder, self.name, self.read)
                    rows = compiler.read_main(source)
                    self.plant(rows, heard)
                    compiler.program(rows)
                alive = True
            except EnglishError as error:
                if error.line is None or error.col is None or self.line_of(error) != self.line \
                        or error.col >= self.reach(prefix):
                    alive = True
                    self.expect(heard, error)
            except Exception:
                pass
            if compiler is not None:
                try:
                    names.extend(_table(compiler)["names"])
                except Exception:
                    pass
        self.probes[prefix] = (heard, names, alive)
        return self.probes[prefix]

    def reach(self, prefix):
        words = list(re.finditer(r"\S+", prefix))
        return len(self.indent) + (words[-2].start() if len(words) > 1 else 0)

    def plant(self, rows, heard):
        for row in rows:
            for index, token in enumerate(row.tokens):
                if token.kind == "WORD" and token.text == PROBE:
                    planted = _ProbeToken("WORD", PROBE, token.col)
                    planted.heard = heard
                    row.tokens[index] = planted
            self.plant(row.children, heard)

    @staticmethod
    def join(prefix, text):
        if not prefix or text in (",", "'s", "'", ")", ":") or prefix.endswith(("(", "{")):
            return prefix + text
        return prefix + " " + text

    def phrases(self, prefix, names):
        written = [w.lower() for w in re.findall(r"[^\W\d_][\w-]*", prefix)]
        found = {}
        for entry in names:
            what = entry["what"]
            if what == "reaction" or (what == "verb" and prefix):
                continue
            forms = [(entry["name"], what, entry.get("type"))]
            if what == "kind":
                forms.append((pluralize(entry["name"]), "plural of a kind", None))
            for text, sort, type_ in forms:
                words = text.split()
                if not words:
                    continue
                for k in range(len(words) - 1, 0, -1):
                    if written[-k:] == [w.lower() for w in words[:k]]:
                        found.setdefault(" ".join(words[k:]).lower(), (" ".join(words[k:]), sort, type_, entry))
                        break
                found.setdefault(text.lower(), (text, sort, type_, entry))
        return sorted(found.values(), key=lambda item: (
            bool(item[3].get("library")), item[3].get("scope") is None, -(item[3].get("line") or 0)))

    def candidates(self, prefix, spent):
        heard, names, alive = self.probe(prefix, spent)
        if not alive:
            return []
        words = sorted(heard.words, key=lambda word: (word in heard.named, heard.words[word]), reverse=True)
        if not prefix:
            starts = (lexer._BODY_SENTENCE_SINGLE | lexer._BLOCK_OPENER_SINGLE
                      | {a for a, _ in lexer._BODY_SENTENCE_PAIR | lexer._BLOCK_OPENER_PAIR}
                      | {"a", "an", "the", "there", "to", "no", "use", "this", "keep", "when", "whenever"})
            words += sorted(starts - set(words))
        written = prefix.lower().split()
        last = written[-1] if written else ""
        phrases = self.phrases(prefix, names)
        if prefix.endswith("'s") or prefix.lower().endswith(" its"):
            phrases.sort(key=lambda item: "property" not in item[1])
        elif last == "of":
            phrases.sort(key=lambda item: item[1] != "thing")
        named = {item[0].lower(): item for item in phrases}

        def of_word(word):
            if word in named:
                return of_name(named[word])
            return (word[:1].upper() + word[1:] if not prefix else word, "word", {})

        def of_name(item):
            text, sort, type_, _ = item
            if not prefix:
                text = text[:1].upper() + text[1:]
            return (text, "name", {"what": sort, **({"type": type_} if isinstance(type_, str) else {})})

        heard.named.difference_update(written)
        others = []
        if last.endswith("'s") or last == "its":
            others.append(("name", "name", {"what": "property", "type": "text"}))
        if any(last in item[0].lower().split() for item in phrases):
            others.append(("'s", "mark", {}))
        marks = [(mark, "mark", {}) for mark in sorted(heard.marks, key=heard.marks.get, reverse=True)
                 if mark in (",", "(", "+", "-", "*", "/", ")", ":")
                 and (mark != ")" or prefix.count("(") > prefix.count(")"))]
        literals = [(example, "slot", {"slot": slot}) for slot, example in LITERALS] if prefix else []
        first = [of_name(item) for item in phrases[:4]]
        for index in range(4):
            others += first[index:index + 1] + literals[index:index + 1]
        others += literals[4:] + [of_name(item) for item in phrases[4:]] + marks
        named = [of_word(word) for word in words if word in heard.named]
        expected = [of_word(word) for word in words if word not in heard.named and word != last]
        out = {found[0].lower(): found for found in named}
        for index in range(max(len(expected), len(others))):
            for found in others[index:index + 1] + expected[index:index + 1]:
                out.setdefault(found[0].lower(), found)
        return list(out.values())

    def witness(self, prefix, kind, spent, first=True):
        lines = self.accepts(prefix, spent)
        if lines is not None:
            return lines
        low = prefix.lower()
        seeds = [seed for seed in self.seeds if seed.lower().startswith(low)
                 and not seed[len(low):len(low) + 1].isalnum()][:SEEDS]
        for joined in (seeds if first else []) + [prefix + tail for tail in self.tails.get(kind, ())[:SEEDS if first else 1]]:
            lines = self.accepts(joined, spent)
            if lines is not None:
                return lines
        return None

    def learn(self, prefix, kind, lines):
        first = lines[0][len(self.indent):]
        whole = first[:-1]
        if self.suffix:
            whole = whole[:-len(self.suffix)]
        if whole.startswith(prefix):
            tail = whole[len(prefix):]
            tails = self.tails.setdefault(kind, [])
            if kind != "word" and tail and tail not in tails:
                tails.append(tail)

    def run(self, kinds=None):
        error = self.settle()
        if error is not None:
            return [], None, error
        spent = [0]
        top = self.candidates(self.base.rstrip(), spent)
        prefix = self.base.rstrip()
        if kinds:
            top = sorted((c for c in top if c[1] in kinds), key=lambda c: c[1] != "name")
        if self.partial:
            top = [c for c in top if c[0].lower().startswith(self.partial.lower())]
        found = {}
        queue = []
        order = 0
        cost = {}
        for rank, (text, kind, extra) in enumerate(top):
            if self.late():
                break
            joined = self.join(prefix, text)
            spent = [0]
            lines = self.witness(joined, kind, spent)
            cost[rank] = spent[0]
            if lines is not None:
                found[rank] = lines
                self.learn(joined, kind, lines)
            else:
                order += 1
                heapq.heappush(queue, (0 if joined in self.onward else STUCK, order, rank, 1, joined))
                if extra.get("what") in ("property", "worked-out property", "worked-out value"):
                    order += 1
                    heapq.heappush(queue, (1, order, rank, 2, joined + " of"))
                if extra.get("what") == "thing":
                    owned = [entry["name"] for entry in self.probe(joined, [0])[1] if entry["what"] == "property"]
                    for part in list(dict.fromkeys(owned))[:3]:
                        order += 1
                        heapq.heappush(queue, (1, order, rank, 2, joined + "'s " + part))
        while queue and not self.late():
            priority, _, rank, depth, node = heapq.heappop(queue)
            if rank in found or cost[rank] >= ROOT_COMPILES:
                continue
            kind = top[rank][1]
            spent = [0]
            lines = self.witness(node, kind, spent, False) if depth > 1 else None
            if lines is not None:
                found[rank] = lines
                self.learn(self.join(prefix, top[rank][0]), kind, lines)
            elif depth < MAX_DEPTH:
                children = self.candidates(node, spent)[:CHILDREN]
                named = self.probes[node][0].named
                if node in self.probes and depth > 0:
                    for text, _, _ in children[:EAGER]:
                        if self.late():
                            break
                        lines = self.accepts(self.join(node, text), spent)
                        if lines is not None:
                            found[rank] = lines
                            self.learn(self.join(prefix, top[rank][0]), kind, lines)
                            break
                for index, (text, _, _) in enumerate(children if lines is None else ()):
                    order += 1
                    ahead = priority + (0 if text.lower() in named else 1 + index // 2) + cost[rank] // 16
                    heapq.heappush(queue, (ahead, order, rank, depth + 1, self.join(node, text)))
            cost[rank] += spent[0]
        end = None if self.partial or not prefix else self.accepts(prefix, [0])
        return [(top[rank], found[rank]) for rank in sorted(found)], end, None


def complete(source, line, column=None, *, folder=None, name=None, read=None, seconds=20.0, compiles=COMPILES,
             kinds=None):
    """What may be written next at `line` and `column` (both from 1; no column means the end of the line).

    Every suggestion carries `lines`: what stands in place of the line in a program that
    compiles (`with_sentence` puts them there, blanking `skipped_lines`)."""
    search = _Search(source, line, column, folder, name, read, seconds, compiles)
    result = {"line": line, "prefix": search.indent + search.base + search.partial, "partial": search.partial,
              "context": search.where, "suggestions": [], "can_end": None, "skipped_lines": [],
              "complete": True, "error": None, "compiles": 0}
    if search.where in ("comment", "text"):
        return result
    found, end, error = search.run(kinds)
    for (text, kind, extra), lines in found:
        result["suggestions"].append({"text": text, "kind": kind, **extra, "lines": lines})
    if end is not None:
        result["can_end"] = end[0].strip()[-1]
        result["end_lines"] = end
    if error is not None:
        result["error"] = error.message
    result.update(skipped_lines=sorted(set(search.skipped)), complete=not search.cut, compiles=search.compiles)
    return result


def cli(path, where, seconds=20.0):
    found = re.fullmatch(r"(\d+)(?::(\d+))?", where)
    if not path or not found or int(found[1]) < 1 or found[2] == "0":
        print("--complete takes a file and LINE or LINE:COLUMN, both counted from 1.", file=sys.stderr)
        return 2
    path = Path(path)
    try:
        source = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as error:
        print(f"I cannot read {path}: {error}", file=sys.stderr)
        return 1
    result = complete(source, int(found[1]), int(found[2]) if found[2] else None,
                      folder=path.parent, name=str(path), seconds=seconds)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
