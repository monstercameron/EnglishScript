import json
import tempfile
import unittest
from pathlib import Path

from englishscript._mine_specs import mine_specs


class MineTraceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.folder = Path(self.temporary.name)

    def write(self, name, content):
        path = self.folder / name
        path.write_text(content, encoding="utf-8")
        return path

    def trace(self):
        return self.write("trace.jsonl", "\n".join(
            json.dumps({"cycle": number, "event": "checked", "state": {"qty": 5}})
            for number in range(3)))

    def test_intermediate_counterexample_overrides_holding_final_state(self):
        program = self.write("program.english", """A quantity is a whole number.
Let qty (quantity) be 0.
Set qty to 5. # the transient low value must still be checked
""")

        report = mine_specs(self.trace(), against=program)

        check = next(item["proof_check"] for item in report["candidates"] if item["rule"] == "qty >= 5")
        self.assertIn("counterexample at an intermediate source state", check)
        self.assertIn("qty is 0", check)

    def test_looping_program_falls_back_to_final_state_only(self):
        program = self.write("program.english", """A quantity is a whole number.
Let qty (quantity) be 5.
Repeat 2 times:
  Each time round, qty is at least 5.
  Set qty to 7.
""")

        report = mine_specs(self.trace(), against=program)

        check = next(item["proof_check"] for item in report["candidates"] if item["rule"] == "qty >= 5")
        self.assertEqual(check, "established by the prover at the end of the supplied program only")
        self.assertTrue(any("Intermediate-state checking was skipped" in limit
                            for limit in report["evidence_limits"]))

    def test_candidate_is_established_only_when_all_checkpoints_hold(self):
        program = self.write("program.english", """A quantity is a whole number.
Let qty (quantity) be 5.
Set qty to 7.
""")

        report = mine_specs(self.trace(), against=program)

        check = next(item["proof_check"] for item in report["candidates"] if item["rule"] == "qty >= 5")
        self.assertEqual(check, "established by the prover at every checked source state")
        self.assertIn("flat top-level Let or Set", report["evidence_limits"][-1])


if __name__ == "__main__":
    unittest.main()
