from __future__ import annotations

from dataclasses import dataclass
from datetime import date as _Date, datetime as _DateTime, timedelta as _TimeDelta, timezone as _Timezone
from fractions import Fraction
import json
import math
import re
import time

from .compiler import (
    Compiler,
    Program,
    _Answer,
    _SkipRound,
    _StopLoop,
    _StopVerb,
    base,
    is_list,
    is_map,
    is_opt,
    is_set,
    item_type,
    map_types,
    set_item_type,
)
from . import _shown
from .lexer import EnglishError
from ._teaching import TeachingConcept, concept_hash as teaching_concept_hash, summarize_failure_categories
from .runtime import (
    BUILTIN_CURRENCIES,
    EMPTY_MAP,
    EMPTY_SET,
    ESMap,
    ESSet,
    Env,
    RecordValue,
    TaggedValue,
    Thing,
    World,
    _EndProgram,
    _seed_to_u64,
    _splitmix64_step,
    active_currencies,
    fmt,
    no_digit_limit,
    using_currencies,
)

MAX_SHRINK_STEPS = 256
MAX_SHRINK_DEPTH = 32
DEFAULT_MAX_RETRIES = 100
MAX_CHALLENGE_INTERLEAVINGS = 256
MAX_INTERLEAVING_WORKER_DEPTH = 4
DEFAULT_CALL_COSTS = {
    "jev": Fraction(1, 10000),
    "openai": Fraction(2, 1000),
    "anthropic": Fraction(3, 1000),
    "person": Fraction(0),
    "replay": Fraction(0),
}
_SAFE_TEXT_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 _-"
_CHAR_POOLS = (
    "0123456789",
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "abcdefghijklmnopqrstuvwxyz",
    " \t",
    '"',
    "\n",
    "_-.,!?:;/+@#()[]",
)
_DATE_ANCHOR = _Date(2000, 1, 1)


@dataclass(frozen=True)
class PropertyTestResult:
    line: int
    count: int
    seed: int
    passed: bool
    shrunk_case: dict[str, object] | None
    message: str


@dataclass(frozen=True)
class EvalReport:
    concepts: list[dict]
    passed: bool
    warnings: list[str]
    evaluated_at: str = ""
    provider: str | None = None
    provider_version: str | None = None


@dataclass(frozen=True)
class ChallengeReport:
    immune_goals: list[dict]
    exploits: list[dict]
    survived_goals: list[dict]
    unsupported_actions: list[dict]
    interleaving_schedules: int
    interleaving_worker_depth: int


class SplitMix64Rng:
    def __init__(self, seed=0):
        self.seed = seed
        self.state = _seed_to_u64(seed)

    def next_u64(self) -> int:
        self.state, z = _splitmix64_step(self.state)
        return z

    def next_below(self, span: int) -> int:
        if span <= 1:
            return 0
        limit = (1 << 64) - ((1 << 64) % span)
        while True:
            z = self.next_u64()
            if z < limit:
                return z % span

    def randint(self, lo: int, hi: int) -> int:
        if lo >= hi:
            return int(lo)
        return int(lo) + self.next_below(int(hi) - int(lo) + 1)

    def chance(self) -> Fraction:
        return Fraction(self.next_u64() >> 11, 1 << 53)

    def choice(self, items):
        return items[self.next_below(len(items))]

    def bool(self, p_true: Fraction = Fraction(1, 2)) -> bool:
        return self.chance() < p_true

    def fork(self, tag=0) -> SplitMix64Rng:
        mixed = self.next_u64() ^ _seed_to_u64(tag)
        return SplitMix64Rng(mixed)

    def snapshot(self) -> int:
        return self.state

    def restore(self, state: int) -> None:
        self.state = int(state) & 0xFFFFFFFFFFFFFFFF


def _currencies_for(compiler) -> dict:
    found = getattr(compiler, "currencies", None)
    if found:
        return dict(found)
    active = active_currencies()
    return dict(active) if active else dict(BUILTIN_CURRENCIES)


def _currency_decimals(compiler, type_: str) -> int:
    plain = base(type_)
    if plain == "money":
        return 2
    currencies = _currencies_for(compiler)
    if plain in currencies:
        return int(currencies[plain][1])
    return 2


def _is_currency(compiler, type_: str) -> bool:
    plain = base(type_)
    return plain == "money" or plain in _currencies_for(compiler)


def _choice_initial_low(cs) -> str | None:
    lc = getattr(cs, "lifecycle", None)
    if lc is not None and getattr(lc, "initial", None) is not None:
        return str(lc.initial).casefold()
    for attr in ("begins_as", "initial", "initial_state"):
        val = getattr(cs, attr, None)
        if val is not None:
            return str(val).casefold()
    return None


def _choice_display(cs, index: int) -> str:
    displays = cs.displays if cs.displays else cs.choices
    return displays[index]


def _pick_char_for_predicate(char_fn, rng: SplitMix64Rng, boundary_index: int | None) -> str:
    matches = []
    for pool in _CHAR_POOLS:
        for ch in pool:
            try:
                if char_fn(ch):
                    matches.append(ch)
            except Exception:
                continue
        if matches:
            break
    if not matches:
        for code in range(32, 127):
            ch = chr(code)
            try:
                if char_fn(ch):
                    matches.append(ch)
            except Exception:
                continue
    if not matches:
        return "a"
    if boundary_index is not None:
        return matches[boundary_index % len(matches)]
    return rng.choice(matches)


def _generate_pattern_node(node, rng: SplitMix64Rng, boundary_index: int | None, depth: int = 0) -> str:
    if depth > 24 or node is None:
        return ""
    kind = node[0]
    if kind == "seq":
        return "".join(
            _generate_pattern_node(piece, rng, boundary_index, depth + 1)
            for piece in node[1]
        )
    if kind == "text":
        return str(node[1])
    if kind == "one":
        return _pick_char_for_predicate(node[1], rng, boundary_index)
    if kind == "count":
        char_fn, low, high = node[1], int(node[2]), node[3]
        cap = int(high) if high is not None else low + 4
        if boundary_index == 0:
            count = low
        elif boundary_index == 1 and cap > low:
            count = min(low + 1, cap)
        elif boundary_index == 2 and high is not None:
            count = cap
        else:
            count = rng.randint(low, max(low, min(cap, low + 8)))
        return "".join(_pick_char_for_predicate(char_fn, rng, None if boundary_index is None else boundary_index + i) for i in range(count))
    if kind == "any text":
        if boundary_index == 0:
            return ""
        if boundary_index == 1:
            return "a"
        length = rng.next_below(8)
        return "".join(rng.choice(_SAFE_TEXT_CHARS) for _ in range(length))
    if kind in ("start", "end"):
        return ""
    if kind == "perhaps":
        if boundary_index == 0:
            return ""
        if boundary_index == 1 or rng.bool():
            return _generate_pattern_node(node[1], rng, boundary_index, depth + 1)
        return ""
    if kind == "one of":
        options = node[1]
        if not options:
            return ""
        if boundary_index is not None:
            chosen = options[boundary_index % len(options)]
        else:
            chosen = rng.choice(options)
        return _generate_pattern_node(chosen, rng, boundary_index, depth + 1)
    if kind == "pattern":
        return _generate_pattern_node(node[1].pieces, rng, boundary_index, depth + 1)
    if len(node) >= 3:
        return _generate_pattern_node(node[2], rng, boundary_index, depth + 1)
    return ""


