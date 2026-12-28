"""Opt-in structured English front end for the ordinary compiler."""

from pathlib import Path
import json
import re
from collections import Counter
from difflib import SequenceMatcher
from dataclasses import replace

from . import (
    _amount_forms, _bounded_forms, _continuations, _derived_forms, _effect_bounds,
    _expect_forms, _finish_with, _full_choices, _giving_forms, _group_loops, _grouped_rows,
    _position_forms, _question_forms, _queue_forms, _range_rows, _return_checks,
    _secondary_index, _tally_forms, _total_tables,
)
from . import _retention
from .lexer import EnglishError, Line, _strip_comment
from ._writer_guard import WriterGuard
from ._book_imports import import_groups, lower_import
from ._outline import read_outline

HEADER = "Use structured English."
VERSION_HEADER = re.compile(r"^EnglishScript\s+[0-9]+\.[0-9]+\.$", re.I)
WRITER = re.compile(r"^Only ([\w ]+) may change an? ([\w ]+)'s ([\w ]+) after creation\.$", re.M)
GROUP = re.compile(r"^(An? (?:(?!called )[\w]+ )+?)(has|starts with|is a record with):$")
START = "When the program starts:"
SHORT_EXIT = re.compile(r'^( *)If ((?:"(?:\\.|[^"\\])*"|[^"])+?), (stop\.|answer (.+)\.|finish with:)$')


def is_structured(source):
    """Is the first sentence, after any notes, the one that asks for structured English?"""
    lines = (_strip_comment(line).strip() for line in source.splitlines())
    first = next(filter(None, lines), "")
    if first.startswith(HEADER):
        return True
    if VERSION_HEADER.fullmatch(first):
        return next(filter(None, lines), "").startswith(HEADER)
    return False


def logical(source):
    result = []
    current = ""
    for line in source.splitlines():
        line = _strip_comment(line)
        if not line.strip():
            continue
        current = (current + " " + line.strip()) if current else line.rstrip()
        if _logical_sentence_end(current):
            result.append(current)
            current = ""
    if current:
        result.append(current)
    return result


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
            entries.append(entry[:1].lower() + entry[1:])
            i += 1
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


def examples(source):
    clean = []
    cases = {}
    title = None
    for line in source.splitlines():
        match = re.fullmatch(r'Example "([^"]+)":', line)
        if match:
            title = match[1]
            if title in cases:
                raise EnglishError(f'Duplicate example "{title}".')
            cases[title] = []
        elif title and line.startswith("  "):
            cases[title].append(line[2:])
        else:
            title = None
            clean.append(line)
    return "\n".join(clean) + "\n", cases


def refinements(source):
    rules = (
        (re.compile(r"(?m)^(An? [\w ]+ is a whole number) from (-?\d+) through (\d+)\.$"),
         r"\1 between \2 and \3."),
        (re.compile(r"(?m)^(An? [\w ]+ is a whole number) of at least (\d+)\.$"),
         r"\1 that is at least \2."),
    )
    pieces = []
    start = 0
    quoted = False
    escaped = False
    for index, char in enumerate(source):
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
                pieces.append(source[start:index + 1])
                start = index + 1
        elif char == '"':
            code = source[start:index]
            for pattern, replacement in rules:
                code = pattern.sub(replacement, code)
            pieces.append(code)
            start = index
            quoted = True
    tail = source[start:]
    if not quoted:
        for pattern, replacement in rules:
            tail = pattern.sub(replacement, tail)
    pieces.append(tail)
    return "".join(pieces)


def _locate_sentence(error, source, unit):
    sentence = getattr(error, "sentence", None)
    if error.line is not None or not sentence:
        return
    for number, text in enumerate(source.splitlines(), 1):
        if text.strip() == sentence:
            error.line = Line(number, sentence, len(text) - len(text.lstrip()), unit=unit)
            return


