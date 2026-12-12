from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple
from decimal import Decimal
from fractions import Fraction
from datetime import date, time

from .lexer import EnglishError


@dataclass(frozen=True)
class CacheType:
    key: object
    value: object
    unit: object
    runtime_name: object


class CacheEntry(NamedTuple):
    value: object
    user_confirmed: bool


def ahead(sentence, compiler=None):
    if sentence.at_words("a", "confirmed", "cache") or sentence.at_words("save", "confirmed"):
        return True
    if not sentence.at_words("look", "up"):
        return False
    if compiler is not None and any(name == "look up" for name in compiler.procs):
        return False
    words = [token.low for token in sentence.toks if token.kind == "WORD"]
    in_at = next((index for index in range(2, len(words)) if words[index] == "in"), None)
    if in_at is None:
        return False
    and_at = next((index for index in range(in_at + 1, len(words) - 1)
                   if words[index:index + 2] == ["and", "let"]), None)
    if and_at is None:
        return False
    return words[-3:] == ["be", "the", "result"] or words[-2:] == ["be", "result"]


def _name(sentence):
    words = []
    while sentence.peek().kind == "WORD":
        words.append(sentence.next().low)
    if not words:
        sentence.fail("Name the confirmed cache.", teach="sentence_form")
    return " ".join(words)


def _type(compiler, sentence):
    token = sentence.next()
    result = compiler.type_name(sentence, token)
    if result not in ("text", "number", "percent", "money", "date", "time") and result not in compiler.choice_names:
        sentence.fail("A confirmed cache needs a plain immutable value type.", token, teach="types")
    if compiler.type_contains_protected(result):
        sentence.fail("A confirmed cache cannot store protected information.", token, teach="privacy")
    return result


def _definition(compiler, sentence):
    from .prover import SNoop
    if compiler.scope is not compiler.globals:
        sentence.fail("Declare a confirmed cache at the top level of its chapter.", teach="top_level")
    for word in ("a", "confirmed", "cache", "called"):
        sentence.expect_word(word)
    name = _name_until(sentence, "maps")
    sentence.expect_word("maps")
    key_type = _type(compiler, sentence)
    sentence.expect_word("to")
    value_type = _type(compiler, sentence)
    compiler.end(sentence)
    caches = getattr(compiler, "confirmed_cache_types", None)
    if caches is None:
        caches = compiler.confirmed_cache_types = {}
    if name in caches:
        sentence.fail(f'The confirmed cache "{name}" is already declared.', teach="duplicate")
    unit = compiler.unit
    runtime_name = (getattr(unit, "number", 0), name)
    caches[runtime_name] = CacheType(key_type, value_type, unit, runtime_name)
    def run(env):
        env.world.confirmed_caches.setdefault(runtime_name, {})
    run.sym = SNoop((), sentence.line)
    return run


def _name_until(sentence, word):
    words = []
    while sentence.peek().kind == "WORD" and not sentence.peek().is_word(word):
        words.append(sentence.next().low)
    if not words:
        sentence.fail("Name the confirmed cache.", teach="sentence_form")
    return " ".join(words)


def _lookup_type(compiler, cache):
    from .compiler import opt
    return opt(cache.value)


def _exact_type(value, expected):
    if expected == "text":
        return type(value) is str
    if expected in ("number", "percent", "money") or expected.startswith("\0currency:"):
        return type(value) in (int, Fraction, Decimal) and not isinstance(value, bool)
    if expected == "date":
        return type(value) is date
    if expected == "time":
        return type(value) is time
    return type(value) is str


def _is_parameter(compiler, expr):
    binding = getattr(expr, "verb_binding", None)
    verb = getattr(compiler, "verb", None)
    return bool(binding is not None and verb is not None
                and any(param.name == binding.name for param in getattr(verb, "params", ())))


def _safe_expr(compiler, sentence, expr, expected, label):
    if expr.protected or compiler.type_contains_protected(expr.type):
        sentence.fail("A confirmed cache cannot store protected information.", teach="privacy")
    from . import _policy_syntax
    active_protection = _policy_syntax.current_pc_protected(compiler)[0]
    pc_integrity = _policy_syntax.current_pc_integrity(compiler)[0]
    if active_protection or pc_integrity != "verified":
        sentence.fail("A cache operation cannot depend on a protected or unverified condition.", teach="privacy")
    if not compiler.fits(expr.type, expected):
        sentence.fail(f'The cache {label} needs {compiler.describe(expected)}.', teach="fit")
    origins = set(expr.provenance_origins or ())
    if any(origin in ("model_inferred", "judge_inferred", "judge") for origin in origins):
        if not (expr.key and expr.key[0] == "var" and expr.method_origin_slot == expr.key[1]):
            sentence.fail("A model or Judge result must be confirmed with the user before it enters a cache.", teach="confirmation")
    direct_value = bool(expr.key and expr.key[0] == "var")
    if (expr.verb_opaque or expr.integrity != "verified") and not direct_value:
        sentence.fail("A confirmed cache accepts only exact, verified values.")
    if expr.imagined:
        sentence.fail("An imagined value cannot be saved in a confirmed cache.")


