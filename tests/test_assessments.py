import asyncio
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript._allowance import ExecutionProfile
from englishscript.libraries import page
from englishscript.models import Transcript
from englishscript.prover import SOpaque


ASSESSMENT = '''An assessment of any value type is a record with:
  a value (value type).
  a likelihood (percent, if any).
  a fingerprint (text).
  an assessment time (text).
  a judge provider (text).
  a superseded mark (yes or no).
'''

PROGRAM = ASSESSMENT + '''
A transaction has an evidence statement (text) and a suspicion (assessment of percent, if any).
A transaction is suspicious according to a judge when:
  "It requests a secret."
  "It creates time pressure."
There is a transaction called T whose evidence statement is "Send your password now.".
'''


def reconsider(subject="T", evidence=None, field="suspicion"):
    evidence = evidence or f"{subject}'s evidence statement"
    return (f"Reconsider whether {subject} is suspicious about {evidence} and set "
            f"{subject}'s {field} to the assessment.\n")


class AssessmentTests(unittest.TestCase):
    def test_reconsider_stores_typed_provenance_and_bypasses_the_judge_cache(self):
        calls = []

        def judge(question, state, choices, meanings):
            calls.append((question, state, choices, meanings))
            return .82 if len(calls) == 1 else .31

        world = compile_source(PROGRAM + reconsider() + reconsider()).run(judge=judge)
        first = world.globals.vars["\0assessments"]["history"][(world.named["t"].serial, "suspicion")][0]
        current = world.named["t"].fields["suspicion"]
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][1], "Send your password now.")
        self.assertIsNone(calls[0][2])
        self.assertEqual(first.field("superseded mark"), True)
        self.assertEqual(current.field("value"), Fraction(31, 100))
        self.assertEqual(current.field("likelihood"), None)
        self.assertEqual(current.field("fingerprint"), first.field("fingerprint"))
        self.assertEqual(current.field("judge provider"), "judge")
        self.assertEqual(current.field("superseded mark"), False)
        self.assertEqual(current.kind, "assessment of percent")
        self.assertEqual(world.globals.vars["\0assessments"]["epoch"], 2)
        self.assertEqual(sum(key[0] == "reconsider" for key in world.answers), 2)

    def test_evidence_change_produces_a_new_hash_and_the_new_assessment_is_current(self):
        calls = []

        def judge(_question, state, _choices, _meanings):
            calls.append(state)
            return .6

        source = PROGRAM + reconsider() + 'Set T\'s evidence statement to "The invoice is overdue.".\n' + reconsider()
        program = compile_source(source)
        world = program.run(judge=judge)
        older = world.globals.vars["\0assessments"]["history"][(world.named["t"].serial, "suspicion")][0]
        current = world.named["t"].fields["suspicion"]
        self.assertNotEqual(older.field("fingerprint"), current.field("fingerprint"))
        self.assertEqual(calls, ["Send your password now.", "The invoice is overdue."])

    def test_transcript_records_and_replays_each_reconsideration(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "assessments.jsonl"
            calls = []

            def judge(*args):
                calls.append(args)
                return .4 if len(calls) == 1 else .9

            source = PROGRAM + reconsider() + reconsider()
            recorded = compile_source(source).run(judge=Transcript(path, (None, judge)).judge)
            records = path.read_text(encoding="utf-8").splitlines()
            replayed = compile_source(source).run(judge=Transcript(path).judge)

        self.assertEqual(len(calls), 2)
        self.assertEqual(len(records), 2)
        self.assertEqual(recorded.named["t"].fields["suspicion"].field("value"), Fraction(9, 10))
        self.assertEqual(replayed.named["t"].fields["suspicion"].field("value"), Fraction(9, 10))

    def test_assessment_field_cannot_be_written_manually(self):
        source = PROGRAM + 'Set T\'s suspicion to nothing.\n'
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("Reconsider", caught.exception.message)

    def test_reconsider_cannot_write_a_different_subject(self):
        source = PROGRAM + 'There is a transaction called U whose evidence statement is "Other".\n' + \
            "Reconsider whether T is suspicious about T's evidence statement and set U's suspicion to the assessment.\n"
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("same one", caught.exception.message)

    def test_failed_try_does_not_supersede_the_previous_assessment_or_commit_an_epoch(self):
        source = PROGRAM + reconsider() + '''Try:
  Reconsider whether T is suspicious about T's evidence statement and set T's suspicion to the assessment.
  Fail because "rollback".
If that fails because of a failure:
  Say "rolled back".
'''
        lines = []
        world = compile_source(source).run(out=lines.append, judge=lambda *_: .8)
        assessment = world.named["t"].fields["suspicion"]
        state = world.globals.vars["\0assessments"]
        self.assertEqual(lines, ["rolled back"])
        self.assertEqual(assessment.field("value"), Fraction(4, 5))
        self.assertEqual(assessment.field("superseded mark"), False)
        self.assertEqual(state["epoch"], 1)
        self.assertEqual(state["history"], {})

    def test_reconsider_requires_text_evidence_and_a_typed_assessment_field(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(PROGRAM + reconsider(field="evidence statement"))
        self.assertIn("assessment of", caught.exception.message)

    def test_reconsideration_is_opaque_to_system_three(self):
        program = compile_source(PROGRAM + reconsider())
        self.assertIsInstance(program.steps[-1].sym, SOpaque)

    def test_reconsideration_does_not_count_as_a_return_value(self):
        samples = (
            PROGRAM + '''To review, giving (percent):
  Reconsider whether T is suspicious about T's evidence statement and set T's suspicion to the assessment.
Review.
''',
            PROGRAM + '''To review, giving (percent):
  If T has a suspicion:
    The answer is 10%.
  Otherwise:
    Reconsider whether T is suspicious about T's evidence statement and set T's suspicion to the assessment.
Review.
''',
        )
        for source in samples:
            with self.subTest(source=source):
                with self.assertRaises(EnglishError) as caught:
                    compile_source(source)
                self.assertIn("reaches an answer", caught.exception.message)

    def test_sixth_reconsideration_in_a_minute_is_refused(self):
        source = PROGRAM + reconsider() * 6
        calls = []
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(judge=lambda *args: calls.append(args) or .5)
        self.assertIn("five times", caught.exception.message)
        self.assertEqual(len(calls), 5)

    def test_allowance_reserves_before_calling_the_judge(self):
        source = PROGRAM + '''An allowance called Monthly AI has a limit of $0.05.
Try:
  Within an allowance of $0.01 from Monthly AI:
    Reconsider whether T is suspicious about T's evidence statement and set T's suspicion to the assessment.
If that fails because of an exhausted allowance:
  Say "refused before dispatch".
'''
        calls = []
        judge = lambda *args: calls.append(args) or .5
        judge.f4_profile = ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))
        lines = []
        world = compile_source(source).run(out=lines.append, judge=judge)
        self.assertEqual(lines, ["refused before dispatch"])
        self.assertEqual(calls, [])
        self.assertEqual(world.external_spend, {})

    def test_debounced_reconsideration_assesses_only_the_final_evidence(self):
        source = PROGRAM + '''Use the page library.
There is a field called Query whose hint is "Evidence".
Whenever Query is changed, after 100 milliseconds of stillness, stopping any earlier run:
  Reconsider whether T is suspicious about Query's wording and set T's suspicion to the assessment.
'''
        calls = []

        def judge(_question, state, _choices, _meanings):
            calls.append(state)
            return .73

        async def scenario():
            world = await compile_source(source).run_async(judge=judge, out=lambda *_: None)
            search = world.named["query"]
            page.type_in(world, search, "first")
            await asyncio.sleep(.005)
            page.type_in(world, search, "final")
            await asyncio.sleep(.25)
            return world

        world = asyncio.run(scenario())
        self.assertEqual(calls, ["final"])
        assessment = world.named["t"].fields["suspicion"]
        self.assertEqual(assessment.field("value"), Fraction(73, 100))

    def test_cancelled_suspended_reconsideration_does_not_commit_or_supersede(self):
        source = PROGRAM + reconsider() + '''Use the page library.
There is a field called Query whose hint is "Evidence".
Whenever Query is changed, after 100 milliseconds of stillness, stopping any earlier run:
  Reconsider whether T is suspicious about Query's wording and set T's suspicion to the assessment.
'''
        calls = []
        release = asyncio.Event()

        async def judge(_question, state, _choices, _meanings):
            calls.append(state)
            if state == "middle":
                await release.wait()
                return .9
            return .5 if len(calls) == 1 else .75

        async def scenario():
            world = await compile_source(source).run_async(judge=judge, out=lambda *_: None)
            query = world.named["query"]
            page.type_in(world, query, "middle")
            await asyncio.sleep(.13)
            self.assertIn("middle", calls)
            page.type_in(world, query, "final")
            release.set()
            await asyncio.sleep(.25)
            return world

        world = asyncio.run(scenario())
        state = world.globals.vars["\0assessments"]
        history = state["history"][(world.named["t"].serial, "suspicion")]
        current = world.named["t"].fields["suspicion"]
        self.assertEqual(calls, ["Send your password now.", "middle", "final"])
        self.assertEqual(state["epoch"], 2)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0].field("value"), Fraction(1, 2))
        self.assertEqual(current.field("value"), Fraction(3, 4))


if __name__ == "__main__":
    unittest.main()
