import json
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.models import Transcript


SOURCE = '''EnglishScript 1.36.
Let draft be "ACME order 42 ships tomorrow".
Revise draft using "accuracy and clarity" up to 3 rounds preserving "ACME" and "42" and let polished (text) be the result.
Say polished.
'''


class PublicRevisionReplayTests(unittest.TestCase):
    def test_failed_last_revision_keeps_last_valid_draft_and_replays_in_round_order(self):
        replies = iter((
            "Replace tomorrow with Friday.",
            "ACME order 42 ships Friday.",
            "Add more useful detail.",
            "The order ships Friday.",
        ))
        provider_calls = []

        def provider(question, state, shape, complaint):
            provider_calls.append((question, state, complaint))
            return next(replies)

        program = compile_source(SOURCE)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "revision.jsonl"
            recorder = Transcript(path, (provider, None))
            recorded_output = []
            program.run(recorded_output.append, model=recorder.model, testing=True)
            recorder.finish()

            entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(entries), 4)
            self.assertEqual(
                [entry["question"].split(".", 1)[0] for entry in entries],
                ["Revision round 1", "Revision round 1", "Revision round 2", "Revision round 2"],
            )
            self.assertEqual(
                [entry["state"] for entry in entries],
                ["ACME order 42 ships tomorrow", "ACME order 42 ships tomorrow",
                 "ACME order 42 ships Friday.", "ACME order 42 ships Friday."],
            )
            self.assertEqual(recorded_output, ["ACME order 42 ships Friday."])
            self.assertEqual(len(provider_calls), 4)

            player = Transcript(path)
            replayed_output = []
            program.run(replayed_output.append, model=player.model, testing=True)
            player.finish()
            self.assertEqual(replayed_output, recorded_output)


if __name__ == "__main__":
    unittest.main()
