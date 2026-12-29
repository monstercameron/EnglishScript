from fractions import Fraction
import json
import math
import os
from pathlib import Path
import tempfile
import time

from .lexer import EnglishError
from .runtime import Thing


_TRANSITIONS = {
    'fulfilled': frozenset(('pending', 'overdue')),
    'waived': frozenset(('pending', 'overdue')),
    'overdue': frozenset(('pending',)),
    'escalated': frozenset(('overdue',)),
}

_LEDGER_VERSION = 1
_MAX_LEDGER_BYTES = 4 * 1024 * 1024
_MAX_LEDGER_ITEMS = 10_000
_MAX_ID_LENGTH = 256
_MAX_KIND_LENGTH = 128
_MAX_TIME_BITS = 4096
_OPEN_STATUSES = frozenset(('pending', 'overdue', 'escalated'))


class ObligationLedgerError(ValueError):
    pass


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('The obligation ledger contains a duplicate field.')
        result[key] = value
    return result


def _stable_id(thing, identify):
    if not isinstance(thing, Thing) or thing.removed:
        raise ObligationLedgerError('An obligation refers to a missing party or subject.')
    value = identify(thing)
    if not isinstance(value, str) or not value.strip() or len(value) > _MAX_ID_LENGTH:
        raise ObligationLedgerError('A party or subject needs a bounded stable identity.')
    try:
        value.encode('utf-8')
    except UnicodeError:
        raise ObligationLedgerError('A party or subject identity must be valid UTF-8.') from None
    return value


def _time_pair(value):
    instant = _instant(value)
    if instant.numerator.bit_length() > _MAX_TIME_BITS or instant.denominator.bit_length() > _MAX_TIME_BITS:
        raise ObligationLedgerError('An obligation deadline exceeds the supported exact-time limit.')
    return [str(instant.numerator), str(instant.denominator)]


def _clock_instant(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, Fraction)):
        raise ObligationLedgerError('An obligation clock must be a finite number.')
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ObligationLedgerError('An obligation clock must be a finite number.')
        value = Fraction.from_float(value)
    return _instant(value)


def _runtime_clock(world, explicit=None):
    if explicit is not None:
        return _clock_instant(explicit)
    strands = getattr(world, 'strands', None)
    return _clock_instant(strands.now() if strands is not None else 0)


def _read_time_pair(value):
    if not isinstance(value, list) or len(value) != 2:
        raise ObligationLedgerError('An obligation deadline is malformed.')
    numerator, denominator = value
    if (not isinstance(numerator, str) or not numerator or len(numerator) > 1235
            or not isinstance(denominator, str) or not denominator or len(denominator) > 1235):
        raise ObligationLedgerError('An obligation deadline is malformed.')
    if numerator.startswith('+') or denominator.startswith('+'):
        raise ObligationLedgerError('An obligation deadline is malformed.')
    try:
        n, d = int(numerator), int(denominator)
        instant = Fraction(n, d)
    except (ValueError, ZeroDivisionError):
        raise ObligationLedgerError('An obligation deadline is malformed.') from None
    if (str(instant.numerator) != numerator or str(instant.denominator) != denominator
            or n.bit_length() > _MAX_TIME_BITS or d.bit_length() > _MAX_TIME_BITS):
        raise ObligationLedgerError('An obligation deadline is not a bounded canonical exact time.')
    return instant


def _world_occurrences(world, thing):
    return sum(candidate is thing for group in world.things.values() for candidate in group)


def _world_identity_index(world, identify):
    identities = {}
    seen = set()
    for group in world.things.values():
        for thing in group:
            if (id(thing) in seen or not isinstance(thing, Thing) or thing.removed
                    or thing.kind == 'obligation'):
                continue
            seen.add(id(thing))
            identity = _stable_id(thing, identify)
            previous = identities.get(identity)
            if previous is not None and previous is not thing:
                raise ObligationLedgerError('Two different parties or subjects share a stable identity.')
            identities[identity] = thing
    return identities


