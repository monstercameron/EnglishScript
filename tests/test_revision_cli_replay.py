import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "revision_lab.english"


class RevisionCliReplayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.program = self.folder / "revision_lab.english"
        self.transcript = self.folder / "run.jsonl"
        self.program.write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")

    def cli(self, *arguments):
        return subprocess.run(
            [sys.executable, "-m", "englishscript", str(self.program), *arguments],
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
            env={**os.environ, "PYTHONPATH": str(ROOT)},
        )

    def record(self):
        return self.cli("--model", f"record:{self.transcript}:person")

    def replay(self):
        return self.cli("--model", f"replay:{self.transcript}")

    def transcript_events(self):
        return [json.loads(line) for line in self.transcript.read_text(encoding="utf-8").splitlines()]

    def write_events(self, events):
        self.transcript.write_text(
            "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events),
            encoding="utf-8",
        )

    def test_public_cli_records_and_replays_the_example_swaps_offline(self):
        recorded = self.record()
        self.assertEqual(recorded.returncode, 0, recorded.stderr)
        events = self.transcript_events()
        self.assertEqual([event["kind"] for event in events], ["code_swap"] * 3)
        self.assertEqual(
            [(event["old_revision"], event["new_revision"]) for event in events],
            [(1, 2), (2, 3), (3, 1)],
        )

        replayed = self.replay()
        self.assertEqual(replayed.returncode, 0, replayed.stderr)
        self.assertEqual(replayed.stdout, recorded.stdout)

    def test_cli_refuses_a_swap_when_the_candidate_source_hash_changes(self):
        recorded = self.record()
        self.assertEqual(recorded.returncode, 0, recorded.stderr)
        changed = self.program.read_text(encoding="utf-8").replace(
            "The answer is 20% of the purchase.",
            "The answer is 15% of the purchase.",
            1,
        )
        self.assertNotEqual(changed, EXAMPLE.read_text(encoding="utf-8"))
        self.program.write_text(changed, encoding="utf-8")

        replayed = self.replay()
        self.assertNotEqual(replayed.returncode, 0)
        self.assertIn("code swap", replayed.stderr.lower())
        self.assertNotIn("The summer rates are active", replayed.stdout)

    def test_cli_refuses_changed_time_and_hash_metadata(self):
        recorded = self.record()
        self.assertEqual(recorded.returncode, 0, recorded.stderr)
        original = self.transcript_events()

        for changes in ({"at": 1.0}, {"source_sha256": "0" * 64}):
            with self.subTest(changes=changes):
                events = [dict(event) for event in original]
                events[0].update(changes)
                self.write_events(events)

                replayed = self.replay()
                self.assertNotEqual(replayed.returncode, 0)
                self.assertIn("code swap", replayed.stderr.lower())
                self.assertNotIn("The summer rates are active", replayed.stdout)

    def test_unused_swap_is_refused_even_when_program_ends_explicitly_successfully(self):
        recorded = self.record()
        self.assertEqual(recorded.returncode, 0, recorded.stderr)
        events = self.transcript_events()
        source = self.program.read_text(encoding="utf-8").replace(
            "Install summer rates.", "End the program.\nInstall summer rates.", 1
        )
        self.program.write_text(source, encoding="utf-8")

        replayed = self.replay()
        self.assertNotEqual(replayed.returncode, 0)
        self.assertIn("extra code swap", replayed.stderr.lower())
        self.assertEqual(len(events), 3)


if __name__ == "__main__":
    unittest.main()
