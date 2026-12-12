import unittest

from englishscript import EnglishError, compile_source


BASE = ("A reading has a subtotal (number), a tax (number), and a total (number).\n"
        "There is a reading called Meter whose subtotal is 0 and whose tax is 5 and whose total is 0.\n")
KEEP = ("Keep Meter's total as Meter's subtotal + Meter's tax, flowing in both directions, "
        "adjusting subtotal and preserving tax.\n")


def run(source):
    output = []
    compile_source(source).run(output.append)
    return output


class TwoInputLensTests(unittest.TestCase):
    def test_adjusts_named_input_and_holds_other_input_fixed(self):
        self.assertEqual(run(BASE + KEEP +
                             "Set Meter's total to 50.25.\n"
                             "Say Meter's subtotal.\nSay Meter's tax.\nSay Meter's total.\n"
                             "Set Meter's subtotal to 60.25.\nSay Meter's total.\n"),
                         ['45.25', '5', '50.25', '65.25'])

    def test_rule_failure_does_not_mutate_either_input_or_target(self):
        base = ("A reading has a subtotal (number), a tax (number), and a total (number).\n"
                "A reading's subtotal is never more than 10.\n"
                "There is a reading called Meter whose subtotal is 0 and whose tax is 5 and whose total is 0.\n")
        self.assertEqual(run(base + KEEP +
                             "Try:\n  Set Meter's total to 50.\nIf that fails:\n"
                             "  Say Meter's subtotal.\n  Say Meter's tax.\n  Say Meter's total.\n"),
                         ['0', '5', '5'])

    def test_two_inputs_need_explicit_matching_preservation(self):
        for suffix in (", flowing in both directions.",
                       ", flowing in both directions, adjusting subtotal and preserving total."):
            with self.subTest(suffix=suffix), self.assertRaises(EnglishError):
                compile_source(BASE + "Keep Meter's total as Meter's subtotal + Meter's tax" + suffix + "\n")


if __name__ == '__main__':
    unittest.main()
