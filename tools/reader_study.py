import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from englishscript import compile_file


REVISION = "097c253cfebcd250fc607ebfb8247915a981f49c"
PINNED = {
    "apps/maintenance/desk.english": "8c9e03b35e715343e973d8fb304d8826b7d9c4a90f60230e5260b1cd4f7bdbbb",
    "apps/maintenance/intake.english": "12b4d0990f2db5a55351635e8d75d45de76413592b339d6d16710c33d4bdd245",
    "apps/bouncer/bouncer.english": "12e2120b7bd54a546ef6d47c4fd05728563ab122ef097f5aea9e88110da137f7",
    "apps/bouncer/policy.english": "e515035ad9e62a8b25141c396828e35dec88aed405b3262e9c91da383c5e058d",
    "apps/bouncer/formatting.english": "d2551aaeff53f85b35b1bf3078797f623a23a750df23e4c8f7d5ade68c63817e",
    "docs/red/battle.english": "c6f2acaeb09c9c0d2870e1ce713274d83d7a2fd8624b4ef990e1b19d06c3a312",
    "docs/red/foundation.english": "3d2753d6835fba3e840ccd4460b7c770a46394345b59e9ceedf3701ca1a8e91f",
    "tests/test_red_battle_reference.py": "b812ed3349e492e6ac31bd4d665268a6d9365ba77a70152ddaeba6128c35120e",
}
TASKS = {
    "maintenance": {
        "prompt": "At $200 and $200.01, which ticket reaches any model call? In a disposable copy raise the approval cutoff to $250, keep the notice consistent, and predict the outcomes at $249.99, $250 and $250.01. Before execution, cite the governing sentence and record confidence from 1 (guess) to 5 (certain).",
        "citation": ("If the ticket's quote is more than $200:", "Supervisor approval required for estimates over $200"),
        "criteria": ["prediction accuracy", "governing rule identified", "cutoff edit preserves all three boundaries and the notice"],
    },
    "bouncer": {
        "prompt": "Does the batch check establish that every inbox input produced a stored verdict? Identify exactly what its counted conservation check measures. Then, in a disposable copy, remove the result append and compare the printed count with the audit count. Cite the governing sentence and record confidence from 1 (guess) to 5 (certain).",
        "citation": ("Verify batch conservation for 5.", "delivered + held + muted is processed."),
        "criteria": ["prediction accuracy", "governing rule identified", "correct mutation and interpretation of changed output"],
    },
    "battle": {
        "prompt": "Both combatants faint in one turn. Does the result differ when the opponent has a reserve? Give the outcome in each case, cite the deciding rule, and record confidence from 1 (guess) to 5 (certain).",
        "citation": ("If the duel's foe's health is less than 1:", "If the duel's ally's health is less than 1 and the duel's active is 1:"),
        "criteria": ["both outcomes correct", "governing order identified"],
    },
}
ANSWER_KEY = {
    "maintenance": {"prediction": {"at_200": "model", "at_200_01": "stop"},
                    "edit": {"at_249_99": "model", "at_250": "model", "at_250_01": "stop", "notice_cutoff": 250}},
    "bouncer": {"prediction": {"proves_each_stored_verdict": False, "measures": "processed_outcome_counters"},
                "edit": {"audit_entries": 5, "stored_verdicts": 0}},
    "battle": {"prediction": {"with_reserve": "fainted", "reserve_summoned": True, "without_reserve": "win"}},
}


def git_environment():
    environment = os.environ.copy()
    for name in tuple(environment):
        if name.startswith("GIT_CONFIG_"):
            environment.pop(name)
    return environment


def git_run(arguments, **options):
    return subprocess.run(["git", *arguments], env=git_environment(), **options)


def verify_pin():
    mismatches = []
    for relative, expected in PINNED.items():
        if os.environ.get("ENGLISHSCRIPT_READER_STUDY_CLEAN_RUN") == "1":
            path = ROOT / relative
            data = path.read_bytes() if path.is_file() else None
        else:
            result = git_run(["show", f"{REVISION}:{relative}"], cwd=ROOT, capture_output=True)
            data = result.stdout if result.returncode == 0 else None
        actual = hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest() if data is not None else "missing"
        if actual != expected:
            mismatches.append(f"{relative}: expected {expected}, found {actual}")
    if mismatches:
        raise RuntimeError("Pinned fixture history is unavailable or its source hashes drifted; refusing to prepare or score: " + "; ".join(mismatches))


