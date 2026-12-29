"""Opt-in structured English front end for the ordinary compiler."""

from pathlib import Path
import json
import re
from collections import Counter
from difflib import SequenceMatcher

from . import (
    _amount_forms, _effect_bounds,
    _expect_forms, _finish_with,
    _position_forms, _queue_forms, _return_checks,
)
from . import _retention
from .lexer import EnglishError, Line, _can_continue_onto, _has_unclosed_quote, _paren_depth, _strip_comment
from ._book_imports import FROM, import_groups, lower_import
from ._outline import read_outline

HEADER = "Use structured English."
VERSION_HEADER = re.compile(r"^EnglishScript\s+[0-9]+\.[0-9]+\.$", re.I)
GROUP = re.compile(r"^(An? (?:(?!called )[\w]+ )+?)(has|starts with|is a record with):$")
START = "When the program starts:"
OWN_SENTENCE = re.compile(r"(?i:there is|if|for|repeat|while|try|to|whenever|together|let|say|set|add|remove|print|show|"
                          r"expect|example|use) .*|(?i:an?) (?:[\w-]+ )+?(?:has|can be|is|starts with)\b.*")
SHORT_EXIT = re.compile(r'^( *)If ((?:"(?:\\.|[^"\\])*"|[^"])+?), (stop\.|answer (.+?)(?:\.|(?<="))|finish with:)$')


def is_structured(source):
    """Is the first sentence, after any notes, a version and what the file shares, the one that asks for structured
    English, or does the file have a sentence only its front end reads?"""
    lines = filter(None, (_strip_comment(line).strip() for line in source.splitlines()))
    first = next(lines, "")
    if VERSION_HEADER.fullmatch(first):
        first = next(lines, "")
    if first.startswith("This chapter shares "):
        while first and not first.endswith("."):
            first = next(lines, "")
        first = next(lines, "")
    return first.startswith(HEADER) or _needs_front_end(first, source)


def _needs_front_end(first, source):
    from . import _bitemporal
    if "the list of numbers at " in source or _bitemporal.dated(source):
        return True
    glossary = first == "Glossary."
    imports = any(FROM.fullmatch(_strip_comment(line).rstrip()) for line in source.splitlines()
                  if line.startswith("From "))
    if not (glossary or imports):
        return False
    verbs = _expect_forms.declared_verbs(source)
    return glossary and "glossary" not in verbs or imports and "from" not in verbs


def names_glossary_term(source, glossary):
    """Does the file write a kind or type the glossary describes, without describing it itself?"""
    plain = "\n".join(_strip_comment(re.sub(r'"(?:\\.|[^"\\])*"', '""', line)) for line in source.splitlines())
    for term in re.findall(r"(?m)^An? ([a-z][a-z ]*?) (?:is|has|can)\b", glossary):
        written = rf"\((?:(?:a |an )?(?:list|set) of )?{term}s?\??\)|\b[Aa]n? (?:new )?{term}\b"
        if re.search(written, plain) and not re.search(rf"(?m)^An? {term} (?:is|has|also has|can)\b", plain):
            return True
    return False


def logical(source):
    result = []
    current = ""
    indent, blank = 0, False
    for line in source.splitlines():
        line = _strip_comment(line).rstrip()
        if not line.strip():
            blank = True
            continue
        if current and not _goes_on(current, indent, line, blank):
            result.append(current)
            current = ""
        if not current:
            indent = len(line) - len(line.lstrip())
        blank = False
        current =(current + " " + line.strip()) if current else line.rstrip()
        if _logical_sentence_end(current):
            result.append(current)
            current = ""
    if current:
        result.append(current)
    return result


def _goes_on(current, indent, line, blank):
    """Does a sentence with no end yet go on at this line, or was its period left out? An open quote or
    bracket goes on anywhere; otherwise the next line is indented further, as in ordinary EnglishScript."""
    if _has_unclosed_quote(current) or _paren_depth(current) > 0:
        return True
    return _can_continue_onto(current, indent, line, blank, "\t" in line[:len(line) - len(line.lstrip())])


