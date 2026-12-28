from dataclasses import dataclass
import textwrap

from .lexer import EnglishError


@dataclass(frozen=True)
class Candidate:
    name: str
    target: str
    source: str
    line: object
    proc: object = None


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
        conditional = toks[idx].is_word('only') and toks[idx + 1].is_word('when')
        if toks[idx].is_word('for') or conditional:
            head = toks[start:idx]
            if head and all(token.kind == 'WORD' for token in head):
                name = ' '.join(token.low for token in head)
                if name in revision_names:
                    return name, not conditional
    return '', False


def _match_let_query(toks, start):
    for words, key, val_type, label in _QUERY_FORMS:
        span = len(words)
        for i in range(start + 1, len(toks) - span - 1):
            if toks[i].is_word('be') and toks[i + 1].is_word('the'):
                if all(toks[i + 2 + offset].is_word(word) for offset, word in enumerate(words)):
                    return key, words, val_type, label
    return None


def _replace_chapter_ahead(compiler, s):
    if not s.at_words('replace', 'the'):
        return False
    if compiler.verbs_ahead(s):
        s.fail('This chapter replacement could also be a user verb. Rename one so it reads one way.',
               teach='ambiguous_name')
    return any(tok.is_word('chapter') for tok in s.toks[s.i + 2:-1])


def _resolve_chapter(compiler, s, words):
    if not words or any(tok.kind != 'WORD' for tok in words):
        s.fail('Name one imported chapter.', teach='chapter')
    name = ' '.join(tok.low for tok in words)
    found = None
    for unit in getattr(compiler, 'chapters', {}).values():
        uname = getattr(unit, 'name', '') or ''
        stem = uname.rsplit('/', 1)[-1].rsplit('\\', 1)[-1]
        if stem.lower().endswith('.english'):
            stem = stem[:-len('.english')]
        cand = ' '.join(stem.replace('_', ' ').replace('-', ' ').casefold().split())
        if cand == name or uname.casefold() == name:
            found = (name, unit)
            break
    if found is None:
        s.fail(f'No imported chapter is named "{name}".', words[0], teach='chapter')
    return found


def ahead(compiler, s):
    if _checked_rule_ahead(compiler, s):
        return True
    if _replace_chapter_ahead(compiler, s):
        return True
    revision_names = getattr(compiler, '_authored_revisions', {})
    if s.at_words('install', 'the', 'best', 'revision', 'of'):
        if compiler.verbs_ahead(s):
            s.fail('This revision action could also be a user verb. Rename one so it reads one way.',
                   teach='ambiguous_name')
        return True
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


def _top(compiler, s, *, writing=False):
    if (compiler.scope is not compiler.globals or compiler.unit is not compiler.main and not writing
            or compiler.trying or compiler.verb is not None or compiler.workout is not None):
        s.fail('Revision and checked-rule actions belong at the top level of the entry program.', teach='top_level',
               hint=None if compiler.unit is compiler.main else
               'A chapter may only write revisions of its own verbs: "A revision called <name> for <verb>:".')


def _offered(compiler, proc):
    """Has the chapter that teaches this verb written a revision of it for the program to install?"""
    return compiler.unit is compiler.main and any(
        candidate.target == proc.verb and candidate.line.unit is proc.unit
        for candidate in getattr(compiler, '_authored_revisions', {}).values())


def _check_offered(compiler, s, candidate):
    unit = getattr(candidate.line, 'unit', None)
    if unit is None or unit is compiler.main:
        return
    proc = compiler.procs.get(candidate.target)
    if proc is None or proc.unit is not unit:
        s.fail(f'"{candidate.name}" is a revision of "{candidate.target}", and this file can\'t say that verb.',
               hint=f'Use {unit.title}, and let it share "{candidate.target}".', teach='unknown_verb')


