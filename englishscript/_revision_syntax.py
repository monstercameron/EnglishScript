from dataclasses import dataclass
import textwrap

from .lexer import EnglishError


@dataclass(frozen=True)
class Candidate:
    name: str
    target: str
    source: str
    line: object


_QUERY_FORMS = (
    (('active', 'revision', 'of'), 'active_revision', 'number', 'the active revision'),
    (('trial', 'calls', 'of'), 'trial_calls', 'number', 'the trial calls'),
    (('trial', 'matches', 'of'), 'trial_matches', 'number', 'the trial matches'),
    (('trial', 'differences', 'of'), 'trial_differences', 'number', 'the trial differences'),
    (('last', 'rollback', 'reason', 'of'), 'rollback_reason', 'text', 'the last rollback reason'),
)


def _checked_rule_ahead(compiler, s):
    if not (s.at_words('admit', 'the', 'checked', 'rule')
            or s.at_words('withdraw', 'the', 'checked', 'rule')):
        return False
    if compiler.verbs_ahead(s):
        s.fail('This checked-rule action could also be a user verb. Rename one so it reads one way.',
               teach='ambiguous_name')
    return True


def _install_target_name(toks, start, revision_names):
    tail = toks[start:-1]
    if all(token.kind == 'WORD' for token in tail):
        full = ' '.join(token.low for token in tail)
        if full in revision_names:
            return full, False
    for idx in range(start + 1, len(toks) - 2):
        if toks[idx].is_word('for'):
            head = toks[start:idx]
            if head and all(token.kind == 'WORD' for token in head):
                name = ' '.join(token.low for token in head)
                if name in revision_names:
                    return name, True
    return '', False


def _match_let_query(toks, start):
    for words, key, val_type, label in _QUERY_FORMS:
        span = len(words)
        for i in range(start + 1, len(toks) - span - 1):
            if toks[i].is_word('be') and toks[i + 1].is_word('the'):
                if all(toks[i + 2 + offset].is_word(word) for offset, word in enumerate(words)):
                    return key, words, val_type, label
    return None


def ahead(compiler, s):
    if _checked_rule_ahead(compiler, s):
        return True
    revision_names = getattr(compiler, '_authored_revisions', {})
    install_name, _ = _install_target_name(s.toks, s.i + 1, revision_names)
    restore_form = any(
        s.toks[i].is_word('to') and (s.toks[i + 1].is_word('revision')
        or (s.toks[i + 1].is_word('the') and s.toks[i + 2].is_word('original')))
        for i in range(s.i + 1, len(s.toks) - 2)
    )
    if compiler.verbs_ahead(s):
        explicit_verify = s.at_words('verify', 'a', 'revision', 'called')
        explicit_install = s.at_word('install') and bool(install_name)
        explicit_restore = s.at_word('restore') and restore_form
        if explicit_verify or explicit_install or explicit_restore:
            s.fail('This revision action could also be a user verb. Rename one so it reads one way.', teach='ambiguous_name')
        return False
    if s.at_words('verify', 'a', 'revision', 'called'):
        return True
    if (s.line.terminator == ':' and s.at_words('a', 'revision', 'called')
            and any(token.is_word('for') for token in s.toks[s.i + 3:-1])):
        return True
    if s.at_word('install'):
        return bool(install_name)
    if s.at_word('restore'):
        return restore_form
    if s.at_word('let'):
        matched = _match_let_query(s.toks, s.i)
        if matched is not None:
            key = matched[0]
            if key == 'active_revision' and compiler.workouts.get('active revision') is not None:
                s.fail('This active revision could also be your worked-out value. Rename one so it reads one way.',
                       teach='ambiguous_name')
            return True
    return False


def _top(compiler, s):
    if (compiler.scope is not compiler.globals or compiler.unit is not compiler.main
            or compiler.trying or compiler.verb is not None or compiler.workout is not None):
        s.fail('Revision and checked-rule actions belong at the top level of the entry program.', teach='top_level')


