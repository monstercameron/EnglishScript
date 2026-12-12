import unittest

from englishscript import compile_source, prove_source


SOURCE = '''EnglishScript 1.41.
To calculate rate for a base (number), giving (number):
  This verb may be rewritten.
  This verb works only when the base is at least 0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least 0.
  By the end, the answer is at most the base times 2.
  The answer is the base times 1.

Verify a revision called doubled rate for calculate rate:
  The answer is the base times 2.
Install doubled rate.
Calculate rate for 10 and let result be the result.
In every case, result is at most 20.
In every case, result is 10.
Let current be the active revision of calculate rate.
In every case, current is 2.
'''


class RevisionProofTests(unittest.TestCase):
    def test_calls_after_install_use_the_sealed_contract_not_the_initial_body(self):
        results, _, _ = prove_source(SOURCE)
        by_text = {result.line.text.strip(): result for result in results if result.line is not None}

        self.assertEqual(by_text['In every case, result is at most 20.'].status, "holds")
        self.assertEqual(by_text['In every case, result is 10.'].status, "fails")

    def test_active_revision_is_not_assumed_to_be_a_constant(self):
        results, _, _ = prove_source(SOURCE)
        active = next(result for result in results if result.line is not None
                      and result.line.text.strip() == "In every case, current is 2.")
        self.assertNotEqual(active.status, "holds")

    def test_installed_contract_preserving_revision_runs_with_its_new_body(self):
        runtime_source = SOURCE.replace('In every case, result is 10.\n', '').replace(
            'In every case, current is 2.\n', '')
        program = compile_source(runtime_source)
        world = program.run(out=lambda _text: None)

        self.assertEqual(world.globals.vars["result"], 20)
        self.assertEqual(world.revisions["calculate rate"].active_rev, 2)


if __name__ == "__main__":
    unittest.main()
