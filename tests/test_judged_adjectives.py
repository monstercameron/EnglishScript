import asyncio
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from englishscript import EnglishError, compile_source, prove_source
from englishscript._allowance import ExecutionProfile
from englishscript.models import Transcript


BASE = '''EnglishScript 1.19.
A message has a body (text), a private secret (text), a judged suspicion (percent, if any).
A message is suspicious according to a judge when:
  "It asks the recipient to reveal a password."
  "It pressures the recipient to act at once."
There is a message called Alpha whose body is "Please send your password now.", whose secret is "TOP SECRET TOKEN".
'''


JUDGE = '''Judge whether Alpha is suspicious and set Alpha's judged suspicion to the assessment.
If Alpha has a judged suspicion:
  Say Alpha's judged suspicion.
'''


class JudgedAdjectiveTests(unittest.TestCase):
    def test_explicit_judge_caches_a_percent_and_redacts_private_fields(self):
        calls = []

        def judge(question, state, choices, meanings):
            calls.append((question, state, choices, meanings))
            return .84

        program = compile_source(BASE + JUDGE)
        lines = []
        world = program.run(out=lines.append, judge=judge)
        alpha = world.named["alpha"]
        self.assertEqual(alpha.fields["judged suspicion"], Fraction(21, 25))
        self.assertEqual(lines, ["84%"])
        self.assertEqual(len(calls), 1)
        self.assertIsNone(calls[0][2])
        self.assertIn("It asks the recipient to reveal a password.", calls[0][0])
        self.assertIn("Please send your password now.", calls[0][1])
        self.assertNotIn("TOP SECRET TOKEN", calls[0][1])

    def test_reading_the_cache_does_not_silently_call_a_judge(self):
        source = BASE + '''If Alpha has a judged suspicion:
  Say "unexpected cache".
Otherwise:
  Say "not assessed".
'''
        calls = []
        lines = []
        compile_source(source).run(out=lines.append, judge=lambda *args: calls.append(args))
        self.assertEqual(lines, ["not assessed"])
        self.assertEqual(calls, [])

    def test_cached_assessment_cannot_be_forged_with_set(self):
        source = BASE + "Set Alpha's judged suspicion to 99%.\n"
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("cached judgement", caught.exception.message)

    def test_cached_assessment_cannot_be_forged_through_a_subject_alias(self):
        source = BASE + "Let reviewed be Alpha.\nSet reviewed's judged suspicion to 99%.\n"
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("cached judgement", caught.exception.message)

    def test_semantic_adjective_is_not_usable_as_a_pure_condition(self):
        source = BASE + '''If Alpha is suspicious:
  Say "unsafe".
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("judged by a model", caught.exception.message)
        self.assertIn("Judge whether", caught.exception.message)

    def test_no_sentence_that_reads_adjectives_judges_silently(self):
        sentences = ['Say the number of suspicious messages.\n',
                     'For each suspicious message:\n  Say 1.\n',
                     'Whenever a message becomes suspicious:\n  Say 1.\n',
                     'Now Alpha is suspicious.\n']
        for sentence in sentences:
            with self.subTest(sentence=sentence), self.assertRaisesRegex(EnglishError, 'judged by a model'):
                compile_source(BASE + sentence)

    def test_judge_permission_is_required_in_a_verb(self):
        source = BASE + '''To inspect:
  This verb asks no judge.
  Judge whether Alpha is suspicious and set Alpha's judged suspicion to the assessment.
Inspect.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("asks a judge", caught.exception.message)

    def test_judge_statement_must_write_the_subject_it_judged(self):
        source = BASE + 'There is a message called Beta whose body is "other", whose secret is "other".\n' + (
            "Judge whether Alpha is suspicious and set Beta's judged suspicion to the assessment.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("same subject", caught.exception.message)

    def test_judge_requires_an_optional_percent_cache_field(self):
        source = '''EnglishScript 1.19.
A message has a body (text).
A message is suspicious according to a judge when:
  "It asks for a password."
There is a message called Alpha whose body is "Send the password.".
Judge whether Alpha is suspicious and set Alpha's judged suspicion to the assessment.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("needs a \"judged suspicion", caught.exception.message)

    def test_transcript_replays_explicit_semantic_judgement(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "semantic-judgement.jsonl"
            recorded = []
            def judge(question, state, choices, meanings):
                recorded.append((question, state, choices, meanings))
                return .7

            record_program = compile_source(BASE + JUDGE)
            output = []
            record_program.run(out=output.append, judge=Transcript(path, (None, judge)).judge)
            replay_output = []
            compile_source(BASE + JUDGE).run(out=replay_output.append, judge=Transcript(path).judge)
        self.assertEqual(recorded and output, ["70%"])
        self.assertEqual(replay_output, output)

    def test_async_explicit_semantic_judgement(self):
        async def judge(*_args):
            return .25

        lines = []
        asyncio.run(compile_source(BASE + JUDGE).run_async(out=lines.append, judge=judge))
        self.assertEqual(lines, ["25%"])

    def test_system_three_proves_the_cached_percent_bounds(self):
        source = '''EnglishScript 1.19.
A message has a body (text), a judged suspicion (percent, if any).
A message is suspicious according to a judge when:
  "It asks for a password."
There is a message called Alpha whose body is "Send the password now.".
Judge whether Alpha is suspicious and set Alpha's judged suspicion to the assessment.
If Alpha has a judged suspicion:
  In every case, Alpha's judged suspicion is at least 0% and Alpha's judged suspicion is at most 100%.
'''
        self.assertEqual([result.status for result in prove_source(source)[0]], ["holds"])

    def test_allowance_reservation_failure_does_not_dispatch_the_provider(self):
        source = BASE + '''An allowance called Monthly AI has a limit of $0.05.
Try:
  Within an allowance of $0.01 from Monthly AI:
    Judge whether Alpha is suspicious and set Alpha's judged suspicion to the assessment.
If that fails because of an exhausted allowance:
  Say "refused before dispatch".
'''
        calls = []

        def judge(*args):
            calls.append(args)
            return .5

        judge.f4_profile = ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))
        lines = []
        world = compile_source(source).run(out=lines.append, judge=judge)
        self.assertEqual(lines, ["refused before dispatch"])
        self.assertEqual(calls, [])
        self.assertEqual(world.external_spend, {})


if __name__ == "__main__":
    unittest.main()
