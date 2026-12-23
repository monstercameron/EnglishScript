import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript._mine_specs import MiningInputError, format_report, mine_specs


class MineDraftTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.folder = Path(self.temporary.name)

    def write(self, name, content):
        path = self.folder / name
        path.write_text(content, encoding="utf-8")
        return path

    def check_cli(self, draft_path):
        repo = Path(__file__).resolve().parents[1]
        return subprocess.run(
            [sys.executable, "-m", "englishscript", "--check", str(draft_path)],
            cwd=repo,
            capture_output=True,
            text=True,
            check=False,
        )

    def mine_cli(self, *options):
        repo = Path(__file__).resolve().parents[1]
        return subprocess.run([sys.executable, "-m", "englishscript", *map(str, options)], cwd=repo,
                              capture_output=True, text=True, check=False)

    def test_the_command_line_writes_a_new_draft_and_never_replaces_one(self):
        trace = self.write("trace.jsonl", "\n".join(
            json.dumps({"cycle": n, "event": event, "state": {"demand": n}})
            for n in range(1, 4) for event in ("ordered", "shipped")) + "\n")
        draft = self.folder / "proposal.english"
        first = self.mine_cli("--mine-specs", trace, "--draft", draft)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn(f"Draft proposal written (not adopted, not installed): {draft}", first.stdout)
        written = draft.read_bytes()
        self.assertEqual(self.check_cli(draft).returncode, 0)
        second = self.mine_cli("--mine-specs", trace, "--draft", draft)
        self.assertEqual(second.returncode, 1)
        self.assertIn("refusing to overwrite", second.stderr)
        self.assertEqual(draft.read_bytes(), written)
        for options, message in ((("--model", "person"), "needs --draft"),
                                 (("--draft", self.folder / "other.english", "--model", "nosuch"), "nosuch")):
            with self.subTest(options):
                refused = self.mine_cli("--mine-specs", trace, *options)
                self.assertNotEqual(refused.returncode, 0)
                self.assertIn(message, refused.stderr)

    def test_writes_compilable_draft_excluding_guaranteed_promises_and_marking_not_adopted(self):
        trace = self.write("warehouse.jsonl", "\n".join(
            json.dumps({"cycle": n, "event": event, "state": {"qty": 5, "demand": 2}})
            for n in range(1, 4)
            for event in ("ordered", "shipped")
        ) + "\n")
        program = self.write("warehouse.english", """A quantity is a whole number.
Let qty (quantity) be 5.
Let demand (quantity) be 2.
Ask "Shift?" and let shift (number) be the reply.
If shift is at least 0:
  Set qty to 7.
""")
        program_before = program.read_bytes()
        draft = self.folder / "proposal.english"

        report = mine_specs(trace, against=program, draft=draft)

        self.assertEqual(program.read_bytes(), program_before)
        self.assertEqual(report["draft_file"], str(draft))
        self.assertIn("not adopted", format_report(report))
        text = draft.read_text(encoding="utf-8")
        self.assertIn("draft only; not adopted", text)
        self.assertIn("6/6 observed (100%)", text)
        self.assertNotIn("In every case, qty is at least 5.", text)
        self.assertIn("In every case, qty is at most 5.", text)
        self.assertIn("draft pattern one", text)
        self.assertIn("3/3 cycles: ordered then shipped", text)

        proc = self.check_cli(draft)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_uses_model_for_concept_names_and_falls_back_on_reserved_or_failed_replies(self):
        trace = self.write("cycles.jsonl", "\n".join([
            json.dumps({"cycle": 1, "event": "ordered", "state": {"order": 1, "total_qty": 4}}),
            json.dumps({"cycle": 1, "event": "shipped", "state": {"order": 1, "total_qty": 4}}),
            json.dumps({"cycle": 2, "event": "ordered", "state": {"order": 1, "total_qty": 4}}),
            json.dumps({"cycle": 2, "event": "shipped", "state": {"order": 1, "total_qty": 4}}),
            json.dumps({"cycle": 3, "event": "ordered", "state": {"order": 1, "total_qty": 4}}),
            json.dumps({"cycle": 3, "event": "shipped", "state": {"order": 1, "total_qty": 4}}),
            json.dumps({"cycle": 4, "event": "stalled", "state": {"order": 1, "total_qty": 4}}),
            json.dumps({"cycle": 5, "event": "stalled", "state": {"order": 1, "total_qty": 4}}),
            json.dumps({"cycle": 6, "event": "stalled", "state": {"order": 1, "total_qty": 4}}),
        ]) + "\n")
        draft = self.folder / "named.english"
        replies = iter(["rush replenishment", "if"])

        def model(question, state, shape, complaint):
            return next(replies)

        report = mine_specs(trace, draft=draft, model=model)
        concepts = report["draft_concepts"]
        self.assertEqual(len(concepts), 2)
        self.assertEqual(concepts[0]["name"], "rush replenishment")
        self.assertEqual(concepts[0]["naming_source"], "model")
        self.assertEqual(concepts[1]["name"], "draft pattern two")
        self.assertEqual(concepts[1]["naming_source"], "placeholder")
        text = draft.read_text(encoding="utf-8")
        self.assertIn("A trace cycle is rush replenishment according to a judge:", text)
        self.assertIn("A trace cycle is draft pattern two according to a judge:", text)
        self.assertIn("first amount", text)

        proc = self.check_cli(draft)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_refuses_to_overwrite_existing_file(self):
        trace = self.write("trace.jsonl", "\n".join(
            json.dumps({"cycle": n, "event": "checked", "state": {"qty": 5}})
            for n in range(3)
        ) + "\n")
        existing = self.write("existing.english", 'Say "keep me".\n')
        before = existing.read_bytes()

        with self.assertRaisesRegex(MiningInputError, "already exists"):
            mine_specs(trace, draft=existing)
        self.assertEqual(existing.read_bytes(), before)

    def test_all_guaranteed_candidates_still_produce_compilable_draft(self):
        trace = self.write("exact.jsonl", "\n".join(
            json.dumps({"cycle": n, "event": "checked", "state": {"qty": 5}})
            for n in range(3)
        ) + "\n")
        program = self.write("exact.english", "A quantity is a whole number.\nLet qty (quantity) be 5.\n")
        draft = self.folder / "all_guaranteed.english"

        mine_specs(trace, against=program, draft=draft)
        text = draft.read_text(encoding="utf-8")
        self.assertIn("No unguaranteed candidate promises were found.", text)
        self.assertIn("draft pattern one", text)

        proc = self.check_cli(draft)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