def pinned_text(relative):
    verify_pin()
    if os.environ.get("ENGLISHSCRIPT_READER_STUDY_CLEAN_RUN") == "1":
        return (ROOT / relative).read_text(encoding="utf-8")
    data = git_run(["show", f"{REVISION}:{relative}"], cwd=ROOT, check=True, capture_output=True).stdout
    return data.decode("utf-8")


def ordered_keys(participant):
    digest = hashlib.sha256(participant.encode("utf-8")).digest()
    suffix = "".join(c for c in participant if c.isdigit())
    sequence = int(suffix) if suffix else int.from_bytes(digest[:4], "big")
    permutations = (("maintenance", "bouncer", "battle"), ("maintenance", "battle", "bouncer"),
                    ("bouncer", "maintenance", "battle"), ("bouncer", "battle", "maintenance"),
                    ("battle", "maintenance", "bouncer"), ("battle", "bouncer", "maintenance"))
    return list(permutations[sequence % len(permutations)])


def assigned_tasks(participant):
    suffix = "".join(c for c in participant if c.isdigit())
    sequence = int(suffix) if suffix else int.from_bytes(hashlib.sha256(participant.encode("utf-8")).digest()[:4], "big")
    keys = ordered_keys(participant)
    return [(key, "named" if (sequence + list(TASKS).index(key)) % 2 else "source") for key in keys]


def labels(participant):
    suffix = "".join(c for c in participant if c.isdigit())
    sequence = int(suffix) if suffix else int.from_bytes(hashlib.sha256(participant.encode("utf-8")).digest()[:4], "big")
    return {"source": "Format B", "named": "Format A"} if sequence % 2 else {"source": "Format A", "named": "Format B"}


def excerpt(key):
    if key == "maintenance":
        lines = pinned_text("apps/maintenance/desk.english").splitlines()
        start = next(i for i, line in enumerate(lines) if "If the ticket's quote is more than $200:" in line)
        return "\n".join(lines[start:start + 4])
    if key == "bouncer":
        policy = pinned_text("apps/bouncer/policy.english").splitlines()
        start = next(i for i, line in enumerate(policy) if line.strip().startswith("To verify batch conservation"))
        end = next(i for i in range(start + 1, len(policy)) if policy[i].strip().startswith("To assess a note"))
        source = pinned_text("apps/bouncer/bouncer.english").splitlines()
        loop = next(i for i, line in enumerate(source) if line.strip().startswith("For each item at position in inbox"))
        stop = next(i for i in range(loop + 1, len(source)) if source[i].strip().startswith("In every case, Study's interruptions used"))
        return "\n".join([*policy[start:end], "", *source[loop:stop]]).strip()
    lines = pinned_text("docs/red/battle.english").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("To settle a duel"))
    return "\n".join(lines[start:start + 7]).strip()


def named_condition(key):
    return {
        "maintenance": "Named condition: Approval required\n  The ticket's quote is more than $200.",
        "bouncer": "Named condition: Counted outcomes match processed inputs\n  Delivered + held + muted is processed.",
        "battle": "Named condition: The foe has fainted\n  The foe is checked before the ally faint condition.",
    }[key]


def response_fields(key):
    return {
        "maintenance": {"prediction": {"at_200": ["model", "stop"], "at_200_01": ["model", "stop"]},
                        "edit": {"at_249_99": ["model", "stop"], "at_250": ["model", "stop"],
                                 "at_250_01": ["model", "stop"], "notice_cutoff": "integer dollars"}},
        "bouncer": {"prediction": {"proves_each_stored_verdict": [True, False],
                                    "measures": ["processed_outcome_counters", "results_list", "audit_entries"]},
                    "edit": {"audit_entries": "integer", "stored_verdicts": "integer"}},
        "battle": {"prediction": {"with_reserve": ["win", "fainted"], "reserve_summoned": [True, False],
                                   "without_reserve": ["win", "fainted"]}},
    }[key]


