import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from englishscript.__main__ import main
from englishscript._mine_specs import mine_specs


class MineBranchTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.folder = Path(self.temporary.name)

    def write(self, name, content):
        path = self.folder / name
        path.write_text(content, encoding="utf-8")
        return path

    def qty_trace(self):
        return self.write("trace.jsonl", "\n".join(
            json.dumps({"cycle": number, "event": "checked", "state": {"qty": 5}})
            for number in range(3)))

    def test_catches_transient_violation_inside_otherwise_branch(self):
        program = self.write("branch.english", """A quantity is a whole number.
Let qty (quantity) be 5.
Ask "Delta?" and let delta (number) be the reply.
If delta is at least 0:
  Set qty to 7.
Otherwise:
  Set qty to 2.
  Set qty to 6.
""")
        report = mine_specs(self.qty_trace(), against=program)
        check = next(item["proof_check"] for item in report["candidates"] if item["rule"] == "qty >= 5")
        self.assertIn("counterexample at an intermediate source state", check)
        self.assertIn("qty is 2", check)
        self.assertFalse(any("Intermediate-state checking was skipped" in limit
                             for limit in report["evidence_limits"]))

    def test_proves_candidate_across_nested_if_otherwise_if_and_otherwise(self):
        program = self.write("nested.english", """A quantity is a whole number.
Let qty (quantity) be 5.
Ask "Delta?" and let delta (number) be the reply.
If delta is at least 10:
  Set qty to 12.
  If delta is at least 20:
    Add 3 to qty.
Otherwise if delta is at least 0:
  Set qty to 7.
Otherwise:
  Set qty to 6.
""")
        report = mine_specs(self.qty_trace(), against=program)
        check = next(item["proof_check"] for item in report["candidates"] if item["rule"] == "qty >= 5")
        self.assertEqual(check, "established by the prover at every checked source state")

    def test_catches_violation_after_augmented_assignment_in_branch(self):
        program = self.write("aug.english", """A quantity is a whole number.
Let qty (quantity) be 5.
Ask "Flag?" and let flag (number) be the reply.
If flag is at least 1:
  Subtract 3 from qty.
  Add 4 to qty.
""")
        report = mine_specs(self.qty_trace(), against=program)
        check = next(item["proof_check"] for item in report["candidates"] if item["rule"] == "qty >= 5")
        self.assertIn("counterexample at an intermediate source state", check)
        self.assertIn("qty is 2", check)

    def test_unreachable_branch_assignment_does_not_create_false_counterexample(self):
        program = self.write("dead.english", """A quantity is a whole number.
Let qty (quantity) be 5.
If qty is less than 0:
  Set qty to 0.
""")
        report = mine_specs(self.qty_trace(), against=program)
        check = next(item["proof_check"] for item in report["candidates"] if item["rule"] == "qty >= 5")
        self.assertEqual(check, "established by the prover at every checked source state")

    def test_mines_and_checks_sum_equality_across_branches(self):
        trace = self.write("sum.jsonl", "\n".join(
            json.dumps({"cycle": n, "event": "balanced", "state": {"opening": n, "received": 2, "closing": n + 2}})
            for n in range(1, 4)))
        holding = self.write("holding.english", """A quantity is a whole number.
Let opening (quantity) be 2.
Let received (quantity) be 3.
Let closing (quantity) be 5.
Ask "Shift?" and let shift (number) be the reply.
If shift is at least 1:
  Set opening to 4.
  Set received to 1.
""")
        report = mine_specs(trace, against=holding)
        rules = {item["rule"]: item["proof_check"] for item in report["candidates"]}
        self.assertIn("opening + received == closing", rules)
        self.assertIn("counterexample at an intermediate source state", rules["opening + received == closing"])

    def test_loop_program_falls_back_to_final_state_only(self):
        program = self.write("loop.english", """A quantity is a whole number.
Let qty (quantity) be 5.
Repeat 2 times:
  Each time round, qty is at least 5.
  Set qty to 7.
""")
        report = mine_specs(self.qty_trace(), against=program)
        check = next(item["proof_check"] for item in report["candidates"] if item["rule"] == "qty >= 5")
        self.assertEqual(check, "established by the prover at the end of the supplied program only")
        self.assertTrue(any("Intermediate-state checking was skipped" in limit
                            for limit in report["evidence_limits"]))

    def test_cli_against_branching_program_is_read_only(self):
        trace = self.qty_trace()
        program = self.write("cli_branch.english", """A quantity is a whole number.
Let qty (quantity) be 5.
Ask "Delta?" and let delta (number) be the reply.
If delta is less than 0:
  Set qty to 1.
  Set qty to 5.
""")
        trace_before = trace.read_bytes()
        program_before = program.read_bytes()
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            status = main(["--mine-specs", str(trace), "--json", "--against", str(program)])
        self.assertEqual(status, 0)
        report = json.loads(output.getvalue())
        check = next(item["proof_check"] for item in report["candidates"] if item["rule"] == "qty >= 5")
        self.assertIn("counterexample at an intermediate source state", check)
        self.assertEqual(trace.read_bytes(), trace_before)
        self.assertEqual(program.read_bytes(), program_before)


if __name__ == "__main__":
    unittest.main()