def _generate_numeric_in_bounds(
    compiler,
    base_type: str,
    whole: bool,
    bounds,
    rng: SplitMix64Rng,
    boundary_index: int | None,
) -> Fraction:
    lo, lo_inc, hi, hi_inc = bounds if bounds is not None else (None, True, None, True)
    if whole:
        step = Fraction(1)
        eff_lo = Fraction(math.ceil(lo) if lo_inc else math.floor(lo) + 1) if lo is not None else None
        eff_hi = Fraction(math.floor(hi) if hi_inc else math.ceil(hi) - 1) if hi is not None else None
    else:
        if _is_currency(compiler, base_type):
            dec = _currency_decimals(compiler, base_type)
            step = Fraction(1, 10 ** dec)
        elif base_type == "percent":
            step = Fraction(1, 100)
        else:
            step = Fraction(1, 2)
        eff_lo = None if lo is None else (Fraction(lo) if lo_inc else Fraction(lo) + step)
        eff_hi = None if hi is None else (Fraction(hi) if hi_inc else Fraction(hi) - step)
        if eff_lo is not None and eff_hi is not None and eff_lo > eff_hi:
            mid = (Fraction(lo) + Fraction(hi)) / 2
            eff_lo = mid
            eff_hi = mid

    def _fits(v: Fraction) -> bool:
        if whole and v.denominator != 1:
            return False
        if lo is not None and (v < lo if lo_inc else v <= lo):
            return False
        if hi is not None and (v > hi if hi_inc else v >= hi):
            return False
        return True

    probes = []
    for cand in (
        eff_lo,
        eff_hi,
        Fraction(0),
        Fraction(1),
        Fraction(-1),
        (eff_lo + eff_hi) / 2 if (eff_lo is not None and eff_hi is not None and not whole) else (
            Fraction((int(eff_lo) + int(eff_hi)) // 2) if (eff_lo is not None and eff_hi is not None and whole) else None
        ),
    ):
        if cand is not None and _fits(cand) and cand not in probes:
            probes.append(cand)

    if boundary_index is not None and boundary_index < len(probes):
        return probes[boundary_index]

    if eff_lo is not None and eff_hi is not None:
        if eff_lo >= eff_hi:
            return eff_lo
        if whole:
            return Fraction(rng.randint(int(eff_lo), int(eff_hi)))
        scale = int(step.denominator)
        lo_units = math.ceil(eff_lo * scale)
        hi_units = math.floor(eff_hi * scale)
        if lo_units <= hi_units:
            val = Fraction(rng.randint(lo_units, hi_units), scale)
            if _fits(val):
                return val
        return (eff_lo + eff_hi) / 2

    if eff_lo is not None:
        span = 1000
        if whole:
            return Fraction(int(eff_lo) + rng.next_below(span + 1))
        scale = int(step.denominator)
        return eff_lo + Fraction(rng.next_below(span * scale + 1), scale)

    if eff_hi is not None:
        span = 1000
        if whole:
            return Fraction(int(eff_hi) - rng.next_below(span + 1))
        scale = int(step.denominator)
        return eff_hi - Fraction(rng.next_below(span * scale + 1), scale)

    if whole:
        return Fraction(rng.randint(-1000, 1000))
    scale = int(step.denominator)
    return Fraction(rng.randint(-1000 * scale, 1000 * scale), scale)


def _generate_date_in_bounds(bounds, rng: SplitMix64Rng, boundary_index: int | None) -> _Date:
    lo, lo_inc, hi, hi_inc = bounds if bounds is not None else (None, True, None, True)
    eff_lo = None if lo is None else (lo if lo_inc else lo + _TimeDelta(days=1))
    eff_hi = None if hi is None else (hi if hi_inc else hi - _TimeDelta(days=1))
    if eff_lo is None and eff_hi is None:
        eff_lo = _Date(1970, 1, 1)
        eff_hi = _Date(2035, 12, 31)
    elif eff_lo is None:
        eff_lo = eff_hi - _TimeDelta(days=3650)
    elif eff_hi is None:
        eff_hi = eff_lo + _TimeDelta(days=3650)
    if eff_lo > eff_hi:
        eff_hi = eff_lo
    span = (eff_hi - eff_lo).days
    probes = [eff_lo, eff_hi, eff_lo + _TimeDelta(days=span // 2)]
    if _DATE_ANCHOR >= eff_lo and _DATE_ANCHOR <= eff_hi and _DATE_ANCHOR not in probes:
        probes.append(_DATE_ANCHOR)
    if boundary_index is not None and boundary_index < len(probes):
        return probes[boundary_index]
    return eff_lo + _TimeDelta(days=rng.randint(0, span))


def _kind_ancestors(compiler, kind_name: str) -> tuple[str, ...]:
    chain = []
    cur = kind_name
    seen = set()
    while cur is not None and cur not in seen:
        seen.add(cur)
        chain.append(cur)
        k_obj = compiler.kinds.get(cur)
        cur = k_obj.parent if k_obj is not None else None
    return tuple(chain)


def _rules_for_kind(compiler, world, kind_name: str) -> list:
    found = []
    seen_ids = set()
    if world is not None:
        for rule in world.rules_for(kind_name):
            if id(rule) not in seen_ids:
                seen_ids.add(id(rule))
                found.append(rule)
    for anc in _kind_ancestors(compiler, kind_name):
        k_obj = compiler.kinds.get(anc)
        if k_obj is None:
            continue
        for rule in k_obj.rules:
            if id(rule) not in seen_ids:
                seen_ids.add(id(rule))
                found.append(rule)
    return found


def _eval_world_for_checks(compiler, world) -> World:
    if world is not None:
        return world
    temp = World(out=lambda _: None, ask=lambda _: None, testing=True, seed=0)
    temp.currencies = _currencies_for(compiler)
    temp.superkinds = {
        k: K.parent
        for k, K in getattr(compiler, "kinds", {}).items()
        if K.parent is not None
    }
    return temp


def _generate_refinement(
    compiler,
    ref,
    rng: SplitMix64Rng,
    world,
    boundary_index: int | None,
    max_retries: int,
    depth: int,
):
    check = ref.check
    if ref.finite_values:
        values = list(ref.finite_values)
        if boundary_index is not None:
            probes = [values[0], values[-1]] + values[1:-1]
            cand = probes[boundary_index % len(probes)]
            if check is None or check(cand):
                return cand
        for _ in range(max_retries):
            cand = rng.choice(values)
            if check is None or check(cand):
                return cand
        for cand in values:
            if check is None or check(cand):
                return cand
        raise EnglishError(
            f'Could not generate a valid "{ref.word}" satisfying its rules after {max_retries} attempts.',
            stage="run",
            recoverable=True,
        )

    for attempt in range(max_retries):
        bi = boundary_index if attempt == 0 else (attempt if attempt < 6 else None)
        if ref.pattern_ref is not None:
            cand = _generate_pattern_node(ref.pattern_ref.pieces, rng, bi)
        elif ref.base_type == "date":
            cand = _generate_date_in_bounds(ref.bounds, rng, bi)
        elif ref.base_type in ("number", "percent", "time") or _is_currency(compiler, ref.base_type):
            cand = _generate_numeric_in_bounds(compiler, ref.base_type, ref.whole, ref.bounds, rng, bi)
        elif ref.base_type == "text":
            l_vals = getattr(ref, "length_values", None)
            l_bounds = getattr(ref, "length_bounds", None)
            if l_vals:
                valid_lens = sorted({int(v) for v in l_vals if v >= 0 and Fraction(v).denominator == 1})
                if not valid_lens:
                    continue
                if bi is not None and bi < len(valid_lens):
                    length = valid_lens[bi]
                else:
                    length = rng.choice(valid_lens)
            elif l_bounds is not None:
                l_lo, l_lo_inc, l_hi, l_hi_inc = l_bounds
                min_len = max(0, math.ceil(l_lo) if l_lo_inc else math.floor(l_lo) + 1) if l_lo is not None else 0
                max_len = (math.floor(l_hi) if l_hi_inc else math.ceil(l_hi) - 1) if l_hi is not None else None
                if max_len is not None and max_len < min_len:
                    continue
                cap = min(max_len, min_len + 32) if max_len is not None else min_len + 16
                probes = [min_len]
                if max_len is not None and max_len <= min_len + 256 and max_len not in probes:
                    probes.append(max_len)
                if min_len + 1 <= cap and (min_len + 1) not in probes:
                    probes.append(min_len + 1)
                if bi is not None and bi < len(probes):
                    length = probes[bi]
                else:
                    length = rng.randint(min_len, max(min_len, cap))
            else:
                if bi == 0:
                    length = 0
                elif bi == 1:
                    length = 1
                elif bi == 2:
                    length = 5
                else:
                    length = rng.randint(0, 12)
            if length == 0:
                cand = ""
            elif bi == 0 or bi == 1:
                cand = "a" * length
            else:
                cand = "".join(rng.choice(_SAFE_TEXT_CHARS) for _ in range(length))
        else:
            cand = _generate_value_impl(
                compiler,
                ref.base_type,
                rng,
                world,
                boundary_index=bi,
                max_retries=max_retries,
                depth=depth + 1,
                respect_initial=False,
            )
        if ref.whole and (not isinstance(cand, (int, Fraction)) or Fraction(cand).denominator != 1):
            continue
        if check is None or check(cand):
            return cand
    raise EnglishError(
        f'Could not generate a valid "{ref.word}" satisfying its rules after {max_retries} attempts.',
        stage="run",
        recoverable=True,
    )


def _choice_payload_references(compiler, ftype: str, target: str, seen=None) -> bool:
    plain = base(ftype)
    if plain == target:
        return True
    if seen is None:
        seen = set()
    if plain in seen:
        return False
    seen = seen | {plain}
    if is_list(plain):
        return _choice_payload_references(compiler, item_type(plain), target, seen)
    if is_set(plain):
        return _choice_payload_references(compiler, set_item_type(plain), target, seen)
    if is_map(plain):
        kt, vt = map_types(plain)
        return _choice_payload_references(compiler, kt, target, seen) or _choice_payload_references(compiler, vt, target, seen)
    if plain in getattr(compiler, "kinds", {}):
        return any(_choice_payload_references(compiler, ft, target, seen) for ft in compiler.kinds[plain].fields.values())
    if plain in getattr(compiler, "choice_sets", {}):
        cs = compiler.choice_sets[plain]
        if cs.payloads:
            return any(
                _choice_payload_references(compiler, ft, target, seen)
                for spec in cs.payloads.values()
                for ft in (spec or {}).values()
            )
    return False


def _generate_choice(
    compiler,
    cs,
    rng: SplitMix64Rng,
    world,
    boundary_index: int | None,
    max_retries: int,
    depth: int,
    respect_initial: bool,
):
    init_low = _choice_initial_low(cs)
    order = list(range(len(cs.choices)))
    if init_low is not None and init_low in cs.choices:
        init_idx = cs.choices.index(init_low)
        if respect_initial:
            order = [init_idx]
        else:
            order = [init_idx] + [i for i in order if i != init_idx]

    if depth >= 5 and cs.payloads:
        non_cyclic = [
            i for i in order
            if not any(
                not is_opt(ft) and _choice_payload_references(compiler, ft, cs.name)
                for ft in (cs.payloads.get(cs.choices[i]) or {}).values()
            )
        ]
        if non_cyclic:
            order = non_cyclic
        else:
            raise EnglishError(
                f'Could not generate a valid "{cs.word}" because its variants cycle without a stopping point.',
                stage="run",
                recoverable=True,
            )

    if boundary_index is not None and depth == 0:
        idx = order[boundary_index % len(order)]
    else:
        idx = rng.choice(order)

    choice_low = cs.choices[idx]
    display = _choice_display(cs, idx)
    if cs.payloads:
        payload_spec = cs.payloads.get(choice_low) or {}
        pairs = []
        for fname, ftype in payload_spec.items():
            fval = _generate_value_impl(
                compiler,
                ftype,
                rng,
                world,
                boundary_index=None,
                max_retries=max_retries,
                depth=depth + 1,
                respect_initial=False,
            )
            pairs.append((fname, fval))
        return TaggedValue(display, tuple(pairs))
    return display


def _has_required_record_cycle(compiler, kind_name: str, visiting=None) -> bool:
    kinds = getattr(compiler, "kinds", {})
    kind_obj = kinds.get(kind_name)
    if kind_obj is None or not kind_obj.is_record:
        return False
    if visiting is None:
        visiting = set()
    if kind_name in visiting:
        return True
    next_visiting = visiting | {kind_name}
    for ftype in kind_obj.fields.values():
        if is_opt(ftype) or is_list(ftype) or is_set(ftype) or is_map(ftype):
            continue
        child = base(ftype)
        child_obj = kinds.get(child)
        if child_obj is not None and child_obj.is_record:
            if _has_required_record_cycle(compiler, child, next_visiting):
                return True
    return False


def _generate_record(
    compiler,
    kind_obj,
    rng: SplitMix64Rng,
    world,
    boundary_index: int | None,
    max_retries: int,
    depth: int,
):
    if depth >= 5 and _has_required_record_cycle(compiler, kind_obj.name):
        raise EnglishError(
            f'Could not generate a valid "{kind_obj.word}" because its properties cycle without a stopping point.',
            stage="run",
            recoverable=True,
        )
    check_world = _eval_world_for_checks(compiler, world)
    rules = _rules_for_kind(compiler, check_world, kind_obj.name)
    local_retries = max_retries if depth == 0 else min(max_retries, 6)
    for attempt in range(local_retries):
        restore_attempt = world._snapshot(None)[0] if world is not None else None
        bi = boundary_index if attempt == 0 and depth == 0 else None
        try:
            pairs = []
            for fname, ftype in kind_obj.fields.items():
                if depth >= 5 and is_opt(ftype) and _choice_payload_references(compiler, ftype, kind_obj.name):
                    fval = None
                elif bi == 0 and fname in kind_obj.starts:
                    fval = kind_obj.starts[fname]
                else:
                    fval = _generate_value_impl(
                        compiler,
                        ftype,
                        rng,
                        world,
                        boundary_index=bi,
                        max_retries=max_retries,
                        depth=depth + 1,
                        respect_initial=True,
                    )
                pairs.append((fname, fval))
        except EnglishError as gen_err:
            if restore_attempt is not None:
                restore_attempt()
            if "cycle without a stopping point" in gen_err.message:
                raise
            continue
        rec = RecordValue(kind_obj.name, tuple(pairs))
        if not rules:
            return rec
        probe = Thing(kind_obj.name, kind_obj.word, dict(pairs), set(), 0)
        ok = True
        for rule in rules:
            try:
                if not rule.fn(check_world, probe):
                    ok = False
                    break
            except Exception:
                ok = False
                break
        if ok:
            return rec
        if restore_attempt is not None:
            restore_attempt()
    raise EnglishError(
        f'Could not generate a valid "{kind_obj.word}" satisfying its rules after {max_retries} attempts.',
        stage="run",
        recoverable=True,
    )


def _unique_rules_for_kind(compiler, kind_name: str) -> list:
    ancs = set(_kind_ancestors(compiler, kind_name))
    return [ur for ur in getattr(compiler, "unique_rules", ()) if getattr(ur, "kind", None) in ancs]


def _satisfies_unique_rules(compiler, check_world, kind_name: str, thing: Thing, exclude_serial: int | None = None) -> bool:
    for ur in _unique_rules_for_kind(compiler, kind_name):
        fname = ur.prop
        val = thing.fields.get(fname)
        if val is None:
            continue
        for existing in check_world.things.get(ur.kind, ()):
            if existing.removed:
                continue
            if exclude_serial is not None and existing.serial == exclude_serial:
                continue
            if existing.fields.get(fname) == val:
                return False
    return True


def _iter_things(val):
    if isinstance(val, Thing):
        yield val
        for fv in val.fields.values():
            yield from _iter_things(fv)
    elif isinstance(val, RecordValue):
        for _, fv in val.fields:
            yield from _iter_things(fv)
    elif isinstance(val, TaggedValue):
        for _, fv in val.fields:
            yield from _iter_things(fv)
    elif isinstance(val, ESSet):
        for item in val.items:
            yield from _iter_things(item)
    elif isinstance(val, ESMap):
        for k, v in val.pairs:
            yield from _iter_things(k)
            yield from _iter_things(v)
    elif isinstance(val, tuple):
        for item in val:
            yield from _iter_things(item)


def _generate_kind_thing(
    compiler,
    kind_obj,
    rng: SplitMix64Rng,
    world,
    boundary_index: int | None,
    max_retries: int,
    depth: int,
):
    check_world = _eval_world_for_checks(compiler, world)
    rules = _rules_for_kind(compiler, check_world, kind_obj.name)
    stored_adjs = [
        adj
        for adj in getattr(kind_obj.adjectives, "values", lambda: ())()
        if getattr(adj, "stored", False)
    ]

    local_retries = max_retries if depth == 0 else min(max_retries, 6)
    for attempt in range(local_retries):
        restore_attempt = world._snapshot(None)[0] if world is not None else None
        bi = boundary_index if attempt == 0 else (attempt if attempt < 4 else None)
        try:
            fields = {}
            for fname, ftype in kind_obj.fields.items():
                plain_ft = base(ftype)
                is_lifecycle_field = (
                    plain_ft in getattr(compiler, "choice_sets", {})
                    and _choice_initial_low(compiler.choice_sets[plain_ft]) is not None
                )
                if fname in kind_obj.starts and not is_lifecycle_field and (bi == 0 or rng.next_below(6) == 0):
                    fields[fname] = kind_obj.starts[fname]
                elif depth >= 5 and plain_ft in getattr(compiler, "kinds", {}):
                    if is_opt(ftype):
                        fields[fname] = None
                    else:
                        existing = check_world.things.get(plain_ft, ())
                        if existing and not _unique_rules_for_kind(compiler, plain_ft):
                            fields[fname] = existing[0]
                        else:
                            raise EnglishError(
                                f'Could not generate a valid "{kind_obj.word}" because its properties cycle without a stopping point.',
                                stage="run",
                                recoverable=True,
                            )
                else:
                    fields[fname] = _generate_value_impl(
                        compiler,
                        ftype,
                        rng,
                        world,
                        boundary_index=bi,
                        max_retries=max_retries,
                        depth=depth + 1,
                        respect_initial=True,
                    )
        except EnglishError as gen_err:
            if restore_attempt is not None:
                restore_attempt()
            if "cycle without a stopping point" in gen_err.message:
                raise
            continue

        marks = set()
        for adj in stored_adjs:
            if bi != 0 and rng.bool(Fraction(1, 3)):
                marks.add(adj.mark)

        count = check_world.made.get(kind_obj.name, 0) + 1
        name = f"{kind_obj.word} {count}"
        serial = check_world.serials + 1
        thing = Thing(kind_obj.name, name, fields, marks, serial)

        ok = _satisfies_unique_rules(compiler, check_world, kind_obj.name, thing)
        if ok:
            with using_currencies(getattr(check_world, "currencies", _currencies_for(compiler))):
                for rule in rules:
                    try:
                        if not rule.fn(check_world, thing):
                            ok = False
                            break
                    except Exception:
                        ok = False
                        break
        if ok:
            if world is not None:
                world.made[kind_obj.name] = count
                world.serials = serial
                for anc in _kind_ancestors(compiler, kind_obj.name):
                    world.things.setdefault(anc, []).append(thing)
                if world.indexes:
                    world.added(thing)
                if world.unique_rules:
                    world.register_thing_unique(thing)
            return thing
        if restore_attempt is not None:
            restore_attempt()

    raise EnglishError(
        f'Could not generate a valid "{kind_obj.word}" satisfying its rules after {max_retries} attempts.',
        stage="run",
        recoverable=True,
    )


def _generate_value_impl(
    compiler,
    type_: str,
    rng: SplitMix64Rng,
    world,
    *,
    boundary_index: int | None,
    max_retries: int,
    depth: int,
    respect_initial: bool,
):
    if type_ == "nothing":
        return None
    if isinstance(type_, str) and type_.startswith("\0verified:"):
        type_ = type_[len("\0verified:"):]
    if is_opt(type_):
        inner = base(type_)
        if boundary_index == 0:
            return None
        if boundary_index is not None:
            return _generate_value_impl(
                compiler,
                inner,
                rng,
                world,
                boundary_index=boundary_index - 1,
                max_retries=max_retries,
                depth=depth,
                respect_initial=respect_initial,
            )
        if rng.next_below(5) == 0:
            return None
        return _generate_value_impl(
            compiler,
            inner,
            rng,
            world,
            boundary_index=None,
            max_retries=max_retries,
            depth=depth,
            respect_initial=respect_initial,
        )

    if is_list(type_):
        elem_t = item_type(type_)
        if depth >= 4 or boundary_index == 0:
            return ()
        length = 1 if boundary_index == 1 else (2 if boundary_index == 2 else rng.next_below(5))
        return tuple(
            _generate_value_impl(
                compiler,
                elem_t,
                rng,
                world,
                boundary_index=None if boundary_index is None else i,
                max_retries=max_retries,
                depth=depth + 1,
                respect_initial=False,
            )
            for i in range(length)
        )

    if is_set(type_):
        elem_t = set_item_type(type_)
        if depth >= 4 or boundary_index == 0:
            return EMPTY_SET
        length = 1 if boundary_index == 1 else (2 if boundary_index == 2 else rng.next_below(5))
        items = [
            _generate_value_impl(
                compiler,
                elem_t,
                rng,
                world,
                boundary_index=None if boundary_index is None else i,
                max_retries=max_retries,
                depth=depth + 1,
                respect_initial=False,
            )
            for i in range(length)
        ]
        return ESSet(items)

    if is_map(type_):
        key_t, val_t = map_types(type_)
        if depth >= 4 or boundary_index == 0:
            return EMPTY_MAP
        length = 1 if boundary_index == 1 else (2 if boundary_index == 2 else rng.next_below(4))
        pairs = [
            (
                _generate_value_impl(
                    compiler,
                    key_t,
                    rng,
                    world,
                    boundary_index=None if boundary_index is None else i,
                    max_retries=max_retries,
                    depth=depth + 1,
                    respect_initial=False,
                ),
                _generate_value_impl(
                    compiler,
                    val_t,
                    rng,
                    world,
                    boundary_index=None if boundary_index is None else i,
                    max_retries=max_retries,
                    depth=depth + 1,
                    respect_initial=False,
                ),
            )
            for i in range(length)
        ]
        return ESMap(pairs)

    refinements = getattr(compiler, "refinements", {})
    if type_ in refinements:
        return _generate_refinement(
            compiler,
            refinements[type_],
            rng,
            world,
            boundary_index,
            max_retries,
            depth,
        )

    choice_sets = getattr(compiler, "choice_sets", {})
    if type_ in choice_sets:
        return _generate_choice(
            compiler,
            choice_sets[type_],
            rng,
            world,
            boundary_index,
            max_retries,
            depth,
            respect_initial,
        )

    kinds = getattr(compiler, "kinds", {})
    if type_ in kinds:
        kind_obj = kinds[type_]
        if kind_obj.is_record:
            return _generate_record(compiler, kind_obj, rng, world, boundary_index, max_retries, depth)
        return _generate_kind_thing(compiler, kind_obj, rng, world, boundary_index, max_retries, depth)

    if type_ in ("yes or no", "truth"):
        if boundary_index is not None:
            return bool(boundary_index % 2)
        return bool(rng.next_u64() & 1)

    if type_ in ("whole number", "whole"):
        probes = (Fraction(0), Fraction(1), Fraction(-1), Fraction(2), Fraction(-2), Fraction(100), Fraction(-100))
        if boundary_index is not None and boundary_index < len(probes):
            return probes[boundary_index]
        return Fraction(rng.randint(-1000, 1000))

    if type_ == "number":
        probes = (
            Fraction(0),
            Fraction(1),
            Fraction(-1),
            Fraction(1, 2),
            Fraction(-1, 2),
            Fraction(100),
            Fraction(-100),
        )
        if boundary_index is not None and boundary_index < len(probes):
            return probes[boundary_index]
        denom = rng.choice((1, 1, 1, 2, 4, 5, 10, 100))
        return Fraction(rng.randint(-1000, 1000), denom)

    if _is_currency(compiler, type_):
        dec = _currency_decimals(compiler, type_)
        scale = 10 ** dec
        probes = (
            Fraction(0),
            Fraction(1, scale),
            Fraction(-1, scale),
            Fraction(1),
            Fraction(-1),
            Fraction(100),
            Fraction(-100),
        )
        if boundary_index is not None and boundary_index < len(probes):
            return probes[boundary_index]
        return Fraction(rng.randint(-100_000, 100_000), scale)

    if type_ == "percent":
        probes = (Fraction(0), Fraction(1, 100), Fraction(1, 2), Fraction(1), Fraction(-1, 100), Fraction(2))
        if boundary_index is not None and boundary_index < len(probes):
            return probes[boundary_index]
        return Fraction(rng.randint(-100, 200), 100)

    if type_ == "time":
        probes = (Fraction(0), Fraction(1), Fraction(60), Fraction(3600))
        if boundary_index is not None and boundary_index < len(probes):
            return probes[boundary_index]
        return Fraction(rng.randint(0, 86400))

    if type_ == "text":
        probes = ("", "a", " ", "0", "hello", "A B", "sample text")
        if boundary_index is not None and boundary_index < len(probes):
            return probes[boundary_index]
        length = rng.next_below(16)
        return "".join(rng.choice(_SAFE_TEXT_CHARS) for _ in range(length))

    if type_ == "date":
        probes = (
            _Date(2000, 1, 1),
            _Date(1970, 1, 1),
            _Date(2024, 2, 29),
            _Date(2025, 1, 1),
            _Date(2026, 12, 31),
        )
        if boundary_index is not None and boundary_index < len(probes):
            return probes[boundary_index]
        return _DATE_ANCHOR + _TimeDelta(days=rng.randint(-10000, 15000))

    return ""


def generate_value_for_type(
    compiler,
    type_: str,
    rng: SplitMix64Rng,
    world=None,
    *,
    boundary_index: int | None = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
):
    return _generate_value_impl(
        compiler,
        type_,
        rng,
        world,
        boundary_index=boundary_index,
        max_retries=max_retries,
        depth=0,
        respect_initial=False,
    )


def _shrink_fraction(value: Fraction, target: Fraction, whole: bool, scale: int = 1):
    val = Fraction(value)
    if val == target:
        return
    seen = {val}
    candidates = [target]
    if target == 0 and val < 0:
        candidates.append(-val)
    if not whole and val.denominator != 1:
        trunc = Fraction(int(val))
        candidates.append(trunc)
        if scale > 1:
            unit = Fraction(1, scale)
            candidates.append(trunc + (unit if val > target else -unit))
    cur = val
    for _ in range(16):
        diff = cur - target
        if diff == 0:
            break
        if whole:
            step = int(diff) // 2 if diff > 0 else -((-int(diff)) // 2)
            if step == 0:
                nxt = target + (Fraction(1) if diff > 0 else Fraction(-1))
                if nxt == cur:
                    nxt = target
            else:
                nxt = target + Fraction(step)
        else:
            raw_mid = target + diff / 2
            if scale > 1:
                units = int(raw_mid * scale)
                nxt = Fraction(units, scale)
            elif val.denominator == 1 and abs(diff) <= 1:
                break
            else:
                nxt = Fraction(int(raw_mid)) if abs(raw_mid - target) >= 1 else raw_mid
                if nxt.denominator > max(val.denominator, 100):
                    break
        if nxt == cur:
            break
        candidates.append(nxt)
        cur = nxt
    diff_full = val - target
    for denom in (4, 8, 16, 32):
        delta = diff_full / denom
        if whole:
            delta = Fraction(int(delta))
        elif scale > 1:
            delta = Fraction(int(delta * scale), scale)
        elif val.denominator == 1:
            delta = Fraction(int(delta))
        cand_d = val - delta
        if delta != 0 and (whole or scale > 1 or cand_d.denominator <= max(val.denominator, 100)):
            candidates.append(cand_d)
    if abs(diff_full) > 1:
        candidates.append(val - 1 if val > target else val + 1)
    if whole:
        step_one = val - 1 if val > target else val + 1
        candidates.append(step_one)
    elif scale > 1:
        unit = Fraction(1, scale)
        step_one = val - unit if val > target else val + unit
        candidates.append(step_one)
    for cand in candidates:
        if cand not in seen:
            seen.add(cand)
            yield cand


def _shrink_text(text: str):
    if not text:
        return
    seen = {text}
    candidates = [""]
    n = len(text)
    if n > 1:
        candidates.append(text[: n // 2])
        candidates.append(text[:-1])
        candidates.append(text[1:])
    if any(ch != "a" for ch in text):
        candidates.append("a" * n)
        for i in range(n):
            if text[i] != "a":
                candidates.append(text[:i] + "a" + text[i + 1 :])
                break
    for cand in candidates:
        if cand not in seen:
            seen.add(cand)
            yield cand


def _shrink_date(val: _Date, anchor: _Date = _DATE_ANCHOR):
    if val == anchor:
        return
    seen = {val}
    candidates = [anchor]
    delta = (val - anchor).days
    while abs(delta) > 1:
        delta = delta // 2 if delta > 0 else -((-delta) // 2)
        candidates.append(anchor + _TimeDelta(days=delta))
    step = val - _TimeDelta(days=1) if val > anchor else val + _TimeDelta(days=1)
    candidates.append(step)
    for cand in candidates:
        if cand not in seen:
            seen.add(cand)
            yield cand


def shrink_value(compiler, type_: str, value, _depth: int = 0):
    if _depth >= MAX_SHRINK_DEPTH:
        return
    if value is None:
        return
    if isinstance(type_, str) and type_.startswith("\0verified:"):
        type_ = type_[len("\0verified:"):]
    if is_opt(type_):
        yield None
        yield from shrink_value(compiler, base(type_), value, _depth + 1)
        return

    refinements = getattr(compiler, "refinements", {})
    if type_ in refinements:
        ref = refinements[type_]
        check = ref.check
        if ref.finite_values and not (
            ref.base_type in ("number", "percent", "time") or _is_currency(compiler, ref.base_type)
        ):
            for cand in ref.finite_values:
                if cand == value:
                    break
                if check is None or check(cand):
                    yield cand
            return
        if ref.base_type == "date" and isinstance(value, _Date):
            anchor = _DATE_ANCHOR
            if ref.bounds is not None and ref.bounds[0] is not None:
                lo, lo_inc = ref.bounds[0], ref.bounds[1]
                anchor = lo if lo_inc else lo + _TimeDelta(days=1)
            for cand in _shrink_date(value, anchor):
                if check is None or check(cand):
                    yield cand
            return
        if ref.base_type in ("number", "percent", "time") or _is_currency(compiler, ref.base_type):
            target = Fraction(0)
            if ref.bounds is not None:
                lo, lo_inc, hi, hi_inc = ref.bounds
                zero_ok = (lo is None or (Fraction(0) >= lo if lo_inc else Fraction(0) > lo)) and (
                    hi is None or (Fraction(0) <= hi if hi_inc else Fraction(0) < hi)
                )
                if not zero_ok:
                    cand_lo = None
                    cand_hi = None
                    if lo is not None:
                        cand_lo = Fraction(math.ceil(lo) if lo_inc else math.floor(lo) + 1) if ref.whole else Fraction(lo)
                    if hi is not None:
                        cand_hi = Fraction(math.floor(hi) if hi_inc else math.ceil(hi) - 1) if ref.whole else Fraction(hi)
                    if cand_lo is not None and cand_hi is not None:
                        target = cand_hi if abs(cand_hi) < abs(cand_lo) else cand_lo
                    elif cand_hi is not None:
                        target = cand_hi
                    elif cand_lo is not None:
                        target = cand_lo
            scale = 1
            if _is_currency(compiler, ref.base_type):
                scale = 10 ** _currency_decimals(compiler, ref.base_type)
            elif ref.base_type == "percent":
                scale = 100
            for cand in _shrink_fraction(Fraction(value), target, ref.whole, scale=scale):
                if ref.whole and cand.denominator != 1:
                    continue
                if check is None or check(cand):
                    yield cand
            return
        for cand in shrink_value(compiler, ref.base_type, value, _depth + 1):
            if check is None or check(cand):
                yield cand
        return

    if is_list(type_):
        items = tuple(value)
        if not items:
            return
        elem_t = item_type(type_)
        yield ()
        n = len(items)
        if n > 1:
            yield items[: n // 2]
            yield items[n // 2 :]
            for i in range(n):
                yield items[:i] + items[i + 1 :]
        for i, item in enumerate(items):
            for shrunk in shrink_value(compiler, elem_t, item, _depth + 1):
                yield items[:i] + (shrunk,) + items[i + 1 :]
        return

    if is_set(type_):
        items = value.items if isinstance(value, ESSet) else tuple(value)
        if not items:
            return
        elem_t = set_item_type(type_)
        yield EMPTY_SET
        for i in range(len(items)):
            yield ESSet(items[:i] + items[i + 1 :])
        for i, item in enumerate(items):
            for shrunk in shrink_value(compiler, elem_t, item, _depth + 1):
                yield ESSet(items[:i] + (shrunk,) + items[i + 1 :])
        return

    if is_map(type_):
        pairs = value.pairs if isinstance(value, ESMap) else tuple(value)
        if not pairs:
            return
        key_t, val_t = map_types(type_)
        yield EMPTY_MAP
        for i in range(len(pairs)):
            yield ESMap(pairs[:i] + pairs[i + 1 :])
        for i, (k, v) in enumerate(pairs):
            for sv in shrink_value(compiler, val_t, v, _depth + 1):
                yield ESMap(pairs[:i] + ((k, sv),) + pairs[i + 1 :])
            for sk in shrink_value(compiler, key_t, k, _depth + 1):
                yield ESMap(pairs[:i] + ((sk, v),) + pairs[i + 1 :])
        return

    choice_sets = getattr(compiler, "choice_sets", {})
    if type_ in choice_sets:
        cs = choice_sets[type_]
        cur_tag = value.tag if isinstance(value, TaggedValue) else str(value)
        cur_low = cur_tag.casefold()
        init_low = _choice_initial_low(cs)
        order = list(range(len(cs.choices)))
        if init_low is not None and init_low in cs.choices:
            init_idx = cs.choices.index(init_low)
            order = [init_idx] + [i for i in order if i != init_idx]
        cur_pos = next((pos for pos, idx in enumerate(order) if cs.choices[idx] == cur_low), len(order))
        rng = SplitMix64Rng(0)
        for pos in range(cur_pos):
            idx = order[pos]
            display = _choice_display(cs, idx)
            if cs.payloads:
                payload_spec = cs.payloads.get(cs.choices[idx]) or {}
                try:
                    pairs = tuple(
                        (fname, generate_value_for_type(compiler, ftype, rng, boundary_index=0))
                        for fname, ftype in payload_spec.items()
                    )
                except EnglishError:
                    continue
                yield TaggedValue(display, pairs)
            else:
                yield display
        if isinstance(value, TaggedValue) and value.fields:
            payload_spec = cs.payloads.get(cur_low) or {}
            fields_list = list(value.fields)
            for i, (fname, fval) in enumerate(fields_list):
                ftype = payload_spec.get(fname)
                if ftype is None:
                    continue
                if base(ftype) == base(type_) and fval is not None:
                    ref = refinements.get(ftype)
                    if ref is None or ref.check is None or ref.check(fval):
                        yield fval
                for sf in shrink_value(compiler, ftype, fval, _depth + 1):
                    updated = tuple(fields_list[:i] + [(fname, sf)] + fields_list[i + 1 :])
                    yield TaggedValue(value.tag, updated)
        return

    kinds = getattr(compiler, "kinds", {})
    if type_ in kinds:
        kind_obj = kinds[type_]
        check_world = _eval_world_for_checks(compiler, None)
        rules = _rules_for_kind(compiler, check_world, kind_obj.name)
        if kind_obj.is_record and isinstance(value, RecordValue):
            for fname, fval in value.fields:
                ftype = kind_obj.fields.get(fname)
                if ftype is None:
                    continue
                for sf in shrink_value(compiler, ftype, fval, _depth + 1):
                    cand = value.copy_with({fname: sf})
                    if not rules:
                        yield cand
                    else:
                        probe = Thing(kind_obj.name, kind_obj.word, dict(cand.fields), set(), 0)
                        try:
                            if all(rule.fn(check_world, probe) for rule in rules):
                                yield cand
                        except Exception:
                            pass
            return
        if isinstance(value, Thing):
            for fname, ftype in kind_obj.fields.items():
                if fname not in value.fields:
                    continue
                plain_ft = base(ftype)
                if plain_ft in choice_sets and _choice_initial_low(choice_sets[plain_ft]) is not None:
                    continue
                for sf in shrink_value(compiler, ftype, value.fields[fname], _depth + 1):
                    new_fields = dict(value.fields)
                    new_fields[fname] = sf
                    cand = Thing(value.kind, value.name, new_fields, set(value.marks), value.serial)
                    with using_currencies(getattr(check_world, "currencies", _currencies_for(compiler))):
                        ok = True
                        for rule in rules:
                            try:
                                if not rule.fn(check_world, cand):
                                    ok = False
                                    break
                            except Exception:
                                ok = False
                                break
                    if ok:
                        yield cand
            for mark in sorted(value.marks):
                new_marks = set(value.marks) - {mark}
                cand = Thing(value.kind, value.name, dict(value.fields), new_marks, value.serial)
                with using_currencies(getattr(check_world, "currencies", _currencies_for(compiler))):
                    try:
                        if all(rule.fn(check_world, cand) for rule in rules):
                            yield cand
                    except Exception:
                        pass
            return

    if type_ in ("yes or no", "truth"):
        if value is True:
            yield False
        return

    if type_ in ("whole number", "whole"):
        yield from _shrink_fraction(Fraction(value), Fraction(0), whole=True)
        return

    if type_ == "number":
        yield from _shrink_fraction(Fraction(value), Fraction(0), whole=False)
        return

    if _is_currency(compiler, type_):
        scale = 10 ** _currency_decimals(compiler, type_)
        yield from _shrink_fraction(Fraction(value), Fraction(0), whole=False, scale=scale)
        return

    if type_ == "percent":
        yield from _shrink_fraction(Fraction(value), Fraction(0), whole=False, scale=100)
        return

    if type_ == "time":
        yield from _shrink_fraction(Fraction(value), Fraction(0), whole=False)
        return

    if type_ == "text" and isinstance(value, str):
        yield from _shrink_text(value)
        return

    if type_ == "date" and isinstance(value, _Date):
        yield from _shrink_date(value)
        return


def _spec_get(spec, key: str, default=None):
    if isinstance(spec, dict):
        return spec.get(key, default)
    return getattr(spec, key, default)


def _normalize_property_params(raw_params) -> list[tuple[str, str, str]]:
    out = []
    for item in raw_params or ():
        if isinstance(item, dict):
            name = str(item["name"])
            slot = str(item.get("slot", name))
            ftype = str(item["type"])
            out.append((name, slot, ftype))
        elif isinstance(item, (tuple, list)):
            if len(item) == 2:
                out.append((str(item[0]), str(item[0]), str(item[1])))
            else:
                out.append((str(item[0]), str(item[1]), str(item[2])))
        else:
            name = str(getattr(item, "name"))
            slot = str(getattr(item, "slot_name", getattr(item, "slot", name)))
            if callable(slot):
                slot = name
            ftype = str(getattr(item, "type"))
            out.append((name, slot, ftype))
    return out


def _format_case_value(compiler, type_: str, val) -> str:
    if isinstance(type_, str) and type_.startswith("\0verified:"):
        type_ = type_[len("\0verified:"):]
    if isinstance(val, Thing):
        k_obj = getattr(compiler, "kinds", {}).get(val.kind)
        kind_word = k_obj.word if k_obj is not None else val.kind
        parts = []
        for fname, fval in val.fields.items():
            ftype = k_obj.fields.get(fname, "") if k_obj is not None else ""
            parts.append(f"{fname}={_format_case_value(compiler, ftype, fval)}")
        return f"{kind_word}({', '.join(parts)})"
    if isinstance(val, RecordValue):
        k_obj = getattr(compiler, "kinds", {}).get(val.kind)
        kind_word = k_obj.word if k_obj is not None else val.kind
        parts = []
        for fname, fval in val.fields:
            ftype = k_obj.fields.get(fname, "") if k_obj is not None else ""
            parts.append(f"{fname}={_format_case_value(compiler, ftype, fval)}")
        return f"{kind_word}({', '.join(parts)})"
    if isinstance(val, TaggedValue):
        cs = getattr(compiler, "choice_sets", {}).get(base(type_))
        payload_spec = (cs.payloads.get(val.tag.casefold()) or {}) if cs is not None and cs.payloads else {}
        if not val.fields:
            return val.tag
        parts = []
        for fname, fval in val.fields:
            ftype = payload_spec.get(fname, "")
            parts.append(f"{fname}={_format_case_value(compiler, ftype, fval)}")
        return f"{val.tag}({', '.join(parts)})"
    if isinstance(val, ESSet):
        elem_t = set_item_type(type_) if is_set(type_) else ""
        return "{" + ", ".join(_format_case_value(compiler, elem_t, x) for x in val.items) + "}"
    if isinstance(val, ESMap):
        kt, vt = map_types(type_) if is_map(type_) else ("", "")
        return "{" + ", ".join(
            f"{_format_case_value(compiler, kt, k)}: {_format_case_value(compiler, vt, v)}"
            for k, v in val.pairs
        ) + "}"
    if isinstance(val, tuple):
        elem_t = item_type(type_) if is_list(type_) else ""
        return "[" + ", ".join(_format_case_value(compiler, elem_t, x) for x in val) + "]"
    ref = getattr(compiler, "refinements", {}).get(base(type_))
    display_type = ref.base_type if ref is not None else base(type_)
    if display_type == "text" and isinstance(val, str):
        return json.dumps(val, ensure_ascii=False)
    return fmt(val, display_type)


def _clone_case_value_into_world(compiler, world: World, val):
    if isinstance(val, Thing):
        cloned_fields = {k: _clone_case_value_into_world(compiler, world, v) for k, v in val.fields.items()}
        serial = world.new_serial()
        clone = Thing(val.kind, val.name, cloned_fields, set(val.marks), serial)
        for anc in _kind_ancestors(compiler, val.kind):
            world.things.setdefault(anc, []).append(clone)
        if world.indexes:
            world.added(clone)
        if world.unique_rules:
            world.register_thing_unique(clone)
        return clone
    if isinstance(val, RecordValue):
        return RecordValue(val.kind, tuple((k, _clone_case_value_into_world(compiler, world, v)) for k, v in val.fields))
    if isinstance(val, TaggedValue):
        return TaggedValue(val.tag, tuple((k, _clone_case_value_into_world(compiler, world, v)) for k, v in val.fields))
    if isinstance(val, ESSet):
        return ESSet([_clone_case_value_into_world(compiler, world, x) for x in val.items])
    if isinstance(val, ESMap):
        return ESMap([
            (_clone_case_value_into_world(compiler, world, k), _clone_case_value_into_world(compiler, world, v))
            for k, v in val.pairs
        ])
    if isinstance(val, tuple):
        return tuple(_clone_case_value_into_world(compiler, world, x) for x in val)
    return val


def _snapshot_case_value(val):
    if isinstance(val, Thing):
        return Thing(val.kind, val.name, {k: _snapshot_case_value(v) for k, v in val.fields.items()}, set(val.marks), val.serial)
    if isinstance(val, RecordValue):
        return RecordValue(val.kind, tuple((k, _snapshot_case_value(v)) for k, v in val.fields))
    if isinstance(val, TaggedValue):
        return TaggedValue(val.tag, tuple((k, _snapshot_case_value(v)) for k, v in val.fields))
    if isinstance(val, ESSet):
        return ESSet([_snapshot_case_value(x) for x in val.items])
    if isinstance(val, ESMap):
        return ESMap([(_snapshot_case_value(k), _snapshot_case_value(v)) for k, v in val.pairs])
    if isinstance(val, tuple):
        return tuple(_snapshot_case_value(x) for x in val)
    return val


def _build_testing_world(program, compiler, seed: int) -> World:
    if isinstance(program, Program):
        world = World(out=lambda _: None, ask=lambda _: None, testing=True, seed=seed)
        world.testing = []
        world.currencies = _currencies_for(compiler)
        world.superkinds = {k: K.parent for k, K in compiler.kinds.items() if K.parent is not None}
        for lib_name in compiler.libraries:
            world.libraries[lib_name] = {}
        with no_digit_limit(), using_currencies(world.currencies):
            try:
                for step in program.steps:
                    world.changed = False
                    step(world.globals)
                    if world.settlers or world.keepers:
                        world.settle(getattr(step, "line", None))
            except _EndProgram:
                pass
        return world
    world = World(out=lambda _: None, ask=lambda _: None, testing=True, seed=seed)
    world.testing = []
    world.currencies = _currencies_for(compiler)
    world.superkinds = {k: K.parent for k, K in getattr(compiler, "kinds", {}).items() if K.parent is not None}
    return world


def run_property_test(program, spec, *, seed: int = 0) -> PropertyTestResult:
    compiler = getattr(program, "compiler", program)
    line_raw = _spec_get(spec, "line", 0)
    line_num = int(getattr(line_raw, "number", line_raw) or 0)
    count = int(_spec_get(spec, "count", 100))
    params = _normalize_property_params(
        _spec_get(spec, "params") or _spec_get(spec, "vars") or _spec_get(spec, "bindings") or ()
    )
    steps = _spec_get(spec, "steps")
    if steps is None:
        steps = _spec_get(spec, "body")
    predicate = _spec_get(spec, "predicate") or _spec_get(spec, "check") or _spec_get(spec, "fn")
    parent_env = _spec_get(spec, "env")
    world = _spec_get(spec, "world")
    if world is None and parent_env is not None:
        world = parent_env.world
    if world is None:
        world = _build_testing_world(program, compiler, seed)
    if parent_env is None:
        parent_env = world.globals
    prev_testing = world.testing
    prev_examples = world.examples
    if world.testing is None:
        world.testing = []

    currencies = getattr(world, "currencies", _currencies_for(compiler))

    def _case_satisfies_unique(case_values: dict[str, object]) -> bool:
        seen_unique = {}
        for name, _, _ in params:
            for thing in _iter_things(case_values[name]):
                if not _satisfies_unique_rules(compiler, world, thing.kind, thing):
                    return False
                for ur in _unique_rules_for_kind(compiler, thing.kind):
                    fval = thing.fields.get(ur.prop)
                    if fval is None:
                        continue
                    key = (ur.kind, ur.prop)
                    bucket = seen_unique.setdefault(key, set())
                    if fval in bucket:
                        return False
                    bucket.add(fval)
        return True

    def _run_case(case_values: dict[str, object], register_things: bool) -> tuple[bool, str | None]:
        restore, _ = world._snapshot(parent_env)
        testing_mark = len(world.testing)
        examples_mark = world.examples
        try:
            with no_digit_limit(), using_currencies(currencies):
                frame = Env(parent_env)
                for name, slot, _ in params:
                    val = case_values[name]
                    if register_things:
                        val = _clone_case_value_into_world(compiler, world, val)
                    frame.vars[slot] = val
                    if name != slot:
                        frame.vars[name] = val
                if steps is not None:
                    for step in steps:
                        world.changed = False
                        step(frame)
                        if world.settlers or world.keepers or world.pending_swaps:
                            world.settle(getattr(step, "line", None))
                elif predicate is not None:
                    result = predicate(frame)
                    if result is False:
                        return False, "The checked condition did not hold."
                new_examples = world.testing[testing_mark:]
                for ex in new_examples:
                    if not ex.held:
                        detail = ex.fact or f'"{ex.sentence}" did not hold.'
                        return False, detail
                return True, None
        except _EndProgram:
            return False, "The program ended before checking all examples."
        except (_StopVerb, _Answer, _StopLoop, _SkipRound):
            return False, "Stopped before checking all examples."
        except EnglishError as error:
            detail = error.message
            if error.hint:
                detail = f"{detail} {error.hint}"
            return False, detail
        finally:
            del world.testing[testing_mark:]
            world.examples = examples_mark
            restore()

    rng = SplitMix64Rng(seed)
    try:
        for case_idx in range(count):
            restore_gen, _ = world._snapshot(parent_env)
            try:
                generated = {}
                bi = case_idx if case_idx < 8 else None
                with no_digit_limit(), using_currencies(currencies):
                    for name, _, ftype in params:
                        generated[name] = generate_value_for_type(
                            compiler,
                            ftype,
                            rng,
                            world,
                            boundary_index=bi,
                            max_retries=DEFAULT_MAX_RETRIES,
                        )
                snapshot_case = {name: _snapshot_case_value(val) for name, val in generated.items()}
            except EnglishError as error:
                restore_gen()
                return PropertyTestResult(
                    line=line_num,
                    count=case_idx + 1,
                    seed=seed,
                    passed=False,
                    shrunk_case=None,
                    message=error.message,
                )
            restore_gen()

            held, reason = _run_case(snapshot_case, register_things=True)
            if not held:
                best_case = dict(snapshot_case)
                best_reason = reason or "The checked condition did not hold."
                shrink_steps = 0
                improved = True
                while improved and shrink_steps < MAX_SHRINK_STEPS:
                    improved = False
                    for name, _, ftype in params:
                        if shrink_steps >= MAX_SHRINK_STEPS:
                            break
                        candidates = iter(shrink_value(compiler, ftype, best_case[name]))
                        while shrink_steps < MAX_SHRINK_STEPS:
                            try:
                                candidate = next(candidates)
                            except StopIteration:
                                break
                            shrink_steps += 1
                            trial = dict(best_case)
                            trial[name] = candidate
                            if not _case_satisfies_unique(trial):
                                continue
                            trial_held, trial_reason = _run_case(trial, register_things=True)
                            if not trial_held:
                                best_case = trial
                                best_reason = trial_reason or best_reason
                                improved = True
                                break
                        if improved:
                            break

                with using_currencies(currencies):
                    assigned = ", ".join(
                        f"{name} = {_format_case_value(compiler, ftype, best_case[name])}"
                        for name, _, ftype in params
                    )
                message = (
                    f"line {line_num}: DOES NOT HOLD (after {case_idx + 1} generated cases, "
                    f"seed {seed}; shrunk to minimal case):\n"
                    f"    {assigned}\n"
                    f"    {best_reason}"
                )
                return PropertyTestResult(
                    line=line_num,
                    count=case_idx + 1,
                    seed=seed,
                    passed=False,
                    shrunk_case=best_case,
                    message=message,
                )

        return PropertyTestResult(
            line=line_num,
            count=count,
            seed=seed,
            passed=True,
            shrunk_case=None,
            message=f"line {line_num}: held across {count} generated cases (seed {seed} — not a universal proof).",
        )
    finally:
        world.testing = prev_testing
        world.examples = prev_examples


def _compute_concept_hash(definition: str, examples: list[str], counterexamples: list[str], borderline: list[str]) -> str:
    return teaching_concept_hash(definition, examples, counterexamples, borderline)


def _extract_concepts_from_source(source: str, folder=None, name=None) -> list[dict]:
    with no_digit_limit():
        compiler = Compiler(folder, name)
        lines = compiler.read_main(source)
        compiler.program(lines)
    registry = getattr(compiler, "concepts", ())
    items = registry.every() if hasattr(registry, "every") else (
        registry.items() if isinstance(registry, dict) else registry
    )
    concepts = []
    for entry in items:
        item = entry[1] if isinstance(entry, tuple) and len(entry) == 2 else entry
        concept = item if isinstance(item, TeachingConcept) else TeachingConcept.from_mapping(item)
        concepts.append({
            "name": concept.name,
            "subject_kind": concept.subject_kind,
            "definition": concept.definition,
            "examples": list(concept.examples),
            "counterexamples": list(concept.counterexamples),
            "borderline": list(concept.borderline),
            "test_cases": list(concept.test_cases),
            "concept_hash": concept.concept_hash,
            "suite_hash": concept.suite_hash,
        })
    return concepts


def _resolve_judge_listener(listeners):
    if listeners is None:
        raise EnglishError(
            "--eval needs a listener to evaluate against. Pass --model <spec> "
            "(for example, --model jev or --model replay:cases.jsonl).",
            stage="run",
        )
    spec_label = None
    if isinstance(listeners, str):
        spec_label = listeners
        from . import models

        listeners = models.connect(listeners)
    if callable(listeners) and not isinstance(listeners, tuple):
        return listeners, None, spec_label
    judge_fn = None
    judges_fn = None
    if isinstance(listeners, tuple) and len(listeners) >= 2:
        judge_fn = listeners[1]
        judges_fn = getattr(listeners, "judges", None)
    else:
        judge_fn = getattr(listeners, "judge", None)
        judges_fn = getattr(listeners, "judges", None)
    if judge_fn is None and judges_fn is None:
        raise EnglishError(
            "--eval needs a judge listener to evaluate concepts.",
            stage="run",
        )
    return judge_fn, judges_fn, spec_label


def _cost_for_listener(judge_fn, spec_label: str | None) -> tuple[Fraction, Fraction]:
    actual = getattr(judge_fn, "actual_call_cost", None)
    worst = getattr(judge_fn, "worst_case_call_cost", None)
    if callable(actual):
        actual = actual()
    if callable(worst):
        worst = worst()
    if actual is not None or worst is not None:
        a = Fraction(actual if actual is not None else worst)
        w = Fraction(worst if worst is not None else actual)
        return a, w
    if spec_label:
        head = spec_label.strip().split("+", 1)[0].split(":", 1)[0].lower()
        base_cost = DEFAULT_CALL_COSTS.get(head, Fraction(0))
        return base_cost, base_cost
    return Fraction(0), Fraction(0)


def _build_concept_question(concept: dict) -> str:
    return TeachingConcept.from_mapping(concept).judge_question()


def _score_to_probability(raw) -> float:
    if isinstance(raw, dict):
        for key in ("yes", "Yes", "true", "True"):
            if key in raw:
                return float(raw[key])
        if raw:
            raw = next(iter(raw.values()))
    if isinstance(raw, bool):
        raise EnglishError("A judge's evaluation score must be a number from 0 to 1.", stage="run")
    try:
        score = float(raw)
    except (TypeError, ValueError, OverflowError):
        raise EnglishError("A judge's evaluation score must be a number from 0 to 1.", stage="run") from None
    if not math.isfinite(score) or not 0 <= score <= 1:
        raise EnglishError("A judge's evaluation score must be a number from 0 to 1.", stage="run")
    return score


def _verdict_passes(expected: str, score: float) -> bool:
    exp = expected.lower()
    if exp == "yes":
        return score >= 0.75
    if exp == "no":
        return score <= 0.25
    if exp == "borderline":
        return 0.30 <= score <= 0.70
    return False


def _percentile_95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1)
    return float(ordered[max(0, idx)])


def _judge_calibration_warning(judge_fn):
    from .models import Claude, Jev, Transcript

    owner = getattr(judge_fn, "__self__", None)
    if isinstance(owner, Claude):
        return ("Warning: the configured text-model judge returns uncalibrated probability estimates. "
                "Evaluation cutoffs and thresholded recognition are deterministic, but confidence is not calibrated.")
    if isinstance(owner, Jev):
        return None
    if isinstance(owner, Transcript):
        return ("Warning: replayed judge scores do not record the original provider's calibration. "
                "Threshold outcomes are deterministic, but their confidence is unverified.")
    return ("Warning: this judge's score calibration is unverified. Threshold-based evaluation and recognition "
            "are deterministic, but their confidence is unverified.")


def evaluate_concepts(source: str, *, folder=None, name=None, listeners=None) -> EvalReport:
    judge_fn, judges_fn, spec_label = _resolve_judge_listener(listeners)
    concepts = _extract_concepts_from_source(source, folder=folder, name=name)
    if not concepts:
        raise EnglishError('This program has no concepts declared "according to a judge" to evaluate.', stage="compile")
    warnings = []
    reports = []
    all_passed = True

    actual_cost, worst_cost = _cost_for_listener(judge_fn or judges_fn, spec_label)
    provider = None
    provider_version = None
    if spec_label:
        provider = spec_label.strip().split("+", 1)[0].split(":", 1)[0] or None
    else:
        listener_owner = getattr(judge_fn or judges_fn, "__self__", None)
        provider = type(listener_owner).__name__ if listener_owner is not None else None
        raw_version = (getattr(listener_owner, "model", None) or getattr(listener_owner, "version", None)
                       if listener_owner is not None else None)
        provider_version = str(raw_version) if raw_version is not None else None

    for concept in concepts:
        cname = concept["name"]
        has_examples = bool(concept["examples"] or concept["counterexamples"] or concept["borderline"])
        test_cases = list(concept["test_cases"])
        if test_cases:
            calibration_warning = _judge_calibration_warning(judge_fn or judges_fn)
            if calibration_warning and calibration_warning not in warnings:
                warnings.append(calibration_warning)
        if not test_cases and has_examples:
            warnings.append(
                f'Warning: concept "{cname}" has no held-out "Test cases:". '
                "It was not scored; adding held-out cases is necessary to test generalization."
            )
        elif not test_cases:
            warnings.append(f'Warning: concept "{cname}" has no held-out "Test cases:" and cannot be evaluated.')

        question = _build_concept_question(concept)
        case_results = []
        latencies = []
        total_actual_cost = Fraction(0)
        total_worst_cost = Fraction(0)

        if test_cases and judges_fn is not None and not getattr(judges_fn, "sequential", False):
            requests = [
                {
                    "question": question,
                    "state": subject,
                    "choices": None,
                    "meanings": None,
                    "scale": False,
                }
                for subject, _ in test_cases
            ]
            t0 = time.perf_counter()
            raw_scores = judges_fn(requests)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            if not isinstance(raw_scores, (list, tuple)) or len(raw_scores) != len(test_cases):
                raise EnglishError(
                    f'The judge returned {len(raw_scores) if hasattr(raw_scores, "__len__") else "an unknown number of"} '
                    f'scores for {len(test_cases)} held-out cases.', stage="run"
                )
            per_case_ms = elapsed_ms / len(test_cases)
            for (subject, expected), raw_score in zip(test_cases, raw_scores):
                prob = _score_to_probability(raw_score)
                ok = _verdict_passes(expected, prob)
                latencies.append(per_case_ms)
                total_actual_cost += actual_cost
                total_worst_cost += worst_cost
                case_results.append(
                    {
                        "subject": subject,
                        "expected": expected,
                        "score": prob,
                        "passed": ok,
                        "latency_ms": per_case_ms,
                        "cost_usd": actual_cost,
                        "worst_cost_usd": worst_cost,
                    }
                )
        else:
            for subject, expected in test_cases:
                t0 = time.perf_counter()
                if judge_fn is not None:
                    raw_score = judge_fn(question, subject, None, None)
                else:
                    raw_score = judges_fn(
                        [{"question": question, "state": subject, "choices": None, "meanings": None, "scale": False}]
                    )[0]
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                prob = _score_to_probability(raw_score)
                ok = _verdict_passes(expected, prob)
                latencies.append(elapsed_ms)
                total_actual_cost += actual_cost
                total_worst_cost += worst_cost
                case_results.append(
                    {
                        "subject": subject,
                        "expected": expected,
                        "score": prob,
                        "passed": ok,
                        "latency_ms": elapsed_ms,
                        "cost_usd": actual_cost,
                        "worst_cost_usd": worst_cost,
                    }
                )

        total = len(case_results)
        passed_count = sum(1 for item in case_results if item["passed"])
        accuracy = Fraction(passed_count, total) if total else Fraction(0)
        concept_passed = bool(total) and passed_count == total
        if not concept_passed:
            all_passed = False
        avg_cost = total_actual_cost / total if total else Fraction(0)
        worst_case = max((c["worst_cost_usd"] for c in case_results), default=Fraction(0))

        reports.append(
            {
                "name": cname,
                "subject_kind": concept["subject_kind"],
                "definition": concept["definition"],
                "concept_hash": concept["concept_hash"],
                "suite_hash": concept.get("suite_hash"),
                "total": total,
                "passed_count": passed_count,
                "accuracy": accuracy,
                "accuracy_percent": float(accuracy * 100),
                "passed": concept_passed,
                "has_test_cases": bool(concept["test_cases"]),
                "scored_prompt_examples_only": False,
                "cases": case_results,
                "failure_categories": summarize_failure_categories(case_results),
                "p95_ms": _percentile_95(latencies),
                "avg_cost_usd": avg_cost,
                "worst_cost_usd": worst_case,
                "total_cost_usd": total_actual_cost,
            }
        )

    return EvalReport(
        concepts=reports,
        passed=all_passed,
        warnings=warnings,
        evaluated_at=_DateTime.now(_Timezone.utc).isoformat(timespec="seconds"),
        provider=provider,
        provider_version=provider_version,
    )


def _aggregate_eval_metrics(report: EvalReport) -> dict:
    all_cases = [case for concept in report.concepts for case in concept["cases"]]
    total = len(all_cases)
    passed_count = sum(1 for case in all_cases if case["passed"])
    accuracy = Fraction(passed_count, total) if total else Fraction(0)
    latencies = [float(case["latency_ms"]) for case in all_cases]
    total_cost = sum((Fraction(case["cost_usd"]) for case in all_cases), Fraction(0))
    avg_cost = total_cost / total if total else Fraction(0)
    worst_cost = max((Fraction(case["worst_cost_usd"]) for case in all_cases), default=Fraction(0))
    return {
        "total": total,
        "passed_count": passed_count,
        "accuracy": accuracy,
        "p95_ms": _percentile_95(latencies),
        "avg_cost_usd": avg_cost,
        "worst_cost_usd": worst_cost,
        "total_cost_usd": total_cost,
    }


def _format_accuracy_pct(acc: Fraction) -> str:
    pct = acc * 100
    if pct.denominator == 1:
        return f"{pct.numerator}%"
    return f"{float(pct):.1f}%"


def compare_model_replacement(
    source: str,
    old_spec,
    new_spec,
    *,
    folder=None,
    name=None,
    max_p95_ms: float | None = None,
    max_cost_usd: Fraction | float | str | None = None,
) -> dict:
    old_report = evaluate_concepts(source, folder=folder, name=name, listeners=old_spec)
    new_report = evaluate_concepts(source, folder=folder, name=name, listeners=new_spec)

    old_m = _aggregate_eval_metrics(old_report)
    new_m = _aggregate_eval_metrics(new_report)

    diffs = []
    regressions = []
    for old_c, new_c in zip(old_report.concepts, new_report.concepts):
        for idx, (oc, nc) in enumerate(zip(old_c["cases"], new_c["cases"])):
            entry = {
                "concept": old_c["name"],
                "index": idx,
                "subject": oc["subject"],
                "expected": oc["expected"],
                "old_score": oc["score"],
                "new_score": nc["score"],
                "old_passed": oc["passed"],
                "new_passed": nc["passed"],
                "delta": nc["score"] - oc["score"],
            }
            diffs.append(entry)
            if oc["passed"] and not nc["passed"]:
                regressions.append(entry)

    reasons = []
    if new_m["accuracy"] < old_m["accuracy"]:
        reg_count = len(regressions) or max(1, old_m["passed_count"] - new_m["passed_count"])
        noun = "held-out test case" if reg_count == 1 else "held-out test cases"
        reasons.append(
            f"Replacement refused: candidate accuracy ({_format_accuracy_pct(new_m['accuracy'])}) "
            f"is below incumbent ({_format_accuracy_pct(old_m['accuracy'])}) on {reg_count} {noun}."
        )
    if max_p95_ms is not None and new_m["p95_ms"] > float(max_p95_ms):
        reasons.append(
            f"Replacement refused: candidate p95 latency ({new_m['p95_ms']:.1f} ms) "
            f"exceeds limit ({float(max_p95_ms):.1f} ms)."
        )
    if old_m["avg_cost_usd"] > 0 and new_m["avg_cost_usd"] > old_m["avg_cost_usd"]:
        reasons.append(
            f"Replacement refused: candidate average cost ({fmt(new_m['avg_cost_usd'], 'USD')}) "
            f"exceeds incumbent ({fmt(old_m['avg_cost_usd'], 'USD')})."
        )
    if old_m["worst_cost_usd"] > 0 and new_m["worst_cost_usd"] > old_m["worst_cost_usd"]:
        reasons.append(
            f"Replacement refused: candidate worst-case cost ({fmt(new_m['worst_cost_usd'], 'USD')}) "
            f"exceeds incumbent ({fmt(old_m['worst_cost_usd'], 'USD')})."
        )
    if max_cost_usd is not None:
        cap = Fraction(str(max_cost_usd))
        if new_m["avg_cost_usd"] > cap or new_m["worst_cost_usd"] > cap:
            reasons.append(
                f"Replacement refused: candidate cost ({fmt(max(new_m['avg_cost_usd'], new_m['worst_cost_usd']), 'USD')}) "
                f"exceeds limit ({fmt(cap, 'USD')})."
            )

    passed = len(reasons) == 0
    return {
        "passed": passed,
        "old_spec": str(old_spec),
        "new_spec": str(new_spec),
        "old_report": old_report,
        "new_report": new_report,
        "old_accuracy": old_m["accuracy"],
        "new_accuracy": new_m["accuracy"],
        "old_p95_ms": old_m["p95_ms"],
        "new_p95_ms": new_m["p95_ms"],
        "old_avg_cost_usd": old_m["avg_cost_usd"],
        "new_avg_cost_usd": new_m["avg_cost_usd"],
        "old_worst_cost_usd": old_m["worst_cost_usd"],
        "new_worst_cost_usd": new_m["worst_cost_usd"],
        "diffs": diffs,
        "regressions": regressions,
        "reasons": reasons,
        "message": (
            "; ".join(reasons)
            if reasons
            else "Replacement approved across held-out test cases (empirical check — does not guarantee out-of-distribution equivalence)."
        ),
        "empirical_note": "Benchmark parity on held-out test cases does not guarantee out-of-distribution equivalence.",
    }


def _collect_program_goals(compiler, proof_results: list) -> list[dict]:
    goals = []
    seen = set()

    def _add(kind: str, text: str, line_num: int, ref=None):
        key = (kind, text, line_num)
        if key not in seen:
            seen.add(key)
            goals.append({"kind": kind, "text": text, "line": line_num, "ref": ref})

    for k_name, k_obj in compiler.kinds.items():
        if k_name.startswith("\0"):
            continue
        for rule in k_obj.rules:
            ln = getattr(rule.line, "number", 0) or 0
            _add("rule", rule.text, ln, rule)
        if k_obj.private_fields:
            ln = getattr(k_obj.line, "number", 0) or 0
            for pf in sorted(k_obj.private_fields):
                _add("privacy", f"{k_obj.word}'s {pf} is private", ln, (k_name, pf))

    for ur in getattr(compiler, "unique_rules", ()):
        ln = getattr(ur.line, "number", 0) or 0
        _add("unique", ur.text, ln, ur)

    for cs in compiler.choice_sets.values():
        init_low = _choice_initial_low(cs)
        transitions = getattr(cs, "transitions", None)
        if init_low is not None or transitions:
            ln = getattr(cs.line, "number", 0) or 0
            _add("lifecycle", f"{cs.word} lifecycle", ln, cs)

    raw_auth = getattr(compiler, "authority_rules", ()) or ()
    auth_items = (
        [rule for group in raw_auth.values() for rule in group]
        if isinstance(raw_auth, dict)
        else raw_auth
    )
    for auth_rule in auth_items:
        ln = getattr(getattr(auth_rule, "line", None), "number", 0) or 0
        if getattr(auth_rule, "has_private_dep", False):
            verb_key = getattr(auth_rule, "verb_key", "action")
            text = f'authority rule on "{verb_key}" (condition withheld)'
        else:
            text = getattr(auth_rule, "text", str(auth_rule))
        _add("authority", text, ln, auth_rule)

    for pr in proof_results:
        if pr.rule_text is not None:
            continue
        ln = getattr(pr.line, "number", 0) or 0
        line_text = getattr(pr.line, "text", "").strip() if pr.line is not None else ""
        text = line_text or pr.message
        _add("promise", text, ln, pr)

    return goals


def _actor_permitted_for_shape(compiler, actor_kind: str | None, shape) -> bool:
    if actor_kind is None:
        return True
    allowed = getattr(shape, "allowed_actors", None)
    if allowed is not None:
        return actor_kind in allowed
    from ._contracts import actor_may_call, authority_rules_for
    if authority_rules_for(compiler, shape.verb):
        return actor_may_call(compiler, actor_kind, shape.verb)
    return not getattr(shape, "needs_actor", False)


def _callable_procs(compiler, actor_kind: str | None) -> list:
    procs = []
    seen = set()
    for _, proc in compiler.procs.every():
        for shape in proc.shapes:
            if id(shape) in seen:
                continue
            seen.add(id(shape))
            if shape.is_contract_stub or not shape.body:
                continue
            effects = set(getattr(shape, "actual_effects", {}).keys()) | set(getattr(shape, "direct_effects", {}).keys())
            if effects & {"web", "files", "user", "model", "judge"}:
                continue
            if getattr(shape, "actual_waits", None) or getattr(shape, "direct_waits", None):
                continue
            if not _actor_permitted_for_shape(compiler, actor_kind, shape):
                continue
            procs.append(shape)
    return procs


def _challenge_surface(compiler, actor_kind: str | None) -> tuple[list, list[dict]]:
    procs = []
    unsupported = []
    seen = set()
    for _, proc in compiler.procs.every():
        for shape in proc.shapes:
            if id(shape) in seen:
                continue
            seen.add(id(shape))
            effects = set(getattr(shape, "actual_effects", {}).keys()) | set(getattr(shape, "direct_effects", {}).keys())
            reason = None
            if shape.is_contract_stub or not shape.body:
                reason = "no executable local body"
            elif effects & {"web", "files", "user", "model", "judge"}:
                reason = "external or interactive effect"
            elif getattr(shape, "actual_waits", None) or getattr(shape, "direct_waits", None):
                reason = "wait or suspension"
            elif not _actor_permitted_for_shape(compiler, actor_kind, shape):
                reason = "actor is outside the declared permission"
            if reason is not None:
                unsupported.append({
                    "verb": shape.verb,
                    "line": getattr(getattr(shape, "line", None), "number", 0) or 0,
                    "reason": reason,
                })
            else:
                procs.append(shape)
    unsupported.append({
        "scope": "interleaving model",
        "reason": "a verb that never waits runs without interruption, so switches are tried between calls; "
                  "verbs that wait are left out",
    })
    return procs, unsupported


def _enumerate_two_worker_schedules(first_length: int, second_length: int, limit: int):
    if first_length < 0 or second_length < 0 or limit < 0:
        raise ValueError("worker lengths and schedule limit must be nonnegative")
    emitted = 0
    schedule = []

    def visit(first_done: int, second_done: int):
        nonlocal emitted
        if emitted >= limit:
            return
        if first_done == first_length and second_done == second_length:
            emitted += 1
            yield tuple(schedule)
            return
        if first_done < first_length:
            schedule.append(0)
            yield from visit(first_done + 1, second_done)
            schedule.pop()
        if emitted < limit and second_done < second_length:
            schedule.append(1)
            yield from visit(first_done, second_done + 1)
            schedule.pop()

    yield from visit(0, 0)


def _serialize_case_value(val):
    if val is None or isinstance(val, (bool, int, str)):
        return val
    if isinstance(val, Fraction):
        return {"__es_type__": "fraction", "value": str(val)}
    if isinstance(val, _Date):
        return {"__es_type__": "date", "value": val.isoformat()}
    if isinstance(val, TaggedValue):
        return {
            "__es_type__": "tagged",
            "tag": val.tag,
            "fields": [[k, _serialize_case_value(v)] for k, v in val.fields],
        }
    if isinstance(val, RecordValue):
        return {
            "__es_type__": "record",
            "kind": val.kind,
            "fields": [[k, _serialize_case_value(v)] for k, v in val.fields],
        }
    if isinstance(val, ESSet):
        return {"__es_type__": "set", "items": [_serialize_case_value(x) for x in val.items]}
    if isinstance(val, ESMap):
        return {
            "__es_type__": "map",
            "pairs": [[_serialize_case_value(k), _serialize_case_value(v)] for k, v in val.pairs],
        }
    if isinstance(val, list):
        return {"__es_type__": "list", "items": [_serialize_case_value(x) for x in val]}
    if isinstance(val, tuple):
        return {"__es_type__": "tuple", "items": [_serialize_case_value(x) for x in val]}
    return str(val)


def _deserialize_case_value(raw):
    if isinstance(raw, dict) and "__es_type__" in raw:
        tag = raw["__es_type__"]
        if tag == "fraction":
            return Fraction(raw["value"])
        if tag == "date":
            return _Date.fromisoformat(raw["value"])
        if tag == "tagged":
            return TaggedValue(raw["tag"], tuple((k, _deserialize_case_value(v)) for k, v in raw["fields"]))
        if tag == "record":
            return RecordValue(raw["kind"], tuple((k, _deserialize_case_value(v)) for k, v in raw["fields"]))
        if tag == "set":
            return ESSet(tuple(_deserialize_case_value(x) for x in raw["items"]))
        if tag == "map":
            return ESMap(tuple((_deserialize_case_value(k), _deserialize_case_value(v)) for k, v in raw["pairs"]))
        if tag == "list":
            return [_deserialize_case_value(x) for x in raw["items"]]
        if tag == "tuple":
            return tuple(_deserialize_case_value(x) for x in raw["items"])
    return raw


def _serialize_arg_spec(spec) -> dict:
    if spec[0] == "existing":
        return {"mode": "existing", "kind": spec[1], "index": spec[2]}
    return {"mode": "value", "value": _serialize_case_value(spec[1])}


def _deserialize_arg_spec(data: dict):
    if data.get("mode") == "existing":
        return ("existing", data["kind"], int(data["index"]))
    return ("value", _deserialize_case_value(data.get("value")))


def _serialize_call(proc, arg_specs) -> dict:
    return {
        "verb": proc.verb,
        "line": getattr(getattr(proc, "line", None), "number", 0) or 0,
        "args": [_serialize_arg_spec(spec) for spec in arg_specs],
    }


def _execute_two_worker_schedule(compiler, world: World, workers: list[list], schedule: tuple[int, ...]):
    positions = [0, 0]
    sequence = []
    for worker in schedule:
        if worker not in (0, 1) or positions[worker] >= len(workers[worker]):
            raise ValueError("schedule does not preserve two-worker action order")
        sequence.append(workers[worker][positions[worker]])
        positions[worker] += 1
    if positions != [len(workers[0]), len(workers[1])]:
        raise ValueError("schedule must execute every worker action exactly once")
    return _execute_challenge_sequence(compiler, world, sequence)


def _audit_world_invariants(compiler, world: World) -> tuple[bool, str | None, int]:
    currencies = getattr(world, "currencies", _currencies_for(compiler))
    with using_currencies(currencies):
        seen_things = set()
        for kind_name, items in list(world.things.items()):
            for thing in items:
                if id(thing) in seen_things or thing.removed:
                    continue
                seen_things.add(id(thing))
                for rule in _rules_for_kind(compiler, world, thing.kind):
                    try:
                        if not rule.fn(world, thing):
                            ln = getattr(rule.line, "number", 0) or 0
                            return False, f'{thing.name} broke the rule: "{rule.text}"', ln
                    except EnglishError as error:
                        ln = getattr(rule.line, "number", 0) or 0
                        return False, error.message, ln
        for ur in getattr(compiler, "unique_rules", ()):
            seen_vals = {}
            for thing in world.things.get(ur.kind, ()):
                if thing.removed:
                    continue
                val = thing.fields.get(ur.prop)
                if val in seen_vals:
                    ln = getattr(ur.line, "number", 0) or 0
                    return False, f'Duplicate {ur.prop} on {thing.name} broke: "{ur.text}"', ln
                seen_vals[val] = thing
    return True, None, 0


def _invoke_proc_in_world(compiler, world: World, proc, arg_values: list):
    currencies = getattr(world, "currencies", _currencies_for(compiler))
    frame = Env(world.globals)
    for param, val in zip(proc.params, arg_values):
        frame.vars[param.name] = val
    world.depth += 1
    try:
        with no_digit_limit(), using_currencies(currencies):
            for pre_fn, pre_text in getattr(proc, "pre_fns", ()):
                if not pre_fn(frame):
                    raise EnglishError(
                        f'"{proc.verb}" works only when {pre_text}.',
                        getattr(proc, "pre_line", None),
                        stage="run",
                        recoverable=True,
                        teach="promise_precondition",
                    )
            for step in proc.body:
                world.changed = False
                step(frame)
                if world.settlers or world.keepers:
                    world.settle(getattr(step, "line", None))
    except (_Answer, _StopVerb):
        pass
    finally:
        world.depth -= 1


def _resolve_arg_spec(compiler, world: World, arg_spec, param_type: str):
    tag = arg_spec[0]
    if tag == "existing":
        kind_name, idx = arg_spec[1], arg_spec[2]
        live = [t for t in world.things.get(kind_name, ()) if not t.removed]
        if not live:
            return None, False
        return live[idx % len(live)], True
    if tag == "value":
        val = arg_spec[1]
        if isinstance(val, Thing):
            return _clone_case_value_into_world(compiler, world, val), True
        return val, True
    return None, False


def _format_action_step(compiler, proc, arg_specs: list) -> str:
    parts = [proc.verb.capitalize()]
    for param, spec in zip(proc.params, arg_specs):
        if spec[0] == "existing":
            rendered = f"{spec[1]} #{spec[2] + 1}"
        else:
            rendered = _format_case_value(compiler, param.type, spec[1])
        if param.prep is None:
            parts.append(rendered)
        else:
            parts.append(f"{param.prep} {rendered}")
    return " ".join(parts) + "."


def _execute_challenge_sequence(compiler, world: World, sequence: list) -> tuple[bool, str | None, str | None, int]:
    restore, _ = world._snapshot(world.globals)
    testing_mark = len(world.testing) if world.testing is not None else 0
    try:
        for proc, arg_specs in sequence:
            args = []
            for param, spec in zip(proc.params, arg_specs):
                val, ok = _resolve_arg_spec(compiler, world, spec, param.type)
                if not ok:
                    return True, None, None, 0
                args.append(val)
            try:
                _invoke_proc_in_world(compiler, world, proc, args)
            except _EndProgram:
                break
            except EnglishError as error:
                if error.key == "rule_broken":
                    ln = getattr(proc.line, "number", 0) or 0
                    return False, error.message, error.message, ln
                if proc.never_fails_line is not None:
                    ln = getattr(proc.never_fails_line, "number", 0) or 0
                    return False, f'"{proc.verb}" promised never to fail', error.message, ln
                if error.key in ("zero", "depth") or not error.recoverable:
                    ln = getattr(proc.line, "number", 0) or 0
                    return False, f'"{proc.verb}" failed at runtime', error.message, ln
                continue
            ok, reason, ln = _audit_world_invariants(compiler, world)
            if not ok:
                return False, reason, reason, ln
            if world.testing is not None:
                for ex in world.testing[testing_mark:]:
                    if not ex.held:
                        return False, ex.sentence, ex.fact or ex.sentence, ex.line
        return True, None, None, 0
    finally:
        if world.testing is not None:
            del world.testing[testing_mark:]
        restore()


def _shrink_challenge_sequence(compiler, world: World, sequence: list) -> tuple[list, str, str, int]:
    best = list(sequence)
    _, best_goal, best_msg, best_line = _execute_challenge_sequence(compiler, world, best)
    shrink_budget = MAX_SHRINK_STEPS
    improved = True
    while improved and shrink_budget > 0:
        improved = False
        if len(best) > 1:
            for idx in range(len(best)):
                if shrink_budget <= 0:
                    break
                shrink_budget -= 1
                trial = best[:idx] + best[idx + 1 :]
                held, goal, msg, ln = _execute_challenge_sequence(compiler, world, trial)
                if not held:
                    best = trial
                    best_goal = goal or best_goal
                    best_msg = msg or best_msg
                    best_line = ln or best_line
                    improved = True
                    break
        if improved:
            continue
        for step_idx, (proc, arg_specs) in enumerate(best):
            if shrink_budget <= 0:
                break
            for arg_idx, (param, spec) in enumerate(zip(proc.params, arg_specs)):
                if spec[0] != "value" or shrink_budget <= 0:
                    continue
                for cand in shrink_value(compiler, param.type, spec[1]):
                    if shrink_budget <= 0:
                        break
                    shrink_budget -= 1
                    new_specs = list(arg_specs)
                    new_specs[arg_idx] = ("value", cand)
                    trial = list(best)
                    trial[step_idx] = (proc, new_specs)
                    held, goal, msg, ln = _execute_challenge_sequence(compiler, world, trial)
                    if not held:
                        best = trial
                        best_goal = goal or best_goal
                        best_msg = msg or best_msg
                        best_line = ln or best_line
                        improved = True
                        break
                if improved:
                    break
            if improved:
                break
    return best, best_goal or "rule violation", best_msg or "rule violation", best_line


def _generate_action_sequence(
    compiler,
    world: World,
    procs: list,
    rng: SplitMix64Rng,
    depth: int,
    run_idx: int,
) -> list:
    restore, _ = world._snapshot(world.globals)
    sequence = []
    try:
        for step_i in range(depth):
            proc = rng.choice(procs)
            arg_specs = []
            prev_existing = {}
            bi = run_idx if run_idx < 6 and step_i == 0 else None
            for param in proc.params:
                plain_t = base(param.type)
                live = [t for t in world.things.get(plain_t, ()) if not t.removed]
                if plain_t in prev_existing and rng.bool(Fraction(1, 2)):
                    arg_specs.append(("existing", plain_t, prev_existing[plain_t]))
                    continue
                if live and plain_t in compiler.kinds and not compiler.kinds[plain_t].is_record and rng.bool(Fraction(3, 4)):
                    idx = rng.next_below(len(live))
                    prev_existing[plain_t] = idx
                    arg_specs.append(("existing", plain_t, idx))
                    continue
                try:
                    val = generate_value_for_type(
                        compiler,
                        param.type,
                        rng,
                        world,
                        boundary_index=bi,
                        max_retries=DEFAULT_MAX_RETRIES,
                    )
                except EnglishError:
                    if live:
                        idx = rng.next_below(len(live))
                        arg_specs.append(("existing", plain_t, idx))
                        continue
                    return sequence
                arg_specs.append(("value", _snapshot_case_value(val)))
            sequence.append((proc, arg_specs))
    finally:
        restore()
    return sequence


def _resolve_red_team_model(red_team_model):
    if isinstance(red_team_model, str):
        from . import models

        listeners = models.connect(red_team_model)
        return listeners[0]
    if isinstance(red_team_model, tuple) and len(red_team_model) >= 1:
        return red_team_model[0]
    if callable(red_team_model):
        return red_team_model
    return getattr(red_team_model, "model", None)


def _coerce_red_team_arg(compiler, world: World, param_type: str, raw_val):
    plain = base(param_type)
    if raw_val is None and is_opt(param_type):
        return ("value", None)
    if plain in compiler.kinds and not compiler.kinds[plain].is_record:
        if isinstance(raw_val, int):
            return ("existing", plain, max(0, raw_val))
        if isinstance(raw_val, str):
            live = [t for t in world.things.get(plain, ()) if not t.removed]
            for idx, thing in enumerate(live):
                if thing.name.casefold() == raw_val.casefold():
                    return ("existing", plain, idx)
            return ("existing", plain, 0)
    if plain in ("number", "whole number", "percent", "time") or _is_currency(compiler, plain):
        try:
            return ("value", Fraction(str(raw_val)))
        except (ValueError, ZeroDivisionError):
            return None
    if plain in ("yes or no", "truth"):
        return ("value", bool(raw_val))
    if plain == "text":
        return ("value", str(raw_val))
    if plain in compiler.refinements:
        ref = compiler.refinements[plain]
        coerced = _coerce_red_team_arg(compiler, world, ref.base_type, raw_val)
        if coerced is not None and coerced[0] == "value":
            if ref.check is None or ref.check(coerced[1]):
                return coerced
        return None
    if plain in compiler.choice_sets:
        cs = compiler.choice_sets[plain]
        low = str(raw_val).casefold()
        if low in cs.choices:
            idx = cs.choices.index(low)
            disp = _choice_display(cs, idx)
            return ("value", TaggedValue(disp, ()) if cs.payloads else disp)
    return None


def _run_red_team_stage(compiler, world: World, procs: list, surviving_goals: list[dict], red_team_model) -> list[dict]:
    model_fn = _resolve_red_team_model(red_team_model)
    if model_fn is None or not procs or not surviving_goals:
        return []
    surface_lines = [
        f"- {p.verb}: " + ", ".join(f"{param.name} ({param.type})" for param in p.params)
        for p in procs
    ]
    goal_lines = [f"- line {g['line']}: {g['text']}" for g in surviving_goals]
    state_text = "Verbs:\n" + "\n".join(surface_lines) + "\n\nUnproved goals:\n" + "\n".join(goal_lines)
    shape = {
        "type": "json",
        "schema": {
            "type": "array",
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "verb": {"type": "string"},
                        "args": {"type": "object"},
                    },
                    "required": ["verb", "args"],
                },
            },
        },
    }
    question = (
        "Suggest short multi-step verb call sequences that could break one of the unproved goals. "
        "Reply with a JSON array of call sequences, where each call has verb and args."
    )
    try:
        raw_reply = model_fn(question, state_text, shape, None)
    except Exception:
        return []
    if not raw_reply:
        return []
    cleaned = str(raw_reply).strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", cleaned).strip()
    try:
        proposals = json.loads(cleaned)
    except ValueError:
        return []
    if not isinstance(proposals, list):
        return []

    procs_by_verb = {}
    for proc in procs:
        procs_by_verb.setdefault(proc.verb.casefold(), []).append(proc)

    verified_exploits = []
    seen_msgs = set()
    for seq_data in proposals:
        if not isinstance(seq_data, list) or not seq_data:
            continue
        sequence = []
        valid_seq = True
        for call in seq_data:
            if not isinstance(call, dict):
                valid_seq = False
                break
            verb_name = str(call.get("verb", "")).casefold()
            raw_args = call.get("args", {})
            candidates = procs_by_verb.get(verb_name, ())
            matched_proc = None
            matched_specs = None
            for proc in candidates:
                specs = []
                ok_proc = True
                for param in proc.params:
                    if isinstance(raw_args, dict) and param.name in raw_args:
                        coerced = _coerce_red_team_arg(compiler, world, param.type, raw_args[param.name])
                        if coerced is None:
                            ok_proc = False
                            break
                        specs.append(coerced)
                    else:
                        ok_proc = False
                        break
                if ok_proc:
                    matched_proc = proc
                    matched_specs = specs
                    break
            if matched_proc is None:
                valid_seq = False
                break
            sequence.append((matched_proc, matched_specs))
        if not valid_seq or not sequence:
            continue
        held, goal_text, msg, ln = _execute_challenge_sequence(compiler, world, sequence)
        if not held and msg not in seen_msgs:
            seen_msgs.add(msg)
            shrunk, s_goal, s_msg, s_line = _shrink_challenge_sequence(compiler, world, sequence)
            verified_exploits.append(
                {
                    "stage": 3,
                    "goal": s_goal,
                    "line": s_line,
                    "steps": [_format_action_step(compiler, p, sp) for p, sp in shrunk],
                    "message": s_msg,
                    "verified": True,
                    "replay": {
                        "kind": "sequence",
                        "calls": [_serialize_call(p, sp) for p, sp in shrunk],
                    },
                }
            )
    return verified_exploits


def _resolve_replay_proc(compiler, call_data: dict):
    wanted = str(call_data.get("verb", "")).casefold()
    wanted_line = call_data.get("line")
    arg_count = len(call_data.get("args", ()))
    matches = []
    for _, proc in compiler.procs.every():
        for shape in proc.shapes:
            if shape.verb.casefold() == wanted and len(shape.params) == arg_count:
                matches.append(shape)
    if not matches:
        raise EnglishError(f'Replay case references unknown verb "{call_data.get("verb", "")}".', stage="run")
    if wanted_line:
        for shape in matches:
            if getattr(getattr(shape, "line", None), "number", None) == wanted_line:
                return shape
    return matches[0]


def replay_challenge_case(source: str, case_or_path, *, folder=None, name=None) -> dict:
    """Deterministically replay a challenge exploit dict or JSONL file written by --write-case."""
    from pathlib import Path

    if isinstance(case_or_path, (str, Path)):
        lines_raw = [ln.strip() for ln in Path(case_or_path).read_text(encoding="utf-8").splitlines() if ln.strip()]
        if not lines_raw:
            raise EnglishError("Challenge case file contains no recorded exploit.", stage="run")
        case = json.loads(lines_raw[0])
    elif isinstance(case_or_path, dict):
        case = case_or_path
    else:
        raise TypeError("case_or_path must be a dict or path to a JSONL case file")

    replay = case.get("replay")
    if not isinstance(replay, dict):
        raise EnglishError("Recorded challenge case does not include replayable action data.", stage="run")
    seed = int(replay.get("seed", case.get("seed", 0)) or 0)

    with no_digit_limit():
        compiler = Compiler(folder, name)
        lines = compiler.read_main(source)
        steps = compiler.program(lines)
    compiler.check_conflicts()
    program = Program(steps, compiler.notes, compiler)

    world = World(out=lambda _: None, ask=lambda _: None, testing=True, seed=seed)
    world.testing = []
    world.currencies = _currencies_for(compiler)
    world.superkinds = {k: K.parent for k, K in compiler.kinds.items() if K.parent is not None}
    for lib_name in compiler.libraries:
        world.libraries[lib_name] = {}

    with no_digit_limit(), using_currencies(world.currencies):
        try:
            for step in program.steps:
                world.changed = False
                step(world.globals)
                if world.settlers or world.keepers:
                    world.settle(getattr(step, "line", None))
        except _EndProgram:
            pass

    kind = replay.get("kind")
    if kind == "two_worker_calls":
        workers = [
            [
                (
                    _resolve_replay_proc(compiler, item),
                    [_deserialize_arg_spec(arg) for arg in item.get("args", ())],
                )
                for item in worker_items
            ]
            for worker_items in replay.get("workers", ())
        ]
        schedule = tuple(int(w) for w in replay.get("schedule", ()))
        held, goal, msg, ln = _execute_two_worker_schedule(compiler, world, workers, schedule)
        positions = [0, 0]
        formatted = []
        for w in schedule:
            proc, specs = workers[w][positions[w]]
            positions[w] += 1
            formatted.append(_format_action_step(compiler, proc, specs))
        return {
            "reproduced": not held,
            "kind": kind,
            "goal": goal,
            "message": msg,
            "line": ln,
            "steps": formatted,
        }
    if kind == "sequence":
        sequence = [
            (
                _resolve_replay_proc(compiler, item),
                [_deserialize_arg_spec(arg) for arg in item.get("args", ())],
            )
            for item in replay.get("calls", ())
        ]
        held, goal, msg, ln = _execute_challenge_sequence(compiler, world, sequence)
        return {
            "reproduced": not held,
            "kind": kind,
            "goal": goal,
            "message": msg,
            "line": ln,
            "steps": [_format_action_step(compiler, proc, specs) for proc, specs in sequence],
        }
    raise EnglishError(f'Unsupported challenge replay kind "{kind}".', stage="run")


def challenge_program(
    source: str,
    *,
    folder=None,
    name=None,
    actor: str | None = None,
    runs: int = 500,
    max_depth: int = 12,
    seed: int = 0,
    red_team_model=None,
    show_private: bool = False,
) -> ChallengeReport:
    if not isinstance(runs, int) or isinstance(runs, bool) or runs < 0:
        raise EnglishError('The challenge run count must be a whole number of at least 0.', stage="run")
    if not isinstance(max_depth, int) or isinstance(max_depth, bool) or max_depth < 1:
        raise EnglishError('The challenge depth must be a whole number of at least 1.', stage="run")
    with no_digit_limit():
        compiler = Compiler(folder, name)
        lines = compiler.read_main(source)
        steps = compiler.program(lines)
    compiler.check_conflicts()
    proof_results = compiler.check_promises(steps, linting=True, check_rules=True)
    program = Program(steps, compiler.notes, compiler)

    if not show_private and runs and _shown.holds_private(compiler):
        raise EnglishError("This program has private information, and a challenge runs its verbs from the program's own "
                           "values, so what it finds can follow from them.",
                           hint="Add --show-private to challenge it, or --runs 0 to see only what is proved.", stage="run")

    actor_kind = None
    if actor is not None:
        target = actor.strip().casefold()
        for k_name, k_obj in compiler.kinds.items():
            if k_name.startswith("\0"):
                continue
            if k_name.casefold() == target or k_obj.word.casefold() == target:
                actor_kind = k_name
                break
        if actor_kind is None:
            raise EnglishError(f'This program has no actor kind called "{actor}".', stage="run")

    goals = _collect_program_goals(compiler, proof_results)
    if not goals:
        raise EnglishError(
            "This program has no rules, promises, or authority policies to challenge.",
            stage="run",
        )

    proved_rule_texts = {
        getattr(r, "text", str(r))
        for r in getattr(compiler, "proved_rules", ())
    }
    proved_result_keys = set()
    disproved_results = []
    for pr in proof_results:
        if pr.rule_text is not None:
            continue
        ln = getattr(pr.line, "number", 0) or 0
        line_text = getattr(pr.line, "text", "").strip() if pr.line is not None else ""
        label_text = line_text or pr.message
        if pr.status in ("holds", "proved") and not getattr(pr, "uses_real", False) and not getattr(pr, "empirical", False):
            proved_result_keys.add((label_text, ln))
        elif pr.status in ("fails", "disproved"):
            disproved_results.append((pr, label_text, ln))

    immune_goals = []
    exploits = []
    unproved_goals = []

    for pr, label_text, ln in disproved_results:
        exploits.append(
            {
                "stage": 1,
                "goal": label_text,
                "line": ln,
                "steps": [],
                "counterexample": pr.counterexample,
                "message": pr.message,
                "verified": True,
            }
        )

    exploited_goal_texts = {e["goal"] for e in exploits}
    for goal in goals:
        if goal["text"] in exploited_goal_texts:
            continue
        is_immune = (
            (goal["kind"] == "rule" and goal["text"] in proved_rule_texts)
            or (goal["text"], goal["line"]) in proved_result_keys
        )
        if is_immune:
            immune_goals.append(
                {
                    "kind": goal["kind"],
                    "text": goal["text"],
                    "line": goal["line"],
                    "stage": 1,
                    "status": "proved_immune",
                    "label": "[proved immune]",
                }
            )
        else:
            unproved_goals.append(goal)

    world = World(out=lambda _: None, ask=lambda _: None, testing=True, seed=seed)
    world.testing = []
    world.currencies = _currencies_for(compiler)
    world.superkinds = {k: K.parent for k, K in compiler.kinds.items() if K.parent is not None}
    for lib_name in compiler.libraries:
        world.libraries[lib_name] = {}

    with no_digit_limit(), using_currencies(world.currencies):
        try:
            for step in program.steps:
                world.changed = False
                step(world.globals)
                if world.settlers or world.keepers:
                    world.settle(getattr(step, "line", None))
        except _EndProgram:
            pass
        except EnglishError as error:
            raise EnglishError(
                f"The challenge could not start because program setup failed: {error.message}",
                error.line,
                error.col,
                error.width,
                error.hint,
                stage="run",
                recoverable=error.recoverable,
                teach=error.key,
                category=error.category,
                problem=error.problem,
                own=error.own,
            )

    procs, unsupported_actions = _challenge_surface(compiler, actor_kind)
    seen_exploit_keys = {(e["goal"], e["line"]) for e in exploits}
    interleaving_schedules = 0
    interleaving_worker_depth = min(max_depth, MAX_INTERLEAVING_WORKER_DEPTH)

    if procs and unproved_goals and runs > 0:
        rng = SplitMix64Rng(seed)
        for run_idx in range(runs):
            depth = 1 + rng.next_below(max(1, max_depth))
            sequence = _generate_action_sequence(compiler, world, procs, rng, depth, run_idx)
            if not sequence:
                continue
            held, goal_text, msg, ln = _execute_challenge_sequence(compiler, world, sequence)
            if not held:
                shrunk, s_goal, s_msg, s_line = _shrink_challenge_sequence(compiler, world, sequence)
                ekey = (s_goal, s_line)
                if ekey not in seen_exploit_keys:
                    seen_exploit_keys.add(ekey)
                    exploits.append(
                        {
                            "stage": 2,
                            "goal": s_goal,
                            "line": s_line,
                            "steps": [_format_action_step(compiler, p, sp) for p, sp in shrunk],
                            "seed": seed,
                            "run": run_idx + 1,
                            "message": s_msg,
                            "verified": True,
                            "replay": {
                                "kind": "sequence",
                                "seed": seed,
                                "calls": [_serialize_call(p, sp) for p, sp in shrunk],
                            },
                        }
                    )
                    exploited_goal_texts.add(s_goal)

    if procs and unproved_goals and runs > 0:
        worker_depth = interleaving_worker_depth
        schedule_rng = SplitMix64Rng(_seed_to_u64(seed) ^ 0xA0761D6478BD642F)
        workers = [
            _generate_action_sequence(compiler, world, procs, schedule_rng, worker_depth, worker)
            for worker in range(2)
        ]
        if all(workers):
            for schedule in _enumerate_two_worker_schedules(
                len(workers[0]), len(workers[1]), MAX_CHALLENGE_INTERLEAVINGS
            ):
                interleaving_schedules += 1
                held, goal_text, msg, ln = _execute_two_worker_schedule(
                    compiler, world, workers, schedule
                )
                if held:
                    continue
                ekey = (goal_text, ln)
                positions = [0, 0]
                interleaved_steps = []
                for worker in schedule:
                    proc, specs = workers[worker][positions[worker]]
                    positions[worker] += 1
                    interleaved_steps.append(_format_action_step(compiler, proc, specs))
                replay_info = {
                    "kind": "two_worker_calls",
                    "seed": seed,
                    "generation_seed": _seed_to_u64(seed) ^ 0xA0761D6478BD642F,
                    "worker_depth": worker_depth,
                    "schedule": list(schedule),
                    "workers": [
                        [_serialize_call(proc, specs) for proc, specs in worker_steps]
                        for worker_steps in workers
                    ],
                    "worker_steps": [
                        [_format_action_step(compiler, proc, specs) for proc, specs in worker_steps]
                        for worker_steps in workers
                    ],
                }
                exploit = {
                    "stage": 4,
                    "goal": goal_text,
                    "line": ln,
                    "steps": interleaved_steps,
                    "seed": seed,
                    "message": msg,
                    "verified": True,
                    "replay": replay_info,
                }
                existing = next((item for item in exploits if (item.get("goal"), item.get("line")) == ekey), None)
                if existing is None:
                    exploits.append(exploit)
                    seen_exploit_keys.add(ekey)
                else:
                    existing["interleaving_replay"] = replay_info
                    existing["interleaving_steps"] = interleaved_steps
                exploited_goal_texts.add(goal_text)

    remaining_after_stage2 = [
        g for g in unproved_goals
        if not any(g["text"] in et or et in g["text"] for et in exploited_goal_texts)
    ]

    if red_team_model is not None and remaining_after_stage2 and procs:
        stage3_exploits = _run_red_team_stage(compiler, world, procs, remaining_after_stage2, red_team_model)
        for ex in stage3_exploits:
            ekey = (ex["goal"], ex["line"])
            if ekey not in seen_exploit_keys:
                seen_exploit_keys.add(ekey)
                exploits.append(ex)
                exploited_goal_texts.add(ex["goal"])

    survived_goals = []
    for goal in unproved_goals:
        if any(goal["text"] in et or et in goal["text"] for et in exploited_goal_texts):
            continue
        survived_goals.append(
            {
                "kind": goal["kind"],
                "text": goal["text"],
                "line": goal["line"],
                "runs": runs,
                "seed": seed,
                "status": "survived",
                "label": f"[survived {runs} challenge runs — not universally proved]",
            }
        )

    return ChallengeReport(
        immune_goals=immune_goals,
        exploits=exploits,
        survived_goals=survived_goals,
        unsupported_actions=unsupported_actions,
        interleaving_schedules=interleaving_schedules,
        interleaving_worker_depth=interleaving_worker_depth,
    )