def lower(source, declarations, bounds=None, history_names=None, group_witnesses=None, group_namespace="", chapter="",
          plain_verbs=frozenset()):
    source = WRITER.sub("", source)
    source = _retention.lower(source, declarations)
    from ._relationships import expand as expand_relationships
    source = expand_relationships(source, declarations)
    from . import _bitemporal
    historical_properties, _ = _bitemporal._properties(source)
    source = _bitemporal.expand(source, declarations, chapter)
    if history_names is not None:
        history_names.extend(_bitemporal._record(item)['list'] for item in historical_properties)
    has_event = re.search(r"(?mi)^An? [\w ]+ event is called [\w ]+ with ", declarations)
    has_history_form = re.search(
        r"(?mi)^\s*(?:Record an? .+ with |The .+ history is complete\."
        r"|If .+ ever occurred with |Say whether .+ ever occurred with "
        r"|Say how many .+ occurrences match |Say when .+ last occurred with "
        r"|Let the last .+ date with .+ be )",
        source,
    )
    if has_event and has_history_form:
        from ._history import expand as expand_history
        source = expand_history(source, declarations, history_names)
    source = _grouped_rows.lower(source)
    source = _secondary_index.lower(source, declarations)
    source = _total_tables.lower(source)
    source = _range_rows.lower(source)
    source = _question_forms.lower(source, declarations)
    source = _effect_bounds.lower(source, declarations)
    source = _full_choices.lower(source, declarations)
    verbs = _expect_forms.declared_verbs(declarations + "\n" + source) | plain_verbs
    source = _finish_with.lower(source)
    source = _return_checks.lower(source)
    source = _giving_forms.lower(source)
    source = _expect_forms.lower(source, verbs)
    if "Pause and save the rest in " in source:
        source = _continuations.lower(source, declarations)
    source = _position_forms.lower(source, declarations)
    source = _group_loops.lower(source, declarations, group_witnesses, group_namespace)
    source = _bounded_forms.lower(source, bounds)
    if "tally of " in source or "the count of " in source.lower():
        source = _tally_forms.lower(source)
    queues = _queue_forms.declares_queues(declarations)
    source = _queue_forms.lower(source, frozenset() if queues else verbs, not queues and "back (" in declarations)
    source = _derived_forms.lower(source, declarations)
    source = _amount_forms.lower(source, declarations)
    return examples(refinements(source))


