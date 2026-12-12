from __future__ import annotations

from fractions import Fraction
import hashlib
import json
import math
import re

from ._teaching import TeachingConcept
from .eval_challenge import _extract_concepts_from_source


_FORMAT = "englishscript.concept-package"
_VERSION = 1
_EMAIL = re.compile(r"(?i)(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+(?![\w.-])")
_SSN = re.compile(r"(?<!\d)(?:\d{3}-\d{2}-\d{4}|\d{3}\s\d{2}\s\d{4})(?!\d)")
_PHONE = re.compile(r"(?<!\d)(?:\+?1[-. ]?)?(?:\(\d{3}\)|\d{3})[-. ]?\d{3}[-. ]?\d{4}(?!\d)")
_TOKEN = re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9-]{16,}|AKIA[A-Z0-9]{16})\b")
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")


class ConceptPackageError(ValueError):
    pass


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ConceptPackageError("Concept package JSON has duplicate fields.")
        result[key] = value
    return result


def _luhn(value):
    digits = [int(ch) for ch in value if ch.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    parity = len(digits) % 2
    for index, digit in enumerate(digits):
        if index % 2 == parity:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def _privacy_flags(text):
    flags = []
    if _EMAIL.search(text):
        flags.append("email-like text")
    if _SSN.search(text):
        flags.append("government-identifier-like text")
    if _PHONE.search(text):
        flags.append("phone-number-like text")
    if _TOKEN.search(text):
        flags.append("credential-like text")
    if any(_luhn(match.group()) for match in _CARD.finditer(text)):
        flags.append("payment-card-like text")
    return flags


def _concept_texts(concept):
    return [concept["name"], concept["subject_kind"], concept["definition"],
            *concept["examples"], *concept["counterexamples"], *concept["borderline"],
            *(item["subject"] for item in concept["test_cases"])]


def _screen_concepts(concepts):
    found = set()
    for concept in concepts:
        for text in _concept_texts(concept):
            found.update(_privacy_flags(text))
    if found:
        raise ConceptPackageError("Package refused by the privacy screen: " + ", ".join(sorted(found)) +
                                  ". Remove the flagged material and review all content manually.")


def build_concept_package(source: str, *, public_synthetic: bool = False, folder=None, name=None) -> dict:
    if public_synthetic is not True:
        raise ConceptPackageError("Export requires an explicit public-and-synthetic data attestation.")
    concepts = _extract_concepts_from_source(source, folder=folder, name=name)
    if not concepts:
        raise ConceptPackageError("No judge concepts were found to package.")
    payload_concepts = []
    for concept in concepts:
        if not concept.get("test_cases"):
            raise ConceptPackageError(f'Concept "{concept["name"]}" has no held-out test cases; the package cannot support a replacement gate.')
        item = {
            "name": concept["name"],
            "subject_kind": concept["subject_kind"],
            "definition": concept["definition"],
            "examples": list(concept["examples"]),
            "counterexamples": list(concept["counterexamples"]),
            "borderline": list(concept["borderline"]),
            "test_cases": [{"subject": case[0], "expected": case[1]} for case in concept["test_cases"]],
            "concept_hash": concept["concept_hash"],
            "suite_hash": concept["suite_hash"],
        }
        payload_concepts.append(item)
    _screen_concepts(payload_concepts)
    package = {
        "format": _FORMAT,
        "version": _VERSION,
        "transfer": {
            "artifact": "concept definitions, prompt examples, and held-out evaluation cases",
            "model_weights": "not included",
        },
        "privacy": {
            "attestation": "public-and-synthetic-asserted-by-exporter",
            "screen": "email-phone-identifier-card-and-known-credential-patterns-v1",
            "limitation": "Pattern screening is not proof of anonymity or absence of personal information.",
        },
        "evaluation": {
            "suite": "held-out cases only",
            "quality_metric": "exact agreement with authored yes/no/borderline labels",
            "limitation": "Passing this suite is an empirical benchmark result, not a guarantee for unseen inputs.",
        },
        "concepts": payload_concepts,
    }
    package["package_hash"] = hashlib.sha256(_canonical(package).encode("utf-8")).hexdigest()
    return package


def serialize_concept_package(package: dict) -> str:
    verify_concept_package(package)
    return json.dumps(package, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def verify_concept_package(package) -> dict:
    if isinstance(package, (str, bytes, bytearray)):
        try:
            package = json.loads(package, object_pairs_hook=_unique_object)
        except (TypeError, ValueError, UnicodeDecodeError):
            raise ConceptPackageError("Concept package is not valid JSON.") from None
    if not isinstance(package, dict) or package.get("format") != _FORMAT or package.get("version") != _VERSION:
        raise ConceptPackageError("Unsupported concept package format or version.")
    if set(package) != {"format", "version", "transfer", "privacy", "evaluation", "concepts", "package_hash"}:
        raise ConceptPackageError("Concept package contains unsupported fields.")
    if package.get("transfer") != {
        "artifact": "concept definitions, prompt examples, and held-out evaluation cases",
        "model_weights": "not included",
    }:
        raise ConceptPackageError("Concept package transfer scope is invalid.")
    privacy = package.get("privacy")
    if (not isinstance(privacy, dict) or set(privacy) != {"attestation", "screen", "limitation"} or
            privacy.get("attestation") != "public-and-synthetic-asserted-by-exporter" or
            privacy.get("screen") != "email-phone-identifier-card-and-known-credential-patterns-v1" or
            privacy.get("limitation") != "Pattern screening is not proof of anonymity or absence of personal information."):
        raise ConceptPackageError("Concept package has no public-and-synthetic attestation.")
    evaluation = package.get("evaluation")
    if (not isinstance(evaluation, dict) or set(evaluation) != {"suite", "quality_metric", "limitation"} or
            evaluation != {
                "suite": "held-out cases only",
                "quality_metric": "exact agreement with authored yes/no/borderline labels",
                "limitation": "Passing this suite is an empirical benchmark result, not a guarantee for unseen inputs.",
            }):
        raise ConceptPackageError("Concept package evaluation terms are invalid.")
    concepts = package.get("concepts")
    if not isinstance(concepts, list) or not concepts:
        raise ConceptPackageError("Concept package needs at least one concept.")
    seen_names = set()
    concept_fields = {"name", "subject_kind", "definition", "examples", "counterexamples",
                      "borderline", "test_cases", "concept_hash", "suite_hash"}
    for item in concepts:
        if not isinstance(item, dict) or not item.get("test_cases"):
            raise ConceptPackageError("Every packaged concept needs held-out test cases.")
        if set(item) != concept_fields:
            raise ConceptPackageError("Concept package contains unsupported concept fields.")
        if any(not isinstance(item[field], list) for field in ("examples", "counterexamples", "borderline", "test_cases")):
            raise ConceptPackageError("Concept package sections need lists of entries.")
        name = item.get("name")
        if not isinstance(name, str) or name.casefold() in seen_names:
            raise ConceptPackageError("Concept package names must be unique text values.")
        seen_names.add(name.casefold())
        if any(not isinstance(case, dict) or set(case) != {"subject", "expected"} for case in item["test_cases"]):
            raise ConceptPackageError("Concept package contains an unsupported held-out case field.")
        try:
            concept = TeachingConcept(
                name=item["name"], subject_kind=item["subject_kind"], definition=item["definition"],
                examples=tuple(item["examples"]), counterexamples=tuple(item["counterexamples"]),
                borderline=tuple(item["borderline"]),
                test_cases=tuple((case["subject"], case["expected"]) for case in item["test_cases"]),
            )
        except (KeyError, TypeError, ValueError):
            raise ConceptPackageError("Concept package contains an invalid concept or held-out case.") from None
        if item.get("concept_hash") != concept.concept_hash or item.get("suite_hash") != concept.suite_hash:
            raise ConceptPackageError("Concept package fingerprints do not match its contents.")
    _screen_concepts(concepts)
    unsigned = dict(package)
    recorded = unsigned.pop("package_hash", None)
    actual = hashlib.sha256(_canonical(unsigned).encode("utf-8")).hexdigest()
    if not isinstance(recorded, str) or recorded != actual:
        raise ConceptPackageError("Concept package fingerprint does not match its contents.")
    return package


def _priced_judge(spec, connect):
    pair = connect(spec)
    judge = pair[1] if isinstance(pair, (tuple, list)) and len(pair) > 1 else getattr(pair, "judge", None)
    if not callable(judge):
        raise ConceptPackageError(f'Model "{spec}" does not provide one-at-a-time judge calls needed for latency evidence.')
    actual = getattr(judge, "actual_call_cost", None)
    worst = getattr(judge, "worst_case_call_cost", None)
    if callable(actual):
        actual = actual()
    if callable(worst):
        worst = worst()
    if actual is None or worst is None:
        from .eval_challenge import DEFAULT_CALL_COSTS
        providers = [part.strip().split(":", 1)[0].lower() for part in str(spec).split("+")]
        if not providers or any(provider not in DEFAULT_CALL_COSTS for provider in providers):
            raise ConceptPackageError(f'Model "{spec}" has no configured per-call cost; the cost gate cannot pass.')
        actual = worst = max(DEFAULT_CALL_COSTS[provider] for provider in providers)
    actual, worst = Fraction(str(actual)), Fraction(str(worst))
    if actual < 0 or worst < actual:
        raise ConceptPackageError(f'Model "{spec}" has an invalid cost profile.')
    def measured(question, state, choices, meanings):
        return judge(question, state, choices, meanings)
    measured.actual_call_cost = actual
    measured.worst_case_call_cost = worst
    return (None, measured)


def compare_replacement(source: str, old_spec: str, new_spec: str, *, public_synthetic=False,
                        folder=None, name=None, max_p95_ms=200, connect=None) -> dict:
    package = build_concept_package(source, public_synthetic=public_synthetic, folder=folder, name=name)
    if (not isinstance(max_p95_ms, (int, float)) or isinstance(max_p95_ms, bool)
            or not math.isfinite(max_p95_ms) or max_p95_ms <= 0):
        raise ConceptPackageError("The latency limit must be a positive number of milliseconds.")
    if connect is None:
        from . import models
        connect = models.connect
    old_listener = _priced_judge(old_spec, connect)
    new_listener = _priced_judge(new_spec, connect)
    from .eval_challenge import compare_model_replacement
    report = compare_model_replacement(
        source, old_listener, new_listener, folder=folder, name=name,
        max_p95_ms=float(max_p95_ms),
    )
    report["old_spec"] = old_spec
    report["new_spec"] = new_spec
    old_cases = sum(len(c["test_cases"]) for c in package["concepts"])
    old_reports = report["old_report"].concepts
    new_reports = report["new_report"].concepts
    reasons = report["reasons"]
    if (sum(len(c["cases"]) for c in old_reports) != old_cases or
            sum(len(c["cases"]) for c in new_reports) != old_cases):
        reasons.append("Replacement refused: one or more held-out cases were not evaluated.")
    if report["new_p95_ms"] >= float(max_p95_ms):
        reasons.append(f"Replacement refused: candidate p95 latency must be strictly below {float(max_p95_ms):.1f} ms.")
    if (report["new_avg_cost_usd"] > report["old_avg_cost_usd"] and
            not any("average cost" in reason for reason in reasons)):
        reasons.append("Replacement refused: candidate average cost exceeds incumbent.")
    if (report["new_worst_cost_usd"] > report["old_worst_cost_usd"] and
            not any("worst-case cost" in reason for reason in reasons)):
        reasons.append("Replacement refused: candidate worst-case cost exceeds incumbent.")
    if any(not math.isfinite(float(report[key])) or float(report[key]) < 0
           for key in ("old_p95_ms", "new_p95_ms")):
        reasons.append("Replacement refused: measured latency was missing or invalid.")
    report["passed"] = not reasons
    report["reasons"] = reasons
    report["message"] = "; ".join(reasons) if reasons else (
        "Candidate met the held-out accuracy, measured latency, and configured cost gates; "
        "this is an empirical result and does not establish performance on unseen inputs."
    )
    report["evidence_limits"] = [
        "All quality and performance results are empirical observations from this run.",
        "Quality is exact agreement with the authored held-out labels, not a generalization guarantee.",
        "Latency is measured client-side over one-at-a-time judge calls for this run.",
        "Costs use configured per-call prices and do not claim vendor-billed exact totals.",
        "Privacy uses an explicit exporter attestation and a pattern screen, not proof of anonymity.",
    ]
    return report
