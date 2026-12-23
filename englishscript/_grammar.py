from __future__ import annotations

import json
import re

from .lexer import EnglishError
from .runtime import RecordValue

MAX_TEXT_LENGTH = 10_000
MAX_PARSE_STEPS = 50_000
MAX_PARSE_RESULTS = 4_096
MAX_MEMO_ENTRIES = 50_000
MAX_RECURSION_DEPTH = 96
MAX_GRAMMAR_RULES = 128
MAX_GRAMMAR_PRODUCTIONS = 256
MAX_GRAMMAR_ATOMS = 512
MAX_RULE_LINE_LENGTH = 1_024


class GrammarFailure(ValueError):
    pass


class NoSingleReading(GrammarFailure):
    pass


def _split(text, delimiter):
    pieces = []
    start = 0
    quoted = False
    escaped = False
    i = 0
    while i < len(text):
        char = text[i]
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
            i += 1
            continue
        if char == '"':
            quoted = True
            i += 1
            continue
        if text[i:i + len(delimiter)].lower() == delimiter.lower():
            pieces.append(text[start:i].strip())
            i += len(delimiter)
            start = i
            continue
        i += 1
    if quoted:
        raise GrammarFailure("A grammar literal has no closing quote.")
    pieces.append(text[start:].strip())
    return pieces


def _alternatives(text):
    pieces = []
    start = 0
    quoted = False
    escaped = False
    i = 0
    while i < len(text):
        if quoted:
            if escaped:
                escaped = False
            elif text[i] == "\\":
                escaped = True
            elif text[i] == '"':
                quoted = False
            i += 1
            continue
        if text[i] == '"':
            quoted = True
            i += 1
            continue
        primitive = next((value for value in ("one or more digits", "one or more letters")
                          if text[i:i + len(value)].lower() == value), None)
        if primitive is not None:
            i += len(primitive)
            continue
        if text[i:i + 4].lower() == " or ":
            pieces.append(text[start:i].strip())
            i += 4
            start = i
            continue
        i += 1
    pieces.append(text[start:].strip())
    return pieces


def _atoms(text):
    return _split(text, " followed by ")


def _leading_rules(alternatives):
    return [sequence[0][1] for sequence in alternatives if sequence and sequence[0][0] == "ref"]


def _reachable(graph, start):
    found = set()
    pending = list(graph[start])
    while pending:
        name = pending.pop()
        if name not in found:
            found.add(name)
            pending.extend(graph[name])
    return found


def _cycle_from(graph, start):
    pending = [(start, (start,))]
    seen = set()
    while pending:
        name, path = pending.pop(0)
        for target in graph[name]:
            if target == start:
                return path + (start,)
            if target not in seen:
                seen.add(target)
                pending.append((target, path + (target,)))
    return (start, start)


def _left_recursive_groups(productions):
    leading = {name: _leading_rules(alternatives) for name, alternatives in productions.items()}
    reachable = {name: _reachable(leading, name) for name in productions}
    groups = {}
    for name in productions:
        if name in reachable[name]:
            groups[name] = tuple(other for other in productions
                                 if other in reachable[name] and name in reachable[other])
    for name, group in groups.items():
        _check_base_production(name, group, productions, leading)
    _check_progress(productions, groups)
    return groups


def _check_base_production(name, group, productions, leading):
    grounded = set()
    while True:
        found = {member for member in group if member not in grounded and any(
            sequence[0][0] != "ref" or sequence[0][1] not in group or sequence[0][1] in grounded
            for sequence in productions[member])}
        if not found:
            break
        grounded |= found
    if name in grounded:
        return
    if len(group) == 1:
        raise GrammarFailure(f'Left recursion in "{name}" forms a direct left-recursive cycle with no base production. Give it an alternative that can match on its own.')
    cycle = " → ".join(_cycle_from(leading, name))
    raise GrammarFailure(f"Left recursion has no base production: {cycle}. Give one of these rules an alternative that can match on its own.")


def _check_progress(productions, groups):
    units = {name: [sequence[0][1] for sequence in alternatives
                    if len(sequence) == 1 and sequence[0][0] == "ref" and sequence[0][1] != name]
             for name, alternatives in productions.items()}
    for name in groups:
        if name in _reachable(units, name):
            cycle = " → ".join(_cycle_from(units, name))
            raise GrammarFailure(f"Left recursion never reads any text: {cycle}. Give one of these rules something to read before it comes round again.")


