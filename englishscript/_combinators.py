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


def propose_ahead(line) -> bool:
    return _PROPOSE.fullmatch(line.text.strip()) is not None


def accept_line(line) -> bool:
    return line.text.strip().casefold() == "accept when:"


def otherwise_line(line) -> bool:
    return line.text.strip().casefold() == "otherwise:"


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
