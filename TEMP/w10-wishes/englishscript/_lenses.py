from fractions import Fraction

from .prover import SBin, SConst, SField, SNeg


def affine(expression):
    def walk(node):
        if isinstance(node, SConst) and node.type_ == 'number' and isinstance(node.value, (int, Fraction)):
            return None, Fraction(0), Fraction(node.value)
        if isinstance(node, SField) and node.type_ == 'number' and isinstance(node.target, SConst):
            return (node.target.value, node.prop, node.target.type_), Fraction(1), Fraction(0)
        if isinstance(node, SNeg):
            field, scale, offset = walk(node.inner)
            return field, -scale, -offset
        if not isinstance(node, SBin) or node.type_ != 'number':
            raise ValueError('Use an exact affine expression over one numeric field.')
        left, a, b = walk(node.left)
        right, c, d = walk(node.right)
        if left is not None and right is not None and left != right:
            raise ValueError('Use only one adjustable numeric field.')
        field = left if left is not None else right
        if node.op == '+':
            return field, a + c, b + d
        if node.op == '-':
            return field, a - c, b - d
        if node.op == '*' and (a == 0 or c == 0):
            return field, a * d + c * b, b * d
        if node.op == '/' and c == 0 and d != 0:
            return field, a / d, b / d
        raise ValueError('Use only addition, subtraction, multiplication by a constant, or division by a nonzero constant.')

    field, scale, offset = walk(expression)
    if field is None or scale == 0:
        raise ValueError('The adjustable field must have a nonzero scale.')
    return field, scale, offset


def strip_suffix(sentence):
    tokens = sentence.toks
    words = ('flowing', 'in', 'both', 'directions')
    if len(tokens) < 6 or not tokens[-6].is_punct(','):
        return False
    if not all(token.is_word(word) for token, word in zip(tokens[-5:-1], words)):
        return False
    sentence.toks = tokens[:-6] + [tokens[-1]]
    return True


def independent_promises(steps, compiler):
    from dataclasses import fields, is_dataclass
    from . import prover

    safe = (prover.SConst, prover.SBin, prover.SNeg, prover.SAbs, prover.SMinMax,
            prover.SCmp, prover.SBetween, prover.SBool, prover.SNot, prover.SIsNone)
    independent = set()
    independent_owners = set()

    def constant(value):
        if isinstance(value, (str, int, bool, Fraction, type(None))):
            return True
        if isinstance(value, tuple):
            return all(constant(item) for item in value)
        if not isinstance(value, safe):
            return False
        if isinstance(value, prover.SConst):
            return value.type_ in ('number', 'text', 'truth', 'yes-no', 'nothing')
        return all(constant(getattr(value, field.name)) for field in fields(value))

    def visit(value):
        if isinstance(value, (tuple, list)):
            for item in value:
                visit(item)
        elif isinstance(value, prover.SPromise):
            if constant(value.cond):
                independent.add(id(value.line))
        elif is_dataclass(value) and type(value).__module__ == prover.__name__:
            for field in fields(value):
                if field.name != 'line':
                    visit(getattr(value, field.name))

    visit(steps)
    globals_ = {binding.slot for binding in compiler.globals.names.values()}
    pure = safe + (prover.SVar, prover.SAnswer, prover.SReturn, prover.SNoop,
                   prover.SSeq, prover.SAssign, prover.SIf, prover.SPromise, prover.SFail)

    def local(value):
        if isinstance(value, (str, int, bool, Fraction, type(None))):
            return True
        if isinstance(value, (tuple, list, frozenset)):
            return all(local(item) for item in value)
        if not isinstance(value, pure):
            return False
        if isinstance(value, prover.SConst):
            return value.type_ in ('number', 'text', 'truth', 'yes-no', 'nothing')
        if isinstance(value, prover.SVar):
            return value.slot not in globals_
        if isinstance(value, prover.SAssign):
            if value.target_kind != 'var' or value.target in globals_:
                return False
        return all(local(getattr(value, field.name)) for field in fields(value)
                   if field.name not in ('line', 'assumptions', 'lifecycle_spec'))

    for table in (compiler.procs, compiler.workouts):
        for _, owner in table.every():
            for shape in getattr(owner, 'shapes', (owner,)):
                material = (shape.sym_body, shape.pre_sym, shape.post_sym, shape.fail_sym)
                if local(material):
                    for line in (shape.never_fails_line, shape.post_line, shape.fail_line):
                        if line is not None:
                            independent_owners.add(id(line))
                    for _, line in shape.post_clauses:
                        independent_owners.add(id(line))
                    visit(shape.sym_body)
    return independent, independent_owners


def may_target(compiler, kind, owner_key, lens_kind, lens_slot):
    if isinstance(owner_key, tuple) and len(owner_key) >= 2 and owner_key[0] == 'thing' and owner_key[1] != lens_slot:
        return False
    return compiler.is_subkind(kind, lens_kind) or compiler.is_subkind(lens_kind, kind)