def _target(compiler, s, words, *, for_rule=False, allow_live=False, writing=False):
    if not words or any(token.kind != 'WORD' for token in words):
        s.fail('Name one directly visible rewritable target.', teach='unknown_verb')
    if allow_live and len(words) >= 3 and words[0].is_word('the') and words[-1].is_word('chapter'):
        key, _unit = _resolve_chapter(compiler, s, words[1:-1])
        return ('chapter', key)
    name = ' '.join(token.low for token in words)
    if allow_live:
        if name in getattr(compiler, '_live_reactions', {}):
            return ('reaction', name)
        if name in getattr(compiler, '_live_keepers', {}):
            return ('keeper', name)
        if name in compiler.kinds and not compiler.kinds[name].is_record:
            return ('kind', name)
        for kname, K in compiler.kinds.items():
            if not K.is_record and K.word.casefold() == name:
                return ('kind', kname)
    proc = compiler.procs.get(name)
    if proc is None or proc.unit is not compiler.unit and (
            for_rule or writing or not _offered(compiler, proc)):
        s.fail(f'No directly visible entry-program verb is named "{name}".' if compiler.unit is compiler.main else
               f'This chapter teaches no verb named "{name}".', words[0], teach='unknown_verb',
               hint=None if proc is None else
               f'"{name}" is taught in {proc.unit.title}. Only a revision written there can take its place.')
    shapes = getattr(proc, 'shapes', ()) or (proc,)
    takes_rules = for_rule and getattr(shapes[0], 'may_use_checked_rules', False)
    if len(shapes) != 1 or not (takes_rules or getattr(shapes[0], 'may_be_rewritten', False)):
        s.fail(f'"{name}" must have one rewritable verb shape.', words[0], teach='promise_broken')
    return ('verb', name) if allow_live else name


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


def _take_up(world, line):
    """End the turn that changed a revision: the strand that asked for the change goes on with the
    versions now in force, and every other strand keeps the ones it has used."""
    strand = world.strands.current if world.strands is not None else None
    if strand is not None:
        strand.revision_pins.clear()
    world.settle(line)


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
        _take_up(env.world, line)

    step.sym = SRevisionAction(target, revision, line)
    return step


def _install_action(candidate, slot_id, cand_source):
    def install(world):
        from ._revision import offer_revision, restore_revision, revision_record_is_intact, revision_slots_are_intact
        slot = world.revisions.get(slot_id)
        if slot is not None:
            if not revision_slots_are_intact(world):
                return 'The sealed revision slots are damaged.'
            source = textwrap.dedent(cand_source).strip()
            for revision, record in sorted(slot.revisions.items()):
                implementation = record.get('implementation') if isinstance(record, dict) else None
                if implementation is None or textwrap.dedent(implementation.source).strip() != source:
                    continue
                if not revision_record_is_intact(slot, revision, record):
                    return f'Revision {revision} is not certified for "{candidate.target}".'
                return restore_revision(world, slot_id, revision)
        prelude = next(iter(slot.revisions.values()))['type_prelude'] if slot is not None else ''
        result = offer_revision(world, slot_id, cand_source, type_prelude=prelude)
        return result.error

    return install


def _replayed_install(compiler, s, candidate):
    from . import _replay
    from ._live_upgrades import normalize_candidate_source, slot_id_for_target

    verb = candidate.target
    live = (*getattr(compiler, '_live_reactions', {}), *getattr(compiler, '_live_keepers', {}))
    if (candidate.name in getattr(compiler, '_live_shape_specs', {}) or verb in live
            or compiler.procs.get(verb) is None):
        s.fail('Only calls of a rewritable verb can be replayed.', teach='promise_broken')
    slot_id = slot_id_for_target(compiler, verb)
    cand_source = normalize_candidate_source(compiler, verb, candidate.source)
    spec = _replay.compile_block(compiler, s, candidate.name, slot_id, cand_source)
    install = _install_action(candidate, slot_id, cand_source)

    def step(env):
        world = env.world
        if getattr(world.replay_reports, 'compare', False):
            world.replay_reports.append(_replay.compare(world, env, spec))
            return
        report = _replay.decide(world, env, spec)
        world.replay_reports.append(report)
        if not report['accepted']:
            world.revision_rollback_reasons[slot_id] = _replay.rejection(report)
            return
        error = install(world)
        if error:
            raise EnglishError(str(error), spec.line, stage='run', recoverable=True, teach='promise_broken')
        _take_up(world, spec.line)

    from .prover import SRevisionAction
    compiler.record_effect('revision', spec.line)
    compiler.affects('set', ('library', 'revision'))
    step.sym = SRevisionAction(verb, None, spec.line)
    return step


