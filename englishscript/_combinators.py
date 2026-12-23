from __future__ import annotations

from dataclasses import dataclass
from dataclasses import fields, is_dataclass
from contextvars import ContextVar
from copy import copy
from itertools import count
import json
import re
from typing import Callable, Generic, Iterable, TypeVar

from .lexer import EnglishError


T = TypeVar("T")
K = TypeVar("K")
V = TypeVar("V")
_PROPOSAL_CONTEXT = ContextVar("englishscript_proposal_context", default=None)
_PROPOSAL_RUN_IDS = count(1)
_APPROVAL_SCOPE = ContextVar("englishscript_approval_scope", default=())


@dataclass(frozen=True)
class _ApprovalGrant:
    owner: object
    slot: str
    value_type: object
    value: object


def proposal_context():
    return _PROPOSAL_CONTEXT.get()


def _unusable_model_reply(error):
    from .compiler import RejectedModelReply

    return isinstance(error, RejectedModelReply)


@dataclass(frozen=True)
class ProposalResult(Generic[T]):
    value: T
    accepted: bool
    attempts: int
    reason: str | None = None


def _check_result(result):
    if isinstance(result, tuple) and len(result) == 2 and isinstance(result[0], bool):
        accepted, reason = result
        if reason is not None and not isinstance(reason, str):
            raise TypeError("a proposal rejection reason must be text")
        return accepted, reason
    if isinstance(result, bool):
        return result, None
    raise TypeError("a proposal check must return yes or no, or (yes or no, reason)")


def propose_until_accepted(propose: Callable[[str | None], T | None], accept: Callable[[T], object],
                           attempts: int, otherwise: Callable[[str], T]) -> ProposalResult[T]:
    """Try a bounded number of proposals, feeding each rejection back to the next call."""
    if isinstance(attempts, bool) or not isinstance(attempts, int) or not 1 <= attempts <= 8:
        raise ValueError("proposal attempts must be a whole number from 1 through 8")
    if not callable(propose) or not callable(accept) or not callable(otherwise):
        raise TypeError("proposal, acceptance, and otherwise steps must be callable")
    complaint = None
    for number in range(1, attempts + 1):
        candidate = propose(complaint)
        if candidate is not None:
            accepted, reason = _check_result(accept(candidate))
            if accepted:
                return ProposalResult(candidate, True, number)
            complaint = reason or "The proposal did not satisfy the acceptance conditions."
        else:
            complaint = "The model gave no proposal."
    return ProposalResult(otherwise(complaint), False, attempts, complaint)


@dataclass(frozen=True)
class Resolved(Generic[T]):
    value: T
    origin: str


def deterministic_first(exact: Callable[[], T | None], infer: Callable[[], T], *,
                        succeeded: Callable[[T | None], bool] | None = None) -> Resolved[T]:
    """Run an exact interpretation first and call the fallback only when it cannot decide."""
    value = exact()
    if (succeeded(value) if succeeded is not None else value is not None):
        return Resolved(value, "exact_parsed")
    return Resolved(infer(), "model_inferred")


def batched_map_filter(items: Iterable[T], predicate: Callable[[T], bool] | None = None, *,
                       batch: Callable[[tuple[T, ...]], Iterable[bool]] | None = None,
                       limit: int, batch_size: int = 32) -> tuple[T, ...]:
    """Filter in input order with a checked fanout cap and optional bounded batches."""
    values = tuple(items)
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
        raise ValueError("the semantic fanout limit must be a non-negative whole number")
    if len(values) > limit:
        raise EnglishError(f"This semantic operation needs {len(values)} checks, above its limit of {limit}.",
                           stage="run", recoverable=True, teach="scan_limit")
    if (predicate is None) == (batch is None):
        raise TypeError("give either a predicate or a batch function")
    if predicate is not None:
        return tuple(item for item in values if predicate(item))
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size < 1:
        raise ValueError("batch size must be a positive whole number")
    keep = []
    for start in range(0, len(values), batch_size):
        chunk = values[start:start + batch_size]
        verdicts = tuple(batch(chunk))
        if len(verdicts) != len(chunk) or any(not isinstance(verdict, bool) for verdict in verdicts):
            raise EnglishError("The batched filter returned the wrong number or kind of answers.",
                               stage="run", recoverable=True, teach="bad_reply")
        keep.extend(item for item, verdict in zip(chunk, verdicts) if verdict)
    return tuple(keep)


