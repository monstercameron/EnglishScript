"""Lower proposed queue forms to EnglishScript list operations."""

from __future__ import annotations

import re


def lower(source: str) -> str:
    """Translate queue types and FIFO operations, preserving logical lines."""
    out = []
    for line in source.splitlines(keepends=True):
        ending = "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""
        body = line[:-len(ending)] if ending else line
        spans = re.split(r'("(?:[^"\\]|\\.)*")', body)
        for i in range(0, len(spans), 2):
            spans[i] = re.sub(r"\bempty queue of\b", "empty list of", spans[i], flags=re.I)
            spans[i] = re.sub(r"\bqueue of\b", "list of", spans[i], flags=re.I)
        body = "".join(spans)
        append = re.fullmatch(r'(\s*)Add (.+?) to the back of (.+?)(\.)?', body, re.I)
        if append:
            body = f"{append.group(1)}Add {append.group(2)} to {append.group(3)}{append.group(4) or ''}"
        take = re.fullmatch(r'(\s*)Take the first of (.+?) as (.+?)(\.)?', body, re.I)
        if take:
            indent, queue, item, period = take.groups()
            body = (f'{indent}If the number of items in {queue} is 0:\n'
                    f'{indent}  Fail because "Cannot take from an empty queue.".\n'
                    f'{indent}Let {item} be item 1 of {queue} or else fail because "Cannot take from an empty queue."{period or ""}\n'
                    f'{indent}Remove the first item from {queue}.')
        starts = re.fullmatch(r'(\s*If )(.+?) starts with (.+?)(:)', body, re.I)
        if starts:
            body = f'{starts.group(1)}item 1 of {starts.group(2)} is {starts.group(3)}{starts.group(4)}'
        out.append(body + ending)
    return "".join(out)