def _best_install(compiler, s):
    from . import _replay
    from ._live_upgrades import normalize_candidate_source, slot_id_for_target

    for word in ('the', 'best', 'revision', 'of'):
        s.expect_word(word, teach='sentence_form')
    verb = _target(compiler, s, _words_until(s, 'only'))
    slot_id = slot_id_for_target(compiler, verb)
    declared = {
        name: (candidate, normalize_candidate_source(compiler, candidate.target, candidate.source))
        for name, candidate in getattr(compiler, '_authored_revisions', {}).items()
        if candidate.source and candidate.target in compiler.procs
        and slot_id_for_target(compiler, candidate.target) == slot_id
    }
    if not declared:
        s.fail(f'No revision of "{verb}" comes before this sentence, so there is nothing to choose from.',
               hint='Write the revisions above it.', teach='unknown')
    spec = _replay.compile_block(compiler, s, None, slot_id, None, best=True)
    spec.candidates.extend((name, source, candidate.line.number) for name, (candidate, source) in declared.items())

    def step(env):
        world = env.world
        report = _replay.choose(world, env, spec)
        world.replay_reports.append(report)
        if getattr(world.replay_reports, 'compare', False):
            report['accepted'] = False
            return
        if not report['accepted']:
            world.revision_rollback_reasons[slot_id] = _replay.verdict(report)
            return
        candidate, source = declared[report['winner']]
        error = _install_action(candidate, slot_id, source)(world)
        if error:
            raise EnglishError(str(error), spec.line, stage='run', recoverable=True, teach='promise_broken')
        _take_up(world, spec.line)

    from .prover import SRevisionAction
    compiler.record_effect('revision', spec.line)
    compiler.affects('set', ('library', 'revision'))
    step.sym = SRevisionAction(verb, None, spec.line)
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


def _keeps_the_charge(compiler, s, target):
    proc = compiler.procs.get(target)
    if proc is None or proc.line is None:
        return

    def charges(line):
        for child in line.children:
            if child.text.strip().lower().startswith('this verb spends '):
                yield child
            yield from charges(child)

    declared = {line.text.strip() for line in charges(proc.line)}
    for line in charges(s.line):
        if line.text.strip() not in declared:
            raise EnglishError(
                f'A revision keeps the charge "{target}" declares, because its callers rely on it. Change the '
                'verb\'s own "This verb spends" sentence to change what a call costs.', line,
                teach='promise_broken',
            )


