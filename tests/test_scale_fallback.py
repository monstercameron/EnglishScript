import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript.models import Transcript


SCALE = '''EnglishScript 1.26.
An urgency scale is a scale from 0 to 100 where:
  0 means "no rush".
  50 means "needs attention today".
  100 means "immediate emergency".
Let ticket be "The production database is down.".
'''


def assessment(fallback=True):
    phrase = " using the plain text model only when no judge is connected" if fallback else ""
    return f"Assess ticket on the urgency scale{phrase} and let score be the result.\n"


class ScaleFallbackTests(unittest.TestCase):
    def test_explicit_fallback_accepts_only_json_integer_and_stays_in_bounds(self):
        for reply, expected in (("73", Fraction(73)), ("0", Fraction(0)), ("100", Fraction(100))):
            with self.subTest(reply=reply):
                lines = []
                calls = []
                program = compile_source(SCALE + assessment() + 'Say "{score}".\n')
                program.run(out=lines.append, model=lambda *args: calls.append(args) or reply)
                self.assertEqual(lines, [str(expected.numerator)])
                self.assertEqual(len(calls), 1)
                self.assertIn("JSON integer", calls[0][0])
                self.assertEqual(calls[0][2]["type"], "text")

    def test_fallback_rejects_decimals_booleans_objects_and_out_of_range_values(self):
        for reply in ("73.0", "true", '{"score":73}', "101", "-1", "73 points", "NaN"):
            with self.subTest(reply=reply):
                calls = []
                source = SCALE + "Try:\n  " + assessment() + \
                    'If that fails because of a bad reply:\n  Say "refused".\n'
                lines = []
                compile_source(source).run(out=lines.append, model=lambda *args: calls.append(args) or reply)
                self.assertEqual(lines, ["refused"])
                self.assertEqual(len(calls), 1)

    def test_a_connected_judge_takes_priority_and_model_is_not_called(self):
        calls = []
        lines = []
        compile_source(SCALE + assessment()).run(
            out=lines.append,
            judge=lambda *_: {"0": 0, "50": 0, "100": 1},
            model=lambda *args: calls.append(args) or "12",
        )
        self.assertEqual(calls, [])
        self.assertEqual(lines, [])

    def test_opt_in_model_fallback_uses_model_listener_not_judge_listener(self):
        calls = []
        compile_source(SCALE + assessment()).run(
            model=lambda *args: calls.append(args) or "40",
            judge=None,
        )
        self.assertEqual(len(calls), 1)

    def test_fallback_requires_explicit_source_opt_in(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(SCALE + assessment(False)).run(model=lambda *_: "50")
        self.assertIn("No model is listening", caught.exception.message)

    def test_fallback_refuses_private_subject_before_dispatch(self):
        source = '''EnglishScript 1.26.
An urgency scale is a scale from 0 to 100 where:
  0 means "no rush".
  50 means "needs attention today".
  100 means "immediate emergency".
A person has a private note (text).
There is a person called Alice whose note is "private".
Assess Alice's note on the urgency scale using the plain text model only when no judge is connected and let score be the result.
'''
        calls = []
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("private", caught.exception.message.lower())
        self.assertEqual(calls, [])

    def test_transcript_replays_the_fallback_without_a_model_call(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ratings.jsonl"
            calls = []
            source = SCALE + assessment() + 'Say "{score}".\n'
            recorded = []
            transcript = Transcript(path, (lambda *args: calls.append(args) or "88", lambda *_: None))
            compile_source(source).run(
                out=recorded.append,
                model=transcript.model,
            )
            replayed = []
            compile_source(source).run(out=replayed.append, model=Transcript(path).model)
        self.assertEqual(recorded, ["88"])
        self.assertEqual(replayed, recorded)
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