def _logical_sentence_end(line):
    line = line.rstrip()
    if line.endswith((".", ":", "?")):
        return True
    if not line.endswith('"'):
        return False
    backslashes = 0
    index = len(line) - 2
    while index >= 0 and line[index] == "\\":
        backslashes += 1
        index -= 1
    return backslashes % 2 == 0


def expand_exits(lines):
    body_indent = None
    for line in lines:
        indent = len(line) - len(line.lstrip(" "))
        if body_indent is not None and indent > body_indent:
            yield "  " + line
            continue
        body_indent = None
        match = SHORT_EXIT.fullmatch(line)
        if not match:
            yield line
            continue
        space, condition, exit_form, answer = match.groups()
        yield f"{space}If {condition}:"
        if answer is not None:
            yield f"{space}  The answer is {answer}."
        elif exit_form == "stop.":
            yield f"{space}  Stop."
        else:
            yield f"{space}  Finish with:"
            body_indent = indent


def unfold(source):
    lines = list(expand_exits(logical(source)))
    out = []
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if line == HEADER:
            continue
        group = GROUP.fullmatch(line)
        if not group:
            if line.strip() == START and line != START:
                raise EnglishError("When the program starts must be at the top level.")
            out.append(lower_import(line) if line.startswith(("Use ", "From ")) else line)
            continue
        owner, action = group[1].rstrip(), group[2]
        entries = []
        while i < len(lines) and lines[i].startswith(" "):
            entry = lines[i].strip()
            if OWN_SENTENCE.fullmatch(entry):
                raise _not_an_entry(line, entry)
            entries.append(entry[:1].lower() + entry[1:])
            i += 1
        if not entries and i < len(lines) and lines[i].startswith("\t"):
            out.append(line)
            continue
        if not entries:
            raise EnglishError(f"Expected fields below {line}")
        if action == "is a record with":
            fields = [s[:-1] for s in entries]
            out.append(f"{owner} {action} " + ", ".join(fields) + ".")
        else:
            for entry in entries:
                out.append(f"{owner} {action} {entry}")
                if action == "has":
                    action = "also has"
    return "\n".join(out) + "\n"


def _not_an_entry(heading, entry):
    owner, action = GROUP.fullmatch(heading).groups()
    kind = owner.strip()
    listed = {"has": f"what {kind[0].lower() + kind[1:]} has", "is a record with": "the fields of the record",
              "starts with": f"what {kind[0].lower() + kind[1:]} starts with"}[action]
    error = EnglishError(f"This is a sentence of its own, but it is indented with {listed}.",
                         hint="Start it at the left edge.", teach="indent", fix=entry)
    error.sentence, error.heading = entry, heading
    return error


def _locate_sentence(error, source, unit):
    sentence, heading = getattr(error, "sentence", None), getattr(error, "heading", None)
    if error.line is not None or not sentence:
        return
    for number, text in enumerate(source.splitlines(), 1):
        if heading is not None:
            heading = None if _strip_comment(text).rstrip() == heading else heading
        elif _strip_comment(text).strip() == sentence:
            error.line = Line(number, sentence, len(text) - len(text.lstrip()), unit=unit)
            return


def lower(source, declarations, history_names=None, chapter="",
          plain_verbs=frozenset(), everything=None):
    source = _retention.lower(source, declarations)
    from . import _bitemporal
    historical_properties, _ = _bitemporal._properties(source)
    source = _bitemporal.expand(source, declarations, chapter, everything)
    if history_names is not None:
        named = _bitemporal.ledgers(everything or declarations)
        history_names.extend(named[f'{kind} {name}']['list'] for kind, name, _, _ in historical_properties)
    return source


def lower_with_map(source, declarations, history_names=None, chapter="", plain_verbs=frozenset(), everything=None):
    from ._source_map import SourceMap
    lowered = lower(source, declarations, history_names, chapter, plain_verbs, everything)
    return _align_source_map(source, lowered, SourceMap.identity(source))


def _anchors(pairs):
    """The pairs that keep the order of both files."""
    kept = [(-1, -1)]
    for old_index, new_index in sorted(pairs, key=lambda pair: pair[1]):
        if old_index > kept[-1][0]:
            kept.append((old_index, new_index))
    return kept[1:]