def packet(participant):
    if not participant or len(participant) > 32 or any(not (c.isalnum() or c in "-_") for c in participant):
        raise ValueError("Use a short anonymous participant code containing only letters, digits, _ or -.")
    verify_pin()
    assigned = assigned_tasks(participant)
    label_map = labels(participant)
    tasks = []
    for index, (key, arm) in enumerate(assigned):
        source = excerpt(key)
        if arm == "named":
            source = named_condition(key) + "\n\nExecutable source expansion (same behavior):\n" + source
        tasks.append({"task_id": f"T{index + 1}", "excerpt": chr(65 + index), "format": label_map[arm],
                      "source": source, "prompt": TASKS[key]["prompt"], "response_fields": response_fields(key)})
    return {
        "study": "EnglishScript reader study",
        "revision": REVISION,
        "participant_code": participant,
        "order": "Counterbalanced six-order Latin square; Format A/B labels and one named-condition arm are balanced by anonymous participant code.",
        "orientation": "Read the excerpt before answering. Record prediction and citation unaided before running or editing. Record confidence 1-5. Use only this packet and its referenced source excerpt.",
        "predeclaration": {
            "primary_outcomes": ["unaided prediction accuracy", "correct location of the governing rule", "edit accuracy on intended and unaffected cases", "difference between named-condition prototype and plain source by case"],
            "decision_rule": "Treat any confident wrong prediction as a critical comprehension failure. Revise a passage and repeat the pilot if any intended role group scores below 80% on prediction or source identification, or if any edit changes a protected boundary case. Report time, confidence, completion, and preferences separately; do not recommend the named-condition prototype unless its per-case prediction and edit accuracy improves without lowering any protected-case accuracy.",
            "limits": "Format B is a paper prototype that adds a named condition as a callout while retaining the exact executable source expansion. Both arms replay the same pinned executable fixtures; prototype syntax itself is not compiler input.",
        },
        "background": {"role": "PM, domain practitioner, engineer, other, or prefer not to say", "programming_experience": "none, some, substantial, or prefer not to say", "task_domain_familiarity": "none, some, substantial, or prefer not to say"},
        "tasks": tasks,
        "response_schema": {"background": {"role": "...", "programming_experience": "...", "task_domain_familiarity": "..."}, "responses": {"T1": {"pre_execution": {"prediction": "use the listed structured choices", "citation": "exact words copied from the excerpt", "confidence": 1}, "post_execution": {"edit": {"...": "use task fields"}, "seconds": 0}}}},
        "note": "This packet contains prompts only. Do not add names or contact details. Save responses separately and do not include the answer key.",
    }


def _run_maintenance(source, rows):
    app = source.parent
    (app / "inbox.txt").write_text("\n".join(rows), encoding="utf-8")
    calls = []
    def model(*args):
        calls.append("model")
        return "Fixture report."
    def judge(question, state, choices, meanings):
        calls.append("judge")
        if choices:
            target = "plumbing" if "plumbing" in choices else "routine"
            return {choice: int(choice == target) for choice in choices}
        return 1
    previous = Path.cwd()
    os.chdir(app)
    try:
        compile_file(source).run(out=lambda _: None, model=model, judge=judge)
    finally:
        os.chdir(previous)
    return (app / "shift-plan.txt").read_text(encoding="utf-8"), calls


def _check_maintenance(base):
    with tempfile.TemporaryDirectory() as tmp:
        app = Path(tmp) / "maintenance"
        shutil.copytree(base / "apps" / "maintenance", app, ignore=shutil.ignore_patterns("__pycache__"))
        path = app / "desk.english"
        plan, calls = _run_maintenance(path, ["Room|200|Tap drips", "Room|200.01|Shelf broken"])
        assert "M-1 | Room | $200 | plumbing" in plan, plan
        assert "M-2 | Room | $200.01 | unassigned" in plan
        assert calls and "Supervisor approval required for estimates over $200" in plan
        original = path.read_text(encoding="utf-8")
        assert original.count("$200") == 2
        path.write_text(original.replace("$200", "$250"), encoding="utf-8")
        plan, calls = _run_maintenance(path, ["Room|249.99|Tap drips", "Room|250|Shelf broken", "Room|250.01|Door stuck"])
        assert "M-1 | Room | $249.99 | plumbing" in plan
        assert "M-2 | Room | $250 | plumbing" in plan
        assert "M-3 | Room | $250.01 | unassigned" in plan
        assert "Supervisor approval required for estimates over $250" in plan
        assert calls.count("model") == 2


def _check_bouncer(base):
    with tempfile.TemporaryDirectory() as tmp:
        app = Path(tmp) / "bouncer"
        shutil.copytree(base / "apps" / "bouncer", app, ignore=shutil.ignore_patterns("__pycache__"))
        source = app / "bouncer.english"
        original = source.read_text(encoding="utf-8")
        assert "Add outcome to results." in original
        out = []
        compile_file(source).run(out.append)
        baseline = "\n".join(out)
        assert "Audit trail entries: 5 | Verdicts stored: 5" in baseline
        source.write_text(original.replace("    Add outcome to results.\n", ""), encoding="utf-8")
        out = []
        compile_file(source).run(out.append)
        mutant = "\n".join(out)
        assert "Audit trail entries: 5 | Verdicts stored: 0" in mutant


