import json
import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from englishscript._mine_specs import MiningInputError, format_report, mine_specs
from englishscript.__main__ import main


class MineSpecsTests(unittest.TestCase):
    def write_trace(self, content):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "trace.jsonl"
        path.write_text(content, encoding="utf-8")
        return path

    def write_program(self, source):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "program.english"
        path.write_text(source, encoding="utf-8")
        return path

    def test_mines_exact_numeric_and_lifecycle_patterns_deterministically(self):
        content = "\n".join(json.dumps({"cycle": n, "event": event, "state": state}) for n in range(1, 4)
                            for event, state in (("ordered", {"demand": 2, "replenished": 3}),
                                                 ("shipped", {"demand": 2, "replenished": 3})))
        path = self.write_trace(content + "\n")
        first = mine_specs(path)
        second = mine_specs(path)
        self.assertEqual(first, second)
        rules = {item["rule"] for item in first["candidates"]}
        self.assertIn('"ordered" precedes "shipped"', rules)
        self.assertIn("demand <= replenished", rules)
        self.assertTrue(all(item["status"].startswith("candidate empirical") for item in first["candidates"]))
        self.assertTrue(all("not checked" in item["proof_check"] for item in first["candidates"]))
        self.assertIn("not a universal guarantee", format_report(first))

    def test_only_100_percent_support_candidates_are_emitted(self):
        content = "\n".join([
            '{"cycle":"1","event":"ordered","state":{"demand":2,"replenished":3}}',
            '{"cycle":"1","event":"shipped","state":{"demand":2,"replenished":3}}',
            '{"cycle":"2","event":"ordered","state":{"demand":5,"replenished":3}}',
            '{"cycle":"2","event":"shipped","state":{"demand":5,"replenished":3}}',
        ])
        report = mine_specs(self.write_trace(content), min_support=2)
        rules = {item["rule"] for item in report["candidates"]}
        self.assertNotIn("demand <= replenished", rules)

    def test_rejects_invalid_schema_duplicate_keys_and_nonfinite_numbers(self):
        invalid = [
            '{"cycle":"a","event":"x","state":{"n":true}}',
            '{"cycle":"a","cycle":"b","event":"x","state":{}}',
            '{"cycle":"a","event":"x","state":{"n":NaN}}',
            '{"cycle":"a","event":"x","state":{},"answer":"secret"}',
        ]
        for line in invalid:
            with self.subTest(line=line), self.assertRaises(MiningInputError):
                mine_specs(self.write_trace(line))

    def test_rejects_empty_input_and_invalid_support(self):
        with self.assertRaisesRegex(MiningInputError, "empty"):
            mine_specs(self.write_trace(" \n"))
        with self.assertRaisesRegex(MiningInputError, "positive"):
            mine_specs(self.write_trace('{"cycle":1,"event":"x","state":{}}'), min_support=0)

    def test_never_modifies_the_input(self):
        path = self.write_trace('{"cycle":1,"event":"x","state":{"n":1}}')
        before = path.read_bytes()
        mine_specs(path)
        self.assertEqual(path.read_bytes(), before)

    def test_exact_decimal_rendering_preserves_observed_value(self):
        path = self.write_trace('\n'.join([
            '{"cycle":1,"event":"x","state":{"amount":0.12345678901234567890123456789}}',
            '{"cycle":2,"event":"x","state":{"amount":0.12345678901234567890123456789}}',
            '{"cycle":3,"event":"x","state":{"amount":0.12345678901234567890123456789}}',
        ]))
        rules = {item["rule"] for item in mine_specs(path)["candidates"]}
        self.assertIn("amount >= 0.12345678901234567890123456789", rules)

    def test_integer_and_string_cycle_ids_remain_distinct(self):
        path = self.write_trace('\n'.join([
            '{"cycle":1,"event":"early","state":{}}',
            '{"cycle":1,"event":"late","state":{}}',
            '{"cycle":"1","event":"late","state":{}}',
        ]))
        report = mine_specs(path, min_support=2)
        self.assertEqual(report["cycles"], 2)
        self.assertNotIn('"early" precedes "late"', {item["rule"] for item in report["candidates"]})

    def test_real_cli_json_output_is_deterministic_and_read_only(self):
        path = self.write_trace('\n'.join(
            json.dumps({"cycle": n, "event": "stocked", "state": {"qty": 4}}) for n in range(3)))
        before = path.read_bytes()
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            status = main(["--mine-specs", str(path), "--json"])
        self.assertEqual(status, 0)
        self.assertEqual(json.loads(output.getvalue())["records"], 3)
        self.assertEqual(path.read_bytes(), before)

    def test_against_proves_only_numeric_candidates_at_program_end(self):
        trace = self.write_trace("\n".join(
            json.dumps({"cycle": n, "event": "checked", "state": {"qty": 5}}) for n in range(3)))
        program = self.write_program("A quantity is a whole number.\nLet qty (quantity) be 5.\n")
        before = program.read_bytes()
        report = mine_specs(trace, against=program)
        checks = {item["rule"]: item["proof_check"] for item in report["candidates"]}
        self.assertEqual(checks["qty >= 5"], "established by the prover at the end of the supplied program only")
        self.assertIn("final state", report["evidence_limits"][-1])
        self.assertEqual(program.read_bytes(), before)
        self.assertEqual(trace.read_text(encoding="utf-8").count("\n"), 2)

    def test_against_returns_prover_counterexample_for_mismatching_end_state(self):
        trace = self.write_trace("\n".join(
            json.dumps({"cycle": n, "event": "checked", "state": {"qty": 5}}) for n in range(3)))
        program = self.write_program("A quantity is a whole number.\nLet qty (quantity) be 0.\n")
        report = mine_specs(trace, against=program)
        check = next(item["proof_check"] for item in report["candidates"] if item["rule"] == "qty >= 5")
        self.assertIn("counterexample at the end", check)
        self.assertIn("qty is 0", check)

    def test_against_leaves_unbound_names_unknown_and_never_writes_claims(self):
        trace = self.write_trace("\n".join(
            json.dumps({"cycle": n, "event": "checked", "state": {"qty": 5}}) for n in range(3)))
        program = self.write_program("A quantity is a whole number.\nLet amount (quantity) be 5.\n")
        program_before = program.read_bytes()
        trace_before = trace.read_bytes()
        files_before = {path.name for path in program.parent.iterdir()}
        report = mine_specs(trace, against=program)
        check = next(item["proof_check"] for item in report["candidates"] if item["rule"] == "qty >= 5")
        self.assertIn("unknown: exact top-level numeric variable binding not found", check)
        self.assertEqual({path.name for path in program.parent.iterdir()}, files_before)
        self.assertEqual(program.read_bytes(), program_before)
        self.assertEqual(trace.read_bytes(), trace_before)

    def test_real_cli_against_emits_scoped_proof_result(self):
        trace = self.write_trace("\n".join(
            json.dumps({"cycle": n, "event": "checked", "state": {"qty": 5}}) for n in range(3)))
        program = self.write_program("A quantity is a whole number.\nLet qty (quantity) be 5.\n")
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            status = main(["--mine-specs", str(trace), "--json", "--against", str(program)])
        self.assertEqual(status, 0)
        report = json.loads(output.getvalue())
        self.assertEqual(report["program_scope"], str(program))
        self.assertTrue(all("at the end of the supplied program only" in item["proof_check"]
                            for item in report["candidates"]))


if __name__ == "__main__":
    unittest.main()
