from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from types import MappingProxyType
from typing import Iterable

from .lexer import EnglishError


class RelationError(ValueError):
    pass


@dataclass(frozen=True)
class Variable:
    name: str


@dataclass(frozen=True)
class Atom:
    relation: str
    values: tuple
    negative: bool = False


@dataclass(frozen=True)
class Rule:
    head: Atom
    body: tuple[Atom, ...]


@dataclass(frozen=True)
class RelationSpec:
    name: str
    types: tuple[str, ...]
    facts: frozenset[tuple]

    @classmethod
    def create(cls, name, types, facts=()):
        if not name or not types:
            raise RelationError("A finite relation needs a name and at least one column type.")
        types = tuple(types)
        rows = frozenset(tuple(row) for row in facts)
        for row in rows:
            if len(row) != len(types):
                raise RelationError(f'Fact for "{name}" has {len(row)} columns; expected {len(types)}.')
            if any(not _matches_type(value, type_) for value, type_ in zip(row, types)):
                raise RelationError(f'A fact for "{name}" does not match its declared column types.')
        return cls(name, types, rows)


class RelationProgram:
    def __init__(self, relations: Iterable[RelationSpec], rules: Iterable[Rule] = (), *, limit=100_000, join_limit=1_000_000):
        relations = tuple(relations)
        if len({relation.name for relation in relations}) != len(relations):
            raise RelationError("A relation name is declared more than once.")
        self.relations = MappingProxyType({relation.name: relation for relation in relations})
        self.rules = tuple(rules)
        self.limit = limit
        self.join_limit = join_limit
        if not self.relations:
            raise RelationError("A relation program needs at least one declared relation.")
        if limit < 1 or join_limit < 1:
            raise RelationError("The relation fact and join limits must be positive.")
        if sum(len(relation.facts) for relation in relations) > limit:
            raise RelationError(f"The relation program exceeded its {limit} fact limit.")
        self.strata = self._validate()

    def _validate(self):
        graph = {name: [] for name in self.relations}
        for rule in self.rules:
            head = self.relations.get(rule.head.relation)
            if head is None or len(rule.head.values) != len(head.types):
                raise RelationError("A rule head must match a declared relation and its columns.")
            bound = set()
            variable_types = {}
            for atom in rule.body:
                relation = self.relations.get(atom.relation)
                if relation is None or len(atom.values) != len(relation.types):
                    raise RelationError("A rule literal must match a declared relation and its columns.")
                atom_variables = {term for term in atom.values if _is_variable(term)}
                if atom.negative and not atom_variables <= bound:
                    raise RelationError("Unsafe relation rule: variables in a negated literal must already be bound by positive relations.")
                for term, type_ in zip(atom.values, relation.types):
                    if not _is_variable(term) and not _matches_type(term, type_):
                        raise RelationError("A relation rule contains a literal that does not match its column type.")
                    if _is_variable(term):
                        prior = variable_types.setdefault(term, type_)
                        if prior != type_:
                            raise RelationError("A relation rule uses one variable with incompatible column types.")
                        if not atom.negative:
                            bound.add(term)
                graph[rule.head.relation].append((atom.relation, atom.negative))
            needed = {term for term in rule.head.values if _is_variable(term)}
            needed.update(term for atom in rule.body if atom.negative for term in atom.values if _is_variable(term))
            if not needed <= bound:
                raise RelationError("Unsafe relation rule: every head or negated variable must be bound by a positive relation.")
            for term, type_ in zip(rule.head.values, head.types):
                if _is_variable(term) and variable_types.get(term) != type_:
                    raise RelationError("A relation rule uses a variable with an incompatible head column type.")
                if not _is_variable(term) and not _matches_type(term, type_):
                    raise RelationError("A relation rule contains a literal that does not match its head column type.")
        strata = {name: 0 for name in self.relations}
        for _ in range(len(strata) + 1):
            changed = False
            for head, dependencies in graph.items():
                for dependency, negative in dependencies:
                    required = strata[dependency] + int(negative)
                    if strata[head] < required:
                        strata[head] = required
                        changed = True
            if not changed:
                return strata
        raise RelationError("The relation rules contain a negative dependency cycle, so no single settled answer exists.")

    def evaluate(self):
        tables = {name: set(spec.facts) for name, spec in self.relations.items()}
        work = [0]
        max_stratum = max(self.strata.values(), default=0)
        for stratum in range(max_stratum + 1):
            rules = [rule for rule in self.rules if self.strata[rule.head.relation] == stratum]
            changed = True
            while changed:
                changed = False
                pending = {name: set() for name in self.relations}
                for rule in rules:
                    for binding in _matches(rule.body, tables, work, self.join_limit):
                        row = tuple(binding.get(value, value) for value in rule.head.values)
                        if any(_is_variable(value) for value in row):
                            raise RelationError("Unsafe relation rule produced an unbound value.")
                        types = self.relations[rule.head.relation].types
                        if any(not _matches_type(value, type_) for value, type_ in zip(row, types)):
                            raise RelationError("A derived fact does not match its declared column types.")
                        if row not in tables[rule.head.relation]:
                            pending[rule.head.relation].add(row)
                for name, rows in pending.items():
                    if rows:
                        tables[name].update(rows)
                        changed = True
                if sum(map(len, tables.values())) > self.limit:
                    raise RelationError(f'The relation program exceeded its {self.limit} fact limit.')
        return {name: frozenset(rows) for name, rows in tables.items()}

    def contains(self, name, *values):
        spec = self.relations.get(name)
        if spec is None or len(values) != len(spec.types) or any(not _matches_type(v, t) for v, t in zip(values, spec.types)):
            return None
        return tuple(values) in self.evaluate()[name]