def lower_with_map(source, declarations, bounds=None, history_names=None, group_witnesses=None, group_namespace="",
                   chapter="", plain_verbs=frozenset()):
    from ._source_map import SourceMap

    lowered, cases = lower(source, declarations, bounds, history_names, group_witnesses, group_namespace, chapter,
                           plain_verbs)
    original_map = SourceMap.identity(source)
    source_map = _align_source_map(source, lowered, original_map)

    original_cases = {}
    active = None
    for line_number, line in enumerate(source.splitlines(), 1):
        match = re.fullmatch(r'Example "([^"]+)":', line)
        if match:
            active = match[1]
            original_cases[active] = []
        elif active and line.startswith("  "):
            original_cases[active].append((line[2:], line_number, 2))
        else:
            active = None

    source_map.case_maps = {}
    for title, output_lines in cases.items():
        inputs = original_cases.get(title, [])
        old_text = "\n".join(text for text, _, _ in inputs)
        new_text = "\n".join(output_lines)
        old_positions = []
        from ._source_map import SourceSpan
        for index, (text, line_number, column_offset) in enumerate(inputs):
            old_positions.extend(SourceSpan(line_number, column_offset + column, 1) for column in range(len(text)))
            if index + 1 < len(inputs):
                old_positions.append(SourceSpan(line_number, column_offset + len(text), 1))
        old_case_map = SourceMap(old_text, source, old_positions)
        case_map = _align_source_map(old_text, new_text, old_case_map)
        mapped_text = new_text + ("\n" if output_lines else "")
        if output_lines:
            case_map = SourceMap(
                mapped_text, source,
                case_map.positions + (case_map.locate(len(new_text), 0),),
            )
        source_map.case_maps[title] = case_map

    if group_witnesses is not None:
        final_lines = lowered.splitlines(keepends=True)
        final_offsets = []
        offset = 0
        for line in final_lines:
            final_offsets.append(offset)
            offset += len(line)
        remapped = []
        for witness in group_witnesses:
            source_header = witness.source_loop_header
            group_header = witness.group_loop_header
            source_line = next(
                (i + 1 for i, line in enumerate(final_lines) if line.rstrip("\r\n") == source_header),
                witness.source_loop_line,
            )
            group_line = next(
                (i + 1 for i, line in enumerate(final_lines) if line.rstrip("\r\n") == group_header),
                witness.group_loop_line,
            )
            group_index = max(0, min(group_line - 1, len(final_offsets) - 1))
            group_span = source_map.locate(final_offsets[group_index], len(group_header)) if final_offsets else None
            source_index = max(0, min(source_line - 1, len(final_offsets) - 1))
            source_span = source_map.locate(final_offsets[source_index], len(source_header)) if final_offsets else None
            author_line = (group_span or source_span).line if (group_span or source_span) else witness.source_line
            author_text = source_map.line_text(author_line) or witness.source_text
            remapped.append(replace(
                witness,
                source_line=author_line,
                source_text=author_text,
                source_loop_line=source_line,
                group_loop_line=group_line,
            ))
        group_witnesses[:] = remapped

    return source_map, cases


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
    return SourceMap(lowered, origin_map.original, positions)


def _rebase_source_map(source_map, original):
    from ._source_map import SourceMap, SourceSpan

    intermediate = source_map.original
    original_map = SourceMap.identity(original)
    original_lines = original.splitlines(keepends=True)
    intermediate_lines = intermediate.splitlines(keepends=True)
    original_offsets = []
    offset = 0
    for line in original_lines:
        original_offsets.append(offset)
        offset += len(line)
    intermediate_offsets = []
    offset = 0
    for line in intermediate_lines:
        intermediate_offsets.append(offset)
        offset += len(line)
    intermediate_positions = [None] * len(intermediate)
    bare_lines = [_strip_comment(line).rstrip() + "\n" for line in original_lines]
    for original_index, index in _same_lines(bare_lines, intermediate_lines):
        start, end = intermediate_offsets[index], intermediate_offsets[index] + len(intermediate_lines[index])
        old_start = original_offsets[original_index]
        intermediate_positions[start:end] = original_map.positions[old_start:old_start + end - start]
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

    rebased = rebase(source_map)
    rebased.case_maps = {title: rebase(mapped) for title, mapped in source_map.case_maps.items()}
    return rebased


def _remap_group_witnesses(source_map, witnesses, raw_source=None):
    from dataclasses import replace

    lines = source_map.text.splitlines(keepends=True)
    original_lines = source_map.original.splitlines()
    raw_lines = (raw_source or "").splitlines()
    source_line_map = {}
    if raw_lines:
        for operation, start, end, out_start, out_end in SequenceMatcher(
            a=raw_lines, b=original_lines
        ).get_opcodes():
            if operation == "equal":
                source_line_map.update(
                    (start + i + 1, out_start + i + 1) for i in range(end - start)
                )
            elif operation == "replace" and end - start == out_end - out_start:
                source_line_map.update(
                    (start + i + 1, out_start + i + 1) for i in range(end - start)
                )
    offsets = []
    offset = 0
    for line in lines:
        offsets.append(offset)
        offset += len(line)
    remapped = []
    for witness in witnesses:
        found = {}
        for field in ("source_loop", "group_loop"):
            header = getattr(witness, field + "_header")
            number = next(
                (i + 1 for i, line in enumerate(lines) if line.rstrip("\r\n") == header),
                getattr(witness, field + "_line"),
            )
            if 0 < number <= len(offsets):
                span = source_map.locate(offsets[number - 1], len(header))
                if span is not None:
                    found[field + "_line"] = number
                    found["source_line"] = span.line
        if "source_line" in found:
            found["source_text"] = source_map.line_text(found["source_line"]) or witness.source_text
        else:
            candidates = [
                number for number, text in enumerate(original_lines, 1)
                if text.strip() == witness.source_text.strip()
            ]
            mapped_line = source_line_map.get(witness.source_line)
            if mapped_line in candidates:
                found["source_line"] = mapped_line
            elif len(candidates) == 1:
                found["source_line"] = candidates[0]
            if "source_line" in found:
                found["source_text"] = source_map.line_text(found["source_line"]) or witness.source_text
        remapped.append(replace(witness, **found))
    witnesses[:] = remapped


