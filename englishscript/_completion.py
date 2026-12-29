"""The words and slots that can come next in a sentence, each checked by compiling a whole sentence."""
import heapq
import json
import re
import time
from pathlib import Path

from . import lexer
from ._command_line import source_at
from ._diagnosis import revision
from ._trials import PROBE, STAND_IN, Checkpoint, Recompile, block_end, with_sentence
from .compiler import (
    BASE_TYPES, KEYWORDS, POSSESSIVES, PRONOUNS, ROLE_WORDS, SENTENCE_STARTS, VERB_LINKS, pluralize,
)

NEW_NAME = "gadget"
LITERALS = (("number", "7"), ("text", '"a"'), ("new name", NEW_NAME), ("money", "$1"), ("percent", "10%"))
BODIES = (('Say "".',), ("Let the gadget be 0.",), ("The answer is 0.",), ('The answer is "a".',), ("The answer is yes.",),
          ("The answer is $1.",), ("A size (number).",), ('If it is above 0:', '  Say "".'))
TEMPLATES = (
    "Say 7", "Let the gadget be 7", "Set the {variable} to 7", "Add 7 to the {variable}",
    "Subtract 7 from the {variable}", "If 7 is 7", "Otherwise if 7 is 7", "Otherwise", "For each {kind}",
    "While 7 is 7", "Repeat 7 times", "Stop", "Stop repeating", "Skip this round", "End the program",
    "For example, 7 is 7", "The answer is 7", "There is a new {kind}", "To gadget",
    "To work out the gadget (number)", "To work out the gadget (number) of a {kind}", "A gadget has a size (number)",
    "Now {thing} is {adjective}", "When {thing} changes", "Use the page library", "Multiply the {variable} by 7", "Divide the {variable} by 7",
    'Ask "a" and let the gadget (number) be the reply', "Remove {thing}", 'Fail because "a"', "Try",
    'Write 7 to the file "a"', 'Set the {variable} to "a"', "Expect 7 to be 7", "Expect that to fail",
    'Expect that to fail because "a"', 'Expect what is said to be "a"', 'Expect what is said to contain "a"',
    'Do as a step called "a"', "Wait for 7 seconds", "Try up to 7 times", "If that fails", "Meanwhile", "Suppose",
    "Whichever succeeds first", "If that fails, say 7", "Whenever {thing} becomes {adjective}, say 7",
    "Try up to 7 times, waiting 7 seconds between attempts",
)
TAILS = {
    "a": (" has a gadget (number)", " a gadget (number)", " gadget (number)", " (number)", "number)", ")",
          " is one of calm or wild", " one of calm or wild", " of calm or wild", " or wild",
          " is gadget when its {property} is 7", " gadget when its {property} is 7", " when its {property} is 7",
          " its {property} is 7", " {property} is 7", " {property} is never less than 7",
          "'s {property} is never less than 7"),
    "to": (" gadget", " {kind}", " (number)", "number)", ")", " gadget (number)", " out the gadget (number)"),
    "add": (" to {holder}'s {property}", " {holder}'s {property}"),
    "subtract": (" from {holder}'s {property}", " {holder}'s {property}"),
    "transfer": (" 7 from {holder}'s {property} to {holder}'s {property}", " to {holder}'s {property}",
                 " from {holder}'s {property} to {holder}'s {property}", " {holder}'s {property}"),
    "whenever": (" has been {adjective} for 7 seconds", " been {adjective} for 7 seconds", " {adjective} for 7 seconds",
                 " for 7 seconds", " 7 seconds", " seconds",
                 ", only the first time", " only the first time", " the first time", " first time", " time",
                 ", only the first time for each {kind}", " only the first time for each {kind}", " for each {kind}",
                 " each {kind}"),
}
DEFINING = ("a", "an", "to", "whenever")
TAILS["an"] = TAILS["a"]
ATTACHED = ("'s", ",", ")", ":")
MONEY_TEMPLATES = (
    "Set the {variable} to $1", "Add $1 to the {variable}", "Subtract $1 from the {variable}",
    "Subtract $1 from {holder}'s {property}", "Add $1 to {holder}'s {property}",
    "Set {thing}'s {property} to $1", "Add $1 to {thing}'s {property}", "If {thing}'s {property} is $1",
)
COMPARED = {"more", "less", "greater", "fewer", "bigger", "smaller", "higher", "lower", "older", "younger"}
EXTENSIONS = (" of 7", " of {thing}", "'s {property}", ' of "a"')
ENDINGS = (" of 7", ' of "a"', " of {thing}", " 7", ' "a"', " {thing}", " of {list}", "'s {property}", " is 7",
           " is {adjective}", " {adjective}", " {property}")
CHAINED = 6
CHAIN_DEPTH = 3
FINISH_STEPS = 4
VALUES = (NEW_NAME, "{list}", "{variable}", "{property}", "{adjective}", "{thing}", "{kind}", "7", '"a"', "seconds")
FOLLOWER = ("Either way:", '  Say "".')
OPENING =(lexer._BLOCK_OPENER_SINGLE | {first for first, _ in lexer._BLOCK_OPENER_PAIR}
           | {"there", "a", "an", "at", "when", "keep", "either", "consider", "on", "inside", "option", "do",
              "continuously", "look", "each", "adapt", "imagine"})