@dataclass(frozen=True, init=False)
class FiniteRelation:
    name: str
    types: tuple[str, ...]
    facts: frozenset[tuple]
    rules: tuple[Rule, ...]
    program: RelationProgram

    def __init__(self, name, types, facts=(), rules=(), *, limit=100_000):
        program = RelationProgram((RelationSpec.create(name, types, facts),), rules, limit=limit)
        object.__setattr__(self, "program", program)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "types", tuple(types))
        object.__setattr__(self, "facts", program.relations[name].facts)
        object.__setattr__(self, "rules", tuple(rules))

    def evaluate(self):
        return self.program.evaluate()[self.name]

    def contains(self, *values):
        return self.program.contains(self.name, *values)


def supported_membership(relation, values):
    if isinstance(relation, FiniteRelation):
        return relation.contains(*values)
    if isinstance(relation, tuple) and len(relation) == 2 and isinstance(relation[0], RelationProgram):
        return relation[0].contains(relation[1], *values)
    return None


def _is_variable(value):
    return isinstance(value, Variable)


def _matches_type(value, type_):
    return {
        "text": lambda v: isinstance(v, str),
        "number": lambda v: isinstance(v, (int, float, Fraction)) and not isinstance(v, bool),
        "yes or no": lambda v: isinstance(v, bool),
    }.get(type_, lambda v: False)(value)


def _matches(atoms, tables, work, join_limit):
    bindings = [{}]
    for atom in atoms:
        next_bindings = []
        for binding in bindings:
            matches = []
            for row in tables[atom.relation]:
                work[0] += 1
                if work[0] > join_limit:
                    raise RelationError(f"Relation inference exceeded its {join_limit} join-work limit.")
                candidate = dict(binding)
                valid = True
                for term, value in zip(atom.values, row):
                    if _is_variable(term):
                        if term in candidate and candidate[term] != value:
                            valid = False
                            break
                        candidate[term] = value
                    elif term != value:
                        valid = False
                        break
                if valid:
                    matches.append(candidate)
            if atom.negative:
                if not matches:
                    next_bindings.append(binding)
            else:
                next_bindings.extend(matches)
        bindings = next_bindings
        if not bindings:
            break
    return bindings


def is_declaration(line):
    t = line.tokens
    return (len(t) == 12 and t[-1].kind == "END" and t[0].is_word("a") and t[1].is_word("finite") and t[2].is_word("relation")
            and t[3].is_word("named") and t[5].is_word("from") and t[7].is_word("to")
            and t[9].is_word("has") and t[10].is_word("facts") and line.terminator == ":")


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


