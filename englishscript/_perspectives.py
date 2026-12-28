from __future__ import annotations

from dataclasses import dataclass

from ._reasons import fullest
from .runtime import RecordValue, alive, fmt


@dataclass(frozen=True)
class ClaimTarget:
    speaker: object
    subject: object
    member_kind: str
    member: str
    value_type: str
    value: object
    adjective: object = None

    @property
    def key_kind(self):
        return "adjective" if self.adjective is not None else "field"


def _end(s):
    return s.toks[-1]


def _fragment(c, s, tokens):
    from .compiler import Sentence
    sentence = Sentence(s.line, list(tokens) + [_end(s)])
    value = c.expr(sentence)
    if not sentence.at_end():
        sentence.fail("This part needs to be one value.", teach="sentence_form")
    return value


def assertion_ahead(c, s):
    if not s.at_words("according", "to"):
        return False
    comma = next((index for index in range(s.i + 2, len(s.toks) - 1) if s.toks[index].is_punct(",")), None)
    if comma is None or comma + 1 >= len(s.toks) - 1:
        return False
    return any(token.is_word("is") for token in s.toks[comma + 1:-1])


def _speaker_and_comma(c, s):
    from .compiler import Sentence
    s.expect_word("according")
    s.expect_word("to")
    comma = next((index for index in range(s.i, len(s.toks) - 1) if s.toks[index].is_punct(",")), None)
    if comma is None:
        s.fail('After "According to" comes a speaker and a comma.', teach="sentence_form")
    speaker_sentence = Sentence(s.line, list(s.toks[s.i:comma]) + [_end(s)])
    speaker = c.expr(speaker_sentence)
    if not speaker_sentence.at_end():
        speaker_sentence.fail("Name one speaker here.", teach="sentence_form")
    c.need(speaker_sentence, speaker)
    if speaker.type not in c.kinds or c.kinds[speaker.type].is_record:
        s.fail_span("An account belongs to a speaker who is a thing.", speaker.span, teach="fit")
    s.i = comma + 1
    return speaker


def _stored_member(c, s, left):
    target = left.target
    if target is None or target[0] != "field":
        s.fail_span("An account names one stored property of a thing.", left.span, teach="unknown_property")
    subject, name, kind = target[1], target[2], target[3]
    if kind.is_record or name not in kind.fields:
        s.fail_span("An account names a stored property of a thing.", left.span, teach="unknown_property")
    return subject, kind, name, kind.fields[name]


def _inherit_claim_metadata(c, result, subject_type, member_kind=None, member=None):
    metadata = [entry for entry in c.perspective_claim_metadata
                if entry[1] == subject_type
                and (member_kind is None or entry[2] == member_kind)
                and (member is None or entry[3] == member)
                and c.can_see(entry[0], entry[1])]
    if metadata:
        result.role_deps = result.role_deps | frozenset().union(*(entry[8] for entry in metadata))
        result.global_deps = result.global_deps | frozenset().union(*(entry[9] for entry in metadata))
        result.source_deps = result.source_deps | frozenset().union(*(entry[10] for entry in metadata))
        result.call_deps = result.call_deps | frozenset().union(*(entry[11] for entry in metadata))
        protected = next((entry[5] for entry in metadata if entry[4]), None)
        if protected is not None:
            result.protected = True
            result.protected_from = protected
    result.integrity = "opinion"
    result.integrity_from = "attributed accounts"
    return result


