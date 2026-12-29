import time
import unittest

from englishscript import EnglishError, compile_source, prove_source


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
        said = []
        compile_source('''A shade is one of red or blue.
Let shade be red.
Depending on shade in full:
  For red:
    Say "warm".
  For blue:
    Say "cool".
''').run(said.append)
        self.assertEqual(said, ["warm"])

    def test_product_and_grouped_arm(self):
        said = []
        compile_source('''A payment state is one of pending or settled.
A delivery mode is one of pickup or shipment.
Let payment state be pending.
Let delivery mode be shipment.
Depending on the payment state and the delivery mode, covering every case:
  For pending and pickup or shipment:
    Say "await payment".
  For settled and pickup:
    Say "prepare pickup".
  For settled and shipment:
    Say "dispatch".
''').run(said.append)
        self.assertEqual(said, ["await payment"])

    def test_numeric_domain(self):
        said = []
        compile_source('''A workflow step is a whole number between 1 and 4.
A workflow has a step (workflow step).
There is a workflow called Process whose step is 3.
Depending on Process's step in full:
  For 1:
    Say "one".
  For 2 through 3:
    Say "middle".
  For 4:
    Say "four".
''').run(said.append)
        self.assertEqual(said, ["middle"])

    def test_gap_overlap_and_otherwise_are_refused(self):
        head = "A shade is one of red or blue.\nLet shade be red.\nDepending on shade in full:\n"
        warm, cool = '  For red:\n    Say "warm".\n', '  For blue:\n    Say "cool".\n'
        for rows, message in ((warm, "These choices are missing: blue"),
                              ('  For red or blue:\n    Say "warm".\n' + cool, "earlier case already takes"),
                              (warm + '  Otherwise:\n    Say "cool".\n', "there is no")):
            with self.subTest(rows=rows), self.assertRaisesRegex(EnglishError, message):
                compile_source(head + rows)

    def test_values_that_cannot_be_listed_are_refused(self):
        with self.assertRaisesRegex(EnglishError, "needs values that can all be listed"):
            compile_source('Let x be "a".\nDepending on x in full:\n  For "a":\n    Say "one".\n')
        with self.assertRaisesRegex(EnglishError, "These choices are missing: less than 1; more than 1"):
            compile_source('Let x be 1.\nDepending on x in full:\n  For 1:\n    Say "one".\n')

    def test_many_rows_compile_quickly(self):
        names = ["s" + "".join(chr(97 + int(digit)) for digit in f"{number:02d}") for number in range(30)]
        source = (f"A shade is one of {', '.join(names[:-1])} or {names[-1]}.\nLet x be {names[0]}.\n"
                  "Depending on x and x, covering every case:\n"
                  + "".join(f"  For {a} and {b}:\n    Say 1.\n" for a in names for b in names))
        started = time.process_time()
        compile_source(source)
        self.assertLess(time.process_time() - started, 30)

if __name__ == "__main__":
    unittest.main()
