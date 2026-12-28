"""Lower proposed queue forms to EnglishScript list operations."""

from __future__ import annotations

import re

from ._expect_forms import map_code
from ._naming import with_as


def _types(code):
    code = re.sub(r"\bempty queue of\b", "empty list of", code, flags=re.I)
    return re.sub(r"(?<!\bthe )\bqueue of\b", "list of", code, flags=re.I)


def declares_queues(source):
    return map_code(source, _types) != source


_PART = r'(?:"[^"]*"|[^"])+?'


def lower(source: str, verbs=frozenset(), keep_back=False) -> str:
    """Translate queue types and FIFO operations, preserving logical lines."""
    out = []
    for line in source.splitlines(keepends=True):
        ending = "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""
        body = line[:-len(ending)] if ending else line
        body = map_code(body, _types)
        append = None if keep_back else re.fullmatch(
            rf'(\s*)Add ({_PART}) to the back of ({_PART})(\.)?', body, re.I)
        if append:
            body = f"{append.group(1)}Add {append.group(2)} to {append.group(3)}{append.group(4) or ''}"
        take = None if "take" in verbs else re.fullmatch(
            rf'(\s*)Take the first of ({_PART}) as ({_PART})(\.)?', with_as(body), re.I)
        if take:
            indent, queue, item, period = take.groups()
            body = (f'{indent}If the number of items in {queue} is 0:\n'
                    f'{indent}  Fail because "Cannot take from an empty queue.".\n'
                    f'{indent}Let {item} be item 1 of {queue} or else fail because "Cannot take from an empty queue."{period or ""}\n'
                    f'{indent}Remove the first item from {queue}.')
        out.append(body + ending)
    return "".join(out)