def _read_claim_body(c, s, speaker):
    from .compiler import YES_NO, is_opt, policy_syntax
    from .prover import SAttributedClaim, SConst, SSeq

    left = c.primary(s)
    if not s.at_word("is"):
        s.fail('After the speaker and comma comes a stored property or an adjective assertion.', teach="sentence_form")
    is_token = s.next()
    negated = bool(s.eat_word("not"))
    if left.type in c.kinds and not c.kinds[left.type].is_record \
            and (left.target is None or left.target[0] != "field"):
        adjective_token = s.next()
        adj = c.kinds[left.type].adjectives.get(adjective_token.low) if adjective_token.kind == "WORD" else None
        if adj is None or not adj.stored:
            c.hidden_adjective(s, adjective_token, c.kinds[left.type])
            s.fail(f'"{adjective_token.text}" is not a stored adjective of {c.describe(left.type)}.', adjective_token,
                   teach="unknown_adjective")
        if not s.at_end():
            s.fail("An attributed assertion contains one adjective.", teach="sentence_form")
        subject = left
        K = c.kinds[left.type]
        expected = not negated
        typ = YES_NO
        value_fn = lambda env, value=expected: value
        prop_name = adj.name
        private = bool(adj.protected)
        key_kind = "adjective"
        value = None
    else:
        if negated:
            s.fail('For a property, write its opposing value after "is"; "not" belongs to an adjective.',
                   is_token, teach="sentence_form")
        subject, K, prop_name, typ = _stored_member(c, s, left)
        if prop_name in c.forgettable_fields(subject.type):
            s.fail_span("A claim cannot be recorded about a forgettable property.", left.span, teach="privacy")
        value = c.expr(s)
        if not is_opt(value.type) and value.type != "nothing":
            c.need(s, value)
        value = c.settled(s, value, typ)
        value, ref_check = c.wrap_for_refinement(s, value, typ)
        if not c.fits(value.type, typ):
            s.fail_span(f"{value.text.capitalize()} is {c.describe(value.type)}, but this property is {c.describe(typ)}.",
                        value.span, teach="fit")
        if not s.at_end():
            s.fail("An attributed assertion contains one property value.", teach="sentence_form")
        value_fn = value.fn
        private = prop_name in K.private_fields
        key_kind = "field"
    if key_kind == "adjective":
        ref_check = None
    c.no_change_here(s, "record an attributed claim")
    policy_syntax.check_pc_mutation(c, s, False, "an attributed claim", span=(is_token.col, is_token.end))
    c.record_atomic_mutation(is_global=True)
    c.affects("set", ("beliefs", subject.type, key_kind, prop_name))
    sname = speaker.fn
    tname = subject.fn
    prop_type = typ
    line = s.line
    value_protected = bool(getattr(value, "protected", False)) or private
    protected_from = getattr(value, "protected_from", None) or (f'{K.word} {prop_name}' if private else None)
    c.note_lasting_roles(getattr(value, "role_deps", frozenset()))
    if (getattr(value, "protected_from", "") or "").startswith("forgettable field "):
        s.fail_span("A forgettable value cannot be retained in an attributed claim.",
                    value.span, teach="privacy")
    if value_protected and not private:
        s.fail_span("A confidential value cannot be recorded in a public account property.",
                    value.span if key_kind == "field" else subject.span, teach="privacy")
    if c.trying and getattr(c, "perspective_try_claim_stack", None):
        for claim_lines in c.perspective_try_claim_stack:
            claim_lines.append(s.line)
    if c.verb is not None:
        c.verb.perspective_claim_line = s.line
    integrity = getattr(value, "integrity", "verified")
    integrity_from = getattr(value, "integrity_from", None)
    role_deps = getattr(value, "role_deps", frozenset())
    global_deps = getattr(value, "global_deps", frozenset())
    source_deps = getattr(value, "source_deps", frozenset())
    call_deps = getattr(value, "call_deps", frozenset())
    c.perspective_claim_metadata.append((c.unit, subject.type, key_kind, prop_name,
                                        value_protected, protected_from, integrity, integrity_from,
                                        role_deps, global_deps, source_deps, call_deps))

    def step(env):
        sp = alive(sname(env))
        obj = alive(tname(env))
        actual = value_fn(env)
        key = (id(sp), id(obj), key_kind, prop_name)
        world = env.world
        world.belief_clock += 1
        world.beliefs[key] = (sp, actual, world.belief_clock, prop_type,
                              (value_protected, protected_from, integrity, integrity_from,
                               role_deps, global_deps, source_deps, call_deps))
        world.changed = True
    step.line = line
    claim_value = value.sym if key_kind == "field" else SConst(expected, YES_NO)
    claim = SAttributedClaim(speaker.sym, subject.sym, key_kind, prop_name, claim_value, line)
    step.sym = SSeq((ref_check, claim)) if ref_check is not None else claim
    return c.changing(step)


