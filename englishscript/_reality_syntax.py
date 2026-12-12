from ._realities import MAX_ACTIONS, MAX_REALITIES, CandidateAction, Evidence, FieldIs, create, prune, appropriate_in_all
from ._snapshot_syntax import SNAPSHOT
from .lexer import Token
from .prover import SOpaque


REALITY_SET = "\0reality set"


def block_ahead(line):
    tokens = line.tokens
    return (line.terminator == ":" and len(tokens) >= 5 and tokens[0].is_word("let")
            and any(tokens[index].is_word("be") and tokens[index + 1].is_word("these")
                    and tokens[index + 2].is_word("realities")
                    for index in range(1, len(tokens) - 2)))


def actions_ahead(line):
    tokens = line.tokens
    return (line.terminator == ":" and len(tokens) >= 10 and tokens[0].is_word("let")
            and any(tokens[index].is_word("be") and tokens[index + 1].is_word("the")
                    and tokens[index + 2].is_word("actions") and tokens[index + 3].is_word("appropriate")
                    and tokens[index + 4].is_word("in") and tokens[index + 5].is_word("every")
                    and tokens[index + 6].is_word("reality") and tokens[index + 7].is_word("in")
                    for index in range(1, len(tokens) - 7)))


def compile_block(compiler, lines, index):
    from .compiler import Sentence
    line = lines[index]
    compiler.line = line
    sentence = Sentence(line)
    _top_level_only(compiler, sentence)
    sentence.expect_word("let")
    sentence.eat_word("the")
    names = []
    while not sentence.at_words("be", "these"):
        if sentence.at_end():
            sentence.fail('Write "Let <name> be these realities:".')
        names.append(sentence.next())
    if not names:
        sentence.fail('Name the reality set: "Let delivery cases be these realities:".')
    compiler.check_new_name(sentence, names, "a name")
    name = " ".join(token.low for token in names)
    compiler.name_is_new(sentence, name, names[0], local=compiler.scope is not compiler.globals)
    compiler.not_an_adjective(sentence, names, "the name of a variable")
    sentence.expect_word("be")
    sentence.expect_word("these")
    sentence.expect_word("realities")
    compiler.end(sentence)
    compiler.needs_block(sentence, True)
    if not line.children:
        sentence.fail("List at least one labeled snapshot indented under the reality declaration.")
    if len(line.children) > MAX_REALITIES:
        sentence.fail(f"A reality set can list at most {MAX_REALITIES} snapshots.")
    entries = []
    labels = set()
    for child in line.children:
        compiler.line = child
        if compiler.linting(child):
            compiler.lint.capital(child)
        row = Sentence(child)
        if child.children:
            row.fail("A labeled snapshot cannot contain an indented block.")
        label_token = row.next()
        if label_token.kind != "STRING" or type(label_token.value) is not str:
            row.fail('A reality label is plain quoted text, such as "Delivered".')
        row.expect_word("uses")
        snapshot = compiler.primary(row)
        compiler.end(row)
        if snapshot.type != SNAPSHOT:
            row.fail(f"A reality needs a world snapshot, not {compiler.describe(snapshot.type)}.")
        label = label_token.value
        if not label or label in labels:
            row.fail("Reality labels must be nonempty and unique.")
        labels.add(label)
        entries.append((label, snapshot.fn))
    step = _bind(compiler, sentence, name, names, REALITY_SET, line,
                 lambda env, entries=tuple(entries): create(tuple((label, fn(env)) for label, fn in entries)),
                 "a bounded set of labeled world snapshots")
    return index + 1, step


def statement_ahead(compiler, sentence):
    return sentence.at_words("keep", "the", "realities", "in")


def statement(compiler, sentence):
    from .compiler import Sentence
    line = sentence.line
    _top_level_only(compiler, sentence)
    sentence.expect_word("keep")
    sentence.expect_word("the")
    sentence.expect_word("realities")
    sentence.expect_word("in")
    where = next((i for i in range(sentence.i, len(sentence.toks)) if sentence.toks[i].is_word("where")), None)
    if where is None:
        sentence.fail('Name the field condition after "where".')
    name_tokens = sentence.toks[sentence.i:where]
    if not name_tokens:
        sentence.fail("Name the reality set to keep.")
    name = " ".join(token.low for token in name_tokens)
    binding = compiler.scope.find(name)
    if binding is None or binding.type != REALITY_SET:
        sentence.fail(f'"{name}" is not a bounded reality set.')
    binding.reads += 1
    comma = next((i for i in range(where + 1, len(sentence.toks)) if sentence.toks[i].is_punct(",")), None)
    if comma is None:
        sentence.fail('Name the evidence source after the field condition: \', according to "GPS report"\'.')
    phrase = sentence.toks[where + 1:comma]
    owner, field_name, expected, integrity, integrity_from, field_deps = _parse_field_test(
        compiler, line, phrase, "is",
    )
    source = _parse_source(compiler, line, sentence.toks[comma + 1:])
    from . import _policy_syntax
    binding.integrity, binding.integrity_from = _policy_syntax.min_integrity(
        binding.integrity, binding.integrity_from, integrity, integrity_from,
    )
    binding.field_deps = binding.field_deps | field_deps
    _policy_syntax.mark_binding_integrity_from_pc(compiler, binding)
    slot = binding.slot
    owner_fn = owner.fn

    def step(env):
        from ._realities import Evidence
        env.set(slot, prune(env.get(slot), Evidence(source, FieldIs(owner_fn(env).serial, field_name, expected))))

    step.sym = SOpaque("evidence prunes a bounded set of candidate realities", line)
    return step


