from fractions import Fraction

from .prover import SBin, SConst, SField, SNeg


def affine(expression, adjustable=None):
    def walk(node):
        if isinstance(node, SConst) and node.type_ == 'number' and isinstance(node.value, (int, Fraction)):
            return {}, Fraction(node.value)
        if isinstance(node, SField) and node.type_ == 'number' and isinstance(node.target, SConst):
            return {(node.target.value, node.prop, node.target.type_): Fraction(1)}, Fraction(0)
        if isinstance(node, SNeg):
            terms, offset = walk(node.inner)
            return {field: -scale for field, scale in terms.items()}, -offset
        if not isinstance(node, SBin) or node.type_ != 'number':
            raise ValueError('Use an exact affine expression over numeric fields.')
        left, b = walk(node.left)
        right, d = walk(node.right)
        terms = dict(left)
        for field, scale in right.items():
            terms[field] = terms.get(field, Fraction(0)) + scale
        if node.op == '+':
            return terms, b + d
        if node.op == '-':
            terms = dict(left)
            for field, scale in right.items():
                terms[field] = terms.get(field, Fraction(0)) - scale
            return terms, b - d
        if node.op == '*' and (not left or not right):
            factor, variable, offset = (b, right, d) if not left else (d, left, b)
            return {field: scale * factor for field, scale in variable.items()}, offset * factor
        if node.op == '/' and not right and d != 0:
            return {field: scale / d for field, scale in left.items()}, b / d
        raise ValueError('Use only addition, subtraction, multiplication by a constant, or division by a nonzero constant.')

    terms, offset = walk(expression)
    terms = {field: scale for field, scale in terms.items() if scale}
    selected = next((field for field in terms if adjustable is None or field[1] == adjustable), None)
    if selected is None or terms[selected] == 0:
        raise ValueError('The adjustable field must have a nonzero scale.')
    if adjustable is None and len(terms) != 1:
        raise ValueError('Name the field to adjust and the other field to preserve.')
    if len(terms) > 2:
        raise ValueError('A two-input affine expression can use at most two numeric fields.')
    held = next((field for field in terms if field != selected), None)
    if held is not None and adjustable is None:
        raise ValueError('Name the field to adjust and the other field to preserve.')
    return selected, terms[selected], offset, held, terms.get(held, Fraction(0))


def strip_suffix(sentence):
    tokens = sentence.toks
    import re
    explicit = re.search(
        r',\s*flowing in both directions,\s*adjusting (?:the )?(.+?) and preserving (?:the )?(.+?)\.$',
        sentence.line.text, re.IGNORECASE,
    )
    if explicit:
        start = next((i for i, token in enumerate(tokens) if token.is_punct(',') and token.col >= explicit.start()), None)
        if start is None:
            return False
        sentence.toks = tokens[:start] + [tokens[-1]]
        return explicit.group(1).strip().lower(), explicit.group(2).strip().lower()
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