def _ledger_document(world, identify, clock_now, wall_now):
    records = []
    identities = _world_identity_index(world, identify)
    for obligation in items(world):
        if not _present(world, obligation):
            raise ObligationLedgerError('The obligation ledger contains an incompatible record.')
        fields = obligation.fields
        status = fields.get('status')
        if status not in _OPEN_STATUSES:
            continue
        kind = fields.get('kind')
        if not isinstance(kind, str) or not kind.strip() or len(kind) > _MAX_KIND_LENGTH:
            raise ObligationLedgerError('An obligation kind is malformed.')
        references = {}
        for field in ('debtor', 'creditor', 'subject'):
            thing = fields.get(field)
            if thing is None and field == 'subject':
                references[field] = None
                continue
            identity = _stable_id(thing, identify)
            if identities.get(identity) is not thing:
                raise ObligationLedgerError('A party or subject has an unstable identity.')
            if _world_occurrences(world, thing) != 1:
                raise ObligationLedgerError('A party or subject is not uniquely present in this world.')
            references[field] = identity
        due_at = _time_pair(_clock_instant(wall_now) + max(_instant(fields.get('due at')) - clock_now, 0))
        records.append({
            'creditor': references['creditor'],
            'debtor': references['debtor'],
            'due_at': due_at,
            'kind': kind,
            'status': status,
            'subject': references['subject'],
        })
        if len(records) > _MAX_LEDGER_ITEMS:
            raise ObligationLedgerError('The obligation ledger exceeds the supported record limit.')
    return {'obligations': records, 'saved_at': _time_pair(wall_now), 'version': _LEDGER_VERSION}


def export_state(world, identify, *, clock_now=None, wall_now=None):
    if not callable(identify):
        raise TypeError('A stable identity function is required.')
    try:
        clock_now = _runtime_clock(world, clock_now)
        wall_now = _clock_instant(time.time() if wall_now is None else wall_now)
        raw = json.dumps(_ledger_document(world, identify, clock_now, wall_now), ensure_ascii=False,
                         sort_keys=True, separators=(',', ':'))
    except ObligationLedgerError:
        raise
    except Exception as error:
        raise ObligationLedgerError(f'The obligation ledger could not be written: {error}') from None
    try:
        raw_size = len(raw.encode('utf-8'))
    except UnicodeError:
        raise ObligationLedgerError('The obligation ledger contains invalid Unicode.') from None
    if raw_size > _MAX_LEDGER_BYTES:
        raise ObligationLedgerError('The obligation ledger exceeds the supported size limit.')
    return raw