def assertion(c, s):
    speaker = _speaker_and_comma(c, s)
    result = _read_claim_body(c, s, speaker)
    s.i = len(s.toks) - 1
    c.end(s)
    return result


def query_ahead(c, s):
    if not s.at_words("according", "to"):
        return False
    comma = next((index for index in range(s.i + 2, len(s.toks) - 1) if s.toks[index].is_punct(",")), None)
    return comma is not None and comma + 1 < len(s.toks) - 1


def query(c, s):
    from .compiler import Expr, opt
    from .prover import SAttributedValue, SUnknown

    speaker = _speaker_and_comma(c, s)
    start = s.toks[0].col
    target = c.primary(s)
    subject, K, name, type_ = _stored_member(c, s, target)
    key_kind = "field"
    sf, tf = speaker.fn, subject.fn
    def found(env):
        sp = alive(sf(env))
        obj = alive(tf(env))
        record = env.world.beliefs.get((id(sp), id(obj), key_kind, name))
        return None if record is None else record[1]
    result = Expr(opt(type_), found)
    result.text = s.line.text[start:s.prev_end(start)]
    result.span = (start, s.prev_end(start))
    result.sym = (SUnknown(result.type, "an attributed account read in a recorded rule may depend on prior runtime claims")
                  if c.recorders else
                  SAttributedValue(speaker.sym, subject.sym, key_kind, name, result.type))
    c.propagate_presence_privacy(result, speaker, subject)
    _inherit_claim_metadata(c, result, subject.type, key_kind, name)
    private = name in K.private_fields or result.protected
    if private:
        result.protected = True
        result.protected_from = f'{K.word} {name}'
    c.affects(None, ("beliefs", subject.type, key_kind, name))
    return result


def _subject_member(c, s, *, allow_adjective=False):
    from .compiler import YES_NO
    left = c.primary(s)
    if s.at_word("is"):
        if not allow_adjective:
            s.fail('A disagreement about an adjective says "whether <thing> is <adjective>".', teach="sentence_form")
        s.next()
        negated = bool(s.eat_word("not"))
        token = s.next()
        adj = c.kinds[left.type].adjectives.get(token.low) if left.type in c.kinds and token.kind == "WORD" else None
        if adj is None or not adj.stored:
            s.fail("This disagreement needs a declared stored adjective.", token, teach="unknown_adjective")
        return left, c.kinds[left.type], adj.name, YES_NO, "adjective", not negated, adj
    subject, K, name, typ = _stored_member(c, s, left)
    return subject, K, name, typ, "field", None, None


def _bound_thing_length(c, s, start):
    offset = start - s.i
    consumed = 0
    while s.peek(offset).is_word("the", "a", "an"):
        offset += 1
        consumed += 1
    match = c.match_words(s, c.scope.visible(), offset)
    if match is None:
        named = c.match_words(s, c.names, offset)
        return consumed + named[1] if named else None
    binding = c.scope.find(match[0])
    if binding is None or binding.type not in c.kinds or c.kinds[binding.type].is_record:
        return None
    return consumed + match[1]


def disagree_ahead(c, s):
    first_length = _bound_thing_length(c, s, s.i)
    if first_length is None:
        return False
    and_index = s.i + first_length
    if not s.peek(and_index - s.i).is_word("and"):
        return False
    second_start = and_index + 1
    second_length = _bound_thing_length(c, s, second_start)
    if second_length is None:
        return False
    return s.peek(second_start + second_length - s.i).is_word("disagree") and \
        s.peek(second_start + second_length + 1 - s.i).is_word("about")