STARTS = (lexer._BODY_SENTENCE_SINGLE | OPENING | {first for first, _ in lexer._BODY_SENTENCE_PAIR}
          | {"a", "an", "the", "there", "to", "no", "use", "this", "keep", "when", "whenever"})
VOCABULARY = tuple(sorted(word for word in set(KEYWORDS) | set(BASE_TYPES) | set(POSSESSIVES) | set(PRONOUNS)
                          | set(ROLE_WORDS) | set(VERB_LINKS) if word.isalpha()))
MARKS = (",", "(", "+", "-", "*", "/", ")", ":")
MAX_DEPTH = 8
ROOT_TRIALS = 60
LATE_TRIALS = 24
CHILDREN = 24
EAGER = 6
SKIPS = 30
TRIALS = 4000
FORK_FROM = 0.03
_STRAIGHT = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})
_TEXT = re.compile(r'"(?:[^"]|"")*"')
_STEP = re.compile(r'\bcalled ("[^"{}]*")')
_NAMED_AS = re.compile(r"\b(called |^Let the |^Let a |^Let an )[^\W\d_][\w-]*(?: [A-Z][\w-]*)*")
_QUOTED = re.compile(r'"([A-Za-z]+)"')
_MISSING = re.compile(r"is missing something: ([a-z]+) ")
_CERTAIN = re.compile(r"doesn't refer to anything")
_PIECE = re.compile(r"\"(?:[^\"]|\"\")*\"|'s\b|[^\W\d_][\w-]*|[$€£]?\d[\d.,]*%?|\S")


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


class _Position:
    def __init__(self, source, line, column):
        self.source = source.replace("\r\n", "\n")
        rows = self.source.split("\n")
        self.line = line
        text = rows[line - 1] if line <= len(rows) else ""
        cursor = len(text) if column is None else max(0, column - 1)
        if cursor > len(text):
            text = text + " " * (cursor - len(text))
        head = text[:cursor]
        self.indent = " " * _indent(head)
        head = head[len(self.indent):]
        self.where = context(head)
        self.suffix = '}"' if self.where == "fill" else ""
        self.ended, self.row = "", text
        closed = head.rstrip()
        if self.where == "code" and closed.endswith((".", ":")) and not text[cursor:].split("#")[0].strip():
            self.ended = closed[-1]
            cursor -= len(head) - len(closed) + 1
            head = closed[:-1]
        found = None if self.ended else re.search(r"(?:^|(?<=[\s{(]))[^\W\d_][\w-]*$", head)
        self.base, self.partial = (head[:found.start()], head[found.start():]) if found else (head, "")
        self.original = rows[line - 1].strip() if line <= len(rows) else ""
        rest = re.match(r"[\w-]*", text[cursor:]).group() if self.partial else ""
        self.rest = rest
        start = cursor - len(self.partial) + 1
        self.replace = {"line": line, "start": start, "end": cursor + len(rest) + 1}
        self.others = [row for number, row in enumerate(rows, 1) if number != line]
        self.skipped = []
        self.settling = 0

    def written(self, text, kind, extra, lines):
        """A suggestion, with what to write and where, so that the line then begins as `lines[0]` does."""
        replace, insert = self.replace, text
        cursor = replace["start"] + len(self.partial)
        if kind == "attached":
            text, kind = text[len(self.partial):], "mark"
            replace, insert = {**replace, "start": cursor, "end": cursor}, text
        elif not self.partial and text in ATTACHED:
            replace = {**replace, "start": cursor - (len(self.base) - len(self.base.rstrip()))}
        elif not self.partial and self.base and not self.base.endswith((" ", "(", "{")):
            insert = " " + text
        return {"text": text, "kind": kind, **extra, "insert": insert, "replace": replace, "lines": lines}

    def settle(self, folder, name, read):
        """Leave blank the sentences that are mistaken or rest on the one being written.

        The sentence now on the line is kept only when too much rests on it. Return what stops the
        program compiling, if anything."""
        for cut in (False, True):
            if cut:
                self.source = "\n".join(self.source.split("\n")[:self.line])
            rows = self.source.split("\n")
            below = list(range(self.line + 1, block_end(rows, self.line - 1) + 1)) if self.line <= len(rows) else []
            stand_ins = [([self.indent + STAND_IN], below), ([""], below)]
            if self.indent:
                stand_ins.append(([self.indent + "Let the gadget be 0."], below))
            if self.original.endswith((".", ":")):
                stand_ins.append(([self.indent + self.original], []))
            for stand_in, left in stand_ins:
                self.skipped = list(left)
                trials = Recompile(self.source, self.line, folder, name, read)
                for _ in range(SKIPS):
                    trials.skipped = tuple(self.skipped)
                    began = time.process_time()
                    outcome = trials.trial(stand_in)
                    self.cost = time.process_time() - began
                    self.settling += 1
                    if outcome["ok"]:
                        return None
                    number = outcome["row"]
                    rows = self.source.split("\n")
                    if number is None or number == self.line or number in self.skipped or number > len(rows):
                        break
                    if number < self.line <= block_end(rows, number - 1):
                        break
                    self.skipped.extend(range(number, block_end(rows, number - 1) + 1))
        return outcome["message"]