def _cache(compiler, sentence, direction):
    from .compiler import Binding
    from .prover import SAssign, SMutate, SUnknown
    if direction == "save":
        sentence.expect_word("save")
        sentence.expect_word("confirmed")
        value = compiler.primary(sentence)
        sentence.expect_word("for")
        key = compiler.primary(sentence)
        sentence.expect_word("in")
        name = _name(sentence)
        compiler.end(sentence)
        cache = _get_cache(compiler, sentence, name)
        compiler.no_change_here(sentence, "save a confirmed value")
        _safe_expr(compiler, sentence, value, cache.value, "value")
        _safe_expr(compiler, sentence, key, cache.key, "key")
        if value.key is None and not value.literal or key.key is None and not key.literal:
            sentence.fail("A value from a model or Judge must be a named value confirmed with the user.", teach="confirmation")
        vfn, kfn, line = value.fn, key.fn, sentence.line
        vslot = value.key[1] if value.key and value.key[0] == "var" else None
        kslot = key.key[1] if key.key and key.key[0] == "var" else None
        value_is_parameter = _is_parameter(compiler, value)
        key_is_parameter = _is_parameter(compiler, key)
        from . import _policy_syntax
        _policy_syntax.record_opinion_write(compiler, "global", cache.runtime_name, value, sentence.line.number)
        compiler.affects("set", ("library", f"confirmed cache {cache.runtime_name}"))
        compiler.record_effect("confirmed cache write", sentence.line)
        if compiler.verb is not None:
            compiler.verb.written_globals_set.add(cache.runtime_name)
        from ._fallbacks import lookup_origin

        def run(env):
            val, k = vfn(env), kfn(env)
            value_origin = lookup_origin(env, vslot) if vslot is not None else None
            for slot, expr, result, is_parameter, label in (
                    (vslot, value, val, value_is_parameter, "value"),
                    (kslot, key, k, key_is_parameter, "key")):
                origin = lookup_origin(env, slot) if slot is not None else None
                needs_confirmation = (is_parameter or expr.integrity != "verified" or expr.integrity_from is not None
                                      or any(item in ("model_inferred", "judge_inferred", "judge")
                                             for item in expr.provenance_origins or ()))
                if needs_confirmation and origin != "user_confirmed":
                    raise EnglishError(f'The cache {label} must be confirmed with the user.', stage="run", recoverable=True)
                if origin == "user_confirmed" and slot is not None and env.get(slot) != result:
                    raise EnglishError(f'The confirmed cache {label} changed after confirmation.', stage="run", recoverable=True)
            if not _exact_type(val, cache.value) or not _exact_type(k, cache.key):
                raise EnglishError("The confirmed cache received a value of the wrong type.", stage="run", recoverable=True)
            value_confirmed = value_origin == "user_confirmed" and vslot is not None and env.get(vslot) == val
            env.world.confirmed_caches.setdefault(cache.runtime_name, {})[k] = CacheEntry(val, value_confirmed)
            env.world.changed = True
        run.sym = SMutate("cache", cache.runtime_name, None, None,
                          tuple(sym for sym in (value.sym, key.sym) if sym is not None), line)
        return compiler.changing(run)

    sentence.expect_word("look")
    sentence.expect_word("up")
    key = compiler.primary(sentence)
    sentence.expect_word("in")
    name = _name_until(sentence, "and")
    sentence.expect_word("and")
    sentence.expect_word("let")
    sentence.eat_word("the")
    names = []
    while sentence.peek().kind == "WORD" and not sentence.at_words("be", "the", "result"):
        names.append(sentence.next())
    if not names:
        sentence.fail("Name the value for the lookup result.", teach="let_form")
    sentence.expect_word("be")
    sentence.expect_word("the")
    sentence.expect_word("result")
    compiler.end(sentence)
    cache = _get_cache(compiler, sentence, name)
    if compiler.workout is not None:
        sentence.fail("A confirmed cache lookup cannot be used to work out a value.", teach="working_out")
    _safe_expr(compiler, sentence, key, cache.key, "key")
    if key.key is None and not key.literal:
        sentence.fail("A model or Judge result cannot choose a cache key.", teach="confirmation")
    variable_name = " ".join(tok.low for tok in names)
    compiler.check_new_name(sentence, names, "a name")
    compiler.name_is_new(sentence, variable_name, names[0], local=compiler.scope is not compiler.globals)
    out_type = _lookup_type(compiler, cache)
    compiler.kind_named(sentence, variable_name, out_type, (names[0].col, names[-1].end), "variable")
    binding = Binding(variable_name, out_type, let=True)
    binding.protected = key.protected
    binding.protected_from = key.protected_from
    binding.integrity = key.integrity
    binding.integrity_from = key.integrity_from
    binding.provenance_origins = tuple(key.provenance_origins or ())
    slot = compiler.slot(variable_name, compiler.unit) if compiler.scope is compiler.globals else compiler.slot(variable_name)
    binding.slot = slot
    if compiler.scope is compiler.globals:
        binding.unit = compiler.unit
    compiler.scope.names[slot] = binding
    compiler.declare("variable", variable_name, sentence.line, (names[0].col, names[-1].end - names[0].col), lambda: binding.reads > 0, type_=out_type)
    kfn = key.fn
    key_slot = key.key[1] if key.key and key.key[0] == "var" else None
    key_is_parameter = _is_parameter(compiler, key)
    compiler.affects(None, ("library", f"confirmed cache {cache.runtime_name}"))
    compiler.record_read_external(sentence.line)
    compiler.record_effect("confirmed cache read", sentence.line)
    if compiler.verb is not None:
        compiler.verb.written_globals_set.add(cache.runtime_name)
    from ._fallbacks import lookup_origin

    def run(env):
        k = kfn(env)
        key_origin = lookup_origin(env, key_slot) if key_slot is not None else None
        needs_confirmation = (key_is_parameter or key.integrity != "verified" or key.integrity_from is not None
                              or any(item in ("model_inferred", "judge_inferred", "judge")
                                     for item in key.provenance_origins or ()))
        if needs_confirmation and key_origin != "user_confirmed":
            raise EnglishError("A model or Judge result cannot choose a confirmed cache key without user confirmation.", stage="run", recoverable=True)
        table = env.world.confirmed_caches.get(cache.runtime_name, {})
        entry = table.get(k)
        found = entry.value if isinstance(entry, CacheEntry) else None
        env.vars[slot] = found
        from ._fallbacks import store_origin
        store_origin(env, slot, "user_confirmed" if found is not None and entry.user_confirmed else None)
    run.sym = SAssign("var", slot, None,
                      SUnknown(out_type, "confirmed cache contents are known only at run time",
                               tuple(sym for sym in (key.sym,) if sym is not None)),
                      sentence.line, name=variable_name, val_type=out_type)
    return run


