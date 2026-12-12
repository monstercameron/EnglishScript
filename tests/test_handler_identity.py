import json
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.runtime import World


class HandlerIdentityTests(unittest.TestCase):
    def transcript(self, folder, name, value):
        path = Path(folder) / name
        entry = {
            "kind": "judge",
            "question": "Q",
            "state": "x",
            "request": {"choices": None, "meanings": None, "scale": False},
            "answer": value,
        }
        path.write_text(json.dumps(entry) + "\n", encoding="utf-8")
        return path.as_posix()

    def test_sequential_replays_with_same_question_keep_distinct_answers(self):
        with tempfile.TemporaryDirectory() as folder:
            first = self.transcript(folder, "first.jsonl", 0.1)
            second = self.transcript(folder, "second.jsonl", 0.9)
            source = f'''Using the replay "{first}" as the judge:
  Judge "Q" about "x" and let the rate (percent) be the chance.
  Say the rate.
Using the replay "{second}" as the judge:
  Judge "Q" about "x" and let the rate (percent) be the chance.
  Say the rate.
'''
            output = []
            compile_source(source).run(out=output.append)
        self.assertEqual(output, ["10%", "90%"])

    def test_one_handler_reuses_its_cached_answer(self):
        with tempfile.TemporaryDirectory() as folder:
            tape = self.transcript(folder, "one.jsonl", 0.1)
            source = f'''Using the replay "{tape}" as the judge:
  Judge "Q" about "x" and let the first rate (percent) be the chance.
  Say the first rate.
  Judge "Q" about "x" and let the second rate (percent) be the chance.
  Say the second rate.
'''
            output = []
            compile_source(source).run(out=output.append)
        self.assertEqual(output, ["10%", "10%"])

    def test_nested_handler_restores_outer_handler_and_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            outer = self.transcript(folder, "outer.jsonl", 0.1)
            inner = self.transcript(folder, "inner.jsonl", 0.9)
            source = f'''Using the replay "{outer}" as the judge:
  Judge "Q" about "x" and let the outer rate (percent) be the chance.
  Say the outer rate.
  Using the replay "{inner}" as the judge:
    Judge "Q" about "x" and let the inner rate (percent) be the chance.
    Say the inner rate.
  Judge "Q" about "x" and let the repeated rate (percent) be the chance.
  Say the repeated rate.
'''
            output = []
            compile_source(source).run(out=output.append)
        self.assertEqual(output, ["10%", "90%", "10%"])

    def test_failed_nested_replay_restores_outer_handler(self):
        with tempfile.TemporaryDirectory() as folder:
            outer = self.transcript(folder, "outer.jsonl", 0.1)
            missing = Path(folder) / "missing.jsonl"
            source = f'''Using the replay "{outer}" as the judge:
  Judge "Q" about "x" and let the outer rate (percent) be the chance.
  Say the outer rate.
  Try:
    Using the replay "{missing.as_posix()}" as the judge:
      Judge "Q" about "y" and let the missing rate (percent) be the chance.
  If that fails:
    Say "caught".
  Judge "Q" about "x" and let the repeated rate (percent) be the chance.
  Say the repeated rate.
'''
            output = []
            compile_source(source).run(out=output.append)
        self.assertEqual(output, ["10%", "caught", "10%"])

    def test_handler_installations_get_distinct_ids_and_nesting_restores_outer(self):
        world = World(out=lambda _text: None)
        first = ("replay:first", object(), None)
        second = ("replay:second", object(), None)
        world.push_handler("judge", first)
        first_id = world.handler_identity("judge")
        self.assertIs(world.active_handler("judge"), first)
        world.push_handler("judge", second)
        second_id = world.handler_identity("judge")
        self.assertIs(world.active_handler("judge"), second)
        world.pop_handler("judge")
        self.assertEqual(world.handler_identity("judge"), first_id)
        self.assertIs(world.active_handler("judge"), first)
        world.pop_handler("judge")
        self.assertNotEqual(first_id, second_id)
        self.assertIsNone(world.handler_identity("judge"))
        self.assertIsNone(world.active_handler("judge"))


if __name__ == "__main__":
    unittest.main()