def _same_lines(old_lines, new_lines):
    """Pairs of the same line in both: lines written once, and between them lines written equally often."""
    old_counts, new_counts = Counter(old_lines), Counter(new_lines)
    once = {line: index for index, line in enumerate(old_lines) if old_counts[line] == 1}
    pairs = [(once[line], index) for index, line in enumerate(new_lines) if new_counts[line] == 1 and line in once]
    boundaries = [(-1, -1), *_anchors(pairs), (len(old_lines), len(new_lines))]
    for (old_before, new_before), (old_after, new_after) in zip(boundaries, boundaries[1:]):
        places = {}
        for side, lines, start, end in ((0, old_lines, old_before + 1, old_after), (1, new_lines, new_before + 1, new_after)):
            for index in range(start, end):
                places.setdefault(lines[index], ([], []))[side].append(index)
        for line, (old_places, new_places) in places.items():
            if len(old_places) == len(new_places) and (old_counts[line] > 1 or new_counts[line] > 1):
                pairs.extend(zip(old_places, new_places))
    return pairs


def _only_rewording(old_lines, start, end, line):
    def opening(text):
        return len(text) - len(text.lstrip()), text.split()[:1]

    found = [index for index in range(start, end) if opening(old_lines[index]) == opening(line)]
    return found[0] if len(found) == 1 else None


def _align_source_map(original, lowered, origin_map):
    from ._source_map import SourceMap, SourceSpan

    old_lines = original.splitlines(keepends=True)
    new_lines = lowered.splitlines(keepends=True)
    old_offsets = []
    offset = 0
    for line in old_lines:
        old_offsets.append(offset)
        offset += len(line)
    new_offsets = []
    offset = 0
    for line in new_lines:
        new_offsets.append(offset)
        offset += len(line)
    positions = [None] * len(lowered)
    exact_matches = _same_lines(old_lines, new_lines)
    for old_index, new_index in exact_matches:
        length = len(new_lines[new_index])
        new_start = new_offsets[new_index]
        old_start = old_offsets[old_index]
        positions[new_start:new_start + length] = origin_map.positions[old_start:old_start + length]

    original_lines = origin_map.original.splitlines()

    def map_line(old_index, new_index):
        old, new = old_lines[old_index], new_lines[new_index]
        old_start, new_start = old_offsets[old_index], new_offsets[new_index]
        old_content, new_content = old.rstrip("\r\n"), new.rstrip("\r\n")
        first = origin_map.positions[old_start] if old else None
        line_anchor = None
        if first is not None and 0 < first.line <= len(original_lines):
            line_anchor = SourceSpan(first.line, 0, len(original_lines[first.line - 1]), True)
        if max(len(old_content), len(new_content)) > 4096:
            prefix = 0
            while prefix < min(len(old_content), len(new_content)) and old_content[prefix] == new_content[prefix]:
                prefix += 1
            suffix = 0
            while (suffix < len(old_content) - prefix and suffix < len(new_content) - prefix
                   and old_content[-suffix - 1] == new_content[-suffix - 1]):
                suffix += 1
            positions[new_start:new_start + prefix] = origin_map.positions[old_start:old_start + prefix]
            positions[new_start + len(new_content) - suffix:new_start + len(new_content)] = origin_map.positions[
                old_start + len(old_content) - suffix:old_start + len(old_content)
            ]
            positions[new_start + prefix:new_start + len(new_content) - suffix] = [line_anchor] * (
                len(new_content) - prefix - suffix
            )
        else:
            for operation, start, end, out_start, out_end in SequenceMatcher(
                a=old_content, b=new_content
            ).get_opcodes():
                target = new_start + out_start
                if operation == "equal":
                    positions[target:target + out_end - out_start] = origin_map.positions[
                        old_start + start:old_start + end
                    ]
                elif operation in {"replace", "insert"}:
                    positions[target:target + out_end - out_start] = [line_anchor] * (out_end - out_start)
        positions[new_start + len(new_content):new_start + len(new)] = origin_map.positions[
            old_start + len(old_content):old_start + len(old)
        ]

    boundaries = [(-1, -1), *_anchors(exact_matches), (len(old_lines), len(new_lines))]
    for (before_old, before_new), (after_old, after_new) in zip(boundaries, boundaries[1:]):
        old_start, old_end = before_old + 1, after_old
        new_start, new_end = before_new + 1, after_new
        if old_start >= old_end or new_start >= new_end or old_end - old_start + new_end - new_start > 128:
            continue
        for operation, a, b, c, d in SequenceMatcher(
            a=old_lines[old_start:old_end], b=new_lines[new_start:new_end]
        ).get_opcodes():
            source_start, source_end = old_start + a, old_start + b
            target_start, target_end = new_start + c, new_start + d
            if operation == "replace":
                source_count, target_count = source_end - source_start, target_end - target_start
                if source_count == 1:
                    for target_index in range(target_start, target_end):
                        map_line(source_start, target_index)
                elif source_count == target_count:
                    for source_index, target_index in zip(range(source_start, source_end), range(target_start, target_end)):
                        map_line(source_index, target_index)
                else:
                    for target_index in range(target_start, target_end):
                        likeness = SequenceMatcher(b=new_lines[target_index].strip())
                        best, nearest = 0.6, None
                        for source_index in range(source_start, source_end):
                            likeness.set_seq1(old_lines[source_index].strip())
                            if likeness.real_quick_ratio() > best and likeness.quick_ratio() > best \
                                    and likeness.ratio() > best:
                                best, nearest = likeness.ratio(), source_index
                        if nearest is None:
                            nearest = _only_rewording(old_lines, source_start, source_end, new_lines[target_index])
                        if nearest is not None:
                            map_line(nearest, target_index)
    return SourceMap(lowered, origin_map.original, positions)