def _target(compiler, s, words, *, for_rule=False):
    if not words or any(token.kind != 'WORD' for token in words):
        s.fail('Name one directly visible rewritable verb.', teach='unknown_verb')
    name = ' '.join(token.low for token in words)
    proc = compiler.procs.get(name)
    if proc is None or proc.unit is not compiler.main:
        s.fail(f'No directly visible entry-program verb is named "{name}".', words[0], teach='unknown_verb')
    shapes = getattr(proc, 'shapes', ()) or (proc,)
    takes_rules = for_rule and getattr(shapes[0], 'may_use_checked_rules', False)
    if len(shapes) != 1 or not (takes_rules or getattr(shapes[0], 'may_be_rewritten', False)):
        s.fail(f'"{name}" must have one rewritable verb shape.', words[0], teach='promise_broken')
    return name


def _words_until(s, marker):
    result = []
    while not s.at_end() and not s.at_word(marker):
        result.append(s.next())
    return result


def _body(lines):
    output = []

    def visit(line):
        output.append(line.text)
        for child in line.children:
            visit(child)

    for line in lines:
        visit(line)
    return textwrap.dedent('\n'.join(output)).strip()


def _mutating_step(compiler, s, target, revision, action):
    from .prover import SRevisionAction
    compiler.record_effect('revision', s.line)
    compiler.affects('set', ('library', 'revision'))
    line = s.line

    def step(env):
        if env.world.hold is not None:
            raise EnglishError('A revision cannot be changed while a transaction is held.', line,
                               stage='run', recoverable=True, teach='promise_broken')
        error = action(env.world)
        if error:
            raise EnglishError(str(error), line, stage='run', recoverable=True, teach='promise_broken')
        env.world.settle(line)

    step.sym = SRevisionAction(target, revision, line)
    return step


def _checked_rule_action(compiler, s, operation):
    _top(compiler, s)
    compiler.needs_block(s, False)
    s.expect_word('admit' if operation == 'install' else 'withdraw', teach='sentence_form')
    for word in ('the', 'checked', 'rule'):
        s.expect_word(word, teach='sentence_form')
    name_token = s.next()
    if name_token.kind != 'STRING' or not name_token.value.strip() or name_token.value != name_token.value.strip():
        s.fail('Give the checked rule a non-empty quoted name without outside spaces.', name_token,
               teach='sentence_form')
    s.expect_word('for', teach='sentence_form')
    target = _target(compiler, s, _words_until(s, ''), for_rule=True)
    compiler.end(s)

    def change(world):
        from . import _checked_rules
        getattr(_checked_rules, operation)(world, name_token.value, target)

    return _mutating_step(compiler, s, target, None, change)