def _parse_source(compiler, line, tokens):
    from .compiler import Sentence
    sentence = Sentence(line, _with_end(line, tokens))
    sentence.expect_word("according")
    sentence.expect_word("to")
    token = sentence.next()
    if token.kind != "STRING" or type(token.value) is not str or not token.value:
        sentence.fail('Name the evidence source as plain quoted text, such as "GPS report".')
    compiler.end(sentence)
    return token.value


def _parse_field_test(compiler, line, tokens, relation):
    from .compiler import Sentence
    sentence = Sentence(line, _with_end(line, tokens))
    sentence.expect_word("the")
    field_tokens = []
    while not sentence.at_end() and not sentence.at_word("of"):
        field_tokens.append(sentence.next())
    if not field_tokens:
        sentence.fail("Name a public stored field.")
    sentence.expect_word("of")
    owner = compiler.primary(sentence)
    if owner.type not in compiler.kinds or not (owner.key and owner.key[0] == "thing"):
        sentence.fail("A reality condition names one known world thing.")
    sentence.expect_word(relation)
    value = compiler.expr(sentence)
    compiler.end(sentence)
    field_name = " ".join(token.low for token in field_tokens)
    kind = compiler.kinds[owner.type]
    field_type = kind.fields.get(field_name)
    if field_type is None:
        sentence.fail(f'"{field_name}" is not a stored field of {kind.word}.')
    ancestors = compiler.ancestors(owner.type)
    if (any(field_name in compiler.kinds[ancestor].private_fields for ancestor in ancestors if ancestor in compiler.kinds)
            or field_name in compiler.forgettable_fields(owner.type)):
        sentence.fail(f"Reality tests cannot inspect private or forgettable {kind.word} fields.")
    if field_type not in ("number", "money", "text", "percent", "yes or no", "date", "time") and field_type not in compiler.choice_sets:
        sentence.fail(f"Reality tests cannot inspect {compiler.describe(field_type)} values.")
    if value.type != field_type or not value.literal:
        sentence.fail(f"The compared value must be a literal of the field's exact type, {compiler.describe(field_type)}.")
    if value.protected or value.protected_from or value.integrity == "opinion":
        sentence.fail("A reality condition cannot use protected or opinion data.")
    origin = f"{kind.word}'s {field_name} in a saved reality"
    return owner, field_name, value.fn(None), "unverified", origin, frozenset(((owner.type, field_name),))


def _with_end(line, tokens):
    if tokens and tokens[-1].kind == "END":
        return tokens
    end = tokens[-1].end if tokens else len(line.text)
    return list(tokens) + [Token("END", "", end)]


def _parse_action_row(compiler, line):
    from .compiler import Sentence
    sentence = Sentence(line)
    label = sentence.next()
    if label.kind != "STRING" or type(label.value) is not str or not label.value:
        sentence.fail('An action label is plain quoted text, such as "Contact customer".')
    sentence.expect_word("requires")
    field_start = sentence.i
    to = next((i for i in range(field_start, len(sentence.toks)) if sentence.toks[i].is_word("to")), None)
    if to is None or to == field_start:
        sentence.fail('State the condition as "requires the <field> of <thing> to be <value>".')
    field_part = sentence.toks[field_start:to]
    sentence.i = to
    sentence.expect_word("to")
    sentence.expect_word("be")
    value_part = sentence.toks[sentence.i:]
    if not value_part or value_part[0].kind == "END":
        sentence.fail("State a literal value after 'to be'.")
    owner, field_name, expected, integrity, integrity_from, field_deps = _parse_field_test(
        compiler, line, field_part + [Token("WORD", "is", field_part[-1].end)] + value_part, "is",
    )
    return label.value, owner.fn, field_name, expected, integrity, integrity_from, field_deps


