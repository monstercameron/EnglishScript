from collections import deque
from dataclasses import dataclass, field


class SupervisionError(ValueError):
    pass


@dataclass
class Worker:
    name: str
    start: object
    dependencies: tuple = ()
    reset: object = None


@dataclass
class WorkerSlot:
    worker: Worker
    state: str = 'stopped'
    generation: int = 0
    instance: object = None
    failures: deque = field(default_factory=deque)
    error: object = None


class Supervisor:
    strategies = {'one_for_one', 'rest_for_one', 'one_for_all'}

    def __init__(self, workers, now, *, max_restarts=3, window=60, backoff=1,
                 strategy='one_for_one', cancel=None, escalate=None, schedule=None):
        if not callable(now):
            raise SupervisionError('A supervisor needs a clock function.')
        if not isinstance(max_restarts, int) or isinstance(max_restarts, bool) or max_restarts < 1:
            raise SupervisionError('The restart allowance must be a whole number of at least 1.')
        if window <= 0 or backoff <= 0:
            raise SupervisionError('The failure window and restart backoff must be positive.')
        if strategy not in self.strategies:
            raise SupervisionError(f'Unknown restart strategy: {strategy}.')
        self.now = now
        self.max_restarts = max_restarts
        self.window = window
        self.backoff = backoff
        self.strategy = strategy
        self.cancel = cancel or (lambda name, generation: None)
        self.escalate = escalate or (lambda name, error, failures: None)
        self.schedule = schedule or (lambda deadline: None)
        self.slots = {}
        for worker in workers:
            if not isinstance(worker, Worker) or not worker.name or worker.name in self.slots:
                raise SupervisionError('Worker names must be nonempty and unique.')
            if not callable(worker.start):
                raise SupervisionError(f'Worker {worker.name} needs a start function.')
            self.slots[worker.name] = WorkerSlot(worker)
        self.order = self._order()
        self.failures = deque()
        self.closed = False
        self.pending = []

    def _order(self):
        names = set(self.slots)
        for slot in self.slots.values():
            missing = set(slot.worker.dependencies) - names
            if missing:
                raise SupervisionError(f'{slot.worker.name} depends on unknown worker {sorted(missing)[0]}.')
        visiting, visited, order = set(), set(), []

        def visit(name):
            if name in visiting:
                raise SupervisionError('Worker dependencies must be acyclic.')
            if name in visited:
                return
            visiting.add(name)
            for dependency in self.slots[name].worker.dependencies:
                visit(dependency)
            visiting.remove(name)
            visited.add(name)
            order.append(name)

        for name in self.slots:
            visit(name)
        return order

    def start(self):
        self._open()
        try:
            for name in self.order:
                self._start_slot(self.slots[name])
        except BaseException:
            self.close()
            raise

    def _start_slot(self, slot):
        if self.closed:
            return
        slot.generation += 1
        slot.state = 'running'
        slot.error = None
        try:
            if slot.worker.reset is not None:
                slot.worker.reset()
            slot.instance = slot.worker.start(slot.generation)
        except BaseException as error:
            slot.instance = None
            slot.state = 'failed'
            slot.error = error
            raise

    def fail(self, name, error, *, generation=None):
        self._open()
        slot = self._slot(name)
        if slot.state != 'running' or (generation is not None and generation != slot.generation):
            return False
        now = self.now()
        if now < 0:
            raise SupervisionError('A supervisor clock cannot be negative.')
        slot.failures.append(now)
        while slot.failures and now - slot.failures[0] > self.window:
            slot.failures.popleft()
        self.failures.append(now)
        while self.failures and now - self.failures[0] > self.window:
            self.failures.popleft()
        slot.error = error
        restart = [each for each in self._restart_set(name) if self.slots[each].state != 'paused']
        if len(self.failures) > self.max_restarts:
            self._stop_names(restart)
            self.escalate(name, error, len(self.failures))
            return False
        self._stop_names(restart)
        if self.closed:
            return False
        for worker_name in restart:
            self.slots[worker_name].state = 'restarting'
        deadline = now + self.backoff
        self.pending.append((deadline, tuple(restart)))
        self.schedule(deadline)
        return True

    def complete(self, name, generation):
        slot = self._slot(name)
        if slot.state != 'running' or slot.generation != generation:
            return False
        slot.state = 'stopped'
        slot.instance = None
        return True

    def poll(self):
        self._open()
        now = self.now()
        due, later = [], []
        for deadline, names in self.pending:
            (due if deadline <= now else later).append((deadline, names))
        self.pending = later
        started = []
        for _, names in sorted(due, key=lambda item: item[0]):
            for name in names:
                slot = self.slots[name]
                if slot.state != 'restarting' or self.closed:
                    continue
                try:
                    self._start_slot(slot)
                except BaseException as error:
                    slot.error = error
                    slot.state = 'failed'
                    self._stop_names([name])
                    self.escalate(name, error, len(slot.failures))
                    return started
                started.append(name)
        return started

    def _restart_set(self, name):
        if self.strategy == 'one_for_all':
            return list(self.order)
        if self.strategy == 'one_for_one':
            return [name]
        affected = {name}
        for candidate in self.order:
            if any(dependency in affected for dependency in self.slots[candidate].worker.dependencies):
                affected.add(candidate)
        return [candidate for candidate in self.order if candidate in affected]

    def _stop_names(self, names):
        names = list(dict.fromkeys(names))
        names_set = set(names)
        cancellation_error = None
        for name in reversed(names):
            slot = self.slots[name]
            if slot.state in ('stopped', 'paused', 'restarting'):
                if slot.state == 'restarting':
                    slot.state = 'stopped'
                    slot.instance = None
                continue
            generation = slot.generation
            slot.state = 'stopped'
            slot.instance = None
            try:
                self.cancel(name, generation)
            except BaseException as error:
                if cancellation_error is None:
                    cancellation_error = error
        self.pending = [(deadline, left) for deadline, workers in self.pending
                        if (left := tuple(worker for worker in workers if worker not in names_set))]
        if cancellation_error is not None:
            raise cancellation_error

    def pause(self, name):
        self._open()
        if self._slot(name).state not in ('running', 'restarting'):
            return False
        self._stop_names([name])
        self.slots[name].state = 'paused'
        return True

    def resume(self, name):
        self._open()
        slot = self._slot(name)
        if slot.state != 'paused':
            return False
        self._start_slot(slot)
        return True

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            self._stop_names(list(self.order))
        finally:
            self.pending.clear()
            for slot in self.slots.values():
                slot.state = 'stopped'
                slot.instance = None

    def _slot(self, name):
        try:
            return self.slots[name]
        except KeyError:
            raise SupervisionError(f'Unknown worker: {name}.') from None

    def _open(self):
        if self.closed:
            raise SupervisionError('This supervisor has been stopped.')