def _get_cache(compiler, sentence, name):
    caches = getattr(compiler, "confirmed_cache_types", {})
    runtime_name = (getattr(compiler.unit, "number", 0), name)
    cache = caches.get(runtime_name)
    if cache is None:
        if any(key[1] == name for key in caches):
            sentence.fail(f'The confirmed cache "{name}" belongs to another chapter.', teach="shared")
        sentence.fail(f'There is no confirmed cache called "{name}".', teach="unknown_name")
    return cache


def statement(compiler, sentence):
    if sentence.at_words("a", "confirmed", "cache"):
        return _definition(compiler, sentence)
    if sentence.at_words("save", "confirmed"):
        return _cache(compiler, sentence, "save")
    if sentence.at_words("look", "up"):
        return _cache(compiler, sentence, "lookup")
    return None


def check_effects(compiler, linting=False):
    from . import _policy_syntax
    errors = []
    for proc, source, line_number, call_line, token in compiler.pc_opinion_calls:
        for reached in _policy_syntax._collect_reachable_procs(compiler, proc):
            effects = getattr(reached, "direct_effects", {})
            if any(name in ("confirmed cache read", "confirmed cache write") for name in effects):
                error = EnglishError(
                    f'Calling "{proc.verb}" under the unverified condition ({source}) can read or change a confirmed cache.',
                    call_line, token.col, max(1, token.end - token.col), teach="evidence",
                )
                if linting and compiler.lint is not None:
                    compiler.lint.add(error, "error")
                else:
                    errors.append(error)
                break
    if errors:
        raise errors[0]
