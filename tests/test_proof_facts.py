import unittest
from dataclasses import replace

from englishscript import compile_source
from englishscript._proof_facts import canonical_predicate, export_verified_facts
from englishscript.prover import SAssign, SConst, SIf, SPromise


class VerifiedProofFactTests(unittest.TestCase):
    def test_exports_a_source_bound_fact_at_its_exact_top_level_step(self):
        source = '''Let count be 3.
In every case, count is more than 0.
If count is more than 0:
  Say "positive".
Otherwise:
  Say "not positive".
'''
        program = compile_source(source, name="fact.english")
        facts = export_verified_facts(program)

        self.assertEqual(len(facts), 1)
        fact = facts[0]
        self.assertTrue(fact.source.endswith("fact.english"))
        self.assertEqual((fact.scope, fact.step_index, fact.line), ("main", 1, 2))
        self.assertEqual(fact.status, "holds")
        self.assertEqual(fact.assumptions, ())
        self.assertEqual(fact.subjects, ("count",))
        self.assertEqual(fact.predicate, {
            "cmp": "gt",
            "left": {"var": {"slot": "count", "type": "number"}},
            "right": {"const": {"type": "number", "numerator": 0, "denominator": 1}},
        })
        self.assertIs(fact.promise, program.steps[1].sym)
        self.assertIs(fact.condition, fact.promise.cond)
        branch = program.steps[2].sym
        self.assertIsInstance(branch, SIf)
        self.assertEqual(canonical_predicate(branch.branches[0][0]), fact.predicate)
        with self.assertRaises(TypeError):
            fact.predicate["cmp"] = "lt"
        self.assertEqual(fact.to_dict()["predicate"]["cmp"], "gt")

    def test_rechecks_current_steps_and_drops_a_fact_after_a_mutation(self):
        program = compile_source(
            "Let count be 3.\n"
            "In every case, count is more than 0.\n",
            name="mutable-fact.english",
        )
        self.assertEqual(len(export_verified_facts(program)), 1)

        assignment = program.steps[0].sym
        self.assertIsInstance(assignment, SAssign)
        program.steps[0].sym = replace(assignment, expr=SConst(-1, "number"))

        self.assertEqual(export_verified_facts(program), ())

    def test_unknown_or_unmatched_promise_never_exports_a_fact(self):
        program = compile_source(
            "Let count be 3.\n"
            "In every case, count is more than 0.\n",
            name="unknown-fact.english",
        )
        original = program.steps[1].sym
        self.assertIsInstance(original, SPromise)
        program.steps[1].sym = replace(original, cond=SConst(True, "yes or no"))

        self.assertEqual(export_verified_facts(program), ())

    def test_nested_promises_are_not_exported_as_top_level_facts(self):
        source = '''Let count be 3.
If count is less than 0:
  In every case, count is more than 0.
'''
        program = compile_source(source, name="unreachable-fact.english")
        self.assertEqual(export_verified_facts(program), ())


if __name__ == "__main__":
    unittest.main()