class ConfirmedMemo(Generic[K, V]):
    """An explicit-confirmation cache whose values are tied to a rule version."""

    def __init__(self, version: str):
        if not isinstance(version, str) or not version.strip():
            raise ValueError("a memo table needs a non-empty rule version")
        self.version = version
        self._values: dict[tuple[str, K], V] = {}

    def remember(self, key: K, value: V, *, confirmed: bool) -> None:
        if confirmed is not True:
            raise EnglishError("A result can be remembered only after explicit confirmation.",
                               stage="run", recoverable=True)
        self._values[(self.version, key)] = value

    def lookup(self, key: K, *, version: str | None = None) -> V | None:
        active_version = self.version if version is None else version
        return self._values.get((active_version, key))

    def items(self):
        return tuple((key, value) for (version, key), value in self._values.items() if version == self.version)

    def map_confirmed(self, keys: Iterable[K], key_origins: Iterable[str], *, limit: int,
                      on_miss: Callable[[K, str], V] | None = None):
        from itertools import islice
        import sys

        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
            raise ValueError("the mapping limit must be a non-negative whole number")
        values = tuple(islice(keys, min(sys.maxsize, limit + 1)))
        if len(values) > limit:
            raise EnglishError(f"This mapping exceeds the limit of {limit} lookups.",
                               stage="run", recoverable=True, teach="scan_limit")
        origins = tuple(islice(key_origins, len(values) + 1))
        if len(origins) != len(values):
            raise ValueError("each mapped key needs exactly one origin")
        if any(origin != "user_confirmed" for origin in origins):
            raise EnglishError("A mapped cache key must be confirmed with the user.",
                               stage="run", recoverable=True, teach="evidence")
        if on_miss is not None and not callable(on_miss):
            raise TypeError("the cache-miss operation must be callable")
        results = []
        for key, origin in zip(values, origins):
            cache_key = (self.version, key)
            if cache_key in self._values:
                value, value_origin = self.lookup(key), "confirmed_cache"
            elif on_miss is None:
                value, value_origin = None, "missing"
            else:
                value, value_origin = on_miss(key, origin), "model_inferred"
            results.append(MappedMemoResult(key, origin, value, value_origin))
        return tuple(results)


@dataclass(frozen=True)
class MappedMemoResult(Generic[K, V]):
    key: K
    key_origin: str
    value: V | None
    value_origin: str


_PROPOSE = re.compile(r"^Propose\s+until\s+accepted,\s+at\s+most\s+(\d+)\s+times:$", re.I)
_MAP = re.compile(
    r"^Map\s+each\s+([A-Za-z][A-Za-z0-9_]*)\s+in\s+(.+?)\s+using\s+(.+?),\s+at\s+most\s+(\d+)\s+(?:items?|lookups?),\s+and\s+let\s+(?:the\s+)?([A-Za-z][A-Za-z0-9_ ]*?)\s+be\s+the\s+results([:.])$",
    re.I,
)
_WITH_CONFIRMATION = re.compile(r"^With\s+confirmation\s+of\s+(.+):$", re.I)
_REUSE_CONFIRMATION = re.compile(r"^Reuse\s+confirmation\s+for\s+(?:the\s+)?([A-Za-z][A-Za-z0-9_ ]*)\.$", re.I)


def map_ahead(line) -> bool:
    return _MAP.fullmatch(line.text.strip()) is not None


def approval_scope_ahead(line) -> bool:
    return _WITH_CONFIRMATION.fullmatch(line.text.strip()) is not None


def reuse_confirmation_ahead(line) -> bool:
    return _REUSE_CONFIRMATION.fullmatch(line.text.strip()) is not None


def combinator_ahead(line) -> bool:
    return (_PROPOSE.fullmatch(line.text.strip()) is not None
            or map_ahead(line)
            or approval_scope_ahead(line)
            or reuse_confirmation_ahead(line))


def accept_line(line) -> bool:
    return line.text.strip().casefold() == "accept when:"


def otherwise_line(line) -> bool:
    return line.text.strip().casefold() == "otherwise:"


def _parse_expr_fragment(compiler, text, line):
    from .compiler import Sentence
    from .lexer import read_source

    parsed = read_source(text.rstrip(".") + ".", unit=compiler.unit)[0]
    parsed.number = line.number
    parsed.end_number = line.end_number
    parsed.indent = line.indent
    sentence = Sentence(parsed)
    expr = compiler.whole_value(sentence, None)
    compiler.end(sentence)
    return expr


def _split_confirmed_names(text):
    raw_parts = []
    for chunk in text.split(","):
        for piece in re.split(r"\s+and\s+", chunk.strip(), flags=re.I):
            cleaned = piece.strip()
            if cleaned.casefold().startswith("the "):
                cleaned = cleaned[4:].strip()
            if cleaned:
                raw_parts.append(" ".join(cleaned.casefold().split()))
    return raw_parts