def restore_state(world, raw, resolve, identify, *, clock_now=None, wall_now=None):
    if not callable(resolve) or not callable(identify):
        raise TypeError('Stable identity and resolution functions are required.')
    if not isinstance(raw, str):
        raise ObligationLedgerError('The obligation ledger is missing or exceeds the supported size limit.')
    try:
        raw_size = len(raw.encode('utf-8'))
    except UnicodeError:
        raise ObligationLedgerError('The obligation ledger is not valid UTF-8.') from None
    if raw_size > _MAX_LEDGER_BYTES:
        raise ObligationLedgerError('The obligation ledger is missing or exceeds the supported size limit.')
    if '\0obligations' in world.globals.vars:
        raise ObligationLedgerError('This world already has an obligation ledger.')
    world_identities = _world_identity_index(world, identify)
    try:
        document = json.loads(raw, object_pairs_hook=_unique_object)
    except (ValueError, TypeError, RecursionError):
        raise ObligationLedgerError('The obligation ledger is not valid JSON.') from None
    if (not isinstance(document, dict) or set(document) != {'version', 'obligations', 'saved_at'}
            or type(document['version']) is not int or document['version'] != _LEDGER_VERSION
            or not isinstance(document['obligations'], list)
            or len(document['obligations']) > _MAX_LEDGER_ITEMS):
        raise ObligationLedgerError('The obligation ledger has an unsupported format.')
    saved_at = _read_time_pair(document['saved_at'])
    current_wall = _clock_instant(time.time() if wall_now is None else wall_now)
    if current_wall < saved_at:
        raise ObligationLedgerError('The wall clock moved backwards since the obligation ledger was saved.')
    current_clock = _runtime_clock(world, clock_now)
    staged = []
    by_identity = {}
    identities_by_thing = {}
    expected = {'creditor', 'debtor', 'due_at', 'kind', 'status', 'subject'}
    for entry in document['obligations']:
        if not isinstance(entry, dict) or set(entry) != expected:
            raise ObligationLedgerError('An obligation record has an unsupported shape.')
        kind, status = entry['kind'], entry['status']
        if (not isinstance(kind, str) or not kind.strip() or len(kind) > _MAX_KIND_LENGTH
                or status not in _OPEN_STATUSES):
            raise ObligationLedgerError('An obligation record has an unsupported kind or status.')
        deadline = _read_time_pair(entry['due_at'])
        due_at = current_clock + max(deadline - current_wall, 0)
        references = {}
        for field in ('debtor', 'creditor', 'subject'):
            identity = entry[field]
            if identity is None and field == 'subject':
                references[field] = None
                continue
            if not isinstance(identity, str) or not identity.strip() or len(identity) > _MAX_ID_LENGTH:
                raise ObligationLedgerError('An obligation record has a malformed stable identity.')
            if identity not in by_identity:
                try:
                    thing = resolve(identity)
                except Exception:
                    raise ObligationLedgerError('A party or subject could not be safely rebound.') from None
                if (not isinstance(thing, Thing) or thing.removed or _world_occurrences(world, thing) != 1
                        or _stable_id(thing, identify) != identity or world_identities.get(identity) is not thing):
                    raise ObligationLedgerError('A party or subject could not be safely rebound.')
                prior = identities_by_thing.get(id(thing))
                if prior is not None and prior != identity:
                    raise ObligationLedgerError('Two stable identities resolve to the same party or subject.')
                identities_by_thing[id(thing)] = identity
                by_identity[identity] = thing
            references[field] = by_identity[identity]
        staged.append((references, kind, status, due_at))
    if world.things.get('obligation'):
        raise ObligationLedgerError('This world already contains obligations.')
    restored = []
    for references, kind, status, due_at in staged:
        serial = world.new_serial()
        obligation = Thing('obligation', f'obligation {serial}', {
            'debtor': references['debtor'], 'creditor': references['creditor'],
            'kind': kind, 'subject': references['subject'], 'due at': due_at,
            'deadline': due_at, 'status': status,
        }, (status,), serial)
        restored.append(obligation)
    if restored:
        world.things.setdefault('obligation', []).extend(restored)
        world.globals.vars['\0obligations'] = tuple(restored)
        for obligation in restored:
            if world.indexes:
                world.added(obligation)
        world.changed = True
    else:
        world.globals.vars['\0obligations'] = ()
    return len(restored)


class ObligationLedger:
    def __init__(self, path, identify, resolve, *, clock=None, wall_clock=time.time):
        if not callable(identify) or not callable(resolve):
            raise TypeError('Stable identity and resolution functions are required.')
        if (clock is not None and not callable(clock)) or not callable(wall_clock):
            raise TypeError('The obligation clocks must be callable.')
        self.path = Path(path)
        self.identify = identify
        self.resolve = resolve
        self.clock = clock
        self.wall_clock = wall_clock

    def save(self, world):
        clock_now = self.clock(world) if self.clock is not None else None
        raw = export_state(world, self.identify, clock_now=clock_now,
                           wall_now=self.wall_clock()).encode('utf-8') + b'\n'
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.is_symlink():
            raise ObligationLedgerError('The obligation ledger cannot be a symbolic link.')
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.path.parent, prefix=f'.{self.path.name}.',
                                             suffix='.tmp', delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
            temporary = None
        except OSError as error:
            raise ObligationLedgerError(f'The obligation ledger could not be saved: {error}') from None
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass

    def load(self, world):
        if not self.path.exists():
            raise ObligationLedgerError('The obligation ledger is missing.')
        if self.path.is_symlink():
            raise ObligationLedgerError('The obligation ledger cannot be a symbolic link.')
        try:
            with self.path.open('rb') as handle:
                raw = handle.read(_MAX_LEDGER_BYTES + 1)
        except OSError as error:
            raise ObligationLedgerError(f'The obligation ledger could not be read: {error}') from None
        if len(raw) > _MAX_LEDGER_BYTES:
            raise ObligationLedgerError('The obligation ledger exceeds the supported size limit.')
        try:
            text = raw.decode('utf-8')
        except UnicodeError:
            raise ObligationLedgerError('The obligation ledger is not valid UTF-8.') from None
        clock_now = self.clock(world) if self.clock is not None else None
        return restore_state(world, text, self.resolve, self.identify,
                             clock_now=clock_now, wall_now=self.wall_clock())