def _check_battle(base):
    sys.modules.pop("test_red_battle_reference", None)
    sys.path.insert(0, str(base / "tests"))
    try:
        from test_red_battle_reference import RedBattleReference
        suite = unittest.TestSuite([RedBattleReference("test_double_knockout_sends_reinforcement_without_letting_it_act"),
                                    RedBattleReference("test_double_knockout_against_the_last_pokemon_wins")])
        result = unittest.TestResult()
        suite.run(result)
        if not result.wasSuccessful():
            raise AssertionError("; ".join(str(error) for _, error in result.failures + result.errors))
    finally:
        sys.path.pop(0)


def check_fixtures():
    verify_pin()
    if os.environ.get("ENGLISHSCRIPT_READER_STUDY_CLEAN_RUN") != "1":
        with tempfile.TemporaryDirectory() as tmp:
            archive = git_run(["archive", REVISION], cwd=ROOT, capture_output=True)
            if archive.returncode:
                raise RuntimeError(f"Pinned source archive {REVISION} is unavailable: {archive.stderr.decode(errors='replace')}")
            with tarfile.open(fileobj=__import__("io").BytesIO(archive.stdout), mode="r:") as bundle:
                bundle.extractall(tmp, filter="data")
            clean_root = Path(tmp)
            shutil.copy2(Path(__file__), clean_root / "tools" / "reader_study.py")
            env = os.environ.copy()
            env["PYTHONPATH"] = str(clean_root)
            env["ENGLISHSCRIPT_READER_STUDY_CLEAN_RUN"] = "1"
            result = subprocess.run([sys.executable, str(clean_root / "tools" / "reader_study.py"), "check-fixtures"],
                                    cwd=clean_root, env=env, capture_output=True, text=True)
            if result.returncode:
                raise RuntimeError(result.stderr)
            pinned_result = json.loads(result.stdout)
            _check_maintenance(clean_root)
            _check_bouncer(clean_root)
            _check_battle(clean_root)
            return {**pinned_result, "current_compiler": "passed"}
    _check_maintenance(ROOT)
    _check_bouncer(ROOT)
    _check_battle(ROOT)
    return {"revision": REVISION, "maintenance_boundaries": "passed", "bouncer_mutation": "passed", "battle_regressions": "passed"}


def normalize(value):
    return " ".join(str(value).casefold().split())


def score_record(record):
    verify_pin()
    if not isinstance(record, dict) or set(record) - {"participant_code", "background", "answers"}:
        raise ValueError("A response record may contain only participant_code, background, and answers.")
    participant = record.get("participant_code", "")
    if not participant or len(participant) > 32 or any(not (c.isalnum() or c in "-_") for c in participant):
        raise ValueError("Use the short anonymous participant code from the packet.")
    background = record.get("background", {})
    if not isinstance(background, dict) or set(background) - {"role", "programming_experience", "task_domain_familiarity"}:
        raise ValueError("Background data must use only the packet's three non-identifying categories.")
    responses = record.get("answers")
    if not isinstance(responses, dict) or not set(responses).issubset({f"T{index + 1}" for index in range(len(TASKS))}):
        raise ValueError("Response task IDs do not match the revision-pinned assignment.")
    scored = []
    for index, (key, arm) in enumerate(assigned_tasks(participant)):
        task_id = f"T{index + 1}"
        if task_id not in responses:
            continue
        response = responses[task_id]
        if not isinstance(response, dict) or not isinstance(response.get("pre_execution"), dict) or not isinstance(response.get("post_execution"), dict):
            raise ValueError(f"{task_id} requires separate pre_execution and post_execution responses.")
        first = response["pre_execution"]
        after = response["post_execution"]
        confidence = first.get("confidence")
        if not isinstance(confidence, int) or not 1 <= confidence <= 5:
            raise ValueError(f"{task_id} confidence must be an integer from 1 to 5.")
        if not isinstance(after.get("seconds"), int) or after["seconds"] < 0:
            raise ValueError(f"{task_id} seconds must be a nonnegative integer.")
        citation = first.get("citation", "")
        cited = any(normalize(phrase) in normalize(citation) for phrase in TASKS[key]["citation"])
        prediction = first.get("prediction", {})
        edit = after.get("edit", {})
        if not isinstance(response, dict) or not isinstance(edit, dict):
            raise ValueError(f"{task_id} must contain a prediction record and an edit record.")
        expected = ANSWER_KEY[key]
        if key == "maintenance":
            prediction_correct = prediction == expected["prediction"]
            boundaries = all(edit.get(name) == value for name, value in expected["edit"].items() if name != "notice_cutoff")
            notice = edit.get("notice_cutoff") == expected["edit"]["notice_cutoff"]
            objective = {"prediction": prediction_correct, "citation": cited, "edit_boundaries": boundaries, "notice_consistent": notice}
        elif key == "bouncer":
            prediction_correct = prediction == expected["prediction"]
            mutation = all(edit.get(name) == value for name, value in expected["edit"].items())
            objective = {"prediction": prediction_correct, "citation": cited, "mutation_outcomes": mutation}
        else:
            prediction_correct = prediction == expected["prediction"]
            objective = {"prediction": prediction_correct, "citation": cited}
        scored.append({"task_id": task_id, "case_id": key, "variant": arm, "objective": objective,
                       "confidence": confidence, "seconds": after["seconds"]})
    return scored


