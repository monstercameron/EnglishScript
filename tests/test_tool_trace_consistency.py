import json
import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source, models


SOURCE = '''To work out the shipping fee (USD) for a weight (number):
  The answer is $5 + $2 * the weight.
Ask the model "Quote 3 units"
  and let quote (USD) be the reply,
  allowing up to 3 calls to:
    Work out the shipping fee for a weight.
Say quote.
'''


class ScriptedToolModel:
    def __init__(self):
        self.turns = [
            json.dumps({"tool_call": {"name": "work out the shipping fee", "args": {"weight": 3}}}),
            "$11",
        ]

    def __call__(self, question, state, shape, complaint=None):
        return self.turns.pop(0)


def run(source, model):
    output = []
    compile_source(source).run(out=output.append, model=model)
    return output


class TranscriptToolTraceTests(unittest.TestCase):
    def test_valid_trace_replays_and_host_drift_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.jsonl"
            recorder = models.Transcript(path, inner=(ScriptedToolModel(), None))
            self.assertEqual(run(SOURCE, recorder.model), ["$11"])
            self.assertEqual(run(SOURCE, models.Transcript(path).model), ["$11"])
            with self.assertRaises(EnglishError):
                run(SOURCE.replace("$5 +", "$6 +"), models.Transcript(path).model)

    def test_disagreeing_duplicate_tool_trace_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.jsonl"
            recorder = models.Transcript(path, inner=(ScriptedToolModel(), None))
            run(SOURCE, recorder.model)
            entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            entries[1]["tool_trace"][0]["result"] = "$19"
            path.write_text("".join(json.dumps(entry) + "\n" for entry in entries), encoding="utf-8")
            with self.assertRaises(EnglishError) as ctx:
                models.Transcript(path)
            self.assertIn("disagrees with the request's tool history", ctx.exception.message)

    def test_legacy_transcript_without_tool_history_remains_readable(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.jsonl"
            path.write_text(json.dumps({
                "kind": "ask", "question": "Q", "state": None, "answer": "A",
            }) + "\n", encoding="utf-8")
            self.assertEqual(models.Transcript(path).model("Q", None, {"type": "text"}, None), "A")


if __name__ == "__main__":
    unittest.main()
