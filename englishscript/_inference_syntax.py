from __future__ import annotations

from ._inference import Atom, RelationError, Rule, Variable


def parse_atom(tokens, at):
    if at < len(tokens) and tokens[at].kind == "WORD":
        name = tokens[at].low
        if (at + 5 < len(tokens) and tokens[at + 1].is_word("from")
                and tokens[at + 3].is_word("to")):
            first, second = tokens[at + 2], tokens[at + 4]
            if first.kind == "WORD" and second.kind == "WORD":
                return Atom(name, (Variable(first.low), Variable(second.low))), at + 5
    return _parse_call(tokens, at)


def parse_rule(tokens):
    if len(tokens) < 11 or not tokens[0].is_word("a") or not tokens[1].is_word("rule") or not tokens[2].is_word("says"):
        return None
    head, i = parse_atom(tokens, 3)
    if i >= len(tokens) or not tokens[i].is_word("when"):
        raise RelationError('A relation rule needs "when" before its conditions.')
    i += 1
    body = []
    while i < len(tokens) and tokens[i].kind != "END":
        negative = False
        if tokens[i].is_word("not"):
            negative = True
            i += 1
        elif (i + 2 < len(tokens) and tokens[i].is_word("there") and
              tokens[i + 1].is_word("is") and tokens[i + 2].is_word("no")):
            negative = True
            i += 3
        atom, i = parse_atom(tokens, i)
        body.append(Atom(atom.relation, atom.values, negative))
        if i < len(tokens) and tokens[i].is_word("and"):
            i += 1
            if i >= len(tokens) or tokens[i].kind == "END":
                raise RelationError('A relation rule cannot end with "and".')
        elif i >= len(tokens) or tokens[i].kind != "END":
            raise RelationError('Join relation conditions with "and".')
    if not body:
        raise RelationError("A relation rule needs at least one condition.")
    return Rule(head, tuple(body))


def _parse_call(tokens, at):
    if at + 3 >= len(tokens) or tokens[at].kind != "WORD" or not tokens[at + 1].is_punct("("):
        raise RelationError('Write a relation condition as "relation from person to manager" or "relation(person, manager)".')
    name = tokens[at].low
    i = at + 2
    values = []
    if i >= len(tokens) or tokens[i].is_punct(")"):
        raise RelationError("A relation literal needs its column values.")
    values.append(_term(tokens[i]))
    i += 1
    while i < len(tokens) and tokens[i].is_punct(","):
        i += 1
        if i >= len(tokens) or tokens[i].is_punct(")"):
            raise RelationError("A comma in a relation literal must separate two values.")
        values.append(_term(tokens[i]))
        i += 1
    if i >= len(tokens) or not tokens[i].is_punct(")"):
        raise RelationError('Separate relation values with commas and close them with ")".')
    return Atom(name, tuple(values)), i + 1


def _term(token):
    if token.kind == "STRING":
        if "{" in token.text or "}" in token.text:
            raise RelationError("Relation text literals cannot contain fill-ins.")
        return token.value
    if token.kind == "NUMBER":
        return token.value
    if token.kind == "WORD":
        return Variable(token.low)
    raise RelationError("Relation terms must be quoted text, numbers, or variable names.")
