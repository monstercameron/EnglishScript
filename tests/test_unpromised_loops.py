"""Loops without "Each time round": what their body needs is checked from any state a round could start in."""
import unittest

from englishscript import EnglishError, compile_source

SHARE = '''To share a total (number) with a crowd (number):
  This verb works only when the crowd is at least 1.
  Say the total / the crowd.
'''


class UnpromisedLoops(unittest.TestCase):
    def said(self, source):
        out = []
        compile_source(source).run(out.append)
        return out

    def refusal(self, source):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        return caught.exception.message

    def test_a_verb_with_a_condition_can_be_used_in_any_loop(self):
        self.assertEqual(self.said(SHARE + "Repeat 2 times:\n  Share 12 with 3.\n"), ["4", "4"])
        self.assertEqual(self.said(SHARE + "Let fuse be 2.\nWhile fuse is more than 0:\n  Subtract 1 from fuse.\n"
                                   "  Share 12 with 3.\n"), ["4", "4"])

    def test_a_check_inside_the_loop_is_relied_on(self):
        self.assertEqual(self.said(SHARE + "Let crowd be 2.\nRepeat 3 times:\n  If crowd is at least 1:\n"
                                   "    Share 12 with crowd.\n  Subtract 1 from crowd.\n"), ["6", "12"])

    def test_what_the_loop_changes_is_not_relied_on(self):
        message = self.refusal(SHARE + "Let crowd be 2.\nRepeat 3 times:\n  Share 12 with crowd.\n"
                               "  Subtract 1 from crowd.\n")
        self.assertIn('the loop on line 5 has no "Each time round" promise', message)

    def test_nothing_changed_by_the_loop_is_relied_on_after_it(self):
        message = self.refusal(SHARE + "Let crowd be 2.\nRepeat 3 times:\n  Share 12 with 2.\n"
                               "  Subtract 1 from crowd.\nShare 12 with crowd.\n")
        self.assertIn("the crowd is at least 1, and here that may not hold", message)

    def test_repeating_something_part_of_a_time_can_fail(self):
        for size in ("number", "cheer count"):
            source = (f"A cheer count is a whole number between 0 and 1000.\nTo cheer for a size ({size}):\n"
                      "  This verb never fails.\n  Repeat the size times:\n    Say \"Hurrah\".\nCheer for 2.\n")
            if size == "cheer count":
                self.assertEqual(self.said(source), ["Hurrah", "Hurrah"])
            else:
                self.assertIn("the repeat count may be less than 0", self.refusal(source))

    def test_a_loop_that_may_never_end_can_fail(self):
        message = self.refusal("To spin a size (number):\n  This verb never fails.\n  Let left be the size.\n"
                               "  While left is more than 0:\n    Subtract 1 from left.\nSpin 3.\n")
        self.assertIn("was not checked for failures", message)


if __name__ == "__main__":
    unittest.main()