def statement(compiler, s):
    if s.at_words('admit', 'the', 'checked', 'rule'):
        return _checked_rule_action(compiler, s, 'install')
    if s.at_words('withdraw', 'the', 'checked', 'rule'):
        return _checked_rule_action(compiler, s, 'withdraw')
    if s.at_word('let') and _match_let_query(s.toks, s.i) is not None:
        from .prover import SAssign, SRevisionRead, SSeq, SUnknown
        compiler.needs_block(s, False)
        matched = _match_let_query(s.toks, s.i)
        query_key, query_words, val_type, label = matched
        s.expect_word('let', teach='let_form')
        s.eat_word('the')
        names = _words_until(s, 'be')
        if not names or any(token.kind != 'WORD' for token in names):
            s.fail(f'Give {label} a name.', teach='let_form')
        compiler.check_new_name(s, names, 'a name')
        name = ' '.join(token.low for token in names)
        is_local = compiler.scope is not compiler.globals
        compiler.name_is_new(s, name, names[0], local=is_local)
        s.expect_word('be', teach='sentence_form')
        s.expect_word('the', teach='sentence_form')
        for word in query_words:
            s.expect_word(word, teach='sentence_form')
        target = _target(compiler, s, _words_until(s, ''))
        compiler.end(s)
        slot = compiler.bind_reply(s, name, names, val_type, label)

        def step(env):
            from fractions import Fraction
            from ._revision import get_last_rollback_reason, get_trial_stats
            entry = env.world.revisions.get(target)
            if entry is None:
                raise EnglishError(f'No revision slot is registered for "{target}".', s.line,
                                   stage='run', recoverable=True, teach='unknown')
            if query_key == 'active_revision':
                env.vars[slot] = Fraction(entry.active_rev)
            elif query_key == 'rollback_reason':
                env.vars[slot] = get_last_rollback_reason(env.world, target)
            else:
                calls, matches, diffs = get_trial_stats(env.world, target)
                idx = {'trial_calls': 0, 'trial_matches': 1, 'trial_differences': 2}[query_key]
                env.vars[slot] = Fraction((calls, matches, diffs)[idx])

        step.sym = SSeq((SRevisionRead(target, s.line),
                         SAssign('var', slot, None, SUnknown(val_type, label), s.line,
                                 name=name, val_type=val_type)))
        return step
    _top(compiler, s)
    if s.at_words('verify', 'a', 'revision', 'called') or s.at_words('a', 'revision', 'called'):
        compiler.needs_block(s, True)
        s.eat_word('verify')
        for word in ('a', 'revision', 'called'):
            s.expect_word(word, teach='sentence_form')
        names = _words_until(s, 'for')
        if not names or any(token.kind != 'WORD' for token in names):
            s.fail('Give the proposed revision a plain name.', teach='sentence_form')
        compiler.check_new_name(s, names, 'a name')
        name = ' '.join(token.low for token in names)
        compiler.name_is_new(s, name, names[0], local=False)
        if compiler.procs.get(name) is not None:
            s.fail(f'The revision name "{name}" is already a verb.', names[0], teach='taken')
        s.expect_word('for', teach='sentence_form')
        target = _target(compiler, s, _words_until(s, ''))
        compiler.end(s)
        source = _body(s.line.children)
        if not source:
            s.fail('Write the candidate verb body under this revision.', teach='sentence_form')
        registry = getattr(compiler, '_authored_revisions', None)
        if registry is None:
            registry = compiler._authored_revisions = {}
        if name in registry:
            s.fail(f'The revision "{name}" is already declared.', names[0], teach='taken')
        registry[name] = Candidate(name, target, source, s.line)
        return None
    if s.eat_word('install'):
        compiler.needs_block(s, False)
        registry = getattr(compiler, '_authored_revisions', {})
        name, is_trial = _install_target_name(s.toks, s.i, registry)
        if not name:
            names = _words_until(s, '')
            compiler.end(s)
            bad = ' '.join(token.low for token in names)
            s.fail(f'No verified revision named "{bad}" is declared before this sentence.', teach='unknown')
        for _ in name.split():
            s.next()
        candidate = registry[name]
        if is_trial:
            s.expect_word('for', teach='sentence_form')
            pct_token = s.next()
            if pct_token.kind == 'PERCENT':
                pct_val = pct_token.value * 100
            elif pct_token.kind == 'NUMBER':
                pct_val = pct_token.value
                s.expect_punct('%', teach='sentence_form')
            else:
                s.fail('Write a whole percentage from 1% to 99%, such as "for 25% of calls."', pct_token, teach='sentence_form')
            if pct_val.denominator != 1 or not 1 <= int(pct_val) <= 99:
                s.fail('A trial rollout share must be a whole percentage from 1% to 99%.', pct_token, teach='count')
            share_percent = int(pct_val)
            s.expect_word('of', teach='sentence_form')
            s.expect_word('calls', teach='sentence_form')
            seed = 0
            if s.eat_word('with'):
                s.expect_word('seed', teach='sentence_form')
                seed_tok = s.next()
                if seed_tok.kind != 'NUMBER' or seed_tok.value.denominator != 1 or seed_tok.value < 0:
                    s.fail('A trial seed must be a non-negative whole number.', seed_tok, teach='count')
                seed = int(seed_tok.value)
            compiler.end(s)

            def start_trial(world):
                from ._revision import start_trial_rollout
                slot = world.revisions.get(candidate.target)
                prelude = next(iter(slot.revisions.values()))['type_prelude'] if slot is not None else ''
                result = start_trial_rollout(
                    world, candidate.target, candidate.source, share_percent, seed=seed, type_prelude=prelude
                )
                return result.error

            return _mutating_step(compiler, s, candidate.target, None, start_trial)

        compiler.end(s)

        def install(world):
            from ._revision import offer_revision, restore_revision, revision_record_is_intact, revision_slots_are_intact
            slot = world.revisions.get(candidate.target)
            if slot is not None:
                if not revision_slots_are_intact(world):
                    return 'The sealed revision slots are damaged.'
                source = textwrap.dedent(candidate.source).strip()
                for revision, record in sorted(slot.revisions.items()):
                    implementation = record.get('implementation') if isinstance(record, dict) else None
                    if implementation is None or textwrap.dedent(implementation.source).strip() != source:
                        continue
                    if not revision_record_is_intact(slot, revision, record):
                        return f'Revision {revision} is not certified for "{candidate.target}".'
                    return restore_revision(world, candidate.target, revision)
            prelude = next(iter(slot.revisions.values()))['type_prelude'] if slot is not None else ''
            result = offer_revision(world, candidate.target, candidate.source, type_prelude=prelude)
            return result.error

        return _mutating_step(compiler, s, candidate.target, None, install)
    if s.eat_word('restore'):
        compiler.needs_block(s, False)
        words = []
        while not s.at_end() and not (s.at_words('to', 'revision') or s.at_words('to', 'the', 'original')):
            words.append(s.next())
        target = _target(compiler, s, words)
        s.expect_word('to', teach='sentence_form')
        if s.eat_word('the'):
            s.expect_word('original', teach='sentence_form')
            revision = 1
        else:
            s.expect_word('revision', teach='sentence_form')
            number = s.next()
            if number.kind != 'NUMBER' or number.value.denominator != 1 or number.value < 1:
                s.fail('A revision number must be a positive whole number.', number, teach='count')
            revision = int(number.value)
        compiler.end(s)

        def restore(world):
            from ._revision import restore_revision
            return restore_revision(world, target, revision)

        return _mutating_step(compiler, s, target, revision, restore)
    s.fail('I could not read this sentence about a revision.', teach='sentence_form')