class _Search:
    def __init__(self, position, seconds, budget, kinds, enough=None):
        self.at = position
        self.kinds = kinds
        self.enough = enough
        self.refusal = None
        self.deadline = time.monotonic() + seconds
        self.budget = budget
        self.cut = False
        self.oracle = None
        self.nodes = {}
        self.sentences = {}
        self.more = set()
        self.endings = {}
        self.heads = {}
        self.known = {}
        self.first_words, self.next_words = self.follow()

    def follow(self):
        firsts, after = {}, {}
        for row in self.at.others:
            pieces = [piece for piece in _PIECE.findall(row.split("#")[0]) if piece]
            if pieces:
                firsts[pieces[0].lower()] = pieces[0]
            for before, piece in zip(pieces, pieces[1:]):
                if piece.isalpha() or piece in MARKS or piece == "'s":
                    after.setdefault(before.lower(), {})[piece.lower()] = piece
        return firsts, after

    def late(self):
        if time.monotonic() > self.deadline or self.oracle.trials >= self.budget:
            self.cut = True
        return self.cut

    def put(self, text, end, body=()):
        indent = self.at.indent
        return [indent + text + self.at.suffix + end] + [indent + "  " + row for row in body]

    def reaches(self, outcome, prefix):
        return (outcome["ok"] or outcome["col"] is None or outcome["row"] != self.at.line
                or outcome["col"] >= len(self.at.indent) + len(prefix))

    @staticmethod
    def first_word(prefix):
        words = re.findall(r"[^\W\d_]+", prefix.lower())
        return words[0] if words else ""

    def opens(self, prefix):
        return not self.at.suffix and (self.first_word(prefix) in OPENING or self.at.original.endswith(":"))

    def bodies(self, prefix):
        found = list(BODIES[:1])
        rows = self.at.others
        first = self.first_word(prefix)
        for index, row in enumerate(rows):
            if len(found) > 2:
                break
            if self.first_word(row) == first and row.rstrip().endswith(":"):
                below = rows[index + 1:block_end(rows, index)]
                if below:
                    body = tuple(text[_indent(row) + 2:] for text in below if text.strip())
                    if body not in found:
                        found.append(body)
        return found + [body for body in BODIES[1:] if body not in found]

    def followed(self, lines, **options):
        """The trial of `lines`, adding the block or the closing words that the compiler says must follow them."""
        outcome = self.oracle.trial(lines, **options)
        if not outcome["ok"] and 'ends with ", if any"' in outcome["message"]:
            lines = [lines[0][:-1] + ", if any" + lines[0][-1]] + lines[1:]
            outcome = self.oracle.trial(lines, **options)
        if not outcome["ok"] and "straight after it" in outcome["message"]:
            lines = lines + [self.at.indent + row for row in FOLLOWER]
            outcome = self.oracle.trial(lines, **options)
        return outcome, lines

    def opening(self, prefix):
        """The opening words and their comma, after which the compiler reads a sentence of its own."""
        if prefix not in self.heads:
            ends = [found.end() for found in re.finditer(",", prefix)]
            self.heads[prefix] = next((prefix[:end] for end in reversed(ends)
                                       if self.accepts(prefix[:end] + ' say ""') is not None), "")
        return self.heads[prefix]

    def accepts(self, prefix):
        if prefix in self.sentences:
            return self.sentences[prefix]
        found = None
        opens = self.opens(prefix)
        outcome = None
        if not opens or "," in prefix or self.first_word(prefix) in ("there", "a", "an", "keep", "when", "use", "look"):
            outcome, lines = self.followed(self.put(prefix, "."))
            if outcome["ok"]:
                found = lines
            elif self.reaches(outcome, prefix):
                self.more.add(prefix)
        if found is None and not self.at.suffix and (opens or "colon" in outcome["message"]):
            for body in self.bodies(prefix):
                outcome, lines = self.followed(self.put(prefix, ":", body))
                if outcome["ok"]:
                    found = lines
                    break
                if self.reaches(outcome, prefix):
                    self.more.add(prefix)
                if outcome["row"] == self.at.line:
                    break
        self.sentences[prefix] = found
        missing = found is None and outcome is not None and _MISSING.search(outcome["message"])
        if missing:
            self.probe(prefix)["named"].add(missing[1])
        return found

    def probe(self, prefix):
        if prefix in self.nodes:
            return self.nodes[prefix]
        spaced = prefix + " " if prefix and not prefix.endswith(("(", "{")) else prefix
        ends = [".", ":"] if not self.at.suffix else ["."]
        if not (not prefix or self.opens(prefix)):
            ends = ["."]
        words, marks, named, names, reaches = {}, {}, set(), [], False
        clock = 0
        for end in ends:
            lines = self.put(spaced + PROBE, end, ('Say "".',) if end == ":" else ())
            outcome, _ = self.followed(lines, probe=True)
            message = outcome["message"]
            wrong_end = "ends with a colon" in message or "ends with a period" in message
            defining = self.first_word(prefix) in DEFINING and PROBE in message
            if not wrong_end and (defining or self.reaches(outcome, prefix)):
                reaches = True
            for table, heard in ((words, outcome["words"]), (marks, outcome["marks"])):
                for word, when in heard.items():
                    table[word] = clock + when
            clock += 1000
            if not wrong_end:
                named.update(word.lower() for word in _QUOTED.findall(message))
            names.extend(outcome["names"])
        self.known.update({(entry["name"], entry["what"]): entry for entry in names})
        named.discard(PROBE)
        named.difference_update(prefix.lower().split())
        written = prefix.lower().split()
        reaches = reaches or self.begins_a_name(prefix, names) or bool(written) and written[-1] in COMPARED
        self.nodes[prefix] = {"words": words, "marks": marks, "named": named, "names": names, "reaches": reaches}
        return self.nodes[prefix]

    @staticmethod
    def begins_a_name(prefix, names):
        """Do the last words begin a name of several words, or the whole of `prefix` a verb?"""
        written = prefix.lower().split()
        for entry in names:
            words = entry["name"].lower().split()
            if entry["what"] == "verb":
                if written and words[:len(written)] == written and len(words) >= len(written):
                    return True
            elif any(written[-k:] == words[:k] for k in range(1, len(words))):
                return True
        return False

    def phrases(self, prefix, names):
        written = [word.lower() for word in re.findall(r"[^\W\d_][\w-]*", prefix)]
        found = {}
        for entry in names:
            what = entry["what"]
            if what == "reaction":
                continue
            if what == "verb" and prefix:
                words = entry["name"].split()
                if [word.lower() for word in words[:len(written)]] == written and words[len(written):]:
                    rest = " ".join(words[len(written):])
                    found.setdefault(rest.lower(), (rest, what, None, entry))
                continue
            forms = [(entry["name"], what, entry["type"])]
            if what == "kind":
                forms.append((pluralize(entry["name"]), "plural of a kind", None))
            for text, sort, type_ in forms:
                words = text.split()
                if not words:
                    continue
                for k in range(len(words) - 1, 0, -1):
                    if written[-k:] == [word.lower() for word in words[:k]]:
                        found.setdefault(" ".join(words[k:]).lower(), (" ".join(words[k:]), sort, type_, entry))
                        break
                found.setdefault(text.lower(), (text, sort, type_, entry))
        found = sorted(found.values(),
                       key=lambda item: (item[3]["library"], not item[3]["scope"], -(item[3]["line"] or 0)))
        last = written[-1] if written else ""
        if prefix.endswith("'s") or last == "its":
            found.sort(key=lambda item: "property" not in item[1])
        elif last == "of":
            found.sort(key=lambda item: item[1] != "thing")
        elif last in ("is", "not"):
            found.sort(key=lambda item: item[1] not in ("adjective", "choice"))
        return found

    def of_name(self, prefix, item):
        text, sort, type_, _ = item
        if not prefix:
            text = text[:1].upper() + text[1:]
        return (text, "name", {"what": sort, **({"type": type_} if type_ else {})})

    def candidates(self, prefix):
        node = self.probe(prefix)
        phrases = self.phrases(prefix, node["names"])
        named = {item[0].lower(): item for item in phrases}
        written = prefix.lower().split()
        last = written[-1] if written else ""

        def of_word(word):
            if word in named:
                return self.of_name(prefix, named[word])
            return (word[:1].upper() + word[1:] if not prefix else word, "word", {})

        heard = sorted(node["words"], key=node["words"].get, reverse=True)
        expected = [word for word in heard if word in node["named"]] + [
            word for word in sorted(node["named"]) if word not in node["words"]]
        out = {found[0].lower(): found for found in map(of_word, expected)}
        others = [(")", "mark", {})] if prefix.count("(") > prefix.count(")") else []
        if last.endswith("'s") or last == "its":
            others.append(("name", "name", {"what": "property", "type": "text"}))
        if any(last in item[0].lower().split() for item in phrases):
            others.append(("'s", "mark", {}))
        usual = sorted(LITERALS, key=lambda item: item[0] != "money") if "$" in self.at.source else LITERALS
        literals = [(example, "slot", {"slot": slot}) for slot, example in usual] if prefix else []
        first = [self.of_name(prefix, item) for item in phrases[:5]]
        for index in range(5):
            others += first[index:index + 1] + literals[index:index + 1]
        follows = self.next_words.get(last, {}) if prefix else self.first_words
        seen = [(text if prefix else text[:1].upper() + text[1:], "mark" if not text[0].isalpha() else "word", {})
                for text in follows.values()]
        plain = [of_word(word) for word in heard if word != last and word not in node["named"]]
        for index in range(max(len(plain), len(seen))):
            others += seen[index:index + 1] + plain[index:index + 1]
        others += [self.of_name(prefix, item) for item in phrases[5:]]
        others += [(mark, "mark", {}) for mark in sorted(node["marks"], key=node["marks"].get, reverse=True)
                   if mark in MARKS and (mark != ")" or prefix.count("(") > prefix.count(")"))]
        for found in others:
            out.setdefault(found[0].lower(), found)
        return list(out.values())

    def roots(self, prefix):
        found = self.candidates(prefix)
        taken = {entry[0].lower() for entry in found}
        pool = sorted(STARTS) if not prefix else list(VOCABULARY) + [",", "'s", "("]
        found += [(word[:1].upper() + word[1:] if not prefix else word, "word" if word.isalpha() else "mark", {})
                  for word in pool if word not in taken]
        if prefix.endswith(",") and self.opening(prefix) == prefix:
            starts = [(word, "word", {}) for word in sorted(SENTENCE_STARTS)]
            found = starts + [entry for entry in found if entry[0].lower() not in SENTENCE_STARTS]
        if self.at.partial and not self.at.rest:
            opened = prefix.count("(") > prefix.count(")")
            found = [(self.at.partial + mark, "attached", {}) for mark in ATTACHED if mark != ")" or opened] + found
        if self.kinds:
            found = sorted((entry for entry in found if entry[1] in self.kinds), key=lambda entry: entry[1] != "name")
        partial = self.at.partial.lower()
        return [entry for entry in found if entry[0].lower().startswith(partial)]

    @staticmethod
    def join(prefix, text):
        if not prefix or text in (",", "'s", ")", ":") or prefix.endswith(("(", "{")):
            return prefix + text
        return prefix + " " + text

    def holders(self, names):
        """The things, and inside a block the roles, that have properties. A role may share its kind's name."""
        kinds = {entry["name"] for entry in names if entry["what"] == "kind"}
        sorts = ("role", "thing") if self.at.indent else ("thing",)
        return list(dict.fromkeys(entry["name"] for sort in sorts for entry in names
                                  if entry["what"] == sort and entry["type"] in kinds))

    def fill(self, pattern, names):
        wanted_type = "money" if "$" in pattern else "number"
        usual = sorted(names, key=lambda item: item[2] != wanted_type)


        def named(match):
            wanted = match.group(1)
            for text, sort, type_, _ in usual:
                if (sort == wanted or wanted == "plural" and sort == "plural of a kind"
                        or wanted == "list" and str(type_).startswith("list")):
                    return text
            raise LookupError(wanted)
        try:
            return re.sub(r"\{(variable|kind|thing|plural|list|property|adjective)\}", named, pattern)
        except LookupError:
            return None

    def tails(self, prefix, names):
        """The ready-made endings for the kind of sentence `prefix` begins, filled with names in view."""
        holders = self.holders(self.probe(prefix)["names"])[:1]
        kind = self.first_word(prefix[len(self.opening(prefix)):])
        properties = [item[0] for item in names if item[1] == "property"][:4]
        found = [tail for tail in TAILS.get(kind, ()) if holders or "{holder}" not in tail]
        found = [one for tail in found for one in
                 ([tail.replace("{property}", name) for name in properties] if "{property}" in tail else [tail])]
        found = [self.fill(tail.replace("{holder}", "".join(holders)), names) for tail in found]
        return [tail.lstrip() if prefix.endswith("(") else tail for tail in found if tail]

    def forms(self, prefix):
        """The next words of the definitions that begin `prefix`, each with a sentence that compiles."""
        found = {}
        if self.first_word(prefix) not in DEFINING:
            return found
        for tail in self.tails(prefix, self.phrases("x", self.probe(prefix)["names"])):
            piece = _PIECE.search(tail)[0]
            if not piece.lower().startswith(self.at.partial.lower()) or piece.lower() in found or self.late():
                continue
            lines = self.accepts(prefix + tail)
            if lines is not None:
                entry = ((piece, "slot", {"slot": "new name"}) if piece == NEW_NAME
                         else (piece, "word" if piece.isalpha() else "mark", {}))
                found[piece.lower()] = (entry, lines)
        return found

    def witness(self, prefix, kind, deep):
        lines = self.accepts(prefix)
        if lines is not None:
            return lines
        names = self.phrases("x", self.probe(prefix)["names"])
        low = prefix.lower()
        shape = _TEXT.sub('"a"', prefix)

        def follows(text):
            return text and text.lower().startswith(low) and not text[len(low):len(low) + 1].isalnum()

        written = [row.split("#")[0].strip() for row in self.at.others]
        written = [text[:-1] for text in written if text.endswith((".", ":"))]
        renamed = [_NAMED_AS.sub(lambda found: found[1] + NEW_NAME, text) for text in written]
        tried = [text for text in written if follows(text)][:2]
        tried += [text for text, old in zip(renamed, written) if text != old and follows(text)][:2]
        holders = self.holders(self.probe(prefix)["names"])[:1]
        money = "$" in self.at.source or "(money" in self.at.source
        templates = MONEY_TEMPLATES + TEMPLATES if money else TEMPLATES
        templates = [template for template in templates if holders or "{holder}" not in template]
        templates = [template.replace("{holder}", "".join(holders)) for template in templates]
        steps = dict.fromkeys(step for row in self.at.others for step in _STEP.findall(row))
        templates += [f"Undo {step}" for step in list(steps)[:2]]
        filled = [text for text in (self.fill(template, names) for template in templates) if text]
        head = self.opening(prefix)
        if head:
            filled = [self.join(head, text[:1].lower() + text[1:]) for text in filled]
        tried += [text for text in filled if follows(text)][:3]
        if shape != prefix:
            tried += [prefix + text[len(shape):] for text in filled
                      if text.startswith(shape) and not text[len(shape):len(shape) + 1].isalnum()][:2]
        learned = sorted(self.endings.get(kind, {}), key=self.endings.get(kind, {}).get, reverse=True)
        if prefix in self.more:
            tried += [prefix + ending for ending in learned[:3]]
            endings = ((" $1",) if money else ()) + ENDINGS[:5] if deep else ()
        else:
            endings = EXTENSIONS if kind == "name" else EXTENSIONS[:1]
        endings = (*endings, " " + NEW_NAME, " {adjective}")
        if prefix:
            tried += [prefix + text for text in (self.fill(ending, names) for ending in endings) if text]
        if low.split()[-1:] and low.split()[-1] in COMPARED:
            tried = [prefix + " than " + value for value in (("$1", "7") if money else ("7",))] + tried
        tried = [prefix + tail for tail in self.tails(prefix, names)] + tried
        for text in dict.fromkeys(tried):
            if self.late():
                break
            lines = self.accepts(text)
            if lines is not None:
                return lines
        return None

    def follow_up(self, prefix, kind):
        """A sentence that begins `prefix`, and the longer beginnings still worth trying.

        Where the compiler says which word it wants next, that word is tried first: if the compiler then
        refuses a word already written, nothing more is tried here."""
        wanted = sorted(self.probe(prefix)["named"])[:3]
        if not wanted:
            return self.witness(prefix, kind, True), [prefix]
        alive = []
        for word in wanted:
            child = self.join(prefix, word)
            lines = self.accepts(child)
            if lines is not None:
                return lines, []
            if self.probe(child)["reaches"]:
                alive.append(child)
        lines = self.accepts(prefix)
        if lines is not None or not alive and kind != "word":
            return lines, []
        if not alive:
            return self.witness(prefix, kind, False), []
        return self.witness(prefix, kind, False), alive + [prefix]

    def finish(self, prefix, steps=FINISH_STEPS):
        """A sentence that begins `prefix`, built by writing the word the compiler asks for next, or else a
        value or a word it looks for there, until it compiles."""
        node = self.probe(prefix)
        named = sorted(node["named"])[:2]
        names = self.phrases("x", list(self.known.values()))
        values = [self.fill(value, names) for value in VALUES]
        heard = sorted(node["words"], key=node["words"].get, reverse=True)[:CHAINED]
        onward = None
        links = sorted((word for word in node["words"] if word in VERB_LINKS), key=node["words"].get, reverse=True)
        for text in dict.fromkeys(named + [value for value in values if value] + links + heard):
            if self.late():
                return None
            longer = self.join(prefix, text)
            lines = self.accepts(longer)
            if lines is not None:
                return lines
            if onward is None and self.probe(longer)["reaches"]:
                onward = longer
        return self.finish(onward, steps - 1) if onward and steps > 1 else None

    def ahead(self, prefix, heard, alive, depth=1):
        """A sentence of a form the compiler looks several words ahead for, such as "a blank line": until enough
        of them are written it refuses the first, so follow the words it asks for only after `prefix`. Longer
        beginnings that the compiler reads, but that need more than a word, are put in `alive`."""
        node = self.probe(prefix)
        fresh = sorted((word for word in node["words"] if word not in heard), key=node["words"].get, reverse=True)
        for word in fresh[:CHAINED]:
            if self.late():
                break
            longer = self.join(prefix, word)
            lines = self.accepts(longer) or self.witness(longer, "word", False)
            if lines is None and self.probe(longer)["reaches"]:
                lines = self.finish(longer)
                alive.append(longer)
            if lines is None and depth < CHAIN_DEPTH:
                lines = self.ahead(longer, heard, alive, depth + 1)
            if lines is not None:
                return lines
        return None

    def first_answer(self, prefix, forms):
        """One next word found before the long search, by finishing the sentence, so that a slow program
        doesn't leave a plain beginning with nothing."""
        if not prefix or self.at.ended:
            return
        lines = self.witness(prefix, "word", False) or self.probe(prefix)["reaches"] and self.finish(prefix)
        if not lines:
            return
        rest = lines[0][len(self.at.indent) + len(prefix):-1].lstrip()
        piece = _PIECE.match(rest)
        if not rest or piece is None or not piece[0].lower().startswith(self.at.partial.lower()):
            return
        piece = piece[0]
        forms.setdefault(piece.lower(), ((piece, "word" if piece.isalpha() else "mark", {}), lines))

    def learn(self, prefix, kind, lines):
        whole = lines[0][len(self.at.indent):-1]
        if self.at.suffix:
            whole = whole[:-len(self.at.suffix)]
        ending = whole[len(prefix):]
        if whole.startswith(prefix) and ending:
            table = self.endings.setdefault(kind, {})
            table[ending] = table.get(ending, 0) + 1

    def refused(self, prefix):
        """The compiler's complaint about a word already written, or None if it read every one."""
        spaced = prefix + " " if not prefix.endswith(("(", "{")) else prefix
        ends = [".", ":"] if self.opens(prefix) else ["."]
        complaint = None
        for end in ends:
            outcome = self.oracle.trial(self.put(spaced + PROBE, end, ('Say "".',) if end == ":" else ()), probe=True)
            if "ends with a colon" in outcome["message"] or "ends with a period" in outcome["message"]:
                continue
            if self.reaches(outcome, prefix):
                return None
            complaint = outcome
        return complaint

    def misfit(self, prefix):
        """The complaint about what was written, where nothing was found that could follow it."""
        if self.opens(prefix):
            return None
        outcome = self.oracle.trial(self.put(prefix, "."))
        return None if outcome["ok"] or self.reaches(outcome, prefix) else outcome

    def __call__(self, oracle):
        self.oracle = oracle
        prefix = self.at.base.rstrip()
        roots = self.roots(prefix)
        found, spent, queue = {}, {}, []
        order = 0
        unread = []

        def push(priority, rank, depth, node):
            nonlocal order
            order += 1
            heapq.heappush(queue, (priority, order, rank, depth, node))

        def done(rank, node, lines):
            found[rank] = lines
            self.learn(node, roots[rank][1], lines)

        forms = self.forms(prefix) if prefix else {}
        self.first_answer(prefix, forms)
        for rank,(text, kind, extra) in enumerate(roots):
            if self.enough is not None and len(found) >= self.enough:
                break
            if self.late():
                break
            began = oracle.trials
            joined = self.join(prefix, text)
            what = extra.get("what")
            if self.probe(joined)["reaches"]:
                lines, onward = self.follow_up(joined, kind)
                if lines is not None:
                    done(rank, joined, lines)
                else:
                    for node in onward:
                        push(1 if node == joined else 0, rank, 1 if node == joined else 2, node)
            elif text == "7":
                lines = self.witness(joined, kind, False)
                if lines is not None:
                    done(rank, joined, lines)
            if rank not in found and (text == NEW_NAME or kind == "word" and text.lower() in self.probe(prefix)["words"]):
                unread.append((rank, joined))
            if rank not in found:
                if what in ("thing", "variable", "role", "kind"):
                    push(2, rank, 2, joined + "'s")
                if what in ("property", "worked-out property", "worked-out value", "plural of a kind", "kind"):
                    push(2, rank, 2, joined + " of")
            spent[rank] = oracle.trials - began

        def search_on():
            while queue and not self.late() and (self.enough is None or len(found) < self.enough):
                priority, _, rank, depth, node = heapq.heappop(queue)
                begins = {entry["name"].split()[0].lower() for entry in self.probe(prefix)["names"]
                          if entry["what"] == "verb"}
                verb = self.first_word(node) in begins
                cap = 2 * ROOT_TRIALS if verb else LATE_TRIALS if self.endings else ROOT_TRIALS
                if rank in found or spent.get(rank, 0) >= cap:
                    continue
                began = oracle.trials
                kind = roots[rank][1]
                lines = None
                if self.probe(node)["reaches"] or node.endswith(("'s", " of")):
                    if depth > 1:
                        lines = self.witness(node, kind, depth == 2)
                    if lines is None and depth < MAX_DEPTH:
                        self.accepts(node)
                        children = self.candidates(node)[:CHILDREN]
                        owners = [(name + "'s", "name", {}) for name in self.holders(self.probe(node)["names"])[:2]]
                        children = children[:EAGER] + owners + children[EAGER:]
                        if node not in self.more:
                            children = [child for child in children if child[0] in ("of", "'s")]
                        for text, _, _ in children[:EAGER + len(owners)]:
                            if self.late():
                                break
                            lines = self.accepts(self.join(node, text))
                            if lines is not None:
                                break
                        if lines is None:
                            named = self.probe(node)["named"]
                            for index, (text, _, _) in enumerate(children):
                                later = 0 if text.lower() in named else 1 + index // 3
                                push(priority + later + spent.get(rank, 0) // 8, rank, depth + 1,
                                     self.join(node, text))
                if lines is not None:
                    done(rank, self.join(prefix, roots[rank][0]), lines)
                spent[rank] = spent.get(rank, 0) + oracle.trials - began

        search_on()
        for further in (False, True):
            for rank, joined in sorted(unread, key=lambda item: self.probe(item[1])["reaches"]):
                if self.late() or (self.enough is not None and len(found) >= self.enough):
                    break
                if rank in found:
                    continue
                alive = []
                lines = (self.ahead(joined, self.probe(prefix)["words"], alive) if further
                         else self.finish(joined))
                if lines is not None:
                    done(rank, joined, lines)
                for node in alive:
                    push(0, rank, 2, node)
        search_on()
        whole = self.join(prefix, self.at.partial) if self.at.partial else prefix
        end = None if not whole else self.accepts(whole)
        if not found and not forms and end is None and whole:
            self.refusal = (None if self.cut else self.misfit(whole)) or self.refused(whole)
        results = [(roots[rank], found[rank]) for rank in sorted(found)]
        have = {entry[0].lower() for entry, _ in results}
        results += [form for piece, form in forms.items() if piece not in have]
        return results, end