class Grammar:
    def __init__(self, name, productions, value_kind, unit, rules=()):
        self.name = name
        self.rules = tuple(rules)
        self.productions = productions
        self.groups = _left_recursive_groups(productions)
        self.value_kind = value_kind
        self.unit = unit
        self.last_steps = 0
        self.last_memo_hits = 0

    def parse(self, text):
        if not isinstance(text, str):
            raise GrammarFailure("A grammar can parse only text.")
        if len(text) > MAX_TEXT_LENGTH:
            raise GrammarFailure("This text is too long for the grammar's fixed input bound.")
        memo = {}
        active = set()
        steps = 0
        hits = 0
        stored_results = 0

        def spend(amount=1):
            nonlocal steps
            steps += amount
            if steps > MAX_PARSE_STEPS:
                raise GrammarFailure("This grammar used too much parsing work.")

        def node(symbol, alternative, value, parts):
            return RecordValue(self.value_kind, (
                ("symbol", symbol),
                ("alternative", alternative),
                ("text", value),
                ("parts", tuple(parts)),
            ))

        def expand(name, at, depth):
            results = []
            for alternative_number, sequence in enumerate(self.productions[name], 1):
                partials = [(at, [])]
                for atom in sequence:
                    next_partials = []
                    for pos, children in partials:
                        kind, value = atom
                        matches = []
                        if kind == "literal":
                            spend()
                            if text.startswith(value, pos):
                                matches.append((pos + len(value), node("literal", 1, value, ())))
                        elif kind in ("digits", "letters"):
                            end = pos
                            while end < len(text) and (("0" <= text[end] <= "9") if kind == "digits" else text[end].isalpha()):
                                spend()
                                end += 1
                            for stop in range(pos + 1, end + 1):
                                spend()
                                matches.append((stop, node(kind, 1, text[pos:stop], ())))
                        else:
                            spend()
                            matches.extend(parse_rule(value, pos, depth + 1))
                        for end, child in matches:
                            spend()
                            next_partials.append((end, children + [child]))
                            if len(next_partials) > MAX_PARSE_RESULTS:
                                raise GrammarFailure("This grammar produced too many possible parses.")
                    partials = next_partials
                    if not partials:
                        break
                for end, children in partials:
                    spend()
                    if sequence == (("ref", name),):
                        continue
                    results.append((end, node(name, alternative_number, text[at:end], children)))
                    if len(results) > MAX_PARSE_RESULTS:
                        raise GrammarFailure("This grammar produced too many possible parses.")
            return list(dict.fromkeys(results))

        def store(amount):
            nonlocal stored_results
            stored_results += amount
            if stored_results > MAX_PARSE_RESULTS:
                raise GrammarFailure("This grammar produced too many possible parses.")

        def grow(group, at, depth):
            for member in group:
                memo[(member, at)] = []
            growing = True
            while growing:
                growing = False
                for member in group:
                    current = memo[(member, at)]
                    known = set(current)
                    additions = [pair for pair in expand(member, at, depth) if pair not in known]
                    if additions:
                        store(len(additions))
                        current.extend(additions)
                        growing = True

        def parse_rule(name, at, depth):
            nonlocal hits
            key = (name, at)
            if key in memo:
                spend()
                hits += 1
                return memo[key]
            spend()
            group = self.groups.get(name)
            if len(memo) + len(active) + len(group or ()) > MAX_MEMO_ENTRIES:
                raise GrammarFailure("This grammar used too much memoized parsing space.")
            if depth > MAX_RECURSION_DEPTH:
                raise GrammarFailure("This grammar reached its fixed recursion limit.")
            if group:
                grow(group, at, depth)
                return memo[key]
            active.add(key)
            try:
                results = expand(name, at, depth)
                store(len(results))
                memo[key] = results
                return results
            finally:
                active.remove(key)

        try:
            parsed = [(end, tree) for end, tree in parse_rule(next(iter(self.productions)), 0, 0) if end == len(text)]
        finally:
            self.last_steps = steps
            self.last_memo_hits = hits
        if not parsed:
            raise NoSingleReading(f'The text does not match the grammar "{self.name}".')
        distinct = dict.fromkeys(tree for _, tree in parsed)
        if len(distinct) != 1:
            parsed_trees = iter(distinct)
            first = next(parsed_trees)
            second = next(parsed_trees)
            detail = _ambiguity_detail(first, second, 0)
            raise NoSingleReading(f'The text has more than one parse in the grammar "{self.name}"; {detail}.')
        return next(iter(distinct))


def _ambiguity_detail(first, second, offset):
    def field(tree, name):
        return tree.field(name)

    if field(first, "symbol") != field(second, "symbol"):
        return f'the parses disagree about their root rule at character {offset + 1}'
    if field(first, "alternative") != field(second, "alternative"):
        return (f'the first differing choice is rule "{field(first, "symbol")}", '
                f'alternatives {field(first, "alternative")} and {field(second, "alternative")} '
                f'at character {offset + 1}')
    left_parts = field(first, "parts")
    right_parts = field(second, "parts")
    part_offset = offset
    for left, right in zip(left_parts, right_parts):
        if left != right:
            detail = _ambiguity_detail(left, right, part_offset)
            return f'inside rule "{field(first, "symbol")}", {detail}'
        part_offset += len(field(left, "text"))
    if len(left_parts) != len(right_parts):
        return f'rule "{field(first, "symbol")}" has different component counts at character {part_offset + 1}'
    if field(first, "text") != field(second, "text"):
        return (f'rule "{field(first, "symbol")}" consumes {field(first, "text")!r} and '
                f'{field(second, "text")!r} at character {offset + 1}')
    return f'rule "{field(first, "symbol")}" has structurally different components at character {offset + 1}'