def statement(compiler, s):
    if s.at_words('admit', 'the', 'checked', 'rule'):
        return _checked_rule_action(compiler, s, 'install')
    if s.at_words('withdraw', 'the', 'checked', 'rule'):
        return _checked_rule_action(compiler, s, 'withdraw')
    if _replace_chapter_ahead(compiler, s):
        _top(compiler, s)
        compiler.needs_block(s, False)
        s.expect_word('replace', teach='sentence_form')
        s.expect_word('the', teach='sentence_form')
        words = _words_until(s, 'chapter')
        chapter_key, unit = _resolve_chapter(compiler, s, words)
        s.expect_word('chapter', teach='chapter')
        s.expect_word('with', teach='sentence_form')
        ftok = s.next()
        if ftok.kind != 'STRING' or not ftok.value.strip():
            s.fail('Give the replacement chapter file in quotes, such as "pricing_v2.english".', ftok, teach='quotes')
        compiler.end(s)
        rep = getattr(compiler, '_replaceable_chapters', None)
        if rep is None:
            rep = compiler._replaceable_chapters = {}
        rep[chapter_key] = unit
        compiler.has_revisions = True
        compiler.has_promises = True
        line = s.line
        file_name = ftok.value

        def do_replace(world):
            from ._live_upgrades import stage_chapter_replace
            return stage_chapter_replace(world, chapter_key, file_name, line)

        return _mutating_step(compiler, s, f'chapter:{chapter_key}', None, do_replace)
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
        target_kind, target = _target(compiler, s, _words_until(s, ''), allow_live=True)
        compiler.end(s)
        slot = compiler.bind_reply(s, name, names, val_type, label)
        from ._live_upgrades import slot_id_for_target
        slot_id = slot_id_for_target(compiler, target) if target_kind in ('verb', 'reaction', 'keeper') else target

        def step(env):
            from fractions import Fraction
            from ._revision import get_last_rollback_reason, get_trial_stats
            if target_kind == 'kind':
                live = getattr(env.world, 'live_upgrades', None)
                sh = live.shapes.get(target) if live is not None else None
                if query_key == 'active_revision':
                    env.vars[slot] = Fraction(sh.active_rev if sh is not None else 1)
                    return
                if query_key == 'rollback_reason':
                    env.vars[slot] = live.rollback_reasons.get(target, '') if live is not None else ''
                    return
                env.vars[slot] = Fraction(0)
                return
            if target_kind == 'chapter':
                live = getattr(env.world, 'live_upgrades', None)
                ch = live.chapters.get(target) if live is not None else None
                if query_key == 'active_revision':
                    env.vars[slot] = Fraction(ch.active_rev if ch is not None else 1)
                    return
                env.vars[slot] = '' if query_key == 'rollback_reason' else Fraction(0)
                return
            entry = env.world.revisions.get(slot_id)
            if entry is None:
                raise EnglishError(f'No revision slot is registered for "{target}".', s.line,
                                   stage='run', recoverable=True, teach='unknown')
            if query_key == 'active_revision':
                env.vars[slot] = Fraction(entry.active_rev)
            elif query_key == 'rollback_reason':
                env.vars[slot] = get_last_rollback_reason(env.world, slot_id)
            else:
                calls, matches, diffs = get_trial_stats(env.world, slot_id)
                idx = {'trial_calls': 0, 'trial_matches': 1, 'trial_differences': 2}[query_key]
                env.vars[slot] = Fraction((calls, matches, diffs)[idx])

        step.sym = SSeq((SRevisionRead(target, s.line),
                         SAssign('var', slot, None, SUnknown(val_type, label), s.line,
                                 name=name, val_type=val_type)))
        return step
    writing = s.at_words('verify', 'a', 'revision', 'called') or s.at_words('a', 'revision', 'called')
    _top(compiler, s, writing=writing)
    if writing:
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
        target_kind, target = _target(compiler, s, _words_until(s, ''), allow_live=True, writing=True)
        if target_kind == 'chapter':
            s.fail('Use "Replace the <name> chapter with \"<file>\"." to replace a chapter.', teach='chapter')
        if target_kind != 'verb':
            _top(compiler, s)
        compiler.end(s)
        registry = getattr(compiler, '_authored_revisions', None)
        if registry is None:
            registry = compiler._authored_revisions = {}
        if name in registry:
            s.fail(f'The revision "{name}" is already declared.', names[0], teach='taken')
        if target_kind == 'kind':
            from ._live_upgrades import declare_shape_revision
            declare_shape_revision(compiler, s, name, target, s.line.children)
            registry[name] = Candidate(name, target, '', s.line)
            return None
        source = _body(s.line.children)
        if not source:
            s.fail('Write the candidate body under this revision.', teach='sentence_form')
        _keeps_the_charge(compiler, s, target)
        registry[name] = Candidate(name, target, source, s.line, compiler.procs.get(target))
        return None
    if s.eat_word('install'):
        if s.at_words('the', 'best', 'revision', 'of'):
            return _best_install(compiler, s)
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
        _check_offered(compiler, s, candidate)
        if s.at_words('only', 'when'):
            return _replayed_install(compiler, s, candidate)
        compiler.needs_block(s, False)
        shape_specs = getattr(compiler, '_live_shape_specs', {})
        if name in shape_specs:
            if is_trial:
                s.fail('A stored shape revision applies to every existing thing at once and cannot run as a partial trial.',
                       s.line, teach='promise_broken')
            compiler.end(s)
            shape_spec = shape_specs[name]

            def install_shape(world):
                from ._live_upgrades import stage_shape_install
                return stage_shape_install(world, shape_spec)

            return _mutating_step(compiler, s, candidate.target, None, install_shape)

        from ._live_upgrades import normalize_candidate_source, slot_id_for_target
        slot_id = slot_id_for_target(compiler, candidate.target)
        cand_source = normalize_candidate_source(compiler, candidate.target, candidate.source)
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
                slot = world.revisions.get(slot_id)
                prelude = next(iter(slot.revisions.values()))['type_prelude'] if slot is not None else ''
                result = start_trial_rollout(
                    world, slot_id, cand_source, share_percent, seed=seed, type_prelude=prelude
                )
                return result.error

            return _mutating_step(compiler, s, candidate.target, None, start_trial)

        compiler.end(s)
        return _mutating_step(compiler, s, candidate.target, None,
                              _install_action(candidate, slot_id, cand_source))
    if s.eat_word('restore'):
        compiler.needs_block(s, False)
        words = []
        while not s.at_end() and not (s.at_words('to', 'revision') or s.at_words('to', 'the', 'original')):
            words.append(s.next())
        target_kind, target = _target(compiler, s, words, allow_live=True)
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

        if target_kind == 'kind':
            def restore_shape(world):
                from ._live_upgrades import stage_shape_restore
                return stage_shape_restore(world, target, revision)

            return _mutating_step(compiler, s, target, revision, restore_shape)

        if target_kind == 'chapter':
            def restore_chapter(world):
                from ._live_upgrades import stage_chapter_restore
                return stage_chapter_restore(world, target, revision)

            return _mutating_step(compiler, s, f'chapter:{target}', revision, restore_chapter)

        from ._live_upgrades import slot_id_for_target
        slot_id = slot_id_for_target(compiler, target)

        def restore(world):
            from ._revision import restore_revision
            return restore_revision(world, slot_id, revision)

        return _mutating_step(compiler, s, target, revision, restore)
    s.fail('I could not read this sentence about a revision.', teach='sentence_form')


