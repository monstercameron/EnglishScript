from __future__ import annotations

import atexit
import concurrent.futures
import copy
import math
import os
import threading
import types
from contextlib import contextmanager
from fractions import Fraction

from ._thread_status import runtime_thread_status
from .lexer import Line
from .runtime import (
    ESMap,
    ESSet,
    Env,
    RecordValue,
    TaggedValue,
    Thing,
    World,
    advance_rng_state,
    no_digit_limit,
    split_rng_state,
    using_currencies,
)

GIL_REENABLED_WARNING = (
    "Warning: Running one item at a time because a library turned Python's global lock back on."
)

MIN_ITEMS = 4
HEAVY_ITEM_WORK = 400
MIN_TOTAL_WORK = 1200
MAX_DEFAULT_WORKERS = 16

_WORKER_LOCAL = threading.local()
_POOL_LOCK = threading.Lock()
_POOL = None
_POOL_SIZE = 0
_OVERRIDE_THREADS = None
_LAST_DISPATCH_USED_THREADS = False


def free_threaded_runtime_state(*, gil_query=None, free_threaded_build=None):
    """Return 'active', 'gil_reenabled', or 'standard' for this Python host."""
    status = runtime_thread_status(gil_query=gil_query, free_threaded_build=free_threaded_build)["status"]
    if status == "free_threaded_active":
        return "active"
    if status == "free_threaded_gil_enabled":
        return "gil_reenabled"
    return "standard"


def is_free_threaded_active():
    return free_threaded_runtime_state() == "active"


def warn_if_gil_reenabled(world):
    """Warn once per run if a free-threaded Python build has its global lock back on."""
    if free_threaded_runtime_state() != "gil_reenabled":
        return False
    if not getattr(world, "_gil_warning_emitted", False):
        world._gil_warning_emitted = True
        world.err(GIL_REENABLED_WARNING)
    return True


def default_worker_count():
    return min(os.cpu_count() or 1, MAX_DEFAULT_WORKERS)


@contextmanager
def using_threads(count):
    """Temporarily override the maximum worker thread count."""
    global _OVERRIDE_THREADS
    previous = _OVERRIDE_THREADS
    _OVERRIDE_THREADS = count
    try:
        yield
    finally:
        _OVERRIDE_THREADS = previous


def last_dispatch_used_threads():
    return _LAST_DISPATCH_USED_THREADS


def reset_last_dispatch():
    global _LAST_DISPATCH_USED_THREADS
    _LAST_DISPATCH_USED_THREADS = False


def choose_worker_count(item_count, estimated_work, *, concurrency_limit=None, max_threads=None):
    """Choose worker count, returning 1 when the loop is too small to benefit from threads."""
    cap = max_threads if max_threads is not None else (
        _OVERRIDE_THREADS if _OVERRIDE_THREADS is not None else default_worker_count()
    )
    if concurrency_limit is not None:
        cap = min(cap, concurrency_limit)
    if cap is None or cap < 2:
        return 1
    if item_count < 2:
        return 1
    if item_count < MIN_ITEMS and estimated_work < HEAVY_ITEM_WORK:
        return 1
    if item_count * max(1, estimated_work) < MIN_TOTAL_WORK:
        return 1
    return min(cap, item_count)


def _shutdown_pool():
    global _POOL, _POOL_SIZE
    with _POOL_LOCK:
        pool = _POOL
        _POOL = None
        _POOL_SIZE = 0
    if pool is not None:
        pool.shutdown(wait=False, cancel_futures=True)


atexit.register(_shutdown_pool)


def _get_pool(min_workers):
    global _POOL, _POOL_SIZE
    target = max(min_workers, default_worker_count())
    with _POOL_LOCK:
        if _POOL is not None and _POOL_SIZE >= min_workers:
            return _POOL
        old = _POOL
        _POOL = concurrent.futures.ThreadPoolExecutor(max_workers=target, thread_name_prefix="es-ft")
        _POOL_SIZE = target
    if old is not None:
        old.shutdown(wait=False)
    return _POOL


