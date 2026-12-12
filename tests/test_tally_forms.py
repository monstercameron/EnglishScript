import unittest

from englishscript import compile_source
from englishscript._tally_forms import lower
from englishscript.lexer import EnglishError


class TallyFormsTests(unittest.TestCase):
    def test_named_counts_have_zero_default_and_interpolate(self):
        source = '''A supply is one of pen, pencil, or eraser.
A desk has an inventory (tally of supplies).
There is a desk called Office.
Say "{the count of pens in Office's inventory}|{the count of pencils in Office's inventory}".
Set the count of pencils in Office's inventory to 2.
Add 3 to the count of pens in Office's inventory.
Say "{the count of pens in Office's inventory}|{the count of pencils in Office's inventory}".
Subtract 1 from the count of pencils in Office's inventory.
Say the count of pencils in Office's inventory.
'''
        output = []
        compile_source(lower(source)).run(output.append)
        self.assertEqual(output, ["0|0", "3|2", "1"])

    def test_conditions_literals_and_zero_removal(self):
        source = '''A supply is one of pen, pencil, or eraser.
A desk has an inventory (tally of supplies).
There is a desk called Office.
If the count of pencils in Office's inventory is 0:
  Say "zero {the count of pencils in Office's inventory}".
If the count of pencils in Office's inventory is less than 1:
  Say "less".
Let the old count be the count of pencils in Office's inventory.
Subtract 0 from the count of pencils in Office's inventory.
Say "{the old count}|tally of supplies|the count of pencils in Office's inventory".
'''
        lowered = lower(source)
        self.assertIn('Say "zero {the entry for pencil in Office\'s inventory or else 0}".', lowered)
        self.assertIn('tally of supplies|the count of pencils in Office\'s inventory', lowered)
        output = []
        compile_source(lowered).run(output.append)
        self.assertEqual(output, ["zero 0", "less", "0|tally of supplies|the count of pencils in Office's inventory"])

    def test_set_and_add_reject_fractional_or_negative_results(self):
        for operation in (
            "Set the count of pens in Office's inventory to 1.5.",
            "Add 0.5 to the count of pens in Office's inventory.",
            "Add -1 to the count of pens in Office's inventory.",
        ):
            source = f'''A supply is one of pen, pencil, or eraser.
A desk has an inventory (tally of supplies).
There is a desk called Office.
{operation}
'''
            with self.subTest(operation=operation):
                with self.assertRaisesRegex(EnglishError, "Tally values must be nonnegative whole numbers"):
                    compile_source(lower(source)).run(lambda _: None)

    def test_dynamic_items_and_underflow(self):
        source = '''A supply is one of pen, pencil, or eraser.
A desk has an inventory (tally of supplies).
There is a desk called Office.
To put a supply (supply) into a desk:
  Let the old count be the count of the supply in the desk's inventory.
  Add 1 to the count of the supply in the desk's inventory.
To discard a supply (supply) from a desk:
  Subtract 1 from the count of the supply in the desk's inventory.
Put pencil into Office.
Say the count of pencils in Office's inventory.
Discard pencil from Office.
Say the count of pencils in Office's inventory.
'''
        output = []
        compile_source(lower(source)).run(output.append)
        self.assertEqual(output, ["1", "0"])

        underflow = '''A supply is one of pen, pencil, or eraser.
A desk has an inventory (tally of supplies).
There is a desk called Office.
Subtract 1 from the count of pencils in Office's inventory.
'''
        with self.assertRaisesRegex(EnglishError, "Tally underflow"):
            compile_source(lower(underflow)).run(lambda _: None)


if __name__ == "__main__":
    unittest.main()
