"""Shared representation for taught semantic concepts (C11).

The examples in a concept are prompt material.  Its test cases are evaluation
material and must never be included in a judge prompt.  Keeping those two
collections separate here gives the compiler, listener cache, and evaluator a
single definition of the boundary.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import re
from typing import Iterable


_VERDICTS = frozenset(("yes", "no", "borderline"))


def _stable_hash(value: object) -> str:
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _texts(values: Iterable[str], field: str) -> tuple[str, ...]:
    result = tuple(values)
    if any(not isinstance(item, str) for item in result):
        raise TypeError(f"{field} must contain only text")
    return result


@dataclass(frozen=True)
class TeachingConcept:
    """A semantic concept, partitioned into prompt examples and held-out cases.

    `concept_hash` versions only what the judge is taught. `suite_hash` also
    versions the expected labels and inputs used by --eval. A test-set edit
    therefore changes evaluation identity without pretending the model's
    teaching context changed.
    """

    name: str
    subject_kind: str = "text"
    definition: str = ""
    examples: tuple[str, ...] = ()
    counterexamples: tuple[str, ...] = ()
    borderline: tuple[str, ...] = ()
    test_cases: tuple[tuple[str, str], ...] = ()
    unit: object = field(default=None, compare=False, repr=False)
    line: object = field(default=None, compare=False, repr=False)

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("a teaching concept needs a name")
        if not isinstance(self.subject_kind, str) or not self.subject_kind.strip():
            raise ValueError("a teaching concept needs a subject kind")
        if not isinstance(self.definition, str):
            raise TypeError("a teaching concept definition must be text")
        for field in ("examples", "counterexamples", "borderline"):
            object.__setattr__(self, field, _texts(getattr(self, field), field))
        cases = tuple(self.test_cases)
        for case in cases:
            if (not isinstance(case, (tuple, list)) or len(case) != 2
                    or not isinstance(case[0], str) or not isinstance(case[1], str)):
                raise TypeError('each held-out case must be a (text, "yes"|"no"|"borderline") pair')
            if case[1].casefold() not in _VERDICTS:
                raise ValueError(f"unknown held-out verdict {case[1]!r}")
        object.__setattr__(self, "test_cases", tuple((text, verdict.casefold()) for text, verdict in cases))

    @property
    def teaching_material(self) -> dict[str, object]:
        """Canonical data permitted in a judge's concept context."""
        return {
            "name": self.name,
            "subject_kind": self.subject_kind,
            "definition": self.definition,
            "examples": list(self.examples),
            "counterexamples": list(self.counterexamples),
            "borderline": list(self.borderline),
        }

    @property
    def concept_hash(self) -> str:
        return _stable_hash(self.teaching_material)

    @property
    def suite_hash(self) -> str:
        return _stable_hash({"concept_hash": self.concept_hash,
                             "test_cases": [[text, verdict] for text, verdict in self.test_cases]})

    def judge_question(self) -> str:
        """Render the teaching context, deliberately omitting all held-out data."""
        parts = [f'Is this {self.subject_kind} "{self.name}"?']
        if self.definition:
            parts.append(f"Meaning: {self.definition}")
        if self.examples:
            parts.append("Examples: " + "; ".join(f'"{item}"' for item in self.examples))
        if self.counterexamples:
            parts.append("Counterexamples: " + "; ".join(f'"{item}"' for item in self.counterexamples))
        if self.borderline:
            parts.append("Borderline examples: " + "; ".join(f'"{item}"' for item in self.borderline))
        parts.append(f"Concept fingerprint: sha256:{self.concept_hash}")
        return "\n".join(parts)

    @classmethod
    def from_mapping(cls, value: dict) -> "TeachingConcept":
        """Build from compiler/evaluator concept records with their usual aliases."""
        name = value.get("name", "")
        return cls(
            name=name,
            subject_kind=value.get("subject_kind", value.get("kind", "text")),
            definition=value.get("definition", ""),
            examples=tuple(value.get("examples", ()) or ()),
            counterexamples=tuple(value.get("counterexamples", ()) or ()),
            borderline=tuple(value.get("borderline", value.get("borderline_examples", ())) or ()),
            test_cases=tuple(value.get("test_cases", ()) or ()),
            unit=value.get("unit"),
            line=value.get("line"),
        )


class TeachingSyntaxError(ValueError):
    """A malformed C11 concept declaration, with its original source line."""

    def __init__(self, message: str, line: int):
        super().__init__(message)
        self.line = line
        self.source_line = None


_HEADER = re.compile(
    r"^(?:A|An)\s+(.+?)\s+is\s+(?:(?:a|an)\s+)?(.+?)\s+according\s+to\s+a\s+judge\s*:\s*$",
    re.IGNORECASE,
)
_TEST_CASE = re.compile(r'^"((?:[^"\\]|\\.)*)"\s+is\s+(yes|no|borderline)\s*$', re.IGNORECASE)
_CONSTRUCTED_CASE = re.compile(r"^(?:a|an)\s+(.+?)\s+is\s+(yes|no|borderline)\s*$", re.IGNORECASE)


def _quoted(text: str) -> str | None:
    text = text.strip()
    if text.endswith("."):
        text = text[:-1].rstrip()
    if len(text) < 2 or text[0] != '"' or text[-1] != '"':
        return None
    try:
        value = json.loads(text)
    except (ValueError, TypeError):
        return None
    return value if isinstance(value, str) else None