def _rebase_source_map(source_map, original):
    from ._source_map import SourceMap, SourceSpan

    intermediate = source_map.original
    original_map = SourceMap.identity(original)
    original_lines = original.splitlines(keepends=True)
    bare, bare_positions, offset = "", [], 0
    for line in original_lines:
        text = _strip_comment(line).rstrip()
        bare += text + "\n"
        bare_positions += original_map.positions[offset:offset + len(text)]
        bare_positions.append(original_map.locate(offset + len(text), 0))
        offset += len(line)
    intermediate_positions = _align_source_map(
        bare, intermediate, SourceMap(bare, original, bare_positions)).positions
    starts = [0]
    for index, char in enumerate(intermediate):
        if char == "\n":
            starts.append(index + 1)

    def original_span(line, column, width, synthetic):
        if line <= 0 or line > len(starts):
            return None
        offset = starts[line - 1] + column
        selected = intermediate_positions[offset:offset + max(width, 1)]
        if not selected or selected[0] is None:
            return None
        first = selected[0]
        if synthetic or first.synthetic:
            return SourceSpan(first.line, 0, len(original_lines[first.line - 1].rstrip("\r\n")), True)
        if len(selected) == 1:
            return first if first.width == width else SourceSpan(first.line, first.column, width, synthetic)
        if any(origin is None or origin.synthetic for origin in selected):
            return None
        if not all(origin.line == first.line and origin.column == first.column + index
                   for index, origin in enumerate(selected)):
            return None
        return SourceSpan(first.line, first.column, width, synthetic)

    def rebase(mapped):
        positions = []
        for origin in mapped.positions:
            if origin is None:
                positions.append(None)
            else:
                positions.append(original_span(origin.line, origin.column, origin.width, origin.synthetic))
        return SourceMap(mapped.text, original, positions)

    return rebase(source_map)