def aggregate(records):
    scored = [(record, score_record(record)) for record in records]

    def summarize(members):
        totals = {}
        for record, rowset in members:
            completed = {(row["case_id"], row["variant"]) for row in rowset}
            for key, arm in assigned_tasks(record["participant_code"]):
                case = totals.setdefault(key, {})
                for variant in ("all", arm):
                    target = case.setdefault(variant, {"assigned": 0, "n": 0, "correct": {}, "seconds": 0, "confident_errors": 0})
                    target["assigned"] += 1
                    if (key, arm) in completed:
                        target["n"] += 1
        for record, rowset in members:
            for row in rowset:
                case = totals.setdefault(row["case_id"], {})
                for variant in ("all", row["variant"]):
                    target = case[variant]
                    target["seconds"] += row["seconds"]
                    target["confident_errors"] += int(row["confidence"] >= 4 and not all(row["objective"].values()))
                    for criterion, correct in row["objective"].items():
                        target["correct"][criterion] = target["correct"].get(criterion, 0) + int(correct)
        def report(data):
            return {"assigned": data["assigned"], "completed": data["n"], "non_completions": data["assigned"] - data["n"],
                    "accuracy": {criterion: count / data["n"] for criterion, count in data["correct"].items()} if data["n"] else {},
                    "mean_seconds": data["seconds"] / data["n"] if data["n"] else None,
                    "confident_errors": data["confident_errors"]}
        return {task: {"combined": report(data["all"]),
                       "by_variant": {variant: report(stats) for variant, stats in data.items() if variant != "all"}}
                for task, data in totals.items()}

    strata = {}
    for dimension in ("role", "programming_experience", "task_domain_familiarity"):
        values = sorted({record.get("background", {}).get(dimension, "not recorded") for record, _ in scored})
        strata[dimension] = {value: {"participants": sum(record.get("background", {}).get(dimension, "not recorded") == value for record, _ in scored),
                                     "tasks": summarize([(record, rows) for record, rows in scored if record.get("background", {}).get(dimension, "not recorded") == value])}
                             for value in values}
    return {"revision": REVISION, "participants": len(scored), "tasks": summarize(scored), "by_background": strata,
        "limitations": "Offline scoring verifies answer coding and executable fixtures only; it does not represent reader data or human pilot results."}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Prepare, fixture-check, and score the offline EnglishScript reader study.")
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("--participant", required=True)
    prep.add_argument("--out", required=True, type=Path)
    sub.add_parser("check-fixtures")
    score = sub.add_parser("score")
    score.add_argument("--responses", required=True, type=Path)
    score.add_argument("--out", required=True, type=Path)
    agg = sub.add_parser("aggregate")
    agg.add_argument("--responses", required=True, type=Path)
    agg.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.command == "prepare":
        result = packet(args.participant)
        args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    elif args.command == "check-fixtures":
        print(json.dumps(check_fixtures(), indent=2))
    elif args.command == "score":
        record = json.loads(args.responses.read_text(encoding="utf-8"))
        result = {"participant_code": record["participant_code"], "scores": score_record(record)}
        args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    else:
        records = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(args.responses.glob("*.response.json"))]
        result = aggregate(records)
        args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