def _case(text: str) -> tuple[str, str] | None:
    candidate = text.strip()
    if candidate.endswith("."):
        candidate = candidate[:-1].rstrip()
    match = _TEST_CASE.match(candidate)
    if match:
        try:
            subject = json.loads('"' + match.group(1) + '"')
        except ValueError:
            return None
        return subject, match.group(2).casefold()
    match = _CONSTRUCTED_CASE.match(candidate)
    if not match:
        return None
    body, verdict = match.groups()
    pairs = re.findall(r'whose\s+([a-zA-Z0-9_ ]+?)\s+is\s+"((?:[^"\\]|\\.)*)"', body, re.IGNORECASE)
    if pairs:
        values = []
        for key, raw in pairs:
            try:
                value = json.loads('"' + raw + '"')
            except ValueError:
                return None
            values.append(f"{key.strip()}: {value}")
        body = "\n".join(values)
    return body.strip(), verdict.casefold()


def parse_teaching_concepts(source: str, *, line_numbers=None, source_lines=None) -> list[TeachingConcept]:
    """Read C11 declarations while retaining a strict held-out/prompt split.

    This parser deliberately owns just the C11 block grammar; ordinary
    EnglishScript parsing remains the compiler's responsibility. It supports
    multiple declarations and the section syntax specified for 1.22.
    """
    lines = source.splitlines()
    def source_line(index):
        if line_numbers is not None and 0 < index <= len(line_numbers):
            return line_numbers[index - 1]
        return index

    concepts = []
    seen = set()
    index = 0
    while index < len(lines):
        header = _HEADER.match(lines[index].strip())
        if not header:
            index += 1
            continue
        header_line = source_line(index + 1)
        subject_kind, concept_name = (part.strip() for part in header.groups())
        key = concept_name.casefold()
        if key in seen:
            raise TeachingSyntaxError(f'Concept "{concept_name}" is declared more than once.', header_line)
        seen.add(key)
        indent = len(lines[index]) - len(lines[index].lstrip(" "))
        definition = ""
        examples, counterexamples, borderline, test_cases = [], [], [], []
        section = None
        section_names = {
            "examples:": ("examples", examples),
            "counterexamples:": ("counterexamples", counterexamples),
            "borderline examples:": ("borderline", borderline),
            "test cases:": ("test_cases", test_cases),
        }
        section_values = {"examples": examples, "counterexamples": counterexamples,
                          "borderline": borderline, "test_cases": test_cases}
        index += 1
        while index < len(lines):
            line = lines[index]
            if not line.strip():
                index += 1
                continue
            current_indent = len(line) - len(line.lstrip(" "))
            if current_indent <= indent:
                break
            text = line.strip()
            low = text.casefold()
            if low.startswith("it means "):
                value = _quoted(text[len("it means "):])
                if value is None:
                    raise TeachingSyntaxError('A concept meaning needs one quoted text value.', source_line(index + 1))
                if definition:
                    raise TeachingSyntaxError("A concept may have only one meaning.", source_line(index + 1))
                definition = value
                section = None
            elif low in section_names:
                section, _ = section_names[low]
            elif section in {"examples", "counterexamples", "borderline"}:
                value = _quoted(text)
                if value is None:
                    raise TeachingSyntaxError(f'The {section} section needs quoted examples.', source_line(index + 1))
                section_values[section].append(value)
            elif section == "test_cases":
                value = _case(text)
                if value is None:
                    raise TeachingSyntaxError('A test case must end with "is yes", "is no", or "is borderline".', source_line(index + 1))
                test_cases.append(value)
            index += 1
        if not definition:
            raise TeachingSyntaxError(f'Concept "{concept_name}" needs an "It means" definition.', header_line)
        try:
            concepts.append(TeachingConcept(
                name=concept_name, subject_kind=subject_kind, definition=definition,
                examples=tuple(examples), counterexamples=tuple(counterexamples),
                borderline=tuple(borderline), test_cases=tuple(test_cases),
                line=(source_lines or {}).get(header_line),
            ))
        except (TypeError, ValueError) as error:
            raise TeachingSyntaxError(str(error), header_line) from None
    return concepts


def consume_teaching_blocks(lines, *, unit=None):
    """Return ``(ordinary_lines, concepts)`` for compiler program line trees.

    A C11 declaration is a top-level block. This hook removes only matching
    declaration blocks before the ordinary sentence compiler sees them.
    Keeping it separate from ``Compiler`` lets compile, lint, and evaluate use
    the same grammar and concept record.
    """
    kept = []
    source_blocks = []
    for line in lines:
        if not _HEADER.match(line.text.strip()):
            kept.append(line)
            continue
        block_lines = []
        block_numbers = []
        line_objects = {}
        stack = [line]
        while stack:
            current = stack.pop(0)
            raw = getattr(current, "raw", None)
            block_lines.append(raw if raw is not None else current.text)
            block_numbers.append(getattr(current, "number", len(block_numbers) + 1))
            line_objects[block_numbers[-1]] = current
            stack[0:0] = list(getattr(current, "children", ()))
        source_blocks.append(("\n".join(block_lines), block_numbers, line_objects))
    concepts = []
    for block, line_numbers, line_objects in source_blocks:
        try:
            parsed = parse_teaching_concepts(block, line_numbers=line_numbers, source_lines=line_objects)
        except TeachingSyntaxError as error:
            error.source_line = line_objects.get(error.line)
            raise
        concepts.extend(
            TeachingConcept(
                name=item.name,
                subject_kind=item.subject_kind,
                definition=item.definition,
                examples=item.examples,
                counterexamples=item.counterexamples,
                borderline=item.borderline,
                test_cases=item.test_cases,
                unit=unit,
                line=item.line,
            )
            for item in parsed
        )
    return kept, concepts


def concept_hash(definition: str, examples=(), counterexamples=(), borderline=()) -> str:
    """Compatibility helper for compiler/evaluator records without a name."""
    return _stable_hash({
        "definition": definition,
        "examples": list(examples),
        "counterexamples": list(counterexamples),
        "borderline": list(borderline),
    })