def compile_approval_scope(compiler, lines, index):
    """Compile a scoped confirmation block that shares live user approval with helpers."""
    from .compiler import Sentence, carry_out, may_wait
    from .prover import SMayFail, SOpaque, SSeq
    from .runtime import Env
    from ._fallbacks import _origin_owner, lookup_origin

    line = lines[index]
    sentence = Sentence(line)
    match = _WITH_CONFIRMATION.fullmatch(line.text.strip())
    names = _split_confirmed_names(match.group(1))
    if not names:
        sentence.fail('Name at least one confirmed value after "With confirmation of".', teach="names")
    if not line.children:
        sentence.fail('Indent the steps that reuse this confirmation under "With confirmation of ...:".',
                      teach="sentence_form")
    bindings = []
    for name in names:
        binding = compiler.scope.find(name)
        if binding is None:
            sentence.fail(f'There is no value called "{name}" whose confirmation can be shared.', teach="unknown_variable")
        if binding.protected or compiler.type_contains_protected(binding.type):
            sentence.fail("Cannot share confirmation of protected information.", teach="privacy")
        if binding.imagined:
            sentence.fail("Cannot share confirmation of an imagined value.", teach="counterfactual")
        bindings.append((binding.slot, binding.name, binding.type))
    body = compiler.block(line.children)

    def collect_grants(env):
        grants = []
        for slot, name, value_type in bindings:
            if lookup_origin(env, slot) != "user_confirmed":
                raise EnglishError(
                    f'"{name}" must be confirmed with the user before sharing its confirmation.',
                    line, stage="run", recoverable=True, teach="evidence",
                )
            value = env.get(slot)
            if value is None:
                raise EnglishError(
                    f'Cannot share confirmation of "{name}" when it is nothing.',
                    line, stage="run", recoverable=True, teach="evidence",
                )
            grants.append(_ApprovalGrant(_origin_owner(env, slot), slot, value_type, value))
        return tuple(grants)

    def run(env):
        grants = collect_grants(env)
        token = _APPROVAL_SCOPE.set(_APPROVAL_SCOPE.get() + grants)
        try:
            compiler.run_block(body, env)
        finally:
            _APPROVAL_SCOPE.reset(token)

    symbols = tuple(getattr(item, "sym", None) for item in body)
    unread = SOpaque("a step under this confirmation", line)
    run.sym = SSeq((SMayFail("a value may not have been confirmed", line),
                    *(unread if symbol is None else symbol for symbol in symbols)))
    run.changes = any(getattr(item, "changes", False) for item in body)
    run.answers = compiler.answers(body)
    run.leaves = compiler.leaves(body)
    if may_wait(body):
        async def waiting(env):
            grants = collect_grants(env)
            token = _APPROVAL_SCOPE.set(_APPROVAL_SCOPE.get() + grants)
            try:
                await carry_out(body, Env(env))
            finally:
                _APPROVAL_SCOPE.reset(token)
        run.waits = waiting
    return index + 1, run


def compile_reuse_confirmation(compiler, lines, index):
    """Compile an explicit confirmation reuse check inside a helper."""
    from . import _policy_syntax
    from .compiler import Sentence
    from .prover import SMayFail
    from ._fallbacks import lookup_origin, store_origin

    line = lines[index]
    sentence = Sentence(line)
    if line.children:
        sentence.fail('"Reuse confirmation for ..." does not open a block.', teach="sentence_form")
    if compiler.workout is not None:
        sentence.fail("Confirmation reuse cannot be used to work out a value.", teach="working_out")
    if (_policy_syntax.current_pc_protected(compiler)[0]
            or _policy_syntax.current_pc_integrity(compiler)[0] != "verified"):
        sentence.fail("Confirmation reuse cannot depend on a protected or unverified condition.", teach="privacy")
    match = _REUSE_CONFIRMATION.fullmatch(line.text.strip())
    name = " ".join(match.group(1).casefold().split())
    binding = compiler.scope.find(name)
    if binding is None:
        sentence.fail(f'There is no value called "{name}" to reuse confirmation for.', teach="unknown_variable")
    if binding.protected or compiler.type_contains_protected(binding.type):
        sentence.fail("Cannot reuse confirmation for protected information.", teach="privacy")
    if binding.imagined:
        sentence.fail("Cannot reuse confirmation for an imagined value.", teach="counterfactual")
    slot = binding.slot
    expected_type = binding.type

    def run(env):
        current = env.get(slot)
        if current is None:
            raise EnglishError(
                f'Cannot reuse confirmation for "{name}" when it is nothing.',
                line, stage="run", recoverable=True, teach="evidence",
            )
        if lookup_origin(env, slot) == "model_inferred":
            raise EnglishError(
                f'"{name}" was inferred by a model and cannot reuse another confirmation.',
                line, stage="run", recoverable=True, teach="evidence",
            )
        for grant in reversed(_APPROVAL_SCOPE.get()):
            if (grant.value_type == expected_type
                    and type(grant.value) is type(current)
                    and grant.value == current
                    and grant.owner.vars.get(grant.slot) == grant.value
                    and grant.owner.provenance.get(("method", grant.slot)) == "user_confirmed"):
                store_origin(env, slot, "user_confirmed")
                return
        raise EnglishError(
            f'No active user confirmation covers "{name}".',
            line, stage="run", recoverable=True, teach="evidence",
        )

    run.sym = SMayFail("no active confirmation may cover the value", line)
    return index + 1, run