def _parse_rule_line(text):
    match = re.fullmatch(r"\s*(?:a|an|the)\s+(.+?)\s+is\s+(.+?)\.\s*", text, re.IGNORECASE)
    if not match:
        raise GrammarFailure('Write each production as "A name is ... .".')
    name = match.group(1).strip().lower()
    if not name or not re.fullmatch(r"[a-z][a-z0-9 ]*", name):
        raise GrammarFailure("A grammar rule name must use plain words.")
    alternatives = []
    for alt in _alternatives(match.group(2)):
        sequence = []
        for piece in _atoms(alt):
            if not piece:
                raise GrammarFailure("A production cannot have an empty piece.")
            if piece.startswith('"'):
                try:
                    literal = json.loads(piece)
                except (json.JSONDecodeError, TypeError):
                    raise GrammarFailure("A literal must be one valid double-quoted text.") from None
                if not literal:
                    raise GrammarFailure("An empty literal cannot make progress.")
                sequence.append(("literal", literal))
            elif piece.lower() == "one or more digits":
                sequence.append(("digits", None))
            elif piece.lower() == "one or more letters":
                sequence.append(("letters", None))
            elif re.fullmatch(r"(?:a|an|the)\s+.+", piece, re.IGNORECASE):
                sequence.append(("ref", re.sub(r"^(?:a|an|the)\s+", "", piece, flags=re.IGNORECASE).lower()))
            else:
                sequence.append(("ref", piece.lower()))
        alternatives.append(tuple(sequence))
    return name, tuple(alternatives)


def _build(name, rule_lines):
    if len(rule_lines) > MAX_GRAMMAR_RULES:
        raise GrammarFailure(f"A grammar may define at most {MAX_GRAMMAR_RULES} rules.")
    if sum(len(line) for line in rule_lines) > MAX_RULE_LINE_LENGTH * MAX_GRAMMAR_RULES:
        raise GrammarFailure("This grammar declaration is too large.")
    productions = {}
    production_count = 0
    atom_count = 0
    for line in rule_lines:
        if len(line) > MAX_RULE_LINE_LENGTH:
            raise GrammarFailure(f"A grammar rule may use at most {MAX_RULE_LINE_LENGTH} characters.")
        rule_name, alternatives = _parse_rule_line(line)
        production_count += len(alternatives)
        atom_count += sum(len(sequence) for sequence in alternatives)
        if production_count > MAX_GRAMMAR_PRODUCTIONS:
            raise GrammarFailure(f"A grammar may define at most {MAX_GRAMMAR_PRODUCTIONS} productions.")
        if atom_count > MAX_GRAMMAR_ATOMS:
            raise GrammarFailure(f"A grammar may use at most {MAX_GRAMMAR_ATOMS} production pieces.")
        if rule_name in productions:
            raise GrammarFailure(f'The grammar defines "{rule_name}" more than once.')
        productions[rule_name] = alternatives
    if not productions:
        raise GrammarFailure("A grammar must define at least one production.")
    first_rule = next(iter(productions))
    if name in productions and first_rule != name:
        raise GrammarFailure(f'The rule "{name}" names the grammar start; move it to the first production.')
    for rule_name, alternatives in productions.items():
        for sequence in alternatives:
            for kind, value in sequence:
                if kind == "ref" and value not in productions:
                    raise GrammarFailure(f'The production "{rule_name}" refers to unknown rule "{value}".')
    _left_recursive_groups(productions)
    return productions


def definition_ahead(sentence):
    return (sentence.line.terminator == ":" and sentence.at_words("a", "grammar", "for"))


