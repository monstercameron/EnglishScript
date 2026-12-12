import json
import tempfile
import unittest
from pathlib import Path

from englishscript import models
from englishscript.lexer import EnglishError


def event(**changes):
    record = {
        "slot_id": "calculate discount",
        "epoch": 4,
        "at": 12.5,
        "contract_sha256": "a" * 64,
        "source_sha256": "b" * 64,
        "old_revision": 2,
        "new_revision": 3,
    }
    record.update(changes)
    return record


class RevisionTranscript(unittest.TestCase):
    def test_code_swap_batch_is_recorded_and_replayed_strictly(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "run.jsonl")
            recorder = models.Transcript(path, (None, None))
            batch = (event(), event(epoch=5, old_revision=3, new_revision=4,
                                   source_sha256="c" * 64, at=13.0))
            recorder.record_code_swaps(batch)
            recorded = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]
            self.assertEqual(recorded, [dict(item, kind="code_swap") for item in batch])

            replay = models.Transcript(path)
            replay.replay_code_swaps(batch)
            replay.assert_code_swaps_consumed()

    def test_mismatched_revision_metadata_refuses_without_consuming(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "run.jsonl")
            models.Transcript(path, (None, None)).record_code_swaps((event(),))
            replay = models.Transcript(path)
            with self.assertRaises(EnglishError):
                replay.replay_code_swaps((event(new_revision=8),))
            self.assertEqual(replay.code_swap_cursor, 0)
            replay.replay_code_swaps((event(),))

    def test_tampered_hash_is_rejected_when_reading_the_transcript(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "run.jsonl"
            path.write_text(json.dumps(dict(event(), kind="code_swap", source_sha256="not-a-hash")) + "\n",
                            encoding="utf-8")
            with self.assertRaises(EnglishError):
                models.Transcript(str(path))

    def test_missing_and_extra_swap_events_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            missing_path = str(Path(folder) / "missing.jsonl")
            Path(missing_path).write_text("", encoding="utf-8")
            missing = models.Transcript(missing_path)
            with self.assertRaises(EnglishError):
                missing.replay_code_swaps((event(),))

            extra_path = str(Path(folder) / "extra.jsonl")
            models.Transcript(extra_path, (None, None)).record_code_swaps((event(),))
            extra = models.Transcript(extra_path)
            with self.assertRaises(EnglishError):
                extra.assert_code_swaps_consumed()

    def test_preparing_is_nonmutating_until_commit(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "run.jsonl")
            recorder = models.Transcript(path, (None, None))
            token = recorder.prepare_code_swaps((event(),))
            self.assertFalse(Path(path).exists())
            recorder.commit_prepared_code_swaps(token)
            self.assertEqual(len(Path(path).read_text(encoding="utf-8").splitlines()), 1)

            replay = models.Transcript(path)
            token = replay.prepare_code_swaps((event(),))
            self.assertEqual(replay.code_swap_cursor, 0)
            replay.commit_prepared_code_swaps(token)
            self.assertEqual(replay.code_swap_cursor, 1)


if __name__ == "__main__":
    unittest.main()