def finalize(compiler):
    from ._revision import _valid_implementation, _verify_revision_candidate
    from ._revision_prelude import helper_prelude_for
    from .pgre import VerbSlot

    for candidate in getattr(compiler, '_authored_revisions', {}).values():
        if (compiler.globals.find(candidate.name) is not None or compiler.names.get(candidate.name) is not None
                or compiler.workouts.get(candidate.name) is not None or compiler.procs.get(candidate.name) is not None
                or compiler.nouns.get(candidate.name) is not None):
            raise EnglishError(f'The revision name "{candidate.name}" already means something else.',
                               candidate.line, stage='compile', teach='taken')
        proc = compiler.procs.get(candidate.target)
        shapes = getattr(proc, 'shapes', ()) or (proc,)
        contract = getattr(shapes[0], 'revision_contract', None) if len(shapes) == 1 else None
        if contract is None:
            raise EnglishError('This candidate has no sealed rewritable verb.', candidate.line,
                               stage='compile', teach='promise_broken')
        try:
            prelude, _, _ = helper_prelude_for(compiler, shapes[0], candidate.source)
        except ValueError as error:
            raise EnglishError(str(error), candidate.line, stage='compile', teach='promise_broken') from None
        slot = VerbSlot(contract.verb_id, contract, {}, 1)
        implementation, error = _verify_revision_candidate(slot, candidate.source, type_prelude=prelude)
        if error or implementation is None or not _valid_implementation(slot, implementation):
            raise EnglishError(str(error or 'The revision could not be proved.'), candidate.line,
                               stage='compile', teach='promise_broken')
