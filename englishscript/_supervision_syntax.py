from ._supervision import Supervisor, Worker
from .compiler import Env, Scope, SOpaque, carry_out
from .runtime import Pause


def ahead(s):
    return s.at_words('supervise', 'worker') or group_ahead(s)


def group_ahead(s):
    return s.at_words('supervise', 'workers')


def statement(c, s):
    if group_ahead(s):
        return group_statement(c, s)
    line = s.line
    s.next()
    s.next()
    name = s.peek()
    if name.kind != 'STRING' or not name.value.strip():
        s.fail('Name the worker with nonempty quoted text.', name, teach='sentence_form')
    s.next()
    s.expect_word('with')
    s.expect_word('up')
    s.expect_word('to')
    count = s.peek()
    if count.kind != 'NUMBER' or int(count.value) != count.value or count.value < 1:
        s.fail('The restart allowance needs a whole number of at least 1.', count, teach='number')
    s.next()
    if not s.eat_word('restart', 'restarts'):
        s.fail('After the restart allowance, write "restart" or "restarts".', teach='sentence_form')
    s.expect_word('in')
    window = c.expr(s)
    c.need(s, window)
    if c.base_prim(window.type) != 'time':
        s.fail_span('The failure window needs a length of time, such as 10 seconds.', window.span,
                    teach='time')
    s.expect_punct(',')
    s.expect_word('waiting')
    delay = c.expr(s)
    c.need(s, delay)
    if c.base_prim(delay.type) != 'time':
        s.fail_span('The restart delay needs a length of time, such as 1 second.', delay.span, teach='time')
    s.expect_word('between')
    s.expect_word('attempts')
    c.end(s)
    if c.scope is not c.globals:
        s.fail('Supervise a worker at the top level of the program.', s.toks[0], teach='strand_place')
    if not line.children:
        s.fail('A supervised worker needs an indented body.', s.toks[0], teach='block')
    c.timed = True
    c.record_wait(line)
    body = c.block(line.children, Scope(c.globals))
    worker_name = name.value.strip()
    worker_key = worker_name.casefold()

    def register(env):
        world = env.world
        strands = world.strands
        window_value = window.fn(env)
        delay_value = delay.fn(env)
        if window_value <= 0 or delay_value <= 0:
            from .lexer import EnglishError
            raise EnglishError('The failure window and restart delay must be positive.', line,
                               stage='run', recoverable=True, teach='time')
        holder = {}
        timer_count = [0]

        def token(generation):
            return ('supervised worker', id(holder), worker_key, generation)

        async def execute(generation):
            frame = Env(world.globals)
            await carry_out(body, frame)
            strands.failure_handlers.pop(token(generation), None)
            holder['supervisor'].complete(worker_key, generation)

        def start(generation):
            owner_id = token(generation)
            strands.on_owner_failure(owner_id, lambda error: holder['supervisor'].fail(
                worker_key, error, generation=generation))
            child = strands.begin(execute(generation), alone=False, owner_id=owner_id, supervised_owner=True)
            return child

        def cancel(_, generation):
            owner_id = token(generation)
            strands.failure_handlers.pop(owner_id, None)
            strands.abandon_owned({owner_id})

        def schedule(deadline):
            timer_count[0] += 1
            owner_id = ('supervision timer', id(holder), timer_count[0])

            async def wake_supervisor():
                await Pause(('time', deadline))
                holder['supervisor'].poll()

            strands.begin(wake_supervisor(), alone=False, owner_id=owner_id)

        def escalate(_, error, failures):
            world.report_async_error(error)

        worker = Worker(worker_key, start)
        supervisor = Supervisor([worker], strands.now, max_restarts=int(count.value), window=window_value,
                                backoff=delay_value, cancel=cancel, escalate=escalate, schedule=schedule)
        holder['supervisor'] = supervisor
        supervisor.start()

    step = register
    step.sym = SOpaque('"Supervise worker"', line)
    step.line = line
    return step