def _make_worker_fraction_class():
    """Create a thread-owned Fraction subclass to eliminate cross-thread type and closure contention."""
    new_obj = object.__new__
    gcd = math.gcd
    base_frac = Fraction
    int_type = int

    def make(cls, n, d):
        obj = new_obj(cls)
        obj._numerator = n
        obj._denominator = d
        return obj

    def wrap(cls, value):
        if type(value) is base_frac:
            return make(cls, value._numerator, value._denominator)
        return value

    class WorkerFraction(Fraction):
        __slots__ = ()

        def __new__(cls, numerator=0, denominator=None):
            if denominator is None:
                tn = type(numerator)
                if tn is int_type:
                    return make(cls, numerator, 1)
                if tn is cls:
                    return numerator
                if isinstance(numerator, base_frac):
                    return make(cls, numerator._numerator, numerator._denominator)
                built = base_frac(numerator)
                return make(cls, built._numerator, built._denominator)
            if type(numerator) is int_type and type(denominator) is int_type:
                if denominator == 0:
                    raise ZeroDivisionError("Fraction(%s, 0)" % numerator)
                if denominator < 0:
                    numerator = -numerator
                    denominator = -denominator
                g = gcd(numerator, denominator)
                return make(cls, numerator // g, denominator // g)
            built = base_frac(numerator, denominator)
            return make(cls, built._numerator, built._denominator)

        def __add__(a, b):
            tb = type(b)
            if tb is WorkerFraction:
                na, da = a._numerator, a._denominator
                nb, db = b._numerator, b._denominator
                if da == 1 and db == 1:
                    return make(WorkerFraction, na + nb, 1)
                g = gcd(da, db)
                if g == 1:
                    return make(WorkerFraction, na * db + da * nb, da * db)
                s = da // g
                t = na * (db // g) + nb * s
                g2 = gcd(t, g)
                if g2 == 1:
                    return make(WorkerFraction, t, s * db)
                return make(WorkerFraction, t // g2, s * (db // g2))
            if tb is int_type:
                return make(WorkerFraction, a._numerator + b * a._denominator, a._denominator)
            if isinstance(b, base_frac):
                return a.__add__(make(WorkerFraction, b._numerator, b._denominator))
            return wrap(WorkerFraction, base_frac.__add__(a, b))

        def __radd__(b, a):
            ta = type(a)
            if ta is int_type:
                return make(WorkerFraction, a * b._denominator + b._numerator, b._denominator)
            if isinstance(a, base_frac):
                return b.__add__(make(WorkerFraction, a._numerator, a._denominator))
            return wrap(WorkerFraction, base_frac.__radd__(b, a))

        def __sub__(a, b):
            tb = type(b)
            if tb is WorkerFraction:
                na, da = a._numerator, a._denominator
                nb, db = b._numerator, b._denominator
                if da == 1 and db == 1:
                    return make(WorkerFraction, na - nb, 1)
                g = gcd(da, db)
                if g == 1:
                    return make(WorkerFraction, na * db - da * nb, da * db)
                s = da // g
                t = na * (db // g) - nb * s
                g2 = gcd(t, g)
                if g2 == 1:
                    return make(WorkerFraction, t, s * db)
                return make(WorkerFraction, t // g2, s * (db // g2))
            if tb is int_type:
                return make(WorkerFraction, a._numerator - b * a._denominator, a._denominator)
            if isinstance(b, base_frac):
                return a.__sub__(make(WorkerFraction, b._numerator, b._denominator))
            return wrap(WorkerFraction, base_frac.__sub__(a, b))

        def __rsub__(b, a):
            if type(a) is int_type:
                return make(WorkerFraction, a * b._denominator - b._numerator, b._denominator)
            if isinstance(a, base_frac):
                return make(WorkerFraction, a._numerator, a._denominator).__sub__(b)
            return wrap(WorkerFraction, base_frac.__rsub__(b, a))

        def __mul__(a, b):
            tb = type(b)
            if tb is WorkerFraction:
                na, da = a._numerator, a._denominator
                nb, db = b._numerator, b._denominator
                if da == 1 and db == 1:
                    return make(WorkerFraction, na * nb, 1)
                g1 = gcd(na, db)
                if g1 > 1:
                    na //= g1
                    db //= g1
                g2 = gcd(nb, da)
                if g2 > 1:
                    nb //= g2
                    da //= g2
                return make(WorkerFraction, na * nb, db * da)
            if tb is int_type:
                na, da = a._numerator, a._denominator
                if da == 1:
                    return make(WorkerFraction, na * b, 1)
                g = gcd(b, da)
                return make(WorkerFraction, na * (b // g), da // g)
            if isinstance(b, base_frac):
                return a.__mul__(make(WorkerFraction, b._numerator, b._denominator))
            return wrap(WorkerFraction, base_frac.__mul__(a, b))

        def __rmul__(b, a):
            return b.__mul__(a)

        def __truediv__(a, b):
            tb = type(b)
            if tb is WorkerFraction:
                nb, db = b._numerator, b._denominator
                if nb == 0:
                    raise ZeroDivisionError("Fraction(%s, 0)" % a._numerator)
                na, da = a._numerator, a._denominator
                if nb < 0:
                    nb, db = -nb, -db
                g1 = gcd(na, nb)
                if g1 > 1:
                    na //= g1
                    nb //= g1
                g2 = gcd(db, da)
                if g2 > 1:
                    db //= g2
                    da //= g2
                return make(WorkerFraction, na * db, da * nb)
            if tb is int_type:
                if b == 0:
                    raise ZeroDivisionError("Fraction(%s, 0)" % a._numerator)
                na, da = a._numerator, a._denominator
                if b < 0:
                    na, b = -na, -b
                g = gcd(na, b)
                return make(WorkerFraction, na // g, da * (b // g))
            if isinstance(b, base_frac):
                return a.__truediv__(make(WorkerFraction, b._numerator, b._denominator))
            return wrap(WorkerFraction, base_frac.__truediv__(a, b))

        def __rtruediv__(b, a):
            if type(a) is int_type:
                return make(WorkerFraction, a, 1).__truediv__(b)
            if isinstance(a, base_frac):
                return make(WorkerFraction, a._numerator, a._denominator).__truediv__(b)
            return wrap(WorkerFraction, base_frac.__rtruediv__(b, a))

        def __floordiv__(a, b):
            tb = type(b)
            if tb is WorkerFraction:
                return (a._numerator * b._denominator) // (a._denominator * b._numerator)
            if tb is int_type:
                return a._numerator // (a._denominator * b)
            return base_frac.__floordiv__(a, b)

        def __rfloordiv__(b, a):
            if type(a) is int_type:
                return (a * b._denominator) // b._numerator
            return base_frac.__rfloordiv__(b, a)

        def __mod__(a, b):
            tb = type(b)
            if tb is WorkerFraction:
                da, db = a._denominator, b._denominator
                return WorkerFraction((a._numerator * db) % (b._numerator * da), da * db)
            if tb is int_type:
                return WorkerFraction(a._numerator % (b * a._denominator), a._denominator)
            return wrap(WorkerFraction, base_frac.__mod__(a, b))

        def __rmod__(b, a):
            if type(a) is int_type:
                return make(WorkerFraction, a, 1).__mod__(b)
            return wrap(WorkerFraction, base_frac.__rmod__(b, a))

        def __pow__(a, b):
            return wrap(WorkerFraction, base_frac.__pow__(a, b))

        def __rpow__(b, a):
            return wrap(WorkerFraction, base_frac.__rpow__(b, a))

        def __neg__(a):
            return make(WorkerFraction, -a._numerator, a._denominator)

        def __pos__(a):
            return a

        def __abs__(a):
            return make(WorkerFraction, abs(a._numerator), a._denominator)

        def __bool__(a):
            return bool(a._numerator)

        def __floor__(a):
            return a._numerator // a._denominator

        def __ceil__(a):
            return -(-a._numerator // a._denominator)

        def __trunc__(a):
            if a._numerator < 0:
                return -(-a._numerator // a._denominator)
            return a._numerator // a._denominator

        def __round__(a, ndigits=None):
            return wrap(WorkerFraction, base_frac.__round__(a, ndigits))

        def __lt__(a, b):
            tb = type(b)
            if tb is WorkerFraction:
                return a._numerator * b._denominator < b._numerator * a._denominator
            if tb is int_type:
                return a._numerator < b * a._denominator
            if isinstance(b, base_frac):
                return a._numerator * b._denominator < b._numerator * a._denominator
            return base_frac.__lt__(a, b)

        def __le__(a, b):
            tb = type(b)
            if tb is WorkerFraction:
                return a._numerator * b._denominator <= b._numerator * a._denominator
            if tb is int_type:
                return a._numerator <= b * a._denominator
            if isinstance(b, base_frac):
                return a._numerator * b._denominator <= b._numerator * a._denominator
            return base_frac.__le__(a, b)

        def __gt__(a, b):
            tb = type(b)
            if tb is WorkerFraction:
                return a._numerator * b._denominator > b._numerator * a._denominator
            if tb is int_type:
                return a._numerator > b * a._denominator
            if isinstance(b, base_frac):
                return a._numerator * b._denominator > b._numerator * a._denominator
            return base_frac.__gt__(a, b)

        def __ge__(a, b):
            tb = type(b)
            if tb is WorkerFraction:
                return a._numerator * b._denominator >= b._numerator * a._denominator
            if tb is int_type:
                return a._numerator >= b * a._denominator
            if isinstance(b, base_frac):
                return a._numerator * b._denominator >= b._numerator * a._denominator
            return base_frac.__ge__(a, b)

        def __eq__(a, b):
            tb = type(b)
            if tb is WorkerFraction:
                return a._numerator == b._numerator and a._denominator == b._denominator
            if tb is int_type:
                return a._denominator == 1 and a._numerator == b
            if isinstance(b, base_frac):
                return a._numerator == b._numerator and a._denominator == b._denominator
            return base_frac.__eq__(a, b)

        def __hash__(a):
            return base_frac.__hash__(a)

    return WorkerFraction


def _worker_fraction_class():
    cls = getattr(_WORKER_LOCAL, "frac_cls", None)
    if cls is None:
        cls = _make_worker_fraction_class()
        _WORKER_LOCAL.frac_cls = cls
    return cls


def _clone_str(text):
    return text.encode("utf-8").decode("utf-8")


def _clone_for_worker(root, frac_cls):
    """Deep-clone compiled closures, cells, strings, Fractions, Lines, Exprs, Procs, Workouts, and Rules."""
    from .compiler import Expr, Proc, Rule, Workout

    memo = {}
    cell_type = types.CellType
    fn_type = types.FunctionType

    def clone(obj):
        if obj is None or type(obj) in (int, bool, float, bytes):
            return obj
        obj_type = type(obj)
        if obj_type is str:
            oid = id(obj)
            if oid in memo:
                return memo[oid]
            out = _clone_str(obj)
            memo[oid] = out
            return out
        if obj_type is Fraction:
            return frac_cls(obj._numerator, obj._denominator)
        oid = id(obj)
        if oid in memo:
            return memo[oid]

        if obj_type is fn_type:
            if "<locals>" not in obj.__qualname__ and obj.__closure__ is None:
                return obj
            orig_closure = obj.__closure__
            new_cells = tuple(cell_type() for _ in orig_closure) if orig_closure else None
            new_defaults = clone(obj.__defaults__) if obj.__defaults__ is not None else None
            new_fn = fn_type(
                obj.__code__,
                obj.__globals__,
                obj.__name__,
                new_defaults,
                new_cells,
            )
            memo[oid] = new_fn
            if obj.__kwdefaults__ is not None:
                new_fn.__kwdefaults__ = clone(obj.__kwdefaults__)
            if orig_closure:
                for orig_cell, new_cell in zip(orig_closure, new_cells):
                    try:
                        val = orig_cell.cell_contents
                    except ValueError:
                        continue
                    new_cell.cell_contents = clone(val)
            if obj.__dict__:
                for k, v in obj.__dict__.items():
                    if k == "sym":
                        new_fn.__dict__[k] = v
                    else:
                        new_fn.__dict__[k] = clone(v)
            return new_fn

        if obj_type is list:
            out = []
            memo[oid] = out
            out.extend(clone(x) for x in obj)
            return out

        if obj_type is tuple:
            out = tuple(clone(x) for x in obj)
            memo[oid] = out
            return out

        if obj_type is dict:
            out = {}
            memo[oid] = out
            for k, v in obj.items():
                out[clone(k)] = clone(v)
            return out

        if obj_type is Line:
            out = copy.copy(obj)
            memo[oid] = out
            return out

        if obj_type is Expr:
            out = copy.copy(obj)
            memo[oid] = out
            if out.fn is not None:
                out.fn = clone(out.fn)
            if getattr(out, "origin_parts", None):
                out.origin_parts = clone(out.origin_parts)
            if getattr(out, "method_origin_slot", None) is not None:
                out.method_origin_slot = clone(out.method_origin_slot)
            if getattr(out, "method_origin", None) is not None:
                out.method_origin = clone(out.method_origin)
            return out

        if obj_type is Proc:
            out = copy.copy(obj)
            memo[oid] = out
            if out.body is not None:
                out.body = clone(out.body)
            if out.pre_fns:
                out.pre_fns = clone(out.pre_fns)
            return out

        if obj_type is Workout:
            out = copy.copy(obj)
            memo[oid] = out
            if out.body is not None:
                out.body = clone(out.body)
            if out.pre_fns:
                out.pre_fns = clone(out.pre_fns)
            return out

        if obj_type is Rule:
            out = copy.copy(obj)
            memo[oid] = out
            out.fn = clone(out.fn)
            out.text = clone(out.text)
            return out

        return obj

    return clone(root)


def _to_worker_value(value, frac_cls, thing_map, rev_map):
    t = type(value)
    if value is None or t in (int, bool, float, bytes):
        return value
    if t is str:
        return _clone_str(value)
    if t is Fraction:
        return frac_cls(value._numerator, value._denominator)
    if t is tuple:
        return tuple(_to_worker_value(item, frac_cls, thing_map, rev_map) for item in value)
    if t is list:
        return [_to_worker_value(item, frac_cls, thing_map, rev_map) for item in value]
    if t is ESSet:
        return ESSet(tuple(_to_worker_value(item, frac_cls, thing_map, rev_map) for item in value.items))
    if t is ESMap:
        return ESMap(tuple(
            (_to_worker_value(k, frac_cls, thing_map, rev_map),
             _to_worker_value(v, frac_cls, thing_map, rev_map))
            for k, v in value.pairs
        ))
    if t is RecordValue:
        return RecordValue(
            _clone_str(value.kind),
            tuple((_clone_str(k), _to_worker_value(v, frac_cls, thing_map, rev_map)) for k, v in value.fields),
        )
    if t is TaggedValue:
        return TaggedValue(
            _clone_str(value.kind),
            _clone_str(value.tag),
            tuple((_clone_str(k), _to_worker_value(v, frac_cls, thing_map, rev_map)) for k, v in value.fields),
        )
    if t is Thing:
        oid = id(value)
        cached = thing_map.get(oid)
        if cached is not None:
            return cached
        cloned = Thing(
            _clone_str(value.kind),
            _clone_str(value.name),
            {},
            {_clone_str(m) for m in value.marks},
            value.serial,
        )
        cloned.removed = value.removed
        thing_map[oid] = cloned
        rev_map[id(cloned)] = value
        cloned.fields = {
            _clone_str(k): _to_worker_value(v, frac_cls, thing_map, rev_map)
            for k, v in value.fields.items()
        }
        return cloned
    return value


def _from_worker_value(value, rev_map):
    t = type(value)
    if value is None or t in (int, bool, float, str, bytes):
        return value
    if isinstance(value, Fraction):
        if t is Fraction:
            return value
        return Fraction._from_coprime_ints(value._numerator, value._denominator)
    if t is Thing:
        return rev_map.get(id(value), value)
    if t is tuple:
        return tuple(_from_worker_value(item, rev_map) for item in value)
    if t is list:
        return [_from_worker_value(item, rev_map) for item in value]
    if t is ESSet:
        return ESSet(tuple(_from_worker_value(item, rev_map) for item in value.items))
    if t is ESMap:
        return ESMap(tuple(
            (_from_worker_value(k, rev_map), _from_worker_value(v, rev_map))
            for k, v in value.pairs
        ))
    if t is RecordValue:
        return RecordValue(value.kind, tuple((k, _from_worker_value(v, rev_map)) for k, v in value.fields))
    if t is TaggedValue:
        return TaggedValue(value.kind, value.tag, tuple((k, _from_worker_value(v, rev_map)) for k, v in value.fields))
    return value


def _world_supports_threads(world):
    if (
        world.reactions
        or world.keepers
        or world.settlers
        or world.kept_owners
        or world.kept_lists
        or world.unique_rules
        or world.keeps_history
        or world.trace is not None
        or world.hold is not None
        or world.formal_assumptions
        or world.revisions
        or world.live_upgrades is not None
        or world.supervisors
        or world.handler_stacks
        or world.allowance_stack
        or world.trace_stack
        or world.on_step
        or world.has_origins
        or world.revision_fuel is not None
        or world.sandboxed
        or getattr(world, "places", None) is not None
    ):
        return False
    strands = world.strands
    if strands is not None and strands.current is not None:
        if strands.current.revision_fuel is not None or strands.current.limits:
            return False
    return True


def _find_owner_env(env, slot):
    cur = env
    while cur is not None:
        if slot in cur.vars:
            return cur
        cur = cur.parent
    return None


def _build_shard_env(parent_env, shard_world, frac_cls, thing_map, rev_map):
    chain = []
    cur = parent_env
    while cur is not None:
        chain.append(cur)
        cur = cur.parent
    chain.reverse()
    target = shard_world.globals
    for index, frame in enumerate(chain):
        if index > 0:
            target = Env(target)
        for slot, val in frame.vars.items():
            target.vars[_clone_str(slot)] = _to_worker_value(val, frac_cls, thing_map, rev_map)
    return target


def _build_shard_world(parent_world, frac_cls, thing_map, rev_map, cloned_rules, reads_world_things):
    shard = World(out=lambda _: None, testing=parent_world.in_test_mode, seed=0)
    shard._fraction_cls = frac_cls
    shard.offline_from_caller = parent_world.offline
    shard.sandboxed = parent_world.sandboxed
    shard.project = parent_world.project
    shard.currencies = parent_world.currencies.copy()
    shard.superkinds = dict(parent_world.superkinds)
    shard.rules = cloned_rules
    shard.today_override = parent_world.today_override
    if reads_world_things:
        shard.named = {
            _clone_str(k): _to_worker_value(v, frac_cls, thing_map, rev_map)
            for k, v in parent_world.named.items()
        }
        shard.things = {
            _clone_str(kind): [_to_worker_value(item, frac_cls, thing_map, rev_map) for item in items]
            for kind, items in parent_world.things.items()
        }
    return shard


def run_together_sequential_random(env, name, pos_name, active_values, loop, body):
    """Run a random-drawing 'For each ... at the same time' loop sequentially with split RNG states."""
    from .compiler import _SkipRound, _StopLoop

    world = env.world
    base_rng = world.rng_state
    for idx, thing in enumerate(active_values):
        world.rng_state = split_rng_state(base_rng, idx)
        inner = Env(env)
        inner.vars[name] = thing
        if pos_name is not None:
            inner.vars[pos_name] = Fraction(idx + 1)
        frame = Env(inner)
        try:
            for step in body:
                world.consume_revision_step()
                step(frame)
        except _SkipRound as signal:
            if signal.loop != loop:
                raise
        except _StopLoop as signal:
            if signal.loop != loop:
                raise
            world.rng_state = advance_rng_state(base_rng, idx + 1)
            return
        except Exception:
            world.rng_state = advance_rng_state(base_rng, idx)
            raise
    world.rng_state = advance_rng_state(base_rng, len(active_values))


def _apply_thing_delta(world, orig_thing, new_fields, new_marks):
    changed = False
    for fname, new_val in new_fields.items():
        old_val = orig_thing.fields.get(fname)
        if old_val is not new_val and old_val != new_val:
            orig_thing.fields[fname] = new_val
            changed = True
            if world.indexes:
                world.changed_field(orig_thing, fname, old_val)
    if orig_thing.marks != new_marks:
        orig_thing.marks = new_marks
        changed = True
        if world.indexes:
            world.indexes.clear()
    if changed:
        world.changed = True


def try_run_together(env, name, pos_name, active_values, loop, body, safety, *, concurrency_limit=None):
    """Try to execute an independent 'For each ... at the same time' loop across worker threads."""
    from .compiler import _SkipRound, _StopLoop

    global _LAST_DISPATCH_USED_THREADS
    _LAST_DISPATCH_USED_THREADS = False
    world = env.world
    state = free_threaded_runtime_state()
    if state == "gil_reenabled":
        warn_if_gil_reenabled(world)
        return False
    if state != "active":
        return False
    if getattr(_WORKER_LOCAL, "in_worker", False):
        return False
    if not _world_supports_threads(world):
        return False

    outer_add_slots = getattr(safety, "outer_add_slots", ())
    for slot in outer_add_slots:
        owner = _find_owner_env(env, slot)
        if owner is None or not isinstance(owner.vars.get(slot), Fraction):
            return False

    item_count = len(active_values)
    worker_count = choose_worker_count(
        item_count,
        safety.estimated_work,
        concurrency_limit=concurrency_limit,
        max_threads=getattr(world, "max_threads", None),
    )
    if worker_count < 2:
        return False

    base_rng = world.rng_state
    uses_random = safety.uses_random
    writes_own_thing = safety.writes_own_thing
    reads_world_things = safety.reads_world_things
    parent_rules = world.rules
    parent_currencies = dict(world.currencies)

    chunk = item_count // worker_count
    remainder = item_count % worker_count
    slices = []
    start = 0
    for tid in range(worker_count):
        end = start + chunk + (1 if tid < remainder else 0)
        slices.append((start, end))
        start = end

    fail_lock = threading.Lock()
    min_fail = [item_count]

    def run_slice(lo, hi):
        _WORKER_LOCAL.in_worker = True
        try:
            frac_cls = _worker_fraction_class()
            zero = frac_cls(0, 1)
            local_body = _clone_for_worker(body, frac_cls)
            local_rules = _clone_for_worker(parent_rules, frac_cls) if parent_rules else {}
            local_name = _clone_str(name)
            local_pos_name = _clone_str(pos_name) if pos_name is not None else None
            thing_map = {}
            rev_map = {}
            shard_world = _build_shard_world(
                world, frac_cls, thing_map, rev_map, local_rules, reads_world_things
            )
            shard_env = _build_shard_env(env, shard_world, frac_cls, thing_map, rev_map)
            add_targets = []
            for slot in outer_add_slots:
                local_slot = _clone_str(slot)
                owner_env = _find_owner_env(shard_env, local_slot)
                add_targets.append((slot, local_slot, owner_env))
            results = []
            with no_digit_limit(), using_currencies(parent_currencies):
                for idx in range(lo, hi):
                    if idx >= min_fail[0]:
                        break
                    item_out = []
                    shard_world._out = item_out.append
                    if uses_random:
                        shard_world.rng_state = split_rng_state(base_rng, idx)
                    for _, local_slot, owner_env in add_targets:
                        owner_env.vars[local_slot] = zero
                    orig_item = active_values[idx]
                    shard_item = _to_worker_value(orig_item, frac_cls, thing_map, rev_map)
                    inner = Env(shard_env)
                    inner.vars[local_name] = shard_item
                    if local_pos_name is not None:
                        inner.vars[local_pos_name] = frac_cls(idx + 1, 1)
                    frame = Env(inner)
                    caught = None
                    try:
                        for step in local_body:
                            shard_world.consume_revision_step()
                            step(frame)
                    except _SkipRound as signal:
                        if signal.loop != loop:
                            caught = signal
                    except _StopLoop as signal:
                        if signal.loop != loop:
                            caught = signal
                    except Exception as exc:
                        caught = exc
                    thing_delta = None
                    if writes_own_thing and type(orig_item) is Thing:
                        thing_delta = (
                            orig_item,
                            {k: _from_worker_value(v, rev_map) for k, v in shard_item.fields.items()},
                            set(shard_item.marks),
                        )
                    var_deltas = None
                    if add_targets:
                        var_deltas = [
                            (slot, _from_worker_value(owner_env.vars[local_slot], rev_map))
                            for slot, local_slot, owner_env in add_targets
                        ]
                    if caught is not None:
                        with fail_lock:
                            if idx < min_fail[0]:
                                min_fail[0] = idx
                        results.append((idx, item_out, thing_delta, var_deltas, caught))
                        break
                    results.append((idx, item_out, thing_delta, var_deltas, None))
            return results
        finally:
            _WORKER_LOCAL.in_worker = False

    pool = _get_pool(worker_count)
    futures = [pool.submit(run_slice, lo, hi) for lo, hi in slices]
    all_parts = [future.result() for future in futures]
    _LAST_DISPATCH_USED_THREADS = True

    for part in all_parts:
        for idx, item_out, thing_delta, var_deltas, exc in part:
            for text in item_out:
                world.out(text)
            if thing_delta is not None:
                orig_thing, new_fields, new_marks = thing_delta
                _apply_thing_delta(world, orig_thing, new_fields, new_marks)
            if var_deltas is not None:
                for slot, delta in var_deltas:
                    if delta != 0:
                        env.set(slot, env.get(slot) + delta)
                        if slot in world.globals.vars:
                            world.changed = True
            if exc is not None:
                if uses_random:
                    world.rng_state = advance_rng_state(base_rng, idx)
                raise exc

    if uses_random:
        world.rng_state = advance_rng_state(base_rng, item_count)
    return True