def ensure(compiler):
    if getattr(compiler, '_obligations_ready', False):
        return
    from .lexer import read_source
    source = ('An obligation has a permanent debtor (thing), a permanent creditor (thing), '
              'a permanent subject (thing, if any), a permanent kind (text), '
              'a permanent deadline (time), and a permanent status (text).\n'
              'An obligation can be pending.\nAn obligation can be overdue.\n'
              'An obligation can be fulfilled.\nAn obligation can be waived.\n'
              'An obligation can be escalated.\n')
    compiler._obligations_ready = True
    previous_line = compiler.line
    try:
        lines = read_source(source, unit=compiler.unit)
        compiler.block(lines, scope=compiler.globals)
        kind = compiler.kinds['obligation']
        for name in ('pending', 'overdue', 'fulfilled', 'waived', 'escalated'):
            kind.kept[('adjective', name)] = lines[0]
    except Exception:
        compiler._obligations_ready = False
        raise
    finally:
        compiler.line = previous_line


def ahead(compiler, s):
    if compiler.verbs_ahead(s):
        return False
    if s.at_word('discharge', 'waive', 'escalate'):
        return getattr(compiler, '_obligations_ready', False) or _described(s, 1)
    return _owes(s.toks[s.i + 2:] if s.at_words('record', 'that') else s.toks[s.i:])


def _owes(tokens):
    for index, token in enumerate(tokens):
        if not token.is_word('owes') or index == 0:
            continue
        for article in range(index + 2, len(tokens) - 2):
            if tokens[article].is_word('a', 'an') and tokens[article + 1].kind == 'WORD':
                if any(t.is_word('within') for t in tokens[article + 2:-1]):
                    return True
    return False


def _described(s, offset=0):
    return (s.peek(offset).is_word('the') and s.peek(offset + 1).kind == 'WORD'
            and s.peek(offset + 2).is_word('obligation')
            and (s.peek(offset + 3).kind == 'END' or s.peek(offset + 3).is_word('for')))


def _described_obligation(compiler, s):
    s.next()
    kind = s.next().low
    s.next()
    subject = None
    if s.eat_word('for'):
        subject = compiler.expr(s)
        compiler.need(s, subject)
    return lambda env: find(env.world, kind, subject.fn(env) if subject is not None else None)


def statement(compiler, s):
    from . import _policy_syntax
    from .compiler import Binding
    from .prover import SOpaque

    ensure(compiler)
    _policy_syntax.check_pc_mutation(compiler, s, False, 'an obligation')
    if compiler.workout is not None:
        s.fail('Working something out cannot change obligations.', teach='working_out')
    compiler.affects('set', ('things', 'obligation'))
    compiler.record_atomic_mutation(kind='obligation', is_global=True)
    if not s.at_word('discharge', 'waive', 'escalate'):
        from ._counterfactual_syntax import record_forbidden_effect
        record_forbidden_effect(compiler, 'obligation', s.line)
        if s.eat_word('record'):
            s.expect_word('that')
        debtor = compiler.expr(s)
        compiler.need(s, debtor)
        s.expect_word('owes')
        creditor = compiler.expr(s)
        compiler.need(s, creditor)
        if not s.eat_word('a', 'an'):
            s.fail('After the creditor, name a kind of obligation.', teach='sentence_form')
        kind = s.next()
        if kind.kind != 'WORD':
            s.fail('Give this obligation a kind.', kind, teach='sentence_form')
        subject = None
        if s.eat_word('for'):
            subject = compiler.expr(s)
            compiler.need(s, subject)
        s.expect_word('within')
        duration = compiler.time_value(s, 'within')
        binding = None
        if s.eat_word('and'):
            s.expect_word('let')
            s.eat_word('the')
            names = []
            while s.peek().kind == 'WORD' and not s.at_word('be'):
                names.append(s.next())
            if not names:
                s.fail('Give the obligation a name.', teach='let_form')
            s.expect_word('be')
            s.expect_word('the')
            s.expect_word('obligation')
            compiler.check_new_name(s, names, 'a name')
            name = ' '.join(token.low for token in names)
            compiler.name_is_new(s, name, names[0], local=compiler.scope is not compiler.globals)
            binding = Binding(name, 'obligation', fixed=True)
            if compiler.scope is compiler.globals:
                binding.unit = compiler.unit
                binding.slot = compiler.slot(name, compiler.unit)
            compiler.scope.names[binding.slot] = binding
        compiler.end(s)
        if not compiler.pc_imagined_stack:
            from ._undo_syntax import cannot_be_taken_back
            cannot_be_taken_back(compiler, s.line, "makes an obligation")
        for value in (debtor, creditor, subject):
            if value is not None:
                if not compiler.is_subkind(value.type, '\0thing'):
                    s.fail_span('An obligation party or subject must be a thing.', value.span, teach='fit')
                if value.protected:
                    s.fail_span('An obligation cannot expose a protected value.', value.span, teach='privacy')
        compiler.timed = compiler.sets_deadlines = True
        def step(env):
            world = env.world
            clock = world.strands.now() if world.strands is not None else 0
            if isinstance(clock, float):
                clock = Fraction.from_float(clock)
            obligation = record(world, debtor.fn(env), creditor.fn(env), kind.low,
                                subject.fn(env) if subject is not None else None,
                                now=clock, within=duration(env))
            if binding is not None:
                env.vars[binding.slot] = obligation
        step.sym = SOpaque('Record an obligation', s.line)
        return step
    action = s.next().low
    if _described(s) and not compiler.match_words(s, compiler.scope.visible(), 1):
        chosen = _described_obligation(compiler, s)
    else:
        target = compiler.expr(s)
        compiler.need(s, target)
        if target.type != 'obligation':
            s.fail_span('This action needs an obligation.', target.span, teach='fit')
        chosen = target.fn
    compiler.end(s)
    status = {'discharge': 'fulfilled', 'waive': 'waived', 'escalate': 'escalated'}[action]
    def step(env):
        transition(env.world, chosen(env), status)
    step.sym = SOpaque(f'{action} an obligation', s.line)
    return step


