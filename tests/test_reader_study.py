import json
import inspect
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import reader_study


class ReaderStudyTests(unittest.TestCase):
    def test_packets_rotate_tasks_and_hide_scoring_key(self):
        first = reader_study.packet("P001")
        second = reader_study.packet("P002")
        self.assertNotEqual([task["prompt"] for task in first["tasks"]], [task["prompt"] for task in second["tasks"]])
        self.assertEqual(len(first["tasks"]), 3)
        self.assertNotIn("answer_key", first)
        self.assertNotIn("ANSWER_KEY", json.dumps(first))
        self.assertIn("paper prototype", first["predeclaration"]["limits"])
        self.assertTrue(all("Format " in task["format"] for task in first["tasks"]))
        for packet, participant in ((first, "P001"), (second, "P002")):
            for task, (key, arm) in zip(packet["tasks"], reader_study.assigned_tasks(participant)):
                if arm == "named":
                    self.assertTrue(task["source"].endswith(reader_study.excerpt(key)))

    def test_six_assignments_balance_task_order_and_named_conditions(self):
        records = [reader_study.assigned_tasks(f"P00{index}") for index in range(1, 7)]
        self.assertEqual({tuple(key for key, _ in tasks) for tasks in records}, set(__import__("itertools").permutations(reader_study.TASKS)))
        for key in reader_study.TASKS:
            self.assertEqual(sum(arm == "named" for tasks in records for task, arm in tasks if task == key), 3)

    def test_scoring_separates_prediction_citation_edit_confidence_and_time(self):
        record = {"participant_code": "P001", "answers": {}}
        for index, (key, _) in enumerate(reader_study.assigned_tasks("P001"), start=1):
            spec = reader_study.TASKS[key]
            first = {"confidence": 5, "citation": " ".join(spec["citation"])}
            after = {"seconds": 60, "edit": {}}
            if key == "maintenance":
                first["prediction"] = reader_study.ANSWER_KEY[key]["prediction"]
                after["edit"] = reader_study.ANSWER_KEY[key]["edit"]
            elif key == "bouncer":
                first["prediction"] = reader_study.ANSWER_KEY[key]["prediction"]
                after["edit"] = reader_study.ANSWER_KEY[key]["edit"]
            else:
                first["prediction"] = reader_study.ANSWER_KEY[key]["prediction"]
            response = {"pre_execution": first, "post_execution": after}
            record["answers"][f"T{index}"] = response
        result = reader_study.score_record(record)
        self.assertTrue(all(all(row["objective"].values()) for row in result))
        self.assertEqual({row["case_id"] for row in result}, set(reader_study.TASKS))
        aggregate = reader_study.aggregate([record])
        self.assertEqual(aggregate["participants"], 1)
        self.assertIn("by_variant", aggregate["tasks"]["maintenance"])

    def test_unknown_task_id_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "task IDs"):
            reader_study.score_record({"participant_code": "P001", "answers": {"T4": {}}})

    def test_noncompletion_is_counted_without_inventing_an_answer(self):
        result = reader_study.aggregate([{"participant_code": "P001", "answers": {}}])
        self.assertEqual(result["participants"], 1)
        for task in result["tasks"].values():
            self.assertEqual(task["combined"]["assigned"], 1)
            self.assertEqual(task["combined"]["completed"], 0)
            self.assertEqual(task["combined"]["non_completions"], 1)

    def test_source_hash_mismatch_fails_closed(self):
        altered = dict(reader_study.PINNED)
        altered["apps/maintenance/desk.english"] = "0" * 64
        with patch.object(reader_study, "PINNED", altered):
            with self.assertRaisesRegex(RuntimeError, "drifted; refusing"):
                reader_study.verify_pin()

    def test_successor_checkout_does_not_require_head_to_equal_pin(self):
        self.assertNotIn("rev-parse", inspect.getsource(reader_study.verify_pin))
        reader_study.verify_pin()

    def test_git_calls_ignore_inherited_config_overrides(self):
        environment = reader_study.git_environment()
        self.assertFalse(any(name.startswith("GIT_CONFIG_") for name in environment))
        self.assertEqual(environment.get("PATH"), reader_study.os.environ.get("PATH"))

    def test_unavailable_pinned_history_fails_closed_with_clear_error(self):
        failure = reader_study.subprocess.CompletedProcess([], 128, b"", b"missing object")
        with patch.object(reader_study, "git_run", return_value=failure):
            with self.assertRaisesRegex(RuntimeError, "history is unavailable"):
                reader_study.verify_pin()

    def test_executable_fixtures_against_pinned_checkout(self):
        result = reader_study.check_fixtures()
        self.assertEqual(result["maintenance_boundaries"], "passed")
        self.assertEqual(result["bouncer_mutation"], "passed")
        self.assertEqual(result["battle_regressions"], "passed")


if __name__ == "__main__":
    unittest.main()
