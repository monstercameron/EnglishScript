from dataclasses import dataclass


@dataclass(frozen=True)
class SourceSpan:
    line: int
    column: int
    width: int
    synthetic: bool = False


class SourceMap:
    def __init__(self, text, original=None, positions=None):
        self.text = text
        self.original = text if original is None else original
        self._original_lines = self.original.splitlines()
        self.positions = self._identity(text) if positions is None else tuple(positions)
        if len(self.positions) != len(text):
            raise ValueError("A source map needs one origin for each character.")

    @staticmethod
    def _identity(text):
        positions = []
        line = 1
        column = 0
        for char in text:
            positions.append(SourceSpan(line, column, 1))
            if char == "\n":
                line += 1
                column = 0
            else:
                column += 1
        return tuple(positions)

    @classmethod
    def identity(cls, text):
        return cls(text)

    def replace(self, start, end, replacement, origin_span=None):
        if start < 0 or end < start or end > len(self.text):
            raise IndexError("The replacement range is outside the mapped text.")
        if origin_span is None:
            generated = (None,) * len(replacement)
        else:
            line, column, width = origin_span
            generated = (SourceSpan(line, column, width, True),) * len(replacement)
        return SourceMap(
            self.text[:start] + replacement + self.text[end:], self.original,
            self.positions[:start] + generated + self.positions[end:],
        )

    def locate(self, offset, width=1):
        if offset < 0 or offset > len(self.text):
            return None
        if width <= 0 or offset == len(self.text):
            if offset < len(self.positions):
                origin = self.positions[offset]
                return SourceSpan(origin.line, origin.column, 0, origin.synthetic) if origin else None
            if offset:
                origin = self.positions[offset - 1]
                return SourceSpan(origin.line, origin.column + origin.width, 0, origin.synthetic) if origin else None
            return SourceSpan(1, 0, 0)
        selected = self.positions[offset:min(len(self.positions), offset + width)]
        if not selected or selected[0] is None:
            return None
        first = selected[0]
        if first.synthetic:
            if all(origin == first for origin in selected):
                return first
            return None
        for index, origin in enumerate(selected):
            if origin is None or origin.synthetic or origin.line != first.line or origin.column != first.column + index:
                return None
        return SourceSpan(first.line, first.column, len(selected))

    def line_text(self, line):
        return self._original_lines[line - 1] if 0 < line <= len(self._original_lines) else None