def compile_map(compiler, lines, index):
    """Compile a bounded, order-preserving mapping over a confirmed cache."""
    from . import _confirmed_cache, _policy_syntax
    from ._confirmed_cache import CacheEntry, _exact_type, _get_cache
    from ._counterfactual_syntax import SupposeReturnOwner, _SupposeAnswer
    from ._fallbacks import lookup_origin, origin_of, store_origin
    from .compiler import (
        Binding, Effects, Kind, Scope, Sentence, is_list, is_set, item_type, may_wait, opt, set_item_type,
    )
    from .prover import SAssign, SMayFail, SOpaque, SSeq, SUnknown
    from .runtime import Env, RecordValue

    line = lines[index]
    sentence = Sentence(line)
    match = _MAP.fullmatch(line.text.strip())
    var_name = match.group(1).casefold()
    items_text = match.group(2).strip()
    cache_name = " ".join(match.group(3).casefold().split())
    limit = int(match.group(4))
    out_name = " ".join(match.group(5).casefold().split())
    terminator = match.group(6)

    if limit < 1:
        sentence.fail('A mapping limit must be a whole number greater than zero.', teach="count")
    if compiler.workout is not None:
        sentence.fail("A confirmed cache mapping cannot be used to work out a value.", teach="working_out")
    if (_policy_syntax.current_pc_protected(compiler)[0]
            or _policy_syntax.current_pc_integrity(compiler)[0] != "verified"):
        sentence.fail("A cache mapping cannot depend on a protected or unverified condition.", teach="privacy")

    cache = _get_cache(compiler, sentence, cache_name)
    items_expr = _parse_expr_fragment(compiler, items_text, line)
    if items_expr.protected or compiler.type_contains_protected(items_expr.type):
        sentence.fail("A confirmed cache cannot map protected information.", teach="privacy")
    if items_expr.imagined:
        sentence.fail("An imagined list cannot be mapped through a confirmed cache.", teach="counterfactual")
    if is_list(items_expr.type):
        element_type = item_type(items_expr.type)
    elif is_set(items_expr.type):
        element_type = set_item_type(items_expr.type)
    else:
        sentence.fail(f'Mapping needs a list or set, not {compiler.describe(items_expr.type)}.', teach="list")
    if not compiler.fits(element_type, cache.key):
        sentence.fail(f'Each mapped key needs {compiler.describe(cache.key)}.', teach="fit")

    origins = set(items_expr.provenance_origins or ())
    has_inferred_origin = any(origin in ("model_inferred", "judge_inferred", "judge") for origin in origins)
    direct_var = bool(items_expr.key and items_expr.key[0] == "var")
    if items_expr.verb_opaque and not direct_var:
        sentence.fail("A confirmed cache mapping accepts only exact or confirmed key lists.", teach="evidence")

    if compiler.scope.find(var_name) is not None:
        sentence.fail(f'"{var_name}" already means something here.', teach="taken")
    if out_name == var_name or compiler.scope.find(out_name) is not None:
        sentence.fail(f'"{out_name}" already means something here.', teach="taken")

    has_body = terminator == ":"
    if has_body and not line.children:
        sentence.fail('Indent the miss calculation under "Map each ...:".', teach="sentence_form")
    if not has_body and line.children:
        sentence.fail('End "Map each ..." with a colon when you give a miss block.', teach="colon")

    body = None
    miss_effects = None
    ret_owner = None
    item_slot = f"\0map_item_{compiler.uid()}"
    if has_body:
        map_scope = Scope(compiler.scope)
        map_scope.names[var_name] = Binding(var_name, cache.key, focus=True, slot=item_slot)
        saved_ret = compiler.counterfactual_return
        saved_loops = compiler.loops
        ret_owner = SupposeReturnOwner(cache.value)
        compiler.counterfactual_return = ret_owner
        compiler.loops = []
        try:
            miss_effects = Effects(map_scope)
            with compiler.recording(miss_effects):
                body = compiler.block(line.children, map_scope)
        finally:
            compiler.counterfactual_return = saved_ret
            compiler.loops = saved_loops
        if not compiler.answers(body):
            sentence.fail('Every path in a "Map each" miss block must finish with "The answer is ...".',
                          teach="answer_paths")
        if ret_owner.returns_protected:
            sentence.fail("A confirmed cache mapping cannot return protected information.", teach="privacy")
        out_type = "list of " + cache.value
        entry_kind = None
    else:
        entry_kind = f"\0mapped_cache_entry:{cache.key}:{cache.value}"
        if entry_kind not in compiler.kinds:
            compiler.kinds[entry_kind] = Kind(
                entry_kind, "mapped cache entries", line,
                fields={"key": cache.key, "value": opt(cache.value), "origin": "text"},
                word="mapped cache entry", is_record=True,
            )
        out_type = "list of " + entry_kind

    out_binding = Binding(out_name, out_type, let=True)
    out_binding.protected = items_expr.protected
    out_binding.protected_from = items_expr.protected_from
    out_binding.role_deps = set(items_expr.role_deps)
    out_binding.global_deps = set(items_expr.global_deps)
    out_binding.call_deps = set(items_expr.call_deps)
    out_binding.source_deps = set(items_expr.source_deps)
    out_binding.field_deps = set(items_expr.field_deps)
    out_binding.integrity = items_expr.integrity
    out_binding.integrity_from = items_expr.integrity_from
    if ret_owner is not None:
        out_binding.role_deps |= ret_owner.result_depends_on_roles
        out_binding.global_deps |= ret_owner.result_global_deps
        out_binding.call_deps |= ret_owner.result_call_deps
        out_binding.source_deps |= ret_owner.read_sources
        out_binding.field_deps |= ret_owner.result_field_deps
        if ret_owner.returns_integrity != "verified":
            out_binding.integrity = ret_owner.returns_integrity
            out_binding.integrity_from = ret_owner.returns_integrity_from
    _policy_syntax.mark_binding_from_pc(compiler, out_binding)
    _policy_syntax.mark_binding_integrity_from_pc(compiler, out_binding)
    if compiler.scope is compiler.globals:
        out_binding.unit = compiler.unit
        out_binding.slot = compiler.slot(out_name, compiler.unit)
    out_slot = out_binding.slot
    compiler.scope.names[out_slot] = out_binding
    compiler.declare("variable", out_name, line, (0, len(line.text)),
                     lambda b=out_binding: b.reads > 0, type_=out_type)

    compiler.affects(None, ("library", f"confirmed cache {cache.runtime_name}"))
    compiler.record_read_external(line)
    compiler.record_effect("confirmed cache read", line)
    if compiler.verb is not None:
        compiler.verb.written_globals_set.add(cache.runtime_name)

    items_fn = items_expr.fn
    items_slot = items_expr.key[1] if direct_var else None
    needs_confirmation = (
        items_expr.integrity != "verified"
        or items_expr.integrity_from is not None
        or has_inferred_origin
    )

    def prepare_keys(env):
        values = tuple(items_fn(env))
        if len(values) > limit:
            raise EnglishError(
                f"This mapping needs {len(values)} checks, above its limit of {limit}.",
                line, stage="run", recoverable=True, problem="a scan limit", teach="scan_limit",
            )
        origin = lookup_origin(env, items_slot) if items_slot is not None else origin_of(env, items_expr, values)
        if origin == "model_inferred":
            raise EnglishError(
                "A mapped cache key list must be confirmed with the user.",
                line, stage="run", recoverable=True, teach="evidence",
            )
        if needs_confirmation and origin not in ("user_confirmed", "rule_derived"):
            raise EnglishError(
                "A mapped cache key list must be confirmed with the user.",
                line, stage="run", recoverable=True, teach="evidence",
            )
        for key in values:
            if not _exact_type(key, cache.key):
                raise EnglishError(
                    "The confirmed cache mapping received a key of the wrong type.",
                    line, stage="run", recoverable=True,
                )
        return values, origin == "user_confirmed"

    def run(env):
        values, keys_confirmed = prepare_keys(env)
        table = env.world.confirmed_caches.get(cache.runtime_name, {})
        results = []
        for key in values:
            entry = table.get(key)
            if body is None:
                if isinstance(entry, CacheEntry):
                    results.append(RecordValue(entry_kind, (("key", key), ("value", entry.value), ("origin", "confirmed_cache"))))
                else:
                    results.append(RecordValue(entry_kind, (("key", key), ("value", None), ("origin", "missing"))))
            elif isinstance(entry, CacheEntry):
                results.append(entry.value)
            else:
                frame = Env(env)
                frame.vars[item_slot] = key
                if keys_confirmed:
                    store_origin(frame, item_slot, "user_confirmed")
                answered = False
                try:
                    for inner in body:
                        inner(frame)
                except _SupposeAnswer as ans:
                    results.append(ans.value)
                    answered = True
                if not answered:
                    raise EnglishError("A mapping miss block finished without an answer.", line, stage="run",
                                       teach="answer_paths")
        env.vars[out_slot] = tuple(results)

    acts = miss_effects is not None and (miss_effects.changes or miss_effects.called_procs)
    run.sym = SSeq((
        SOpaque("working out the missing values", line) if acts else SMayFail("a mapping can fail", line),
        SAssign("var", out_slot, None, SUnknown(out_type, "bounded confirmed cache mapping"), line, name=out_name,
                val_type=out_type)))
    run.changes = bool(body) and any(getattr(item, "changes", False) for item in body)
    if body is not None and may_wait(body):
        async def waiting(env):
            values, keys_confirmed = prepare_keys(env)
            table = env.world.confirmed_caches.get(cache.runtime_name, {})
            results = []
            for key in values:
                entry = table.get(key)
                if isinstance(entry, CacheEntry):
                    results.append(entry.value)
                else:
                    frame = Env(env)
                    frame.vars[item_slot] = key
                    if keys_confirmed:
                        store_origin(frame, item_slot, "user_confirmed")
                    answered = False
                    try:
                        for inner in body:
                            wait_fn = getattr(inner, "waits", None)
                            if wait_fn is None:
                                inner(frame)
                            else:
                                await wait_fn(frame)
                    except _SupposeAnswer as ans:
                        results.append(ans.value)
                        answered = True
                    if not answered:
                        raise EnglishError("A mapping miss block finished without an answer.", line, stage="run",
                                           teach="answer_paths")
            env.vars[out_slot] = tuple(results)
        run.waits = waiting
    return index + 1, run


