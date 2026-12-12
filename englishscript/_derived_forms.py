"""Expose single-owner computations as native read-only properties."""

import re


_PROPERTY = re.compile(
    r"^To work out the ([\w ]+) \(([^()]+)\) of (an? [\w ]+):$", re.I
)


def lower(source, declarations=None):
    lines = source.splitlines()
    output = []
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        match = _PROPERTY.fullmatch(line)
        if not match:
            output.append(line)
            continue
        label, result, owner = match.groups()
        output.append(f"To work out the calculated {label} ({result}) for {owner}:")
        while index < len(lines) and (not lines[index] or lines[index].startswith(" ")):
            output.append(lines[index])
            index += 1
        output.append(f"The {label} of {owner} is the calculated {label} for it.")
    return "\n".join(output) + ("\n" if source.endswith("\n") else "")