def compile_actions(compiler, lines, index):
    from .compiler import LIST, Sentence
    line = lines[index]
    compiler.line = line
    sentence = Sentence(line)
    _top_level_only(compiler, sentence)
    sentence.expect_word("let")
    sentence.eat_word("the")
    names = []
    while not sentence.at_words("be", "the"):
        if sentence.at_end():
            sentence.fail("Name the action list.")
        names.append(sentence.next())
    compiler.check_new_name(sentence, names, "a name")
    name = " ".join(token.low for token in names)
    compiler.name_is_new(sentence, name, names[0], local=compiler.scope is not compiler.globals)
    compiler.not_an_adjective(sentence, names, "the name of a variable")
    sentence.expect_word("be")
    sentence.expect_word("the")
    sentence.expect_word("actions")
    sentence.expect_word("appropriate")
    sentence.expect_word("in")
    sentence.expect_word("every")
    sentence.expect_word("reality")
    sentence.expect_word("in")
    reality_tokens = []
    while not sentence.at_end():
        reality_tokens.append(sentence.next())
    reality_name = " ".join(token.low for token in reality_tokens)
    reality_binding = compiler.scope.find(reality_name)
    if reality_binding is None or reality_binding.type != REALITY_SET:
        sentence.fail(f'"{reality_name}" is not a bounded reality set.')
    reality_binding.reads += 1
    compiler.needs_block(sentence, True)
    if not line.children:
        sentence.fail("List at least one candidate action underneath the heading.")
    if len(line.children) > MAX_ACTIONS:
        sentence.fail(f"An action catalog can list at most {MAX_ACTIONS} candidates.")
    declarations = []
    labels = set()
    query_integrity = reality_binding.integrity
    query_integrity_from = reality_binding.integrity_from
    query_field_deps = reality_binding.field_deps
    for child in line.children:
        compiler.line = child
        if compiler.linting(child):
            compiler.lint.capital(child)
        if child.children:
            Sentence(child).fail("A candidate action contains conditions, not executable steps.")
        label, owner_fn, field_name, expected, integrity, integrity_from, field_deps = _parse_action_row(compiler, child)
        if label in labels:
            Sentence(child).fail("Candidate action labels must be unique.")
        labels.add(label)
        declarations.append((label, owner_fn, field_name, expected))
        from . import _policy_syntax
        query_integrity, query_integrity_from = _policy_syntax.min_integrity(
            query_integrity, query_integrity_from, integrity, integrity_from,
        )
        query_field_deps = query_field_deps | field_deps
    step = _bind(compiler, sentence, name, names, LIST + "text", line,
                 lambda env, declarations=tuple(declarations), slot=reality_binding.slot:
                     [action.label for action in _safe_actions(env, slot, declarations)],
                 "the actions safe in every remaining reality", integrity=query_integrity,
                 integrity_from=query_integrity_from, field_deps=query_field_deps)
    return index + 1, step


def _safe_actions(env, reality_slot, declarations):
    actions = tuple(CandidateAction(label, (FieldIs(owner_fn(env).serial, field, value),))
                    for label, owner_fn, field, value in declarations)
    return appropriate_in_all(env.get(reality_slot), actions)


def _bind(compiler, sentence, name, name_tokens, type_, line, value_fn, reason,
          *, integrity="verified", integrity_from=None, field_deps=frozenset()):
    from .compiler import Binding
    compiler.kind_named(sentence, name, type_, (name_tokens[0].col, name_tokens[-1].end), "variable")
    compiler.made(name, "a variable", line)
    slot = compiler.slot(name, compiler.unit) if compiler.scope is compiler.globals else name
    binding = Binding(name, type_, let=True, slot=slot, integrity=integrity, integrity_from=integrity_from)
    binding.field_deps = field_deps
    from . import _policy_syntax
    _policy_syntax.mark_binding_integrity_from_pc(compiler, binding)
    if compiler.scope is compiler.globals:
        binding.unit = compiler.unit
    compiler.scope.names[slot] = binding
    compiler.declare("variable", name, line, (name_tokens[0].col, name_tokens[-1].end - name_tokens[0].col),
                     lambda binding=binding: binding.reads > 0, type_=type_)
    step = lambda env, slot=slot, value_fn=value_fn: env.vars.__setitem__(slot, value_fn(env))
    step.sym = SOpaque(reason, line)
    return step


def _top_level_only(compiler, sentence):
    if compiler.verb is not None or compiler.workout is not None:
        sentence.fail("Bounded reality declarations and updates belong at the top level.", teach="top_level")