class FrontEnd:
    def __init__(self, compiler):
        self.compiler = compiler
        self.units = {}
        self.outlines = {}
        self.dependencies = {}
        self.resources = {}
        self.cache = {}
        self.source_maps = {}
        self.forgettable_fields = set()
        self.expiring_fields = {}
        self.public_ledgers = set()
        self.dated = False
        self.plain_verbs = frozenset()

    def inherit(self, folder):
        config = folder / "englishscript.json"
        if not config.is_file():
            return
        data = json.loads(config.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or "inherit" not in data:
            return
        root = folder / data["inherit"]
        inherited = {name + ".english" for name in data["chapters"]}
        read = self.compiler.read

        def resolve(path):
            given = read(path) if read else None
            if given is not None or path.is_file() or path.parent.resolve() != folder.resolve():
                return given
            if path.name in inherited and (root / path.name).is_file():
                return (root / path.name).read_text(encoding="utf-8")
            return None

        self.compiler.read = resolve

    def load(self, name):
        from ._project_inputs import resource
        project = self.compiler.project
        if not project:
            raise EnglishError(f'Using "{name}" needs a project.english manifest.')
        if name not in self.resources:
            self.resources[name] = resource(project, name)
        return self.resources[name]

    def reads(self, source, path):
        """Is this a file for this front end: structured English, or one in need of the project's glossary?"""
        from . import _bitemporal
        if _bitemporal.dated(source):
            self.dated = True
        if is_structured(source) or self.dated and " historical " in source:
            return True
        project = self.compiler.project
        from ._project_inputs import is_same_file
        if not project or not project.glossary or path is not None and is_same_file(path, project.glossary):
            return False
        return names_glossary_term(source, self.compiler.chapter_text(project.glossary))

    def take(self, source, key):
        from ._project_inputs import with_glossary
        self.outlines[key] = read_outline(source, key)
        self.units[key] = with_glossary(unfold(self.outlines[key].source), key, self.compiler.project)

    def gather(self, source, folder, key):
        project = self.compiler.project
        self.take(source, key)
        self.dependencies[key] = []
        from ._chapter_pin import strip_pin_clause
        for line in self.units[key].splitlines():
            if not line.startswith("Use "):
                continue
            for library, book, chapter in import_groups(strip_pin_clause(line)):
                place = self.compiler.book_place(folder, book.lower().split(), library.lower().split())
                if isinstance(place, tuple):
                    continue
                path = self.compiler.chapter_file(place, chapter.lower().split(), book.lower().split())
                path = path.absolute()
                if project and project.glossary and not book and path.name == project.glossary.name:
                    path = project.glossary
                self.dependencies[key].append(path)
                if path in self.units:
                    continue
                try:
                    text = self.compiler.chapter_text(path)
                except OSError:
                    continue
                if self.reads(text, path):
                    self.gather(text, path.parent, path)
                else:
                    self.plain_verbs |= _expect_forms.declared_verbs(text)

    def prepare(self, source, unit):
        if not self.reads(source, Path(unit.path) if unit.path else None):
            return source
        folder = unit.folder
        if not self.units:
            self.inherit(folder)
        key = unit.path or unit.name
        path = Path(unit.path) if unit.path else None
        if key not in self.cache:
            try:
                if path not in self.units:
                    self.gather(source, folder, path)
                else:
                    self.take(source, path)
                unit.outline = self.outlines[path]
                declarations = "\n".join([self.units[p] for p in self.dependencies[path] if p in self.units] + [self.units[path]])
                self.forgettable_fields.update(_retention.forgettable_fields(declarations))
                self.expiring_fields.update(_retention.expiring_fields(declarations))
                if self.expiring_fields:
                    self.compiler.timed = True
                self.compiler.amounts.update(_amount_forms.declared(declarations))
                raw = self.units[path]
                if "the list of numbers at " in raw:
                    from ._project_inputs import expand_lists
                    raw = expand_lists(raw, self.load)
                from ._bitemporal import ledgers, public_ledgers
                everything = "\n".join(self.units.values())
                self.compiler.historical = tuple(ledgers(everything).values())
                history_names = []
                mapped = lower_with_map(
                    raw, declarations, history_names, f"{unit.name} " if unit.kind == "chapter" else "",
                    self.plain_verbs, everything,
                )
                self.compiler.history_bindings.extend((unit, name) for name in history_names)
                self.public_ledgers.update(public_ledgers(declarations))
                mapped = _rebase_source_map(mapped, source)
                result = mapped.text
            except (ValueError, TypeError) as error:
                raise EnglishError(f"Structured English in {unit.file or 'the program'}: {error}") from error
            except EnglishError as error:
                _locate_sentence(error, source, unit)
                raise
            self.cache[key] = result
            self.source_maps[key] = mapped
        unit.source_map = self.source_maps.get(key)
        return self.cache[key]
