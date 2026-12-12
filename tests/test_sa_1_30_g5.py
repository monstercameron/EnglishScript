import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript.eval_challenge import (
    _callable_procs,
    _execute_challenge_sequence,
    challenge_program,
)


class TestSA130G5Challenge(unittest.TestCase):
    SOURCE = (
        "EnglishScript 1.30.\n"
        "A box has a size (number).\n"
        "A box's size is always at least 0.\n"
        "There is a box called B1 whose size is 0.\n"
        "To resize a b (box) to a n (number):\n"
        "  Set b's size to n.\n"
    )

    def test_stage_two_seed_replays_the_same_verified_minimal_attack(self):
        first = challenge_program(self.SOURCE, runs=10, max_depth=3, seed=1)
        replay = challenge_program(self.SOURCE, runs=10, max_depth=3, seed=1)
        self.assertEqual(first, replay)
        self.assertEqual(first.immune_goals, [])
        self.assertEqual(first.survived_goals, [])
        self.assertEqual(len(first.exploits), 1)
        exploit = first.exploits[0]
        self.assertEqual(exploit["stage"], 2)
        self.assertEqual(exploit["seed"], 1)
        self.assertEqual(exploit["steps"], ["Resize box #1 to -1."])
        self.assertTrue(exploit["verified"])

    def test_reported_attack_executes_and_world_state_rolls_back(self):
        program = compile_source(self.SOURCE)
        world = program.run(out=lambda _: None, testing=True, seed=1)
        compiler = program.compiler
        proc = next(p for p in _callable_procs(compiler, None) if p.verb == "resize")
        sequence = [
            (
                proc,
                [
                    ("existing", "box", 0),
                    ("value", Fraction(-1)),
                ],
            )
        ]
        box = world.things["box"][0]
        self.assertEqual(box.fields["size"], 0)
        first = _execute_challenge_sequence(compiler, world, sequence)
        self.assertFalse(first[0])
        self.assertIn("always at least 0", first[2])
        self.assertEqual(box.fields["size"], 0)
        replay = _execute_challenge_sequence(compiler, world, sequence)
        self.assertEqual(first, replay)
        self.assertEqual(box.fields["size"], 0)

    def test_proved_immune_is_distinct_from_empirical_survival(self):
        source = self.SOURCE.split("To resize", 1)[0]
        report = challenge_program(source, runs=0, max_depth=1, seed=4)
        self.assertEqual(len(report.immune_goals), 1)
        self.assertEqual(report.immune_goals[0]["status"], "proved_immune")
        self.assertEqual(report.exploits, [])
        self.assertEqual(report.survived_goals, [])

        empirical = challenge_program(self.SOURCE, runs=0, max_depth=1, seed=4)
        self.assertEqual(empirical.immune_goals, [])
        self.assertGreaterEqual(len(empirical.survived_goals), 1)
        self.assertTrue(all(goal["status"] == "survived" for goal in empirical.survived_goals))
        self.assertTrue(all("not universally proved" in goal["label"] for goal in empirical.survived_goals))
        self.assertTrue(all(goal["seed"] == 4 for goal in empirical.survived_goals))

    def test_red_team_reports_only_executed_attacks(self):
        harmless = challenge_program(
            self.SOURCE,
            runs=0,
            seed=2,
            red_team_model=lambda *args: '[[{"verb":"resize","args":{"b":"B1","n":1}}]]',
        )
        self.assertEqual(harmless.exploits, [])
        self.assertGreaterEqual(len(harmless.survived_goals), 1)
        self.assertTrue(all(goal["status"] == "survived" for goal in harmless.survived_goals))

        harmful = challenge_program(
            self.SOURCE,
            runs=0,
            seed=2,
            red_team_model=lambda *args: '[[{"verb":"resize","args":{"b":"B1","n":-1}}]]',
        )
        self.assertEqual(len(harmful.exploits), 1)
        self.assertEqual(harmful.exploits[0]["stage"], 3)
        self.assertTrue(harmful.exploits[0]["verified"])
        self.assertEqual(harmful.survived_goals, [])

    def test_challenge_never_writes_files_during_setup_or_fuzzing(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "must-not-exist.txt"
            source = (
                "EnglishScript 1.30.\n"
                "A box has a size (number).\n"
                "A box's size is always at least 0.\n"
                "There is a box called B1 whose size is 0.\n"
                f'Write "setup" to the file "{target.as_posix()}".\n'
                "To resize a b (box) to a n (number):\n"
                "  Write \"verb\" to the file \"" + target.as_posix() + "\".\n"
                "  Set b's size to n.\n"
            )
            challenge_program(source, runs=20, max_depth=4, seed=1)
            self.assertFalse(target.exists())

    def test_setup_failure_is_not_reported_as_a_verified_exploit(self):
        source = (
            "EnglishScript 1.30.\n"
            "A box has a size (number).\n"
            "A box's size is always at least 0.\n"
            'Ask the model "Question" and let got (text) be the reply.\n'
        )
        with self.assertRaises(EnglishError) as ctx:
            challenge_program(source, runs=1, max_depth=1, seed=1)
        self.assertIn("setup", ctx.exception.message.lower())

    def test_run_and_depth_limits_are_validated(self):
        with self.assertRaises(EnglishError):
            challenge_program(self.SOURCE, runs=-1, max_depth=1)
        with self.assertRaises(EnglishError):
            challenge_program(self.SOURCE, runs=1, max_depth=0)
        with self.assertRaises(EnglishError):
            challenge_program(self.SOURCE, runs=1.5, max_depth=1)


if __name__ == "__main__":
    unittest.main()
