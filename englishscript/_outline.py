from dataclasses import asdict, dataclass
from pathlib import Path
import re

from .lexer import EnglishError


HEADING = re.compile(r'^(Chapter|Section) ([A-Za-z][\w -]*)\.$')
VERSION_HEADER = re.compile(r'^EnglishScript \d+\.\d+(?:\.\d+)?\.$')


@dataclass
class Paragraph:
    role: str
    name: str
    heading: str
    start_line: int
    end_line: int
    section: str | None


@dataclass
class Section:
    name: str
    heading: str
    start_line: int
    end_line: int


@dataclass
class Outline:
    source: str
    chapter: str
    sections: list[Section]
    paragraphs: list[Paragraph]

    def as_dict(self):
        return {
            'chapter': self.chapter,
            'sections': [asdict(section) for section in self.sections],
            'paragraphs': [asdict(paragraph) for paragraph in self.paragraphs],
        }


def _normalized(name):
    return ' '.join(name.replace('_', ' ').replace('-', ' ').split()).casefold()


def _visible(line, quoted):
    result = []
    escaped = False
    for char in line:
        if quoted:
            result.append(' ')
            if escaped:
                escaped = False
            elif char == '\\':
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '#':
            break
        elif char == '"':
            quoted = True
            result.append(' ')
        else:
            result.append(char)
    return ''.join(result), quoted


def _role(heading):
    if heading == 'When the program starts:':
        return 'startup', 'Program start'
    for prefix, role in [('Use ', 'import'), ('From ', 'import'), ('This chapter shares ', 'visibility'),
                         ('Whenever ', 'reaction'), ('For every ', 'check'), ('To work out ', 'calculation')]:
        if heading.startswith(prefix):
            return role, heading.rstrip('.:')
    match = re.match(r'^Example\s+(?:"([^"]+)"|(.+?)):$', heading)
    if match:
        return 'example', match.group(1) or match.group(2)
    match = re.match(r'^To\s+(.+?):$', heading)
    if match:
        return 'action', match.group(1)
    return 'definition', heading.rstrip('.:')


def read_outline(source, path=None):
    lines = source.splitlines(keepends=True)
    output = list(lines)
    chapter = None
    sections = []
    paragraphs = []
    names = set()
    current_section = None
    current = None
    quoted = False
    seen_content = False
    for number, line in enumerate(lines, 1):
        visible, quoted = _visible(line, quoted)
        stripped = visible.strip()
        if not stripped:
            if current is not None and line.strip() and not line.lstrip().startswith('#'):
                current.end_line = number
            continue
        match = HEADING.fullmatch(stripped)
        if match:
            if visible[:1].isspace():
                raise EnglishError(f'Heading must be at the top level on line {number}.')
            kind, name = match.groups()
            if kind == 'Chapter':
                if chapter is not None or seen_content:
                    raise EnglishError(f'Chapter heading must come first on line {number}.')
                if path is not None and _normalized(name) != _normalized(Path(path).stem):
                    raise EnglishError(f'Chapter {name} does not match the filename on line {number}.')
                chapter = name
            else:
                seen_content = True
                if _normalized(name) in names:
                    raise EnglishError(f'Duplicate section {name} on line {number}.')
                names.add(_normalized(name))
                if sections:
                    sections[-1].end_line = number - 1
                sections.append(Section(name, stripped, number, len(lines)))
                current_section = name
            current = None
            ending = '\r\n' if line.endswith('\r\n') else '\n' if line.endswith('\n') else '\r' if line.endswith('\r') else ''
            output[number - 1] = ending
            continue
        if stripped == 'Use structured English.':
            if seen_content and not (len(paragraphs) == 1 and paragraphs[0].heading.startswith('This chapter shares ')):
                raise EnglishError(f'Use structured English must come before content on line {number}.')
            current = None
            continue
        if not seen_content and VERSION_HEADER.match(stripped):
            current = None
            continue
        if not visible[:1].isspace():
            seen_content = True
            heading = line.strip()
            role, name = _role(heading)
            current = Paragraph(role, name, heading, number, number, current_section)
            paragraphs.append(current)
        elif current is not None:
            current.end_line = number
    if chapter is None:
        chapter = Path(path).stem.replace('_', ' ').replace('-', ' ').title() if path is not None else 'Untitled'
    return Outline(''.join(output), chapter, sections, paragraphs)


def _file(unit):
    return unit.file or unit.name or '<entry>'


def _stored_names(compiler, owners, keys):
    names = set()
    for key in keys:
        if key[0] == 'var' and key[1].slot not in compiler.globals.names:
            continue
        if key[0] == 'mark':
            key = ('field', *key[1:])
        if key[0] in ('field', 'var', 'file'):
            if key[0] == 'field' and key[3] in owners:
                name = f"{owners[key[3]]}'s {key[2]}"
            else:
                name = compiler._suggest_target(key)
            if name:
                names.add(re.sub(r'\x00\d+', '', name))
    return sorted(names)


def program_outline(compiler):
    owners = {('thing', entry.slot): entry[0] for _, entry in compiler.names.every()}
    calls = {}
    for caller, callee, _, _ in compiler.call_edges:
        calls.setdefault(id(caller), set()).add((_file(callee.unit), callee.verb))
    actions = {}
    for _, proc in compiler.procs.every():
        for shape in proc.shapes:
            if not shape.unit or shape.unit.kind == 'library':
                continue
            effects = getattr(shape, 'effects', None)
            details = {'name': shape.verb,
                       'calls': [{'file': path, 'name': name} for path, name in sorted(calls.get(id(shape), ()))]}
            if effects:
                details['reads'] = _stored_names(compiler, owners, (key for key, _ in effects.reads))
                details['changes'] = _stored_names(compiler, owners, (key for key, _, _ in effects.changes))
            actions.setdefault(shape.unit, []).append(details)
    files = []
    units = dict.fromkeys([compiler.main, *compiler.chapters.values()])
    for unit in units:
        item = unit.outline.as_dict() if unit.outline else {'chapter': unit.name}
        item.update(file=_file(unit), uses=sorted(_file(u) for u in unit.uses),
                    aliases={key: _file(u) for key, u in unit.aliases.items()},
                    shares=sorted(unit.shares) if unit.shares is not None else 'all',
                    actions=actions.get(unit, []))
        files.append(item)
    return {'entry': _file(compiler.main), 'files': files}