def group_statement(c, s):
    line = s.line
    s.next()
    s.next()
    s.expect_word('with')
    s.expect_word('up')
    s.expect_word('to')
    count = s.peek()
    if count.kind != 'NUMBER' or int(count.value) != count.value or count.value < 1:
        s.fail('The restart allowance needs a whole number of at least 1.', count, teach='number')
    s.next()
    if not s.eat_word('restart', 'restarts'):
        s.fail('After the restart allowance, write "restart" or "restarts".', teach='sentence_form')
    s.expect_word('in')
    window = c.expr(s)
    c.need(s, window)
    if c.base_prim(window.type) != 'time':
        s.fail_span('The failure window needs a length of time, such as 10 seconds.', window.span,
                    teach='time')
    s.expect_punct(',')
    s.expect_word('waiting')
    delay = c.expr(s)
    c.need(s, delay)
    if c.base_prim(delay.type) != 'time':
        s.fail_span('The restart delay needs a length of time, such as 1 second.', delay.span, teach='time')
    s.expect_word('between')
    s.expect_word('attempts')
    s.expect_punct(',')
    s.expect_word('restarting')
    if s.at_words('only', 'the', 'failed', 'worker'):
        for _ in range(4):
            s.next()
        strategy = 'one_for_one'
    elif s.at_words('the', 'failed', 'worker', 'and', 'every', 'worker', 'depending', 'on', 'it'):
        for _ in range(9):
            s.next()
        strategy = 'rest_for_one'
    elif s.at_words('every', 'worker', 'together'):
        for _ in range(3):
            s.next()
        strategy = 'one_for_all'
    else:
        s.fail('Choose "only the failed worker", "the failed worker and every worker depending on it", or "every worker together".',
               teach='sentence_form')
    c.end(s)
    if c.scope is not c.globals:
        s.fail('Supervise workers at the top level of the program.', s.toks[0], teach='strand_place')
    if not line.children:
        s.fail('A supervised group needs at least one worker.', s.toks[0], teach='block')
    c.timed = True
    c.record_wait(line)
    workers = []
    seen = set()
    for worker_line in line.children:
        ws = type(s)(worker_line)
        ws.expect_word('worker')
        name = ws.peek()
        if name.kind != 'STRING' or not name.value.strip():
            ws.fail('Name the worker with nonempty quoted text.', name, teach='sentence_form')
        ws.next()
        dependencies = []
        if ws.eat_word('depending'):
            ws.expect_word('on')
            while True:
                dependency = ws.peek()
                if dependency.kind != 'STRING' or not dependency.value.strip():
                    ws.fail('Name each dependency with nonempty quoted text.', dependency, teach='sentence_form')
                dependencies.append(dependency.value.strip().casefold())
                ws.next()
                if not ws.eat_punct(','):
                    break
                ws.eat_word('and')
        c.end(ws)
        if not worker_line.children:
            ws.fail('A supervised worker needs an indented body.', ws.toks[0], teach='block')
        key = name.value.strip().casefold()
        if key in seen:
            ws.fail(f'Worker "{name.value.strip()}" is named more than once.', name, teach='duplicate_name')
        seen.add(key)
        body = c.block(worker_line.children, Scope(c.globals))
        workers.append((key, tuple(dependencies), body))
    if not workers:
        s.fail('A supervised group needs at least one worker.', s.toks[0], teach='block')
    graph = {key: dependencies for key, dependencies, _ in workers}
    for key, dependencies, _ in workers:
        missing = set(dependencies) - set(graph)
        if missing:
            s.fail(f'Worker {key} depends on unknown worker {sorted(missing)[0]}.', teach='sentence_form')
    visiting, visited = set(), set()

    def visit(key):
        if key in visiting:
            s.fail('Worker dependencies must be acyclic.', teach='sentence_form')
        if key in visited:
            return
        visiting.add(key)
        for dependency in graph[key]:
            visit(dependency)
        visiting.remove(key)
        visited.add(key)

    for key in graph:
        visit(key)

    def register(env):
        world = env.world
        strands = world.strands
        window_value = window.fn(env)
        delay_value = delay.fn(env)
        if window_value <= 0 or delay_value <= 0:
            from .lexer import EnglishError
            raise EnglishError('The failure window and restart delay must be positive.', line,
                               stage='run', recoverable=True, teach='time')
        holder = {}
        timer_count = [0]

        def token(key, generation):
            return ('supervised worker', id(holder), key, generation)

        def make_worker(key, dependencies, body):
            async def execute(generation):
                frame = Env(world.globals)
                await carry_out(body, frame)
                strands.failure_handlers.pop(token(key, generation), None)
                holder['supervisor'].complete(key, generation)

            def start(generation):
                owner_id = token(key, generation)
                strands.on_owner_failure(owner_id, lambda error: holder['supervisor'].fail(
                    key, error, generation=generation))
                return strands.begin(execute(generation), alone=False, owner_id=owner_id, supervised_owner=True)

            return Worker(key, start, dependencies)

        def cancel(key, generation):
            owner_id = token(key, generation)
            strands.failure_handlers.pop(owner_id, None)
            strands.abandon_owned({owner_id})

        def schedule(deadline):
            timer_count[0] += 1
            owner_id = ('supervision timer', id(holder), timer_count[0])

            async def wake_supervisor():
                await Pause(('time', deadline))
                holder['supervisor'].poll()

            strands.begin(wake_supervisor(), alone=False, owner_id=owner_id)

        def escalate(_, error, failures):
            world.report_async_error(error)

        definitions = [make_worker(*worker) for worker in workers]
        supervisor = Supervisor(definitions, strands.now, max_restarts=int(count.value), window=window_value,
                                backoff=delay_value, strategy=strategy, cancel=cancel,
                                escalate=escalate, schedule=schedule)
        holder['supervisor'] = supervisor
        supervisor.start()

    step = register
    step.sym = SOpaque('"Supervise workers"', line)
    step.line = line
    return step
