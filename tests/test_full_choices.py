import unittest

from englishscript import compile_source, prove_source
from englishscript._full_choices import lower


class FullChoicesTests(unittest.TestCase):
    def test_typed_choice_reaches_the_native_prover(self):
        source = '''Use structured English.
A priority is one of normal or urgent.
Let the level (priority) be urgent.
Let delay be 0.
Depending on the level, covering every case:
  For normal:
    Set delay to 2.
  For urgent:
    Set delay to 1.
In every case, delay is at most 2.
'''
        for bound, expected in [(2, "holds"), (0, "fails")]:
            with self.subTest(bound=bound):
                results, _, _ = prove_source(source.replace("at most 2", f"at most {bound}"))
                self.assertEqual([r.status for r in results], [expected])

    def test_finite_enum(self):
        declarations = "A shade is one of red or blue."
        source = '''Let shade be red.
Depending on shade in full:
  For red:
    Say "warm".
  For blue:
    Say "cool".
'''
        compiled = compile_source(declarations + "\n" + lower(source, declarations + "\n" + source))
        said = []
        compiled.run(said.append)
        self.assertEqual(said, ["warm"])

    def test_product_and_grouped_arm(self):
        declarations = "A payment state is one of pending or settled.\nA delivery mode is one of pickup or shipment."
        source = '''Let payment state be pending.
Let delivery mode be pickup.
Depending on the payment state and the delivery mode, covering every case:
  For pending and pickup or shipment:
    Say "await payment".
  For settled and pickup:
    Say "prepare pickup".
  For settled and shipment:
    Say "dispatch".
'''
        lowered = lower(source, declarations + "\n" + source)
        self.assertEqual(lowered.count("  For "), 4)
        compile_source(declarations + "\n" + lowered)

    def test_numeric_domain(self):
        declarations = "A workflow step is a whole number between 1 and 4.\nA workflow has a step (workflow step).\nThere is a workflow called Process whose step is 1."
        source = '''Depending on Process's step in full:
  For 1:
    Say "one".
  For 2 or 3:
    Say "middle".
  For 4:
    Say "four".
'''
        lowered = lower(source, declarations + "\n" + source)
        self.assertEqual(lowered.count("For "), 4)
        compile_source(declarations + "\n" + lowered)

    def test_gap_and_overlap_rejected_before_compile(self):
        declarations = "A shade is one of red or blue."
        gap = '''Let shade be red.
Depending on shade in full:
  For red:
    Say "warm".
'''
        overlap = '''Let shade be red.
Depending on shade in full:
  For red or blue:
    Say "warm".
  For blue:
    Say "cool".
'''
        for source in (gap, overlap):
            with self.subTest(source=source):
                with self.assertRaises(ValueError):
                    compile_source(lower(source, declarations + "\n" + source))

    def test_subject_type_must_come_from_declaration(self):
        source = '''Let shade be red.
Depending on shade in full:
  For red:
    Say "warm".
  For blue:
    Say "cool".
'''
        with self.assertRaisesRegex(ValueError, "Cannot establish declared finite type"):
            lower(source, source)


if __name__ == "__main__":
    unittest.main()
