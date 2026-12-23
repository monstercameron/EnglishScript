import unittest

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError


class KeepCyclesTests(unittest.TestCase):
    BOX = ("A box has a width (number) and a height (number).\n"
           "There is a box called B whose width is 1 and whose height is 1.\n")

    def test_direct_divergence_is_a_compile_error(self):
        with self.assertRaisesRegex(EnglishError, "would not settle.*each box's width") as error:
            compile_source(self.BOX + "Keep each box's width as its width + 1.\n")
        self.assertEqual(error.exception.stage, "compile")

    def test_mutual_cycle_reports_stable_field_chain(self):
        source = self.BOX + ("Keep each box's width as its height + 1.\n"
                             "Keep each box's height as its width + 1.\n")
        with self.assertRaisesRegex(EnglishError, "each box's height -> each box's width -> each box's height"):
            compile_source(source)

    def test_named_objects_are_distinct(self):
        source = self.BOX + ("There is a box called C whose width is 1 and whose height is 1.\n"
                             "Keep B's width as C's height + 1.\n"
                             "Keep C's height as B's width + 1.\n")
        with self.assertRaisesRegex(EnglishError, "b's width -> c's height -> b's width"):
            compile_source(source)

    def test_settling_cycle_is_allowed(self):
        source = self.BOX + ("Keep each box's width as its height + 1.\n"
                             "Keep each box's height as its width - 1.\n"
                             "Say B's width.\n")
        result = []
        compile_source(source).run(out=result.append)
        self.assertEqual(result, ["2"])

    def test_legacy_keeps_runtime_check(self):
        source = "EnglishScript 1.13.\n" + self.BOX + "Keep each box's width as its width + 1.\n"
        with self.assertRaises(EnglishError) as error:
            compile_source(source).run()
        self.assertEqual(error.exception.stage, "run")

    def test_unknown_cycle_remains_a_runtime_check(self):
        source = self.BOX + "Keep each box's width as its width * 2.\n"
        with self.assertRaises(EnglishError) as error:
            compile_source(source).run()
        self.assertEqual(error.exception.stage, "run")

    def test_a_kept_value_follows_a_change_made_once_everything_settled(self):
        output = []
        compile_source(self.BOX + """There is a box called Shadow whose width is 1 and whose height is 1.
Keep Shadow's width as B's width * 2.
Whenever everything has settled:
  Set B's width to B's height.
Set B's height to 5.
Say Shadow's width.
""").run(out=output.append)
        self.assertEqual(output, ["10"])


if __name__ == "__main__":
    unittest.main()
