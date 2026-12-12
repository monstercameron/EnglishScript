import unittest
from fractions import Fraction

from englishscript import compile_source
from englishscript.eval_challenge import (
    _callable_procs,
    _enumerate_two_worker_schedules,
    _execute_two_worker_schedule,
    challenge_program,
)


class ChallengeSchedulesTests(unittest.TestCase):
    SOURCE = (
        "EnglishScript 1.30.\n"
        "A box has a size (number).\n"
        "A box's size is always at least 0.\n"
        "There is a box called B1 whose size is 0.\n"
        "To resize a b (box) to a n (number):\n"
        "  Set b's size to n.\n"
    )

    def test_enumerator_visits_each_order_preserving_two_worker_schedule_once(self):
        schedules = list(_enumerate_two_worker_schedules(2, 2, 100))
        self.assertEqual(len(schedules), 6)
        self.assertEqual(len(set(schedules)), 6)
        self.assertTrue(all(s.count(0) == 2 and s.count(1) == 2 for s in schedules))
        self.assertEqual(list(_enumerate_two_worker_schedules(2, 2, 3)), schedules[:3])

    def test_failing_interleaving_is_deterministically_replayable(self):
        program = compile_source(self.SOURCE)
        world = program.run(out=lambda _: None, testing=True, seed=1)
        proc = next(p for p in _callable_procs(program.compiler, None) if p.verb == "resize")
        negative = (proc, [("existing", "box", 0), ("value", Fraction(-1))])
        safe = (proc, [("existing", "box", 0), ("value", Fraction(0))])
        workers = [[negative], [safe]]
        failing_schedule = (1, 0)
        first = _execute_two_worker_schedule(program.compiler, world, workers, failing_schedule)
        replay = _execute_two_worker_schedule(program.compiler, world, workers, failing_schedule)
        self.assertFalse(first[0])
        self.assertEqual(first, replay)
        self.assertEqual(world.things["box"][0].fields["size"], 0)

    def test_report_names_model_boundary_and_is_seed_deterministic(self):
        first = challenge_program(self.SOURCE, runs=1, max_depth=2, seed=7)
        second = challenge_program(self.SOURCE, runs=1, max_depth=2, seed=7)
        self.assertEqual(first, second)
        self.assertEqual(first.interleaving_schedules, 6)
        self.assertEqual(first.interleaving_worker_depth, 2)
        self.assertTrue(any(item.get("scope") == "interleaving model" for item in first.unsupported_actions))
        self.assertTrue(any(item.get("interleaving_replay") for item in first.exploits))

    def test_schedule_rejects_missing_or_reordered_worker_actions(self):
        program = compile_source(self.SOURCE)
        world = program.run(out=lambda _: None, testing=True, seed=1)
        proc = next(p for p in _callable_procs(program.compiler, None) if p.verb == "resize")
        action = (proc, [("existing", "box", 0), ("value", Fraction(0))])
        with self.assertRaises(ValueError):
            _execute_two_worker_schedule(program.compiler, world, [[action], [action]], (0,))
        with self.assertRaises(ValueError):
            _execute_two_worker_schedule(program.compiler, world, [[action], [action]], (0, 0, 1))


if __name__ == "__main__":
    unittest.main()
