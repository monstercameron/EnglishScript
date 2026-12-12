import unittest

from englishscript.compiler import compile_source, prove_source
from englishscript.lexer import EnglishError


class ComparisonProofTests(unittest.TestCase):
    def test_result_is_one_of_its_inputs_when_a_winner_exists(self):
        source = '''EnglishScript 1.36.
Compare "A" and "B" by "fit" and let winner be the result.
If winner is not nothing:
  In every case, winner is one of "A" or "B".
'''
        program = compile_source(source)
        self.assertEqual(program.compiler.globals.find("winner").type, "text?")

    def test_result_always_is_an_input_or_the_documented_abstention(self):
        source = '''EnglishScript 1.36.
Compare "A" and "B" by "fit" and let winner be the result.
In every case, winner is nothing or winner is one of "A" or "B".
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds"])

    def test_unconditional_membership_is_rejected_because_compare_can_abstain(self):
        source = '''EnglishScript 1.36.
Compare "A" and "B" by "fit" and let winner be the result.
In every case, winner is one of "A" or "B".
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["fails"])
        self.assertIn("winner is nothing", results[0].message)
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_membership_does_not_admit_a_third_value(self):
        source = '''EnglishScript 1.36.
Compare "A" and "B" by "fit" and let winner be the result.
In every case, winner is "C".
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["fails"])
        self.assertIn('winner is A', results[0].message)


if __name__ == "__main__":
    unittest.main()