def _error(message, problem='broken rule'):
    return EnglishError(message, stage='run', recoverable=True, problem=problem)


def _instant(value):
    if isinstance(value, bool) or not isinstance(value, (int, Fraction)):
        raise _error('An obligation deadline must use an exact time.')
    return Fraction(value)


def items(world):
    return world.globals.vars.get('\0obligations', ())


def record(world, debtor, creditor, kind, subject=None, *, now, within):
    start, duration = _instant(now), _instant(within)
    if duration <= 0:
        raise _error('An obligation deadline must be greater than 0.')
    if not isinstance(kind, str) or not kind.strip():
        raise _error('Give this obligation a kind.')
    serial = world.new_serial()
    obligation = Thing('obligation', f'obligation {serial}', {
        'debtor': debtor, 'creditor': creditor, 'kind': kind,
        'subject': subject, 'due at': start + duration, 'deadline': start + duration, 'status': 'pending',
    }, ('pending',), serial)
    world.things.setdefault('obligation', []).append(obligation)
    world.globals.vars['\0obligations'] = items(world) + (obligation,)
    if world.indexes:
        world.added(obligation)
    world.changed = True
    return obligation


def _present(world, obligation):
    return (isinstance(obligation, Thing) and not obligation.removed and obligation.kind == 'obligation'
            and any(item is obligation for item in items(world))
            and any(item is obligation for item in world.things.get('obligation', ())))


def find(world, kind, subject=None):
    matches = [item for item in items(world)
               if not item.removed and item.fields['kind'] == kind
               and (subject is None or item.fields['subject'] is subject)
               and item.fields['status'] in ('pending', 'overdue')]
    if not matches:
        raise _error('No open obligation matches.', 'missing obligation')
    if len(matches) != 1:
        raise _error('More than one open obligation matches.', 'ambiguous obligation')
    return matches[0]


def transition(world, obligation, status, *, notify=True):
    if not _present(world, obligation):
        raise _error('That obligation is not present.', 'missing obligation')
    previous = obligation.fields['status']
    if status not in _TRANSITIONS or previous not in _TRANSITIONS[status]:
        raise _error(f'An obligation cannot move from {previous} to {status}.')
    before = world.noting() if notify else None
    obligation.fields['status'] = status
    world.mark(obligation, previous, False)
    world.mark(obligation, status, True)
    if world.indexes:
        world.changed_field(obligation, 'status', previous)
    world.changed = True
    if notify:
        world.react(before)


def mark_due(world, now, *, notify=True):
    now = _instant(now)
    for obligation in items(world):
        if (_present(world, obligation) and obligation.fields['status'] == 'pending'
                and obligation.fields['due at'] <= now):
            transition(world, obligation, 'overdue', notify=notify)