def disagree(c, s):
    from .compiler import Expr
    from .prover import SAttributedValue, SCmp, SBool, SConst, SUnknown

    start = s.i
    disagree_index = next(i for i in range(s.i, len(s.toks) - 1) if s.toks[i].is_word("disagree"))
    and_index = next((i for i in range(s.i + 1, disagree_index) if s.toks[i].is_word("and")), None)
    if and_index is None:
        s.fail('Name two speakers as "<speaker> and <speaker> disagree about ...".', teach="sentence_form")
    first = _fragment(c, s, s.toks[s.i:and_index])
    second = _fragment(c, s, s.toks[and_index + 1:disagree_index])
    for speaker in (first, second):
        c.need(s, speaker)
        if speaker.type not in c.kinds or c.kinds[speaker.type].is_record:
            s.fail_span("An account belongs to a speaker who is a thing.", speaker.span, teach="fit")
    s.i = disagree_index + 1
    s.expect_word("about")
    adjective = bool(s.eat_word("whether"))
    subject, K, name, typ, member_kind, expected, adj = _subject_member(c, s, allow_adjective=adjective)
    if adjective and member_kind != "adjective":
        s.fail('After "whether" comes one stored adjective proposition.', teach="sentence_form")
    if (not s.at_end() and not s.peek().is_punct(",")
            and not s.peek().is_word("and", "or")):
        s.fail("A disagreement names one property or adjective.", teach="sentence_form")
    sf, tf = first.fn, second.fn
    objf = subject.fn
    query_key = ("adjective" if member_kind == "adjective" else "field", name)
    def found(env):
        a = alive(sf(env))
        b = alive(tf(env))
        obj = alive(objf(env))
        beliefs = env.world.beliefs
        av = beliefs.get((id(a), id(obj), *query_key))
        bv = beliefs.get((id(b), id(obj), *query_key))
        return av is not None and bv is not None and av[1] != bv[1]
    result = Expr("truth", found)
    result.text = s.line.text
    result.span = (s.toks[start].col, s.prev_end(s.toks[start].col))
    first_value = SAttributedValue(first.sym, subject.sym, *query_key, typ)
    second_value = SAttributedValue(second.sym, subject.sym, *query_key, typ)
    first_present = SAttributedValue(first.sym, subject.sym, *query_key, "yes or no", True)
    second_present = SAttributedValue(second.sym, subject.sym, *query_key, "yes or no", True)
    result.sym = (SUnknown("truth", "speaker accounts in a recorded rule may depend on prior runtime claims")
                  if c.recorders else
                  SBool("and", (SCmp("==", first_present, SConst(True, "yes or no")),
                                SCmp("==", second_present, SConst(True, "yes or no")),
                                SCmp("!=", first_value, second_value))))
    c.propagate_presence_privacy(result, first, second, subject)
    if name in K.private_fields or (adj is not None and adj.protected):
        result.protected = True
        result.protected_from = f'{K.word} {name}'
    _inherit_claim_metadata(c, result, subject.type, *query_key)
    c.affects(None, ("beliefs", subject.type, *query_key))
    return result


def believes_ahead(c, s):
    speaker_length = _bound_thing_length(c, s, s.i)
    if speaker_length is None:
        return False
    return s.peek(speaker_length).is_word("believes")