def compile_combinator(compiler, lines, index):
    """Dispatch authored combinator statements."""
    line = lines[index]
    if map_ahead(line):
        return compile_map(compiler, lines, index)
    if approval_scope_ahead(line):
        return compile_approval_scope(compiler, lines, index)
    if reuse_confirmation_ahead(line):
        return compile_reuse_confirmation(compiler, lines, index)
    return compile_propose(compiler, lines, index)


def compile_propose(compiler, lines, index):
    """Compile a bounded proposal block and its adjacent acceptance and fallback clauses."""
    from .compiler import Sentence, Scope
    from .prover import SAsk, SAssign, SBool, SCall, SCmp, SConst, SIf, SJudge, SOpaque, SProposalFallback, SProposalReadable, SSeq, SUnknown, SVar
    from .runtime import Env

    line = lines[index]
    match = _PROPOSE.fullmatch(line.text.strip())
    if match is None:
        return index + 1, compiler.statement(line)
    attempts = int(match.group(1))
    if not 1 <= attempts <= 8:
        Sentence(line).fail('A proposal limit is from 1 through 8 times.', teach="count")
    if index + 2 >= len(lines) or not accept_line(lines[index + 1]) or not otherwise_line(lines[index + 2]):
        Sentence(line).fail('A proposal needs an "Accept when:" clause and an "Otherwise:" clause straight after it.',
                            teach="sentence_form")
    acceptance_line, otherwise = lines[index + 1], lines[index + 2]
    if not line.children:
        Sentence(line).fail("A proposal needs instructions to produce a candidate.", teach="sentence_form")
    if not acceptance_line.children:
        Sentence(acceptance_line).fail('Say what makes a proposal acceptable under "Accept when:".',
                                       teach="sentence_form")
    if not otherwise.children:
        Sentence(otherwise).fail('Say what to do when no proposal is accepted under "Otherwise:".',
                                 teach="sentence_form")

    old_line = compiler.line
    old_scope = compiler.scope
    scope = Scope(compiler.scope)
    try:
        body = compiler.block(line.children, scope)
        reply_slots = tuple(item.sym.slot for item in body if isinstance(getattr(item, "sym", None), SAsk))
        if len(reply_slots) != 1:
            Sentence(line).fail("A bounded proposal needs exactly one typed model reply as its result.",
                                teach="sentence_form")
        result_slot = reply_slots[0]
        result_binding = scope.names.get(result_slot)
        if result_binding is None:
            Sentence(line).fail("I cannot find the typed proposal result in its block.", teach="sentence_form")
        checks = []
        compiler.scope = scope
        for condition_line in acceptance_line.children:
            compiler.line = condition_line
            sentence = Sentence(condition_line)
            check = compiler.condition(sentence)
            compiler.end(sentence)
            if check.sym is None:
                sentence.fail("An acceptance check must have an exact condition the checker can follow.",
                              teach="sentence_form")
            if check.protected:
                sentence.fail("An acceptance check cannot depend on protected information.", teach="privacy")
            if _contains_symbol(check.sym, (SJudge, SCall, SOpaque, SUnknown)):
                sentence.fail("An acceptance check must be exact and self-contained.", teach="sentence_form")
            checks.append(check)
        fallback_scope = Scope(old_scope)
        fallback_binding = copy(result_binding)
        fallback_binding.reads = 0
        fallback_scope.names[fallback_binding.slot] = fallback_binding
        fallback = compiler.block(otherwise.children, fallback_scope)
    finally:
        compiler.line = old_line
        compiler.scope = old_scope
    if any(not _proposal_body_step(item, SAssign, SAsk, scope) for item in body):
        Sentence(line).fail("A proposal may ask for a candidate and calculate local values, but cannot change the world.",
                            teach="sentence_form")
    fallback_assigns_result = any(
        isinstance(getattr(item, "sym", None), SAssign)
        and item.sym.target_kind == "var"
        and item.sym.target == result_slot
        for item in fallback
    )
    fallback_terminates = bool(fallback) and getattr(fallback[-1], "leaves", False)
    fallback_assignment = next((
        item for item in fallback
        if isinstance(getattr(item, "sym", None), SAssign)
        and item.sym.target_kind == "var"
        and item.sym.target == result_slot
    ), None)
    if fallback_assigns_result:
        if fallback[0] is not fallback_assignment:
            Sentence(otherwise).fail("Set the result before using it in the fallback.", teach="sentence_form")
        if (_contains_symbol(fallback_assignment.sym.expr, (SAsk, SCall, SJudge, SOpaque, SUnknown))
                or _contains_slot(fallback_assignment.sym.expr, SVar, result_slot)):
            Sentence(otherwise).fail("The fallback result must come from an exact, self-contained calculation.",
                                     teach="sentence_form")
    elif fallback_binding.reads:
        Sentence(otherwise).fail("The fallback cannot read a proposal that did not pass its checks.",
                                 teach="sentence_form")
    if not fallback_assigns_result and not fallback_terminates:
        Sentence(otherwise).fail("The fallback must assign the result or end the program; it cannot return a rejected proposal.",
                                 teach="sentence_form")
    if old_scope.find(result_binding.name) is not None:
        Sentence(line).fail(f'"{result_binding.name}" already means something outside this proposal.', teach="taken")
    old_scope.names[result_binding.slot] = result_binding
    proposal_run_id = next(_PROPOSAL_RUN_IDS)

    def rejection_reason(failed):
        exact_checks = [acceptance_line.children[int(number) - 1].text.strip() for number in failed]
        return "The proposal failed acceptance checks " + ", ".join(failed) + ": " + json.dumps(
            exact_checks, ensure_ascii=True, separators=(",", ":")) + "."

    check_sym = checks[0].sym if len(checks) == 1 else SBool("and", tuple(item.sym for item in checks))
    readable_slot = f"\0proposal-readable-{proposal_run_id}"
    readable = SCmp("==", SVar(readable_slot, "proposal reply is readable", "yes or no"),
                    SConst(True, "yes or no"))
    fallback_symbols = tuple(getattr(item, "sym", None) for item in fallback)
    fallback_symbols = tuple(
        symbol if symbol is not None else SOpaque("proposal fallback step", otherwise)
        for symbol in fallback_symbols
    )
    fallback_after_check = (SProposalFallback(result_slot, line),) + fallback_symbols
    fallback_unreadable = (SProposalFallback(result_slot, line, unreadable=True),) + fallback_symbols
    readable_attempt = SIf(((check_sym, ()),), fallback_after_check, line)
    symbolic = SSeq(tuple(getattr(item, "sym", SOpaque("proposal calculation", line)) for item in body) + (
        SProposalReadable(readable_slot, line),
        SIf(((readable, (readable_attempt,)),), fallback_unreadable, line),
    ))

    def publish(frame, parent):
        parent.vars[result_slot] = frame.get(result_slot)

    def publish_fallback(frame, parent):
        if fallback_assigns_result:
            parent.vars[result_slot] = frame.get(result_slot)

    def run(env):
        complaint = None
        for attempt in range(1, attempts + 1):
            frame = Env(env)
            token = _PROPOSAL_CONTEXT.set((complaint, (proposal_run_id, attempt)))
            unusable = False
            try:
                for step in body:
                    step(frame)
            except EnglishError as error:
                if not _unusable_model_reply(error):
                    raise
                unusable = True
            finally:
                _PROPOSAL_CONTEXT.reset(token)
            if unusable:
                complaint = "The model's reply could not be read as the requested type."
                continue
            failed = []
            for number, check in enumerate(checks, 1):
                if not check.fn(frame):
                    failed.append(str(number))
                    break
            if not failed:
                publish(frame, env)
                return
            complaint = rejection_reason(failed)
        frame = Env(env)
        frame.vars[result_slot] = None
        for step in fallback:
            step(frame)
        publish_fallback(frame, env)

    step = run
    step.changes = any(getattr(item, "changes", False) for item in (*body, *fallback))
    step.sym = symbolic
    waits = any(getattr(item, "waits", None) is not None for item in (*body, *fallback))
    if waits:
        async def waiting(env):
            complaint = None
            for attempt in range(1, attempts + 1):
                frame = Env(env)
                token = _PROPOSAL_CONTEXT.set((complaint, (proposal_run_id, attempt)))
                unusable = False
                try:
                    for item in body:
                        waiting = getattr(item, "waits", None)
                        if waiting is None:
                            item(frame)
                        else:
                            await waiting(frame)
                except EnglishError as error:
                    if not _unusable_model_reply(error):
                        raise
                    unusable = True
                finally:
                    _PROPOSAL_CONTEXT.reset(token)
                if unusable:
                    complaint = "The model's reply could not be read as the requested type."
                    continue
                failed = []
                for number, check in enumerate(checks, 1):
                    if not check.fn(frame):
                        failed.append(str(number))
                        break
                if not failed:
                    publish(frame, env)
                    return
                complaint = rejection_reason(failed)
            frame = Env(env)
            frame.vars[result_slot] = None
            for item in fallback:
                waiting = getattr(item, "waits", None)
                if waiting is None:
                    item(frame)
                else:
                    await waiting(frame)
            publish_fallback(frame, env)
        step.waits = waiting
    return index + 3, step


