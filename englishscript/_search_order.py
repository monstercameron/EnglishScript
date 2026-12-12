from collections.abc import Mapping
import inspect
import math
from numbers import Real


def branch_scorer(world, question):
    judge = getattr(world, "judge", None)
    judges = getattr(world, "judges", None)
    if not callable(judge) and not callable(judges):
        return None
    cache = {}

    def score(partial, variable, candidates):
        key = (
            tuple(sorted((name, repr(value)) for name, value in partial.items())),
            variable,
            tuple((type(value).__name__, repr(value)) for value in candidates),
        )
        if key in cache:
            return list(cache[key])

        def deterministic():
            cache[key] = list(candidates)
            return list(candidates)

        labels = [str(value) for value in candidates]
        if len(set(labels)) != len(labels):
            return deterministic()
        state = "Current assignments:\n" + "\n".join(
            f"{name} = {value}" for name, value in sorted(partial.items())
        )
        state += f"\nNext value for {variable}."
        meanings = {label: f"Assign {variable} = {label}." for label in labels}
        if callable(judge):
            if inspect.iscoroutinefunction(judge) or getattr(world, "awaiting", False):
                return deterministic()
            from .compiler import metered_call
            answer = metered_call(world, "judge", judge, question, state, labels, meanings)
        else:
            if inspect.iscoroutinefunction(judges) or getattr(world, "awaiting", False):
                return deterministic()
            from .compiler import metered_call
            answer = metered_call(world, "judges", judges, [{
                "question": question,
                "state": state,
                "choices": labels,
                "meanings": meanings,
            }])
            if inspect.isawaitable(answer):
                close = getattr(answer, "close", None)
                if callable(close):
                    close()
                return deterministic()
            if not isinstance(answer, (list, tuple)) or len(answer) != 1:
                return deterministic()
            answer = answer[0]
        if inspect.isawaitable(answer):
            close = getattr(answer, "close", None)
            if callable(close):
                close()
            return deterministic()
        if not isinstance(answer, Mapping) or set(answer) != set(labels):
            return deterministic()
        scores = []
        for label in labels:
            value = answer[label]
            if isinstance(value, bool) or not isinstance(value, Real):
                return deterministic()
            score_value = float(value)
            if not math.isfinite(score_value) or not 0 <= score_value <= 1:
                return deterministic()
            scores.append(score_value)
        ordered = [candidate for _, candidate in sorted(
            zip(scores, candidates), key=lambda pair: -pair[0]
        )]
        cache[key] = ordered
        return ordered

    return score
