from __future__ import annotations

import unittest

from englishscript import compile_source
from englishscript.compiler import prove_source


SOURCE = '''To increase a count (number), giving (number):
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  On success, the answer is the count + 1.
  The answer is the count + 1.
The purpose of increase is "Count the next arrival.".
'''


class IntentLinksTests(unittest.TestCase):
    def test_purpose_links_to_the_target_verbs_checked_success_contract(self):
        program = compile_source(SOURCE)
        intent = program.intents["increase"]
        proc = program.compiler.procs["increase"]

        self.assertEqual(intent.purpose, "Count the next arrival.")
        self.assertEqual(len(intent.success_conditions), 1)
        linked = intent.success_conditions[0]
        self.assertEqual(linked.target, "increase")
        self.assertIs(linked.condition, proc.post_clauses[0][0])
        self.assertIs(linked.line, proc.post_clauses[0][1])

        results, _, _ = prove_source(SOURCE)
        linked_results = [result for result in results if result.line is not None
                          and result.line.number == linked.line.number
                          and result.line.text.strip() == linked.line.text.strip()]
        self.assertTrue(linked_results)
        self.assertTrue(all(result.status == "holds" for result in linked_results))

    def test_compiled_link_records_the_contract_without_a_proof_claim(self):
        intent = compile_source(SOURCE).intents["increase"]
        self.assertEqual(len(intent.success_conditions), 1)
        self.assertFalse(hasattr(intent.success_conditions[0], "status"))
        self.assertFalse(hasattr(intent.success_conditions[0], "proved"))

    def test_purpose_without_success_contract_has_no_success_links(self):
        source = '''To greet:
  Say "Hello".
The purpose of greet is "Welcome the visitor.".
'''
        program = compile_source(source)
        self.assertEqual(program.intents["greet"].success_conditions, ())


if __name__ == "__main__":
    unittest.main()