def _refused_at(heading, error):
    if error is None:
        return heading, None, 1, None
    waiting = list(heading.children) if error.line is not None else []
    while waiting:
        line = waiting.pop(0)
        if line.text.strip() == error.line.text.strip():
            col = None if error.col is None else error.col - error.line.indent + line.indent
            return line, col, error.width, error.hint
        waiting[:0] = line.children
    return heading, None, 1, error.hint


def finalize(compiler):
    from ._live_upgrades import validate_compiled_program as validate_live, verify_candidate_for_live_target
    from ._revision import _valid_implementation, _verify_revision_candidate
    from ._revision_prelude import helper_prelude_for
    from .pgre import VerbSlot

    validate_live(compiler)
    from ._replay import check_compiled
    check_compiled(compiler)

    shape_specs = getattr(compiler, '_live_shape_specs', {})
    for candidate in getattr(compiler, '_authored_revisions', {}).values():
        if (compiler.globals.find(candidate.name) is not None or compiler.names.get(candidate.name) is not None
                or compiler.workouts.get(candidate.name) is not None or compiler.procs.get(candidate.name) is not None
                or compiler.nouns.get(candidate.name) is not None):
            raise EnglishError(f'The revision name "{candidate.name}" already means something else.',
                               candidate.line, stage='compile', teach='taken')
        if candidate.name in shape_specs:
            continue
        if verify_candidate_for_live_target(compiler, candidate):
            continue
        proc = candidate.proc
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
            line, col, width, hint = _refused_at(candidate.line, getattr(error, 'error', None))
            raise EnglishError(str(error or 'The revision could not be proved.'), line, col, width, hint,
                               stage='compile', teach='promise_broken')
        if getattr(compiler, 'constitutions', ()):
            root_units = set(compiler.constitutions)
            target_proc = shapes[0]
            if target_proc.unit not in root_units:
                governed = {
                    verb for verb, entries in compiler.authority_rules.items()
                    if any(getattr(rule, 'is_constitution', False) for rule in entries)
                }
                if target_proc.verb not in governed and (
                    bool(getattr(target_proc, 'changes_only', None))
                    or bool(getattr(target_proc, 'actual_effects', None))
                    or bool(getattr(target_proc, 'actual_unmocked_effects', None))
                ):
                    raise EnglishError(
                        f'"{target_proc.verb.capitalize()}" changes things or does something outside the program, but has no authority rule in the constitution.',
                        candidate.line, stage='compile', teach='chapter')
