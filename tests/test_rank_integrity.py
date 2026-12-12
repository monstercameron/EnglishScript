import unittest

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError
from englishscript._comparison import MAX_RANK_ITEMS


def rank_source(items):
    values = ", ".join(f'"{item}"' for item in items)
    return (
        "EnglishScript 1.36.\n"
        f"Let candidates be a list of {values}.\n"
        'Rank candidates by "fit" and let ordered be the result.\n'
    )


def global_value(world, program, name):
    binding = next(binding for binding in program.compiler.globals.names.values() if binding.name == name)
    return world.globals.get(binding.slot)


class RankIntegrityTests(unittest.TestCase):
    def test_equal_valued_duplicates_remain_as_separate_input_positions(self):
        items = ["same", "other", "same", "same"]
        program = compile_source(rank_source(items))
        world = program.run(
            out=lambda _line: None,
            judges=lambda requests: [{"0": 0.5, "1": 0.5} for _ in requests],
        )
        self.assertEqual(global_value(world, program, "ordered"), tuple(items))

    def test_maximum_rank_size_is_accepted_at_the_limit(self):
        items = [f"Candidate {index}" for index in range(MAX_RANK_ITEMS)]
        requests = []

        def judges(batch):
            requests.extend(batch)
            return [{"0": 0.5, "1": 0.5} for _ in batch]

        program = compile_source(rank_source(items))
        world = program.run(out=lambda _line: None, judges=judges)
        self.assertEqual(global_value(world, program, "ordered"), tuple(items))
        self.assertEqual(len(requests), MAX_RANK_ITEMS)

    def test_over_limit_rank_is_rejected_before_any_judge_call(self):
        items = [f"Candidate {index}" for index in range(MAX_RANK_ITEMS + 1)]
        calls = []
        program = compile_source(rank_source(items))
        with self.assertRaises(EnglishError) as caught:
            program.run(
                out=lambda _line: None,
                judges=lambda batch: calls.append(batch) or [],
            )
        self.assertIn("no items were sent to a judge", caught.exception.message)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
