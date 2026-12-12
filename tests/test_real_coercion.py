import unittest

from englishscript import EnglishError, compile_source
from englishscript._real import RealValue


class RealCoercionTests(unittest.TestCase):
    def test_set_and_add_store_promoted_real_values(self):
        source = '''EnglishScript 1.24.
Let balance (real) be 0.
Set balance to 1.
Add 1 to balance.
Say balance rounded to 1 decimal places.
'''
        output = []
        world = compile_source(source).run(output.append)
        self.assertEqual(output, ["2"])
        self.assertIsInstance(world.globals.vars["balance"], RealValue)

    def test_exact_procedure_arguments_and_returns_are_promoted(self):
        source = '''EnglishScript 1.24.
To return a value (real), giving (real):
  The answer is value.
To echo a value (real), giving (real):
  The answer is value.
To estimate, giving (real):
  The answer is 3.
Return 1 and let returned be the result.
Echo 2 and let echoed be the result.
Estimate and let estimated be the result.
Say "{returned rounded to 1 decimal places}; {echoed rounded to 1 decimal places}; {estimated rounded to 1 decimal places}".
'''
        output = []
        world = compile_source(source).run(output.append)
        self.assertEqual(output, ["1; 2; 3"])
        self.assertIsInstance(world.globals.vars["returned"], RealValue)
        self.assertIsInstance(world.globals.vars["echoed"], RealValue)
        self.assertIsInstance(world.globals.vars["estimated"], RealValue)

    def test_exact_list_items_are_promoted_on_creation_and_mutation(self):
        source = '''EnglishScript 1.24.
Let samples (list of reals) be a list of 0.1 and 0.2.
Add 0.3 to samples.
Set item 1 of samples to 0.4.
'''
        world = compile_source(source).run(lambda _: None)
        samples = world.globals.vars["samples"]
        self.assertEqual(tuple(float(value) for value in samples), (0.4, 0.2, 0.3))
        self.assertTrue(all(isinstance(value, RealValue) for value in samples))

    def test_has_same_values_as_refuses_real_values_at_compile_time(self):
        source = '''EnglishScript 1.24.
Let left (real) be 1.
Let right (real) be 1.
If left has the same values as right:
  Say "same".
'''
        with self.assertRaisesRegex(EnglishError, "Approximate real values.*compare"):
            compile_source(source)

    def test_has_same_values_refuses_real_fields_at_compile_time(self):
        source = '''EnglishScript 1.24.
A reading has an amount (real).
There is a reading called first whose amount is 1.
There is a reading called second whose amount is 1.
If first has the same values as second:
  Say "same".
'''
        with self.assertRaisesRegex(EnglishError, "Approximate real values.*compare"):
            compile_source(source)


if __name__ == "__main__":
    unittest.main()