def complete(source, line, column=None, *, folder=None, name=None, read=None, seconds=20.0, compiles=TRIALS,
             kinds=None, mode=None, enough=None):
    """What may be written next at `line` and `column` (both from 1; no column means the end of the line).

    `status` is "complete" (the words so far are a sentence the compiler accepts, though more may follow),
    "incomplete" (more words are needed, and `suggestions` has them), "invalid" (a pronoun already written has
    nothing to refer to, which no later word can change) or "unsupported" (it can't be told). A suggestion's word goes in place of
    `replace`. Its `lines` stand in place of the whole line in a program that compiles: `with_sentence`
    puts them there, leaving `skipped_lines` blank. Only that one sentence is checked."""
    at = _Position(source, line, column)
    result = {"format": "continuations", "version": 1, "revision": revision(source), "status": "unsupported",
              "explanation": "", "line": line,
              "prefix": at.indent + at.base + at.partial, "partial": at.partial, "replace": at.replace,
              "context": at.where, "expected": [], "suggestions": [], "can_end": None, "skipped_lines": [],
              "complete": True, "error": None, "compiles": 0, "mode": None}
    if at.where in ("comment", "text"):
        result["explanation"] = f"The cursor is inside {'a comment' if at.where == 'comment' else 'quoted text'}."
        return result
    search = _Search(at, seconds, compiles, kinds, enough)
    error = at.settle(folder, name, read)
    result["skipped_lines"] = sorted(set(at.skipped))
    result["compiles"] = at.settling
    if error is not None:
        result.update(error=error, explanation=f"The program around this line has a mistake: {error}")
        return result
    if mode is None:
        mode = "checkpoint" if at.cost >= FORK_FROM else "recompile"
    oracle = (Checkpoint if mode == "checkpoint" else Recompile)(
        at.source, line, folder, name, read, result["skipped_lines"])
    found, end = oracle.session(search)
    for (text, kind, extra), lines in found:
        result["suggestions"].append(at.written(text, kind, extra, lines))
    if any(entry["text"] == "more" for entry in result["suggestions"]):
        result["suggestions"] = [entry for entry in result["suggestions"] if entry["text"] != "greater"]
    result["expected"] = sorted({entry["slot"] for entry in result["suggestions"] if entry["kind"] == "slot"}
                                | {entry["kind"] for entry in result["suggestions"] if entry["kind"] != "slot"})
    if end is not None:
        result["can_end"] = end[0].strip()[-1]
        result["end_lines"] = end
    result.update(complete=not (search.cut or oracle.gave_up()), compiles=at.settling + oracle.trials, mode=oracle.mode)
    if at.ended and Recompile(source.replace("\r\n", "\n"), line, folder, name, read).trial([at.row])["ok"]:
        result.update(can_end=at.ended, end_lines=[at.row], skipped_lines=result["skipped_lines"])
    result["status"], result["explanation"] = _judge(result, search, at)
    return result