def believes(c, s):
    from .compiler import Expr, is_opt
    from .prover import SAttributedValue, SBool, SCmp, SConst, SUnknown

    index = next(i for i in range(s.i, len(s.toks) - 1) if s.toks[i].is_word("believes"))
    speaker = _fragment(c, s, s.toks[s.i:index])
    if speaker.type not in c.kinds or c.kinds[speaker.type].is_record:
        s.fail_span("A belief belongs to a speaker who is a thing.", speaker.span, teach="fit")
    s.i = index + 1
    subject, K, name, typ, member_kind, expected, adj = _subject_member(c, s, allow_adjective=True)
    if member_kind == "field":
        if not s.at_word("is"):
            s.fail('After a property comes "is" and its value.', teach="sentence_form")
        s.next()
        value = c.expr(s)
        if not is_opt(value.type) and value.type != "nothing":
            c.need(s, value)
        value = c.settled(s, value, typ)
        value, _ = c.wrap_for_refinement(s, value, typ)
        if not c.fits(value.type, typ):
            s.fail_span(f"{value.text.capitalize()} is {c.describe(value.type)}, but this property is {c.describe(typ)}.",
                        value.span, teach="fit")
        value_fn = value.fn
        value_sym = value.sym
    else:
        value_fn = lambda env, value=expected: value
        value_sym = None
    if not s.at_end():
        s.fail("A belief question names one property or adjective.", teach="sentence_form")
    sf, of = speaker.fn, subject.fn
    member_key = (member_kind, name)
    def found(env):
        sp = alive(sf(env))
        obj = alive(of(env))
        record = env.world.beliefs.get((id(sp), id(obj), *member_key))
        return record is not None and record[1] == value_fn(env)
    result = Expr("truth", found)
    result.text = s.line.text
    result.span = (s.toks[0].col, s.prev_end(s.toks[0].col))
    claimed = SAttributedValue(speaker.sym, subject.sym, *member_key, typ)
    present = SAttributedValue(speaker.sym, subject.sym, *member_key, "yes or no", True)
    expected_sym = value_sym if member_kind == "field" else SConst(expected, "yes or no")
    result.sym = (SUnknown("truth", "speaker accounts in a recorded rule may depend on prior runtime claims")
                  if c.recorders else
                  SBool("and", (SCmp("==", present, SConst(True, "yes or no")),
                                SCmp("==", claimed, expected_sym))))
    c.propagate_presence_privacy(result, speaker, subject, *( (value,) if member_kind == "field" else () ))
    if name in K.private_fields or (adj is not None and adj.protected):
        result.protected = True
        result.protected_from = f'{K.word} {name}'
    _inherit_claim_metadata(c, result, subject.type, *member_key)
    c.affects(None, ("beliefs", subject.type, *member_key))
    return result


def ensure_account_kind(c, s):
    from .compiler import Kind
    """The kind of the accounts this file asks for. Each file has its own, as with any word that isn't shared."""
    key = "\0perspectives:account" + ("" if c.unit is c.main else f":{c.unit.name}")
    if key in c.kinds:
        return key
    collision = c.nouns.clash("account", c.unit)
    if collision is not None:
        s.fail('"account" is already a domain kind; attributed account records use that name.', teach="taken")
    kind = Kind(key, "accounts", None, word="account", is_record=True)
    kind.unit = c.unit
    kind.fields.update({"speaker": "\0thing", "property": "text", "member kind": "text",
                        "claimed value": "text", "recorded at": "number"})
    kind.private_fields = set()
    c.kinds[key] = kind
    c.nouns["account"] = (key, False)
    c.nouns["accounts"] = (key, True)
    c.member_names.update(kind.fields)
    return key


def accounts_ahead(c, s):
    return s.at_words("the", "accounts", "of")


def accounts(c, s):
    from .compiler import Expr, LIST
    from .prover import SUnknown
    from .runtime import fmt

    key = ensure_account_kind(c, s)
    start = s.peek().col
    s.next()
    s.next()
    s.next()
    subject = c.expr(s)
    c.need(s, subject)
    if subject.type not in c.kinds or c.kinds[subject.type].is_record:
        s.fail_span("Accounts are about a thing, not a record or value.", subject.span, teach="fit")
    tf = subject.fn
    def found(env):
        target = alive(tf(env))
        result = []
        for (_, target_id, member_kind, name), (speaker, value, when, typ, metadata) in env.world.beliefs.items():
            if target_id != id(target):
                continue
            result.append(RecordValue(key, (
                ("speaker", speaker), ("property", name), ("member kind", member_kind),
                ("claimed value", fmt(value, typ)), ("recorded at", when),
            )))
        return tuple(result)
    result = Expr(LIST + key, found)
    result.text = s.line.text[start:s.prev_end(start)]
    result.span = (start, s.prev_end(start))
    result.sym = SUnknown(result.type, "attributed accounts are runtime data")
    c.propagate_privacy(result, subject)
    kind = c.kinds[subject.type]
    private = any(name in kind.private_fields for name in kind.fields)
    private = private or any(getattr(adjective, "protected", False) for adjective in kind.adjectives.values())
    if private:
        result.protected = True
        result.protected_from = f'{kind.word} account'
    _inherit_claim_metadata(c, result, subject.type)
    if result.protected:
        result.protected_from = fullest((result.protected_from, f'{kind.word} account'))
    c.affects(None, ("beliefs", subject.type))
    return result
