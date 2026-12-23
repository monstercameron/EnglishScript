import json
import hashlib
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from .ir import UnsupportedSemanticsError, lower_program


class LeanNativeError(Exception):
    pass


@dataclass(frozen=True)
class LeanNativeBuild:
    executable: Path
    source: str
    command: tuple
    certificate: "LeanInputCertificate"


@dataclass(frozen=True)
class LeanInputCertificate:
    main_sha256: str
    core_sha256: str
    assumptions_sha256: str
    assumptions: tuple[str, ...]


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _source_bytes(source):
    return source if isinstance(source, bytes) else source.encode("utf-8")


def _assumption_bytes(assumptions):
    return json.dumps(list(assumptions), ensure_ascii=True, separators=(",", ":")).encode("utf-8")


def verify_lean_certificate(certificate, source, core, assumptions=()):
    assumptions = tuple(assumptions)
    return (
        isinstance(certificate, LeanInputCertificate)
        and certificate.assumptions == assumptions
        and certificate.main_sha256 == _sha256(_source_bytes(source))
        and certificate.core_sha256 == _sha256(core)
        and certificate.assumptions_sha256 == _sha256(_assumption_bytes(assumptions))
    )


def _certificate(source, core, assumptions=()):
    assumptions = tuple(assumptions)
    return LeanInputCertificate(
        _sha256(_source_bytes(source)),
        _sha256(core),
        _sha256(_assumption_bytes(assumptions)),
        assumptions,
    )


def _lean_string(value):
    return json.dumps(value, ensure_ascii=True)


def _arithmetic(expr, defined):
    from ..prover import SBin, SConst, SNeg, SVar

    if isinstance(expr, SConst) and expr.type_ == "number" and type(expr.value) in (int, Fraction):
        value = Fraction(expr.value)
        if value.denominator == 1:
            return f".integer ({value.numerator})"
    if isinstance(expr, SVar) and expr.type_ == "number" and isinstance(expr.slot, str) and expr.slot in defined:
        return f".variable ({_lean_string(expr.slot)})"
    if isinstance(expr, SNeg):
        return f".subtract (.integer (0)) ({_arithmetic(expr.inner, defined)})"
    if isinstance(expr, SBin) and expr.op in ("+", "-", "*"):
        op = {"+": "add", "-": "subtract", "*": "multiply"}[expr.op]
        return f".{op} ({_arithmetic(expr.left, defined)}) ({_arithmetic(expr.right, defined)})"
    raise UnsupportedSemanticsError(f"Lean native subset does not support arithmetic {type(expr).__name__}")


def _comparison(expr, defined):
    from ..prover import SCmp, SNot, SBool

    if isinstance(expr, SCmp) and expr.op in ("==", "<=", "<"):
        op = {"==": "equal", "<=": "lessEqual", "<": "less"}[expr.op]
        return f".{op} ({_arithmetic(expr.left, defined)}) ({_arithmetic(expr.right, defined)})"
    if isinstance(expr, SNot):
        return f".not ({_comparison(expr.inner, defined)})"
    if isinstance(expr, SBool) and expr.op in ("and", "or") and len(expr.parts) == 2:
        op = "and" if expr.op == "and" else "or"
        return f".{op} ({_comparison(expr.parts[0], defined)}) ({_comparison(expr.parts[1], defined)})"
    raise UnsupportedSemanticsError(f"Lean native subset does not support condition {type(expr).__name__}")


def _source_shape(program):
    compiler = program.compiler
    forbidden = (
        "procs", "libraries", "library_units", "project_values", "reaction_effects", "settled_effects",
        "keeper_effects", "proved_rules", "unsettled_rules", "unique_rules", "provider_procs", "contract_effect_checks",
        "depends_only_rules", "rule_metadata", "pending_authority_rules", "authority_rules",
        "no_opinion_establish_rules", "keep_cycle_rules", "ui_keep_rules",
        "rule_for", "conflict_checks", "parallel_safety_checks", "authority_checks",
        "establish_checks", "field_write_deps", "field_set_opinion_checks",
        "opinion_actor_checks", "contract_integrity_checks", "global_write_role_deps",
        "field_write_role_deps", "i4_tool_checks", "find_where_checks", "contract_privacy_checks",
    )
    if any(getattr(compiler, name, None) for name in forbidden):
        raise UnsupportedSemanticsError("Lean native subset refuses programs with declared rules, libraries, or structured metadata")
    if getattr(compiler, "project", None) is not None or any(
        bool(getattr(compiler, name, False))
        for name in ("asking", "asks", "timed", "has_revisions", "has_provably_rules")
    ):
        raise UnsupportedSemanticsError("Lean native subset refuses inputs, projects, time, or proof-rule metadata")
    if getattr(compiler, "assumptions", None) or getattr(compiler, "formal_assumptions", None):
        raise UnsupportedSemanticsError("Lean native subset refuses declared assumptions")
    allowed = ("SAssign", "SPromise")
    if any(type(getattr(step, "sym", None)).__name__ not in allowed for step in program.steps):
        raise UnsupportedSemanticsError("Lean native subset accepts only top-level integer assignments and promises")


