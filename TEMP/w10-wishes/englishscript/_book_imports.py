import re


WORD = r"(?!(?i:and|as|from)\b)[A-Za-z]+"
NAME = rf"{WORD}(?: {WORD})*"
NAMES = rf"{NAME}(?:, {NAME})*(?:,? and {NAME})?"
SOURCE = rf"(?:the (?P<external_book>{NAME}) book of the (?P<library>{NAME}) library|(?P<book>{NAME}))"
FROM = re.compile(rf"From {SOURCE}, use (?P<chapters>{NAMES})(?: as (?P<alias>{NAME}))?\.\Z", re.I)
USE_FROM = re.compile(rf"Use (?P<chapters>{NAMES}) from (?P<book>{NAME})(?: as (?P<alias>{NAME}))?\.\Z", re.I)
USE = re.compile(rf"Use (?P<chapters>{NAMES})(?: as (?P<alias>{NAME}))?\.\Z")
CANONICAL = re.compile(
    rf"Use the (?P<chapters>{NAMES}) (?P<kind>chapter|chapters)"
    rf"(?: of the (?P<book>{NAME}) book(?: of the (?P<library>{NAME}) library)?)?"
    rf"(?: as (?P<alias>{NAME}))?\.\Z", re.I
)


def _names(text):
    return re.split(r",? and |, ", text, flags=re.I)


def lower_import(line):
    match = FROM.fullmatch(line) or USE_FROM.fullmatch(line)
    if match is None:
        match = USE.fullmatch(line)
        if match is None:
            return line
        names = _names(match['chapters'])
        if (any(not name[0].isupper() for name in names)
                or re.search(r"\b(?:chapter|chapters|library|libraries|from|as)\b", match['chapters'], re.I)):
            return line
    parts = match.groupdict()
    chapters = parts['chapters']
    names = _names(chapters)
    alias = parts.get('alias')
    if alias and len(names) != 1:
        return line
    book = parts.get('external_book') or parts.get('book')
    library = parts.get('library')
    kind = 'chapter' if len(names) == 1 else 'chapters'
    result = f"Use the {chapters} {kind}"
    if book:
        result += f" of the {book} book"
    if library:
        result += f" of the {library} library"
    if alias:
        result += f" as {alias}"
    return result + '.'


def import_groups(line):
    match = CANONICAL.fullmatch(line)
    if not match:
        return []
    names = _names(match['chapters'])
    if ((match['kind'].lower() == 'chapter') != (len(names) == 1)
            or (match['alias'] and len(names) != 1)):
        return []
    return [(match['library'] or '', match['book'] or '', name) for name in names]
