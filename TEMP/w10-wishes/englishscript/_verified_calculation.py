from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Callable, Mapping

from .pgre import (
    _WORKOUT_PREPS,
    _article,
    _coerce_runtime_value,
    _extract_input_specs,
    _format_type,
    _normalize_bound,
    _prepare_calculation_body,
    verify_candidate_calculation as _verify_candidate_calculation,
)


def _freeze(value):
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    if isinstance(value, tuple):
        return tuple(_freeze(item) for item in value)
    if isinstance(value, set):
        return frozenset(_freeze(item) for item in value)
    return value


@dataclass(frozen=True)
class CalculationParameter:
    name: str
    type: str


@dataclass(frozen=True)
class CalculationContract:
    postcondition: object
    params: tuple[CalculationParameter, ...]


@dataclass(frozen=True)
class VerifiedCalculation:
    calc_sha256: str
    source: str
    inputs: tuple[tuple[str, str], ...]
    return_type: str
    evaluator: Callable[[dict[str, object]], object]
    proof_summary: Mapping
    contract: CalculationContract


def _calculation_source(source, specs, return_type, proof_conds, type_prelude):
    param_phrases = []
    bound_lines = []
    for idx, (param_name, param_type, bounds) in enumerate(specs):
        param_phrases.append(f"{_WORKOUT_PREPS[idx]} {_article(param_name)} ({_format_type(param_type)})")
        for bound in bounds:
            condition = _normalize_bound(param_name, bound)
            if condition:
                bound_lines.append(f"  This value works only when {condition}.")
    heading = f"To work out the candidate ({_format_type(return_type)})"
    if param_phrases:
        heading += " " + " ".join(param_phrases)
    lines = [type_prelude.strip()] if type_prelude.strip() else []
    if lines:
        lines.append("")
    lines.extend([heading + ":", *bound_lines, "  This value never fails."])
    for condition in proof_conds:
        condition = str(condition).strip()
        for prefix in ("in every case,", "in every case ", "by the end,", "by the end "):
            if condition.lower().startswith(prefix):
                condition = condition[len(prefix):].strip()
                break
        if condition:
            lines.append(f"  By the end, {condition.rstrip('.')}.")
    lines.extend(_prepare_calculation_body(source))
    return "\n".join(lines) + "\n"


def _build_bound_checker(program_source):
    from .compiler import compile_source
    from .runtime import Env, World, no_digit_limit, using_currencies

    program = compile_source(program_source)
    workout = program.compiler.workouts.get("candidate")
    if workout is None:
        raise ValueError("The candidate calculation could not be built.")
    currencies = dict(program.compiler.currencies)
    superkinds = {
        kind_name: kind.parent
        for kind_name, kind in program.compiler.kinds.items()
        if kind.parent is not None
    }

    params = tuple(CalculationParameter(param.name, param.type) for param in workout.params)

    def check(arguments):
        if not isinstance(arguments, dict):
            raise ValueError("Inputs must be supplied by name in a mapping.")
        lower_lookup = {str(key).strip().lower(): value for key, value in arguments.items()}
        missing = [
            param.name
            for param in workout.params
            if param.name not in arguments and param.name not in lower_lookup
        ]
        if missing:
            raise ValueError(f'Missing values for: {", ".join(missing)}.')
        world = World(out=lambda _text: None, ask=lambda _question: None)
        world.currencies = dict(currencies)
        world.superkinds = dict(superkinds)
        with no_digit_limit(), using_currencies(world.currencies):
            for step in program.steps:
                step(world.globals)
            frame = Env(world.globals)
            for param in workout.params:
                raw_value = arguments[param.name] if param.name in arguments else lower_lookup[param.name]
                frame.vars[param.name] = _coerce_runtime_value(raw_value, param.type, world.currencies)
            for pre_fn, pre_text in workout.pre_fns:
                if not pre_fn(frame):
                    raise ValueError(f'Input does not satisfy: {pre_text}.')

    return check, CalculationContract(workout.post_sym, params)


def verify_candidate_calculation(
    source: str,
    inputs: list[dict],
    return_type: str,
    proof_conds: list[str],
    *,
    type_prelude: str = "",
) -> tuple[VerifiedCalculation | None, str | None]:
    candidate, error = _verify_candidate_calculation(
        source,
        inputs,
        return_type,
        proof_conds,
        type_prelude=type_prelude,
    )
    if error is not None:
        return None, error
    if candidate is None or candidate.proof_summary.get("status") != "holds":
        return None, "The candidate calculation could not be verified."
    specs, spec_error = _extract_input_specs(inputs)
    if spec_error is not None:
        return None, spec_error
    program_source = _calculation_source(source, specs, return_type, proof_conds, type_prelude)
    try:
        check_bounds, contract = _build_bound_checker(program_source)
    except Exception as error:
        return None, str(error) or "The candidate calculation could not be built."

    def evaluate(arguments):
        check_bounds(arguments)
        return candidate.evaluator(arguments)

    return VerifiedCalculation(
        calc_sha256=candidate.calc_sha256,
        source=candidate.source,
        inputs=tuple(candidate.inputs),
        return_type=candidate.return_type,
        evaluator=evaluate,
        proof_summary=_freeze(candidate.proof_summary),
        contract=contract,
    ), None