def _command(sym, defined):
    from ..prover import SAssign, SPromise

    if isinstance(sym, SAssign) and sym.target_kind == "var" and isinstance(sym.target, str) and sym.val_type == "number":
        expression = _arithmetic(sym.expr, defined)
        defined.add(sym.target)
        return f".assign ({_lean_string(sym.target)}) ({expression})"
    if isinstance(sym, SPromise) and not sym.assumptions:
        return f".promise ({_comparison(sym.cond, defined)})"
    raise UnsupportedSemanticsError(f"Lean native subset does not support {type(sym).__name__}")


def emit_lean(program):
    lower_program(program)
    _source_shape(program)
    commands = []
    variables = []
    defined = set()
    for step in program.steps:
        sym = getattr(step, "sym", None)
        commands.append(_command(sym, defined))
        if getattr(sym, "target_kind", None) == "var" and isinstance(getattr(sym, "target", None), str):
            if sym.target not in variables:
                variables.append(sym.target)
    result = ".skip"
    for command in commands:
        result = f".sequence ({result}) ({command})"
    lines = [
        "import EnglishScriptCore",
        "open EnglishScriptCore",
        f"def sourceCommand : Command := {result}",
        "theorem sourceVerified : verify sourceCommand State.empty = true := by decide",
        "theorem sourceObligationsHold : (execute sourceCommand State.empty).obligations.all Obligation.satisfied = true := verifier_sound sourceCommand State.empty sourceVerified",
        "def main : IO Unit := do",
    ]
    lines.append("  IO.println \"verified\"")
    for variable in variables:
        lines.append(f"  IO.println (toString (finalState sourceCommand State.empty ({_lean_string(variable)})))")
    return "\n".join(lines) + "\n"


def build_native_lean(program, output, *, lean_bin="lake", timeout=120):
    output = Path(os.path.abspath(os.fspath(output)))
    if os.path.lexists(output):
        raise LeanNativeError("output path already exists")
    lake = shutil.which(lean_bin) if not Path(lean_bin).is_file() else str(Path(lean_bin).resolve())
    if not lake:
        raise LeanNativeError(f"Lake executable was not found: {lean_bin}")
    package = Path(__file__).resolve().parents[1]
    core = package / "_lean" / "Core.lean"
    if not core.is_file() and (package.parent / "pyproject.toml").is_file():
        core = package.parent / "lean" / "Core.lean"
    if not core.is_file():
        raise LeanNativeError("Lean native build requires the packaged Core.lean specification")
    source = emit_lean(program)
    core_bytes = core.read_bytes()
    assumptions = ()
    certificate = _certificate(source, core_bytes, assumptions)
    env = os.environ.copy()
    env["PATH"] = str(Path(lake).parent) + os.pathsep + env.get("PATH", "")
    command = (lake, "build", "es_native")
    suffix = ".exe" if os.name == "nt" else ""
    with tempfile.TemporaryDirectory(prefix="englishscript-lean-") as folder:
        project = Path(folder)
        core_path = project / "EnglishScriptCore.lean"
        main_path = project / "Main.lean"
        core_path.write_bytes(core_bytes)
        main_path.write_bytes(source.encode("utf-8"))
        if not verify_lean_certificate(certificate, main_path.read_bytes(), core_path.read_bytes(), assumptions):
            raise LeanNativeError("Lean input no longer matches its verification certificate")
        (project / "lakefile.lean").write_text(
            "import Lake\nopen Lake DSL\npackage englishscriptNative\nlean_lib EnglishScriptCore\nlean_exe es_native where\n  root := `Main\n",
            encoding="utf-8",
        )
        result = subprocess.run(command, cwd=project, env=env, capture_output=True, text=True, timeout=timeout, check=False)
        if result.returncode:
            raise LeanNativeError(result.stdout + result.stderr)
        built = project / ".lake" / "build" / "bin" / f"es_native{suffix}"
        if not built.is_file():
            raise LeanNativeError("Lake reported success without producing the native executable")
        artifact = built.read_bytes()
        mode = built.stat().st_mode
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        stream = output.open("xb")
    except FileExistsError:
        raise LeanNativeError("output path already exists") from None
    with stream:
        stream.write(artifact)
    os.chmod(output, mode)
    return LeanNativeBuild(output, source, command, certificate)
