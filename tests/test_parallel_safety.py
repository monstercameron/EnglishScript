import unittest
from fractions import Fraction
from types import SimpleNamespace

from englishscript import compile_source
from englishscript._parallel_safety import assess_native_loop
from englishscript.compiler import Effects
from englishscript.prover import SConst, SListLit


def run_output(source):
    out = []
    compile_source(source).run(out=out.append, testing=True, simulated=True)
    return out


class TestParallelSafety(unittest.TestCase):
    def test_duplicate_thing_references_fall_back_to_sequential_rounds(self):
        source = (
            "A box has a count (number).\n"
            "There is a box called B whose count is 0.\n"
            "Let selection be a list of B and B.\n"
            "For each box in selection at the same time:\n"
            "  Add 1 to the box's count.\n"
            "  Wait for 1 millisecond.\n"
            "  Set the box's count to the box's count + 10.\n"
            'Say "{B\'s count}".\n'
        )
        self.assertEqual(run_output(source), ["22"])

    def test_native_candidate_is_limited_to_world_isolated_scalar_work(self):
        scalar_source = (
            "Let samples be a list of 2 and 3.\n"
            "For each n in samples at the same time:\n"
            "  Let doubled be n * 2.\n"
        )
        scalar = compile_source(scalar_source)
        self.assertTrue(scalar.compiler.parallel_safety_checks[-1][1].eligible)

        thing_source = (
            "A box has a count (number).\n"
            "There is a box called B whose count is 0.\n"
            "For each box at the same time:\n"
            "  Add 1 to the box's count.\n"
        )
        thing = compile_source(thing_source)
        self.assertFalse(thing.compiler.parallel_safety_checks[-1][1].eligible)
        self.assertIn("World", thing.compiler.parallel_safety_checks[-1][1].reason)

    def test_shared_mutation_and_output_are_not_native_candidates(self):
        source = (
            "Let samples be a list of 2 and 3.\n"
            "Let total be 0.\n"
            "For each n in samples at the same time:\n"
            "  Add n to total.\n"
            '  Say "{n}".\n'
        )
        program = compile_source(source)
        safety = program.compiler.parallel_safety_checks[-1][1]
        self.assertFalse(safety.eligible)
        self.assertTrue(safety.reason)

    def test_cooperative_waits_remain_supported_but_not_native_candidates(self):
        source = (
            "Let delays be a list of 2 and 1.\n"
            "For each delay at pos in delays at the same time:\n"
            "  Wait for the delay * 1 millisecond.\n"
            '  Say "{pos}:{delay}".\n'
            'Say "joined".\n'
        )
        program = compile_source(source)
        self.assertFalse(program.compiler.parallel_safety_checks[-1][1].eligible)
        self.assertEqual(run_output(source), ["2:1", "1:2", "joined"])

    def test_random_world_state_blocks_an_otherwise_isolated_callback(self):
        source = SimpleNamespace(
            type="list of number",
            sym=SListLit((SConst(Fraction(2), "number"),), "list of number"),
            global_deps=frozenset(),
            role_deps=frozenset(),
            call_deps=frozenset(),
            field_deps=frozenset(),
            source_deps=frozenset(),
        )
        body = []
        effects = Effects()
        self.assertTrue(assess_native_loop(source, "number", effects, body, {}).eligible)
        effects.changes.append((("library", "random"), "set", None))
        safety = assess_native_loop(source, "number", effects, body, {})
        self.assertFalse(safety.eligible)
        self.assertIn("World", safety.reason)


if __name__ == "__main__":
    unittest.main()
