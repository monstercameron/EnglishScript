import io
import re
import sys
from contextlib import redirect_stderr
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from englishscript import EnglishError, Problem, compile_source, lint, prove_source

BANNED_WORDS = (
    "token",
    "syntax",
    "parse",
    "invalid",
    "illegal",
    "unexpected",
    "identifier",
    "expression",
    "statement",
    "operator",
    "string",
    "boolean",
    "null",
    "exception",
    "eof",
)

BANNED_PATTERN = re.compile(r"\b(" + "|".join(BANNED_WORDS) + r")s?\b", re.I)


def strip_quoted_spans(text):
    return re.sub(r'"[^"]*"', "", text or "")


def assert_no_banned_words(case, text, context=""):
    cleaned = strip_quoted_spans(text)
    match = BANNED_PATTERN.search(cleaned)
    if match is not None:
        case.fail(
            f"Banned compiler word {match.group(0)!r} in {context or 'message'}: {text!r}"
        )


def assert_error_is_clean(case, error, context=""):
    for label, part in (
        ("message", error.message),
        ("hint", error.hint or ""),
        ("rule", error.rule or ""),
    ):
        assert_no_banned_words(case, part, f"{context} {label}".strip())


def run_output(source, folder=None, **run_kwargs):
    out = []
    program = compile_source(source, folder)
    program.run(out.append, **run_kwargs)
    return out


def run_world(source, folder=None, **run_kwargs):
    out = []
    err = io.StringIO()
    program = compile_source(source, folder)
    with redirect_stderr(err):
        world = program.run(out.append, **run_kwargs)
    return world, out, err.getvalue().splitlines()


def assert_refused(case, source, fragment=None, folder=None, check_linter=True):
    with case.assertRaises(EnglishError) as caught:
        compile_source(source, folder)
    err = caught.exception
    assert_error_is_clean(case, err, "compile refusal")
    combined = " ".join(part for part in (err.message, err.hint or "", err.rule or "") if part)
    if fragment is not None:
        case.assertIn(fragment.lower(), combined.lower(), combined)
    if check_linter:
        problems = lint(source, folder)
        case.assertFalse(
            any(p.message.startswith("The linter could not") for p in problems),
            f"Linter crashed: {problems}",
        )
        case.assertTrue(
            any(p.kind == "error" for p in problems),
            f"Linter missed compile error ({err.message}): {problems}",
        )
        for problem in problems:
            for part in (problem.message, problem.hint or "", problem.rule or ""):
                assert_no_banned_words(case, part, "lint refusal")
    return err


def assert_runtime_error(case, source, fragment=None, folder=None, **run_kwargs):
    program = compile_source(source, folder)
    out = []
    with case.assertRaises(EnglishError) as caught:
        program.run(out.append, **run_kwargs)
    err = caught.exception
    assert_error_is_clean(case, err, "runtime error")
    combined = " ".join(part for part in (err.message, err.hint or "", err.rule or "") if part)
    if fragment is not None:
        case.assertIn(fragment.lower(), combined.lower(), combined)
    return err, out


def assert_clean_lint(case, source, folder=None, allow_warnings=False):
    problems = lint(source, folder)
    case.assertFalse(
        any(p.message.startswith("The linter could not") for p in problems),
        f"Linter crashed: {problems}",
    )
    if allow_warnings:
        errs = [p for p in problems if p.kind == "error"]
        case.assertEqual(errs, [], f"Unexpected lint errors: {errs}")
    else:
        case.assertEqual(problems, [], f"Unexpected lint problems: {problems}")
    return problems


def assert_proves(case, source, folder=None):
    results, proved_rules, _ = prove_source(source, folder)
    promises = [r for r in results if r.rule_text is None]
    bad = [r for r in promises if r.status != "holds"]
    case.assertEqual(bad, [], f"Expected all promises to hold, got: {bad}")
    for r in results:
        assert_no_banned_words(case, r.message, "prover message")
        assert_no_banned_words(case, r.hint or "", "prover hint")
    return results, proved_rules


def assert_proof_fails(case, source, status="fails", fragment=None, folder=None):
    results, proved_rules, _ = prove_source(source, folder)
    promises = [r for r in results if r.rule_text is None]
    matching = [r for r in promises if r.status == status]
    case.assertTrue(matching, f"Expected promise with status={status!r}, got: {results}")
    for r in results:
        assert_no_banned_words(case, r.message, "prover message")
        assert_no_banned_words(case, r.hint or "", "prover hint")
    if fragment is not None:
        combined = " ".join(
            f"{r.message} {r.hint or ''}" for r in matching
        )
        case.assertIn(fragment.lower(), combined.lower(), combined)
    return matching, results, proved_rules