def define(compiler, sentence):
    sentence.expect_word("a")
    sentence.expect_word("grammar")
    sentence.expect_word("for")
    words = []
    while not sentence.at_word("matches") and not sentence.at_end():
        words.append(sentence.next().low)
    if not words:
        sentence.fail('After "A grammar for" comes its name.', teach="pattern_use")
    sentence.expect_word("matches", teach="pattern_use")
    compiler.end(sentence)
    name = " ".join(words)
    all_grammars = getattr(compiler, "grammars", None)
    if all_grammars is None:
        compiler.grammars = all_grammars = {}
    grammars = all_grammars.setdefault(compiler.unit, {})
    if name in grammars:
        sentence.fail(f'The grammar "{name}" is already defined in this file.', teach="pattern_use")
    rules = [line.text.strip() for line in sentence.line.children]
    try:
        productions = _build(name, rules)
    except GrammarFailure as error:
        sentence.fail(str(error), teach="pattern_use")
    from .compiler import Kind, LIST, View
    kind_name = f"\0grammar:{compiler.uid()}"
    tree_word = f"{name} parse tree"
    tree_plural = tree_word + "s"
    first_name = sentence.toks[3]
    compiler.kind_words_free(sentence, first_name, tree_word, tree_plural)
    kind = Kind(kind_name, tree_plural, sentence.line, unit=compiler.unit, word=tree_word)
    kind.is_record = True
    kind.adjectives = View(lambda word, adj: True)
    kind.props = View(lambda word, prop: True)
    kind.fields = {
        "symbol": "text",
        "alternative": "number",
        "text": "text",
        "parts": LIST + kind_name,
    }
    compiler.kinds[kind_name] = kind
    compiler.nouns[tree_word] = (kind_name, False)
    compiler.nouns[tree_plural] = (kind_name, True)
    compiler.member_names.update(kind.fields)
    grammar = Grammar(name, productions, kind_name, compiler.unit, rules)
    grammars[name] = grammar
    last_name = sentence.toks[2 + len(words)]
    compiler.defines("grammar", name, sentence.line, first_name.col, last_name.end - first_name.col, type_=kind_name)
    compiler.note(f'"{name}" has {len(productions)} grammar productions')


def parse_ahead(compiler, sentence):
    if not sentence.at_words("parse", "of"):
        return False
    grammars = getattr(compiler, "grammars", {}).get(compiler.unit, {})
    if not grammars:
        return False
    saved = sentence.i
    try:
        for index in range(saved + 2, len(sentence.toks)):
            if sentence.toks[index].is_word("with"):
                sentence.i = index + 1
                if compiler.match_words(sentence, grammars) is not None:
                    return True
    finally:
        sentence.i = saved
    return False


def parse_expression(compiler, sentence):
    sentence.expect_word("parse")
    sentence.expect_word("of")
    text = compiler.expr(sentence)
    compiler.need(sentence, text)
    if not compiler.fits(text.type, "text"):
        sentence.fail_span(f"A grammar needs text, but {text.text} is {compiler.describe(text.type)}.", text.span,
                           teach="pattern_use")
    sentence.expect_word("with", teach="pattern_use")
    grammars = getattr(compiler, "grammars", {}).get(compiler.unit, {})
    grammar_name = _named_grammar(compiler, sentence, grammars, "with")
    from .compiler import Expr
    text_fn = text.fn
    result = Expr(grammars[grammar_name].value_kind, lambda env: _parse_value(grammars[grammar_name], text_fn(env), sentence.line))
    result.text = f'the parse of {text.text} with "{grammar_name}"'
    result.span = text.span
    from .prover import SOpaque
    from . import _policy_syntax as policy_syntax
    result.sym = SOpaque("a grammar parse", sentence.line)
    compiler.propagate_privacy(result, text)
    policy_syntax.propagate_integrity(result, text)
    return result


def _named_grammar(compiler, sentence, grammars, after):
    match = compiler.match_words(sentence, grammars)
    if match is None:
        sentence.fail(f'After "{after}" name a grammar that has already been defined.', teach="pattern_use")
    name, count = match
    for _ in range(count):
        sentence.next()
    return name


def test_ahead(sentence):
    return sentence.at_words("the", "grammar", "for")


def matching_test(compiler, sentence, left, doing):
    from .compiler import Expr
    compiler.need_text(sentence, left, "match")
    for _ in range(3):
        sentence.next()
    grammars = getattr(compiler, "grammars", {}).get(compiler.unit, {})
    grammar = grammars[_named_grammar(compiler, sentence, grammars, f"{doing} the grammar for")]
    if compiler.in_model_where:
        compiler.model_where_grammars.append(grammar)
    line, text_fn = sentence.line, left.fn
    condition = Expr("truth", lambda env: _has_single_reading(grammar, text_fn(env), line))
    condition.subject = left
    compiler.propagate_privacy(condition, left)
    return condition


def requirement(text, grammars):
    rules = " ".join(rule for grammar in dict.fromkeys(grammars) for rule in grammar.rules)
    return f"{text} ({rules})" if rules else text


def _has_single_reading(grammar, text, line):
    try:
        grammar.parse(text)
    except NoSingleReading:
        return False
    except GrammarFailure as error:
        raise EnglishError(str(error), line, stage="run", recoverable=True, teach="pattern_use") from None
    return True


def _parse_value(grammar, text, line):
    try:
        return grammar.parse(text)
    except GrammarFailure as error:
        raise EnglishError(str(error), line, stage="run", recoverable=True, teach="pattern_use") from None
