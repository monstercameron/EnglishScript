import re
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from englishscript import compile_source, models, prove_source
from englishscript._allowance import ExecutionProfile, MeteredReply


SOURCE = (Path(__file__).resolve().parent.parent / "examples" / "civilization.english").read_text(encoding="utf-8")


class Counsellor:
    """Answers every plea with the same amount and keeps what it was shown."""

    def __init__(self, answer="6", tokens=10):
        self.answer = answer
        self.tokens = tokens
        self.f4_profile = ExecutionProfile(500, 500, Fraction(10), Fraction(10))
        self.states = []

    def __call__(self, question, state, shape, complaint=None):
        self.states.append(state)
        return MeteredReply(self.answer, self.tokens, self.tokens)


def run(source=SOURCE, model=None):
    output = []
    world = compile_source(source).run(out=output.append, model=model)
    return output, world


def everyone(world):
    return {thing.name: {**thing.fields, "home": thing.fields["home"].name} for thing in world.things["person"]}


class CivilizationGenerationsTests(unittest.TestCase):
    def test_conservation_and_the_constitution_are_proved_for_every_run(self):
        results, proved_rules, _ = prove_source(SOURCE)
        self.assertEqual({result.status for result in results}, {"holds"})
        self.assertFalse(any(result.assumptions for result in results))
        self.assertEqual(len(proved_rules), 7)

    def test_a_verb_that_makes_food_is_refused(self):
        broken = SOURCE.replace("    Add crop to the settlement's granary.", "    Add crop + 1 to the settlement's granary.")
        self.assertNotEqual(broken, SOURCE)
        results, _, _ = prove_source(broken)
        self.assertIn("fails", {result.status for result in results})

    def test_fifty_generations_repeat_exactly_and_keep_every_grain(self):
        output, world = run()
        self.assertEqual(run()[0], output)
        self.assertIn("Food at the start and now: 1,734.", output)
        food = sum(thing.fields[name] for thing in world.things["settlement"] for name in ("soil", "granary", "eaten"))
        self.assertEqual(food + sum(fields["pantry"] for fields in everyone(world).values()), 1734)
        self.assertTrue(any("votes to release 6 a season" in line for line in output))

    def test_the_order_people_were_described_in_changes_nothing(self):
        lines = SOURCE.splitlines()
        people = [line for line in lines if line.startswith("There is a person called")]
        first = lines.index(people[0])
        lines[first:first + len(people)] = reversed(people)
        self.assertEqual(everyone(run("\n".join(lines) + "\n")[1]), everyone(run()[1]))

    def test_a_person_is_asked_only_in_a_crisis_and_shown_only_what_they_know(self):
        counsellor = Counsellor()
        run(model=counsellor)
        self.assertGreater(len(counsellor.states), 0)
        self.assertLess(len(counsellor.states), 100)
        for state in counsellor.states:
            self.assertEqual(set(re.findall(r"^\s*([a-z ]+):", state, re.MULTILINE)),
                             {"pantry", "heard stock", "missed meals"})
            for hidden in ("Ada", "Bo", "Cy", "Dee", "Eli", "soil", "news", "wish"):
                self.assertNotIn(hidden, state)

    def test_spending_stops_at_the_limit_and_life_goes_on(self):
        costly = Counsellor(tokens=500)
        output, world = run(SOURCE.replace("has a limit of $1.", "has a limit of $0.03."), model=costly)
        self.assertEqual(len(costly.states), 3)
        self.assertEqual(world.external_spend[("named-allowance", "counsel")], Fraction(3, 100))
        self.assertIn("Food at the start and now: 1,734.", output)

    def test_a_greedy_answer_cannot_break_the_limits(self):
        for answer in ("1,000,000", "-5", "all of it"):
            output, world = run(model=Counsellor(answer))
            self.assertIn("Food at the start and now: 1,734.", output)
            self.assertTrue(all(0 <= fields["wish"] <= 6 for fields in everyone(world).values()))

    def test_a_recorded_run_replays_without_the_model(self):
        with tempfile.TemporaryDirectory() as folder:
            tape = Path(folder) / "civilization.jsonl"
            counsellor = Counsellor("5")
            recorder = models.Transcript(tape, (counsellor, None), f4_profile=counsellor.f4_profile)
            first, world = run(model=recorder.model)
            asked = len(counsellor.states)
            replay = models.Transcript(tape, f4_profile=counsellor.f4_profile)
            second, replayed = run(model=replay.model)
        self.assertGreater(asked, 0)
        self.assertEqual(len(counsellor.states), asked)
        self.assertEqual(second, first)
        self.assertEqual(everyone(replayed), everyone(world))

    def test_a_what_if_from_generation_twelve_leaves_the_real_history_alone(self):
        fork = '''Repeat 12 times:
  Live one generation.
Suppose, giving (number) and let drought missed be the result:
  Set Ashford's growth to 0.
  Set Brook's growth to 0.
  Repeat 80 times:
    Settle everything.
  The answer is Ashford's missed total.
Suppose, giving (number) and let usual missed be the result:
  Repeat 80 times:
    Settle everything.
  The answer is Ashford's missed total.
Say "drought {drought missed}, usual {usual missed}".
'''
        head = SOURCE[:SOURCE.index("Repeat 50 times:")]
        output, world = run(head + fork)
        plain, untouched = run(head + "Repeat 12 times:\n  Live one generation.\n")
        drought, usual = map(int, re.match(r"drought (\d+), usual (\d+)$", output[-1]).groups())
        self.assertGreater(drought, usual)
        self.assertEqual(output[:-1], plain)
        self.assertEqual(everyone(world), everyone(untouched))


if __name__ == "__main__":
    unittest.main()