class FrontEnd:
    def __init__(self, compiler):
        self.compiler = compiler
        self.units = {}
        self.outlines = {}
        self.dependencies = {}
        self.resources = {}
        self.cases = {}
        self.scenarios = {}
        self.cache = {}
        self.source_maps = {}
        self.amounts = {}
        self.writer_guard = WriterGuard()
        self.bounds = {}
        self.forgettable_fields = set()
        self.expiring_fields = {}
        self.history_bindings = []
        self.public_ledgers = set()
        self.group_loop_specs = []
        self.compiler.group_loop_specs = ()
        self.group_unit_names = {}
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
                if is_structured(text):
                    self.gather(text, path.parent, path)
                else:
                    self.plain_verbs |= _expect_forms.declared_verbs(text)

    def inverse_phrases(self, unit, target, links, subject_kind, subject_text):
        from ._relationships import named_inverse_phrases
        path = Path(unit.path) if unit.path else None
        if path not in self.units:
            return ()
        paths = [*self.dependencies[path], path]
        declarations = "\n".join(self.units[p] for p in paths if p in self.units)
        return named_inverse_phrases(declarations, target, links, subject_kind, subject_text)

    def prepare(self, source, unit):
        if not is_structured(source):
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
                self.amounts.update((code, name) for name, code in _amount_forms.codes(declarations).items())
                for verb, kind, field in WRITER.findall(self.units[path]):
                    self.writer_guard.add(kind, field, verb, unit)
                raw = self.units[path]
                if "  Read from " in raw:
                    from ._resource_tables import expand_tables
                    raw = expand_tables(raw, self.load, declarations)
                if "the list of numbers at " in raw:
                    from ._project_inputs import expand_lists
                    raw = expand_lists(raw, self.load)
                from ._bitemporal import public_ledgers
                history_names = []
                group_specs = []
                unit_key = id(unit)
                if unit_key not in self.group_unit_names:
                    self.group_unit_names[unit_key] = f"unit{len(self.group_unit_names) + 1}"
                mapped, cases = lower_with_map(
                    raw, declarations, self.bounds, history_names, group_specs,
                    self.group_unit_names[unit_key],
                    f"{unit.name} " if unit.kind == "chapter" else "",
                    self.plain_verbs,
                )
                self.history_bindings.extend((unit, name) for name in history_names)
                self.public_ledgers.update(public_ledgers(declarations))
                mapped = _rebase_source_map(mapped, source)
                _remap_group_witnesses(mapped, group_specs, raw)
                self.group_loop_specs.extend(replace(spec, unit=unit) for spec in group_specs)
                self.compiler.group_loop_specs = tuple(self.group_loop_specs)
                result = mapped.text
            except (ValueError, TypeError) as error:
                raise EnglishError(f"Structured English in {unit.file or 'the program'}: {error}") from error
            except EnglishError as error:
                _locate_sentence(error, source, unit)
                raise
            self.cache[key] = result
            self.source_maps[key] = mapped
            self.cases[key] = cases
        unit.source_map = self.source_maps.get(key)
        return self.cache[key]
