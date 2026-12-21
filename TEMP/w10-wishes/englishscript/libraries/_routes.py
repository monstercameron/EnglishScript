from dataclasses import dataclass
import re

from .page import _normalize_route


_PARAMETER = re.compile(r"\{([A-Za-z]+(?: [A-Za-z]+)*) \((text|whole number)\)\}\Z", re.I)
_WHOLE = re.compile(r"-?[0-9]+\Z")


@dataclass(frozen=True)
class Segment:
    literal: str | None = None
    name: str | None = None
    kind: str | None = None


@dataclass(frozen=True)
class Route:
    pattern: str
    segments: tuple[Segment, ...]
    line: int | None = None

    def match(self, path):
        path = _normalize_route(path)
        parts = () if path == '/' else tuple(path[1:].split('/'))
        if len(parts) != len(self.segments):
            return None
        values = {}
        for segment, part in zip(self.segments, parts):
            if segment.literal is not None:
                if segment.literal != part:
                    return None
            elif not part:
                return None
            elif segment.kind == 'whole number':
                if not _WHOLE.fullmatch(part):
                    return None
                values[segment.name] = int(part)
            else:
                values[segment.name] = part
        return values


def parse(pattern, line=None):
    if not isinstance(pattern, str) or not pattern.startswith('/') or pattern.startswith('//'):
        raise ValueError('A route must start with a single slash.')
    parts = () if pattern == '/' else tuple(pattern[1:].split('/'))
    segments = []
    names = set()
    for part in parts:
        if not part:
            raise ValueError('A route cannot contain an empty path segment.')
        if '{' in part or '}' in part:
            match = _PARAMETER.fullmatch(part)
            if not match:
                raise ValueError('A path parameter in "At" must be (text) or (whole number).')
            name, kind = match.groups()
            key = name.lower()
            if key in names:
                raise ValueError(f'The path parameter "{name}" appears more than once.')
            names.add(key)
            segments.append(Segment(name=key, kind=kind.lower()))
        else:
            segments.append(Segment(literal=part))
    return Route(pattern, tuple(segments), line)


def overlaps(first, second):
    if len(first.segments) != len(second.segments):
        return False
    for a, b in zip(first.segments, second.segments):
        if a.literal is not None and b.literal is not None:
            if a.literal != b.literal:
                return False
        elif a.literal is not None:
            if b.kind == 'whole number' and not _WHOLE.fullmatch(a.literal):
                return False
        elif b.literal is not None:
            if a.kind == 'whole number' and not _WHOLE.fullmatch(b.literal):
                return False
    return True


class RouteTable:
    def __init__(self):
        self.routes = []

    def add(self, pattern, line=None):
        route = parse(pattern, line)
        for previous in self.routes:
            if overlaps(previous, route):
                raise ValueError(f'Two "At" routes match the same path shape: "{previous.pattern}" '
                                 f'(line {previous.line}) and "{route.pattern}" (line {line}).')
        self.routes.append(route)
        return route

    def match(self, path):
        for route in self.routes:
            values = route.match(path)
            if values is not None:
                return route, values
        return None
