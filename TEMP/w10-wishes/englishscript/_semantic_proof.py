from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SSemanticFilter:
    source: object
    var_slot: object
    pure_conds: tuple
    type_: str
    max_length: int | None
    judge_limit: int
    line: object


def constrain_semantic_length(state, output_length, source_length, max_length):
    if max_length is not None and (not isinstance(max_length, int) or isinstance(max_length, bool) or max_length < 0):
        raise ValueError("a semantic collection maximum must be a non-negative whole number")
    state.add_lin(output_length, ">=", 0)
    if source_length is not None:
        state.add_lin(output_length, "<=", source_length)
    if max_length is not None:
        state.add_lin(output_length, "<=", max_length)
