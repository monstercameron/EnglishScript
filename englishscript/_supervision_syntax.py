from dataclasses import dataclass

from ._policy_syntax import check_pc_mutation, pop_pc_protected, push_pc_protected
from ._private_flow import Attempt, alongside, note_step
from ._supervision import Supervisor, Worker
from .compiler import Effects, Env, Proc, Scope, SOpaque, _StopVerb, carry_out
from .lexer import EnglishError
from .runtime import Pause

RUN_OUT = ('if', 'the', 'restarts', 'run', 'out')
STRATEGIES = {
    'one_for_one': 'only the failed worker',
    'rest_for_one': 'the failed worker and every worker depending on it',
    'one_for_all': 'every worker together',
}
HANDLER = 'supervision handler'


@dataclass(frozen=True)
class Plan:
    """What a "Supervise" sentence says: its workers, its limits and what to do when they are used up."""
    workers: tuple
    allowance: int
    window: object
    delay: object
    strategy: str
    handler: tuple
    line: object


def ahead(s):
    return s.at_words('supervise', 'worker') or s.at_words('supervise', 'workers')


def control_ahead(s):
    return s.at_words('pause', 'worker') or s.at_words('resume', 'worker')


def statement(c, s):
    line, several = s.line, s.at_words('supervise', 'workers')
    s.next()
    s.next()
    name = None if several else worker_name(s, 'the worker')
    allowance, window, delay = limits(c, s)
    strategy = restart_strategy(s) if several else 'one_for_one'
    c.end(s)
    if c.scope is not c.globals:
        s.fail('Supervise a worker at the top level of the program.', s.toks[0], teach='strand_place')
    lines = line.children
    run_out = lines[-1] if lines and type(s)(lines[-1]).at_words(*RUN_OUT) else None
    if run_out is not None:
        lines = lines[:-1]
    if not lines:
        s.fail('A supervised group needs at least one worker.' if several
               else 'A supervised worker needs an indented body.', s.toks[0], teach='empty_block')
    c.timed = c.has_detached_work = True
    c.record_wait(line)
    if several:
        headers = [worker_header(c, type(s)(each)) for each in lines]
        check_dependencies(s, headers)
    else:
        headers = [(name, (), lines)]
    for key, _, _ in headers:
        if key in c.supervised_workers:
            s.fail(f'Worker "{key}" is supervised already.', teach='taken')
        c.supervised_workers.add(key)
    attempt = Attempt(line, Effects(), question=f"whether a worker on line {line.number} fails")
    with c.timing.outcome(attempt, True):
        workers = tuple((key, needs, strand_body(c, line, body)) for key, needs, body in headers)
    on_run_out = run_out_steps(c, s, run_out, attempt)
    plan = Plan(workers, allowance, window, delay, strategy, on_run_out, line)

    def step(env):
        supervise(env, plan)

    from .prover import SDetached, SSeq
    bodies = [wsteps for _, _, wsteps in workers] + ([on_run_out] if on_run_out else [])
    strand_syms = tuple(SSeq(tuple(getattr(st, "sym", None) for st in body)) for body in bodies)
    followed = None if any(None in strand.steps for strand in strand_syms) else SSeq(
        tuple(SDetached(strand.steps, line) for strand in strand_syms))
    step.sym = SOpaque('"Supervise workers"' if several else '"Supervise worker"', line, strand_syms, followed)
    step.line = line
    return step


def worker_name(s, what):
    name = s.peek()
    if name.kind != 'STRING' or not name.value.strip():
        s.fail(f'Name {what} with nonempty quoted text.', name, teach='sentence_form')
    s.next()
    return name.value.strip().casefold()


def limits(c, s):
    for word in ('with', 'up', 'to'):
        s.expect_word(word)
    count = s.peek()
    if count.kind != 'NUMBER' or int(count.value) != count.value or count.value < 1:
        s.fail('The restart allowance needs a whole number of at least 1.', count, teach='count')
    s.next()
    if not s.eat_word('restart', 'restarts'):
        s.fail('After the restart allowance, write "restart" or "restarts".', teach='sentence_form')
    s.expect_word('in')
    window = length_of_time(c, s, 'The failure window needs a length of time, such as 10 seconds.')
    s.expect_punct(',')
    s.expect_word('waiting')
    delay = length_of_time(c, s, 'The restart delay needs a length of time, such as 1 second.')
    s.expect_word('between')
    s.expect_word('attempts')
    return int(count.value), window, delay


def length_of_time(c, s, message):
    value = c.expr(s)
    c.need(s, value)
    if c.base_prim(value.type) != 'time':
        s.fail_span(message, value.span, teach='time')
    c.real_wait(s.line, value)
    return value


def restart_strategy(s):
    s.expect_punct(',')
    s.expect_word('restarting')
    for strategy, words in STRATEGIES.items():
        words = words.split()
        if s.at_words(*words):
            for _ in words:
                s.next()
            return strategy
    s.fail('Choose "only the failed worker", "the failed worker and every worker depending on it", or '
           '"every worker together".', teach='sentence_form')


def worker_header(c, s):
    s.expect_word('worker')
    key, needs = worker_name(s, 'the worker'), []
    if s.eat_word('depending'):
        s.expect_word('on')
        needs.append(worker_name(s, 'each dependency'))
        while s.eat_punct(','):
            s.eat_word('and')
            needs.append(worker_name(s, 'each dependency'))
    c.end(s)
    if not s.line.children:
        s.fail('A supervised worker needs an indented body.', s.toks[0], teach='empty_block')
    return key, tuple(needs), s.line.children


