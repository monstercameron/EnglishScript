import json
import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript.models import Transcript


SOURCE = '''EnglishScript 1.15.
An invoice info is a record with:
  an invoice code (text).
  an amount (USD).
  a due date (date).
Let raw be "Invoice #INV-42 for $250.00 due 2026-05-01.".
Extract an invoice info from raw and let found be the result.
Say "{found's amount's value}|{found's amount's passage}|{found's amount's start}|{found's amount's end}".
'''

PAYLOAD = {
    "invoice code": {"value": "INV-42", "passage": "#INV-42", "start": 9},
    "amount": {"value": "250", "passage": "$250.00", "start": 21},
    "due date": {"value": "2026-05-01", "passage": "2026-05-01", "start": 36},
}


class NestedTranscriptTests(unittest.TestCase):
    def record(self, path):
        recorder = Transcript(path, (lambda *args: json.dumps(PAYLOAD), None))
        output = []
        compile_source(SOURCE).run(out=output.append, model=recorder.model)
        self.assertEqual(output, ["$250|$250.00|21|27"])
        return json.loads(path.read_text(encoding="utf-8").splitlines()[0])

    def test_schema_is_identical_after_fresh_compilation(self):
        shapes = []
        for _ in range(2):
            def model(question, state, shape, complaint):
                shapes.append(shape)
                return json.dumps(PAYLOAD)

            compile_source(SOURCE).run(out=lambda _: None, model=model)
        self.assertEqual(shapes[0], shapes[1])

    def test_nested_record_schema_round_trips(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "recording.jsonl"
            self.record(path)
            replay = Transcript(path)
            output = []
            compile_source(SOURCE).run(out=output.append, model=replay.model)
            self.assertEqual(output, ["$250|$250.00|21|27"])
            replay.finish()

    def test_replay_refuses_changed_or_reordered_nested_schema(self):
        def amount_value(schema):
            name = schema["$defs"]["extraction request"]["properties"]["amount"]["$ref"].rsplit("/", 1)[-1]
            return schema["$defs"][name]["properties"]["value"]

        mutations = (
            lambda schema: amount_value(schema).update({"type": "array"}),
            lambda schema: amount_value(schema)["anyOf"][0]["oneOf"].reverse(),
            lambda schema: schema["$defs"]["extraction request"].update({"additionalProperties": 0}),
        )
        for mutate in mutations:
            with self.subTest(mutate=mutate), tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "recording.jsonl"
                entry = self.record(path)
                schema = entry["request"]["shape"]["schema"]
                mutate(schema)
                path.write_text(json.dumps(entry) + "\n", encoding="utf-8")
                with self.assertRaisesRegex(EnglishError, "Nothing was recorded"):
                    compile_source(SOURCE).run(out=lambda _: None, model=Transcript(path).model)


if __name__ == "__main__":
    unittest.main()