def _parse_rule(tokens):
    from ._inference_syntax import parse_rule
    return parse_rule(tokens)


def compile_declarations(compiler, lines):
    specs = []
    rules = []
    declarations = []
    for line in lines:
        if not is_declaration(line):
            continue
        tokens = line.tokens
        name = tokens[4].low
        types = (tokens[6].low, tokens[8].low)
        if any(type_ not in {"text", "number"} for type_ in types):
            raise EnglishError("A finite relation column needs a supported literal type: text or number.", line, stage="compile", teach="type")
        facts = []
        for child in line.children:
            try:
                rule = _parse_rule(child.tokens)
            except RelationError as error:
                raise EnglishError(str(error), child, stage="compile", teach="sentence_form") from None
            if rule is not None:
                rules.append(rule)
                continue
            t = child.tokens
            if (len(t) == 4 and t[1].is_word("and") and t[-1].kind == "END"
                    and t[0].kind in ("STRING", "NUMBER") and t[2].kind in ("STRING", "NUMBER")):
                try:
                    facts.append((_term(t[0]), _term(t[2])))
                except RelationError as error:
                    raise EnglishError(str(error), child, stage="compile", teach="fill_in") from None
            else:
                raise EnglishError('A relation fact has two literal values joined by "and".', child, stage="compile", teach="sentence_form")
        try:
            specs.append(RelationSpec.create(name, types, facts))
        except RelationError as error:
            raise EnglishError(str(error), line, stage="compile", teach="type") from None
        declarations.append(line)
    if not declarations:
        return lines
    try:
        program = RelationProgram(specs, rules)
    except RelationError as error:
        raise EnglishError(str(error), declarations[0], stage="compile", teach="sentence_form") from None
    compiler.inference_programs[id(compiler.unit)] = program
    declared = {id(line) for line in declarations}
    return [line for line in lines if id(line) not in declared]


def condition(compiler, sentence):
    if not sentence.at_words("the"):
        return None
    start = sentence.i
    t = sentence.toks
    if start + 3 >= len(t) or t[start + 1].kind != "WORD" or not t[start + 2].is_word("relation") or not t[start + 3].is_word("contains"):
        return None
    name = t[start + 1].low
    program = getattr(compiler, "inference_programs", {}).get(id(sentence.line.unit or compiler.unit))
    if program is None or name not in program.relations:
        return None
    if start + 4 >= len(t) or not t[start + 4].is_punct("("):
        sentence.fail('A relation query needs two literal values in parentheses, separated by a comma.', t[start + 3], teach="sentence_form")
    i = start + 5
    values = []
    value_tokens = []
    while True:
        if i >= len(t) or t[i].kind not in ("STRING", "NUMBER"):
            sentence.fail("A relation query needs a quoted text or number for each column.", t[min(i, len(t) - 1)])
        token = t[i]
        if token.kind == "STRING" and ("{" in token.text or "}" in token.text):
            sentence.fail("Relation queries use literal text and cannot fill values in.", token)
        values.append(token.value)
        value_tokens.append(token)
        i += 1
        if i < len(t) and t[i].is_punct(","):
            i += 1
            continue
        break
    if i >= len(t) or not t[i].is_punct(")"):
        sentence.fail('Separate relation query values with a comma and close them with ")".', t[min(i, len(t) - 1)], teach="sentence_form")
    i += 1
    expected = program.relations[name].types
    if len(values) != len(expected):
        sentence.fail(f'The "{name}" relation needs exactly {len(expected)} values.', t[start + 1], teach="sentence_form")
    for token, value, type_ in zip(value_tokens, values, expected):
        if not _matches_type(value, type_):
            sentence.fail(f'This "{name}" column needs {type_}, but the query gives a different type.', token)
    sentence.i = i
    from .compiler import Expr
    captured = tuple(values)
    line = sentence.line

    def contains(env):
        try:
            result = program.contains(name, *captured)
            if result is None:
                raise EnglishError(f'The answer for the "{name}" relation is unknown.', line, stage="run", recoverable=True)
            return result
        except RelationError as error:
            raise EnglishError(str(error), line, stage="run", recoverable=True) from None

    return Expr("truth", contains)

