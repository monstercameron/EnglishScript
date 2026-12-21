from __future__ import annotations

from collections.abc import Mapping
import inspect
import re


MAX_TACTIC_ROUNDS = 3
_SAFE_TACTICS = {
    "assumption": "assumption",
    "apply_search": "apply?",
    "contradiction": "contradiction",
    "decide": "decide",
    "exact_search": "exact?",
    "omega": "omega",
    "rfl": "rfl",
    "simp": "simp",
    "trivial": "trivial",
}


def safe_tactic_ids() -> tuple[str, ...]:
    return tuple(sorted(_SAFE_TACTICS))


def select_tactic(model, *, goal_name: str, goal_code: str, failure: Mapping,
                  tried: tuple[str, ...] = ()) -> str | None:
    choices = tuple(name for name in safe_tactic_ids() if name not in tried)
    if model is None or not choices:
        return None
    request = {
        "kind": "lean_tactic_selection",
        "goal": {"name": goal_name, "lean": goal_code},
        "failure": dict(failure),
        "allowed_tactics": choices,
        "tried_tactics": tuple(tried),
    }
    try:
        answer = model(request)
    except Exception:
        return None
    if inspect.isawaitable(answer):
        close = getattr(answer, "close", None)
        cancel = getattr(answer, "cancel", None)
        if callable(close):
            close()
        elif callable(cancel):
            cancel()
        return None
    if not isinstance(answer, Mapping) or set(answer) != {"tactic"}:
        return None
    tactic = answer.get("tactic")
    return tactic if isinstance(tactic, str) and tactic in choices else None


def append_tactic(lean_code: str, tactic_id: str) -> str | None:
    tactic = _SAFE_TACTICS.get(tactic_id)
    if tactic is None:
        return None
    lines = lean_code.splitlines()
    for index, line in enumerate(lines):
        if line.strip() != "all_goals first":
            continue
        end = index + 1
        while end < len(lines) and re.match(r"^\s+\|\s", lines[end]):
            end += 1
        lines.insert(end, f"    | {tactic}")
        return "\n".join(lines)
    return None


def failure_feedback(kind: str, diagnostics=(), *, attempt: int) -> dict:
    clean = []
    for raw in diagnostics:
        line = str(raw).strip()
        line = re.sub(r"^[A-Za-z]:[^:]*\.lean:\d+:\d+:\s*", "", line)
        if line:
            clean.append(line[:500])
        if len(clean) >= 24:
            break
    return {"kind": str(kind), "diagnostics": tuple(clean), "attempt": int(attempt)}