def check_dependencies(s, headers):
    needs = {}
    for key, wanted, _ in headers:
        if key in needs:
            s.fail(f'Worker "{key}" is named more than once.', teach='taken')
        needs[key] = wanted
    for key, wanted in needs.items():
        unknown = next((name for name in wanted if name not in needs), None)
        if unknown is not None:
            s.fail(f'Worker {key} depends on unknown worker {unknown}.', teach='sentence_form')
    settled = set()
    while len(settled) < len(needs):
        found = {key for key, wanted in needs.items() if key not in settled and settled.issuperset(wanted)}
        if not found:
            s.fail('Worker dependencies must be acyclic.', teach='sentence_form')
        settled |= found


def strand_body(c, line, lines):
    scope = Scope(c.globals)
    saved = (c.loops, c.verb, c.strand_scope, c.present)
    c.loops, c.verb, c.strand_scope = [], Proc('supervise worker', [], line), scope
    working = c.verb
    try:
        with c.timing.apart(), alongside(c):
            return c.block(lines, scope)
    finally:
        c.loops, c.verb, c.strand_scope, c.present = saved
        note_step(c, 'worker', working)
        c.forget_after_verb()


def run_out_steps(c, s, line, attempt):
    if line is None:
        return ()
    head = type(s)(line)
    head.i = len(RUN_OUT)
    c.needs_block(head, True)
    c.end(head)
    if attempt.saw is not None:
        push_pc_protected(c, *attempt.saw)
    c.pc_dep_stack.append(attempt.deps)
    c.try_called_procs_stack.append(attempt.handler_calls)
    try:
        return tuple(strand_body(c, line, line.children))
    finally:
        c.try_called_procs_stack.pop()
        c.pc_dep_stack.pop()
        if attempt.saw is not None:
            pop_pc_protected(c)


def supervise(env, plan):
    world, strands = env.world, env.world.strands
    window, delay = plan.window.fn(env), plan.delay.fn(env)
    if window <= 0 or delay <= 0:
        raise EnglishError('The failure window and restart delay must be positive.', plan.line,
                           stage='run', recoverable=True, teach='time')
    group = object()

    def owner(key, generation):
        return ('supervised worker', id(group), key, generation)

    async def carry(steps):
        try:
            await carry_out(steps, Env(world.globals))
        except _StopVerb:
            pass

    def make_worker(key, needs, body):
        async def execute(generation):
            await carry(body)
            strands.failure_handlers.pop(owner(key, generation), None)
            supervisor.complete(key, generation)

        def start(generation):
            strands.on_owner_failure(owner(key, generation), lambda error: supervisor.fail(
                key, error, generation=generation))
            return strands.begin(execute(generation), alone=False, owner_id=owner(key, generation),
                                 supervised_owner=True)

        return Worker(key, start, needs)

    def cancel(key, generation):
        strands.failure_handlers.pop(owner(key, generation), None)
        strands.abandon_owned({owner(key, generation)})

    def schedule(deadline):
        async def wake_supervisor():
            await Pause(('time', deadline))
            supervisor.poll()

        strands.begin(wake_supervisor(), alone=False, owner_id=('supervision timer', id(group)))

    def escalate(_, error, failures):
        world.report_async_error(error)
        if plan.handler:
            strands.begin(carry(plan.handler), alone=False, detached=True, owner_id=(HANDLER, id(group)),
                          supervised_owner=True)

    supervisor = Supervisor([make_worker(*worker) for worker in plan.workers], strands.now,
                            max_restarts=plan.allowance, window=window, backoff=delay, strategy=plan.strategy,
                            cancel=cancel, escalate=escalate, schedule=schedule)
    supervisor.group = group
    for key, _, _ in plan.workers:
        world.supervisors[key] = supervisor
    supervisor.start()


def control(c, s):
    line, pausing = s.line, s.next().low == 'pause'
    s.next()
    name = s.peek()
    key = worker_name(s, 'the worker')
    c.end(s)
    c.worker_mentions.append((key, name, s))
    check_pc_mutation(c, s, False, f'worker "{key}"', verb_word='Pausing' if pausing else 'Resuming')
    c.affects('set', ('library', 'workers'))
    c.record_wait(line)
    c.forget_after_verb()

    def step(env):
        supervisor = env.world.supervisors.get(key)
        if supervisor is None:
            raise EnglishError(f'Worker "{key}" has not been started yet.', line, stage='run', recoverable=True,
                               teach='strand_place')
        current = env.world.strands.current
        mine = current.owner_id if current is not None else None
        if pausing and mine == ('supervised worker', id(supervisor.group), key, supervisor.slots[key].generation):
            raise EnglishError('A worker can\'t pause itself. Use "Stop." to end its work.', line, stage='run',
                               recoverable=True, teach='strand_place')
        if not pausing and mine == (HANDLER, id(supervisor.group)):
            raise EnglishError('A worker can\'t be resumed because the restarts ran out: it could fail and be resumed '
                               'for ever.', line, stage='run', recoverable=True, teach='strand_place')
        supervisor.pause(key) if pausing else supervisor.resume(key)

    step.sym = SOpaque('"Pause worker"' if pausing else '"Resume worker"', line)
    step.line = line
    return step


def check_mentions(c):
    for key, token, s in c.worker_mentions:
        if key in c.supervised_workers:
            continue
        problem = EnglishError(f'No worker is called "{key}".', s.line, token.col, token.end - token.col,
                               hint='Name it in a "Supervise worker" or "Supervise workers" sentence.',
                               teach='sentence_form')
        if c.lint is None:
            raise problem
        c.lint.add(problem, 'error')