def _contains_symbol(value, symbol_type, seen=None):
    if isinstance(value, symbol_type):
        return True
    if value is None or isinstance(value, (str, bytes, int, float, bool)):
        return False
    if seen is None:
        seen = set()
    identity = id(value)
    if identity in seen:
        return False
    seen.add(identity)
    if isinstance(value, (tuple, list)):
        return any(_contains_symbol(item, symbol_type, seen) for item in value)
    if isinstance(value, dict):
        return any(_contains_symbol(item, symbol_type, seen) for item in value.values())
    if is_dataclass(value):
        return any(
            _contains_symbol(getattr(value, field.name), symbol_type, seen)
            for field in fields(value) if field.name not in {"line", "unit", "scope", "compiler", "env"}
        )
    return False


def _contains_slot(value, symbol_type, slot, seen=None):
    if isinstance(value, symbol_type) and value.slot == slot:
        return True
    if value is None or isinstance(value, (str, bytes, int, float, bool)):
        return False
    if seen is None:
        seen = set()
    identity = id(value)
    if identity in seen:
        return False
    seen.add(identity)
    if isinstance(value, (tuple, list)):
        return any(_contains_slot(item, symbol_type, slot, seen) for item in value)
    if isinstance(value, dict):
        return any(_contains_slot(item, symbol_type, slot, seen) for item in value.values())
    if is_dataclass(value):
        return any(_contains_slot(getattr(value, field.name), symbol_type, slot, seen)
                   for field in fields(value)
                   if field.name not in {"line", "unit", "scope", "compiler", "env"})
    return False


def _proposal_body_step(step, assign_type, ask_type, scope):
    symbol = getattr(step, "sym", None)
    if getattr(step, "changes", False):
        return False
    if isinstance(symbol, ask_type):
        return symbol.source == "model" and not symbol.tool_procs
    if not isinstance(symbol, assign_type) or symbol.target_kind != "var":
        return False
    if symbol.target not in scope.names:
        return False
    from .prover import SOpaque, SCall, SJudge, SUnknown
    return not _contains_symbol(symbol.expr, (ask_type, SCall, SJudge, SOpaque, SUnknown))
