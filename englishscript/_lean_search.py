from __future__ import annotations

from collections.abc import Mapping
import inspect
import json
import re
import textwrap
import time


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

MAX_SCRIPT_LENGTH = 4000
_STANDARD_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}
_SCRIPT_WORDS = frozenset("""
    ac_rfl all_goals any_goals apply apply? as assumption at by by_cases calc case cases change clear
    congr constructor contradiction decide else exact exact? exfalso exists ext false first fun funext
    generalizing generalize grind have if induction injection intro intros left let match next obtain of
    omega on only rcases refine refine' rename_i repeat replace revert rfl right rintro rw show simp
    simp_all simp_arith simpa skip specialize split subst suffices symm then trivial true try unfold
    using with _
""".split())
_SCRIPT_LIBRARIES = frozenset("""
    And Bool Classical Decidable Eq EsRat Exists False Iff Int List Nat Ne Not Option Or Prod Prop True
""".split())
_SCRIPT_NAME = re.compile(r"[^\W\d][\w'?]*")
_DEFINED_NAME = re.compile(r"^(?:@\[\w+\] )?(?:def|structure|inductive|opaque|abbrev|axiom) ([^\W\d][\w']*)", re.MULTILINE)
_SCRIPT_TOKEN = re.compile(r"(?P<name>[^\W\d][\w'?]*(?:\.[\w']+)*)|(?P<number>\d+)|(?P<space>[ \n]+)|(?P<mark>.)", re.DOTALL)
_SCRIPT_MARKS = frozenset("()[]⟨⟩{},;:=|.·+-*/%^≠≤≥<>∧∨¬→↔←∀∃∣_?")
_SCRIPT_LOCAL = re.compile(r"(?:[a-z][\d']*|h[a-z]?[\d'_]\w*|ih\w*)")
_PROOF_REQUEST = (
    "Lean 4 could not finish the proof of the theorem in the JSON state. Write the tactic steps that prove it. "
    "They replace everything after ':= by', one step on each line. Use only Lean's core library: no Mathlib, "
    "no comments, no text in quotes and no commands. Name new hypotheses h1, h2 and so on. "
    "If the state lists steps that failed, fix the reason given for them. "
    "Return the steps as plain text, with no code fences and no explanation."
)


class Deadline:
    def __init__(self, seconds: float):
        self._end = time.monotonic() + seconds

    def remaining(self) -> float:
        return self._end - time.monotonic()

    def waiting_for(self, model):
        def ask(request):
            started = time.monotonic()
            try:
                return model(request)
            finally:
                self._end += time.monotonic() - started
        return ask


def safe_tactic_ids() -> tuple[str, ...]:
    return tuple(sorted(_SAFE_TACTICS))


def select_step(model, *, goal_name: str, goal_code: str, failure: Mapping, definitions: str = "",
                tried: tuple[str, ...] = (), tried_scripts: tuple[str, ...] = ()) -> tuple[str, str] | None:
    choices = tuple(name for name in safe_tactic_ids() if name not in tried)
    if model is None or not choices:
        return None
    request = {
        "kind": "lean_tactic_selection",
        "goal": {"name": goal_name, "lean": goal_code, "definitions": definitions},
        "failure": dict(failure),
        "allowed_tactics": choices,
        "tried_tactics": tuple(tried),
        "tried_scripts": tuple(tried_scripts),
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
    if not isinstance(answer, Mapping) or len(answer) != 1:
        return None
    (kind, value), = answer.items()
    if not isinstance(value, str):
        return None
    if kind == "script" or (kind == "tactic" and value in choices):
        return kind, value
    return None


def select_tactic(model, *, goal_name: str, goal_code: str, failure: Mapping,
                  tried: tuple[str, ...] = ()) -> str | None:
    step = select_step(model, goal_name=goal_name, goal_code=goal_code, failure=failure, tried=tried)
    return step[1] if step is not None and step[0] == "tactic" else None


def script_problem(script: str, goal_code: str, definitions: str = "") -> str | None:
    """Say why a proposed proof may not be shown to Lean, or None when it may."""
    if not script.strip():
        return "The steps are empty."
    if len(script) > MAX_SCRIPT_LENGTH:
        return f"The steps are longer than {MAX_SCRIPT_LENGTH} characters."
    if "--" in script or "/-" in script:
        return "The steps contain a comment."
    statement = goal_code.partition(" := by\n")[0].removeprefix("theorem ")
    goal_names = set(_SCRIPT_NAME.findall(statement)) | set(_DEFINED_NAME.findall(definitions))
    for token in _SCRIPT_TOKEN.finditer(script):
        text = token.group()
        if token.lastgroup == "mark" and text not in _SCRIPT_MARKS:
            return f"The steps use {text!r}, which is not allowed."
        if token.lastgroup != "name":
            continue
        head = text.partition(".")[0]
        if head in _SCRIPT_LIBRARIES or head in goal_names or _SCRIPT_LOCAL.fullmatch(head):
            continue
        if text not in _SCRIPT_WORDS:
            return f"The steps use the word {text!r}, which is not allowed."
    return None


def replace_proof(lean_code: str, script: str) -> str | None:
    statement, marker, _ = lean_code.rpartition(" := by\n")
    if not marker:
        return None
    steps = textwrap.dedent(script.strip("\n").rstrip())
    return statement + marker + textwrap.indent(steps, "  ")


def axioms_accepted(output: str, name: str, header: str) -> bool:
    """Whether Lean's own account of the proof names nothing beyond the program's stated assumptions."""
    if f"'{name}' does not depend on any axioms" in output:
        return True
    found = re.search(rf"'{re.escape(name)}' depends on axioms: \[([^\]]*)\]", output)
    if found is None:
        return False
    stated = set(re.findall(r"^axiom (\S+)", header, re.MULTILINE))
    return {part.strip() for part in found.group(1).split(",")} <= _STANDARD_AXIOMS | stated


def proof_writer(listener):
    """Let a text listener, as named by --model, propose proof steps."""
    def propose(request):
        state = json.dumps({key: request[key] for key in ("goal", "failure", "tried_scripts")},
                           ensure_ascii=False, sort_keys=True)
        return {"script": listener(_PROOF_REQUEST, state, {"type": "text"}, None)}
    return propose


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
    in_warning = False
    for raw in diagnostics:
        line = str(raw).strip()
        heading = re.search(r"\.lean:\d+:\d+: (\w+)", line)
        if heading is not None:
            in_warning = heading.group(1) == "warning"
        if in_warning:
            continue
        line = re.sub(r"^(?:[A-Za-z]:|/)[^:]*\.lean:\d+:\d+:\s*", "", line)
        if line:
            clean.append(line[:500])
        if len(clean) >= 24:
            break
    return {"kind": str(kind), "diagnostics": tuple(clean), "attempt": int(attempt)}
