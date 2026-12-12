from fractions import Fraction

from .lexer import EnglishError
from .prover import SBin, SConst, SField, SVar


def _term(expression, kind, slot):
    offset = Fraction(0)
    while isinstance(expression, SBin):
        if expression.op not in ("+", "-") or not isinstance(expression.right, SConst):
            return None
        amount = expression.right.value
        if not isinstance(amount, (int, Fraction)) or isinstance(amount, bool):
            return None
        offset += amount if expression.op == "+" else -amount
        expression = expression.left
    if not isinstance(expression, SField):
        return None
    target = expression.target
    if slot is None and isinstance(target, SVar) and target.type_ == kind and target.slot == kind:
        return ((kind, None, expression.prop), offset)
    if isinstance(target, SConst) and target.type_ == kind and isinstance(target.value, str):
        return ((kind, target.value, expression.prop), offset)
    return None


def check(keepers):
    edges = {}
    lines = {}
    for kind, field, slot, expression, line in keepers:
        result = _term(expression, kind, slot)
        if result is not None:
            key = (kind, slot, field)
            edges[key] = result
            lines[key] = line
    done = set()
    for first in sorted(edges, key=lambda key: tuple("" if item is None else str(item) for item in key)):
        current = first
        path = []
        positions = {}
        while current in edges and current not in done:
            if current in positions:
                cycle = path[positions[current]:]
                if sum(edges[node][1] for node in cycle) != 0:
                    def label(node):
                        kind, slot, field = node
                        return f"{slot or 'each ' + kind}\'s {field}"
                    chain = " -> ".join(label(node) for node in cycle + cycle[:1])
                    raise EnglishError(
                        f"These kept values would not settle: {chain}.",
                        lines[cycle[0]], stage="compile", teach="keep_rounds",
                        hint="Break the cycle or use a rule that can settle.",
                    )
                break
            positions[current] = len(path)
            path.append(current)
            current = edges[current][0]
        done.update(path)