def _judge(result, search, at):
    left = f" Lines {', '.join(map(str, result['skipped_lines']))} were left out." if result["skipped_lines"] else ""
    if result["can_end"] and at.ended:
        mark = "period" if at.ended == "." else "colon"
        more = f" More could be added before its {mark}, as listed." if result["suggestions"] else ""
        return "complete", "This sentence is complete." + more
    if result["can_end"]:
        return "complete", "The sentence may end here. Only this sentence was checked." + left
    if result["suggestions"]:
        return "incomplete", "More words are needed. Only this sentence was checked." + left
    refusal = search.refusal
    said = "" if refusal is None else " ".join(part for part in (refusal["message"], refusal["hint"]) if part)
    if PROBE in said:
        said = ""
    elif said and refusal["col"] is not None and refusal["row"] == at.line:
        result["refused_at"] = refusal["col"] + 1
    if _CERTAIN.search(said):
        return "invalid", said
    heard = f" The compiler says: {said}" if said else ""
    if not result["complete"]:
        return "unsupported", "I ran out of time before finding a way to finish this sentence." + heard
    if said:
        return "unsupported", "I can't tell whether more words would make this a sentence." + heard
    return "unsupported", "I read every word so far, but I know no way to finish a sentence from here."


def check(source, line, column, text, **options):
    """Whether `text`, written at the cursor, leaves a sentence that can still be finished: the status,
    for a generator that proposes words. Costs no more than finding one way to finish."""
    rows = source.replace("\r\n", "\n").split("\n")
    while len(rows) < line:
        rows.append("")
    cursor = len(rows[line - 1]) if column is None else column - 1
    rows[line - 1] = rows[line - 1][:cursor].ljust(cursor) + text
    found = complete("\n".join(rows), line, None, enough=1, **options)
    return {key: found[key] for key in ("status", "explanation", "can_end")}


def describe(found):
    """The result of `complete` as a short list for a person."""
    rows = [found["status"] + ": " + found["explanation"]]
    if not found.get("complete", True) and found["suggestions"]:
        rows.append("This list may be short: I ran out of time before trying every word.")
    shown = [(entry["text"], entry.get("type") or entry.get("slot") or entry.get("what") or entry["kind"],
              entry["lines"][0].strip()) for entry in found["suggestions"]]
    width = max((len(text) for text, _, _ in shown), default=0)
    wide = max((len(sort) for _, sort, _ in shown), default=0)
    rows += [f"  {text:<{width}}  {sort:<{wide}}  {sentence}" for text, sort, sentence in shown]
    return "\n".join(rows)


def cli(path, where, seconds=60.0, as_json=True):
    found = source_at(path, where)
    if isinstance(found, int):
        return found
    source, (line, column) = found
    result = complete(source, line, column, folder=Path(path).parent, name=str(path), seconds=seconds)
    print(json.dumps(result, ensure_ascii=False, indent=2) if as_json else describe(result))
    return 0
