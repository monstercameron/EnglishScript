import unittest

from englishscript import EnglishError, compile_source, prove_source


INVOICE = ("An invoice has a subtotal (money), a tax (money) and a total (money).\n"
           "Keep the invoice's total as the invoice's subtotal + the invoice's tax.\n"
           "Keep the invoice's tax as 7% of the invoice's subtotal.\n"
           "When the invoice's total is changed:\n"
           "  Adjust the invoice's subtotal, preserving the tax rate.\n")
LUNCH = "There is an invoice called Lunch whose subtotal is $100, whose tax is $7 and whose total is $107.\n"
WARMTH = ("Let the Celsius temperature be 20.\n"
          "Let the Fahrenheit temperature be 0.\n"
          "Keep the Fahrenheit temperature as the Celsius temperature * 1.8 + 32, flowing in both directions.\n")


def run(source):
    output = []
    compile_source(source).run(output.append)
    return output


def statuses(source, text):
    return [result.status for result in prove_source(source)[0]
            if result.line is not None and text in result.line.text and result.rule_text is None]


class TwoWayVariables(unittest.TestCase):
    def test_either_variable_can_be_changed(self):
        self.assertEqual(run(WARMTH + "Say the Fahrenheit temperature.\n"
                                      "Set the Fahrenheit temperature to 86.\nSay the Celsius temperature.\n"
                                      "Add 10 to the Celsius temperature.\nSay the Fahrenheit temperature.\n"),
                         ['68', '30', '104'])

    def test_a_verb_changes_both(self):
        self.assertEqual(run(WARMTH + "To warm by an amount (number):\n"
                                      "  Add the amount to the Fahrenheit temperature.\n"
                                      "Warm by 18.\nSay the Celsius temperature.\n"), ['30'])

    def test_a_chain_is_worked_back_to_its_start(self):
        source = WARMTH + ("Let the Rankine temperature be 0.\n"
                           "Keep the Rankine temperature as the Fahrenheit temperature + 459.67, flowing in both directions.\n"
                           "Set the Rankine temperature to 545.67.\n"
                           "Say the Celsius temperature.\nSay the Fahrenheit temperature.\n")
        self.assertEqual(run(source), ['30', '86'])

    def test_one_direction_follows_and_refuses_a_change(self):
        source = "Let the side be 2.\nLet the edge be 0.\nKeep the edge as the side * 4.\n"
        self.assertEqual(run(source + "Set the side to 5.\nSay the edge.\n"), ['20'])
        with self.assertRaisesRegex(EnglishError, 'kept in step'):
            compile_source(source + "Set the edge to 8.\n")

    def test_the_result_is_proved(self):
        source = WARMTH + "Set the Fahrenheit temperature to 86.\nIn every case, the Celsius temperature is 30.\n"
        self.assertEqual(statuses(source, 'In every case'), ['holds'])
        self.assertEqual(statuses(source, 'flowing'), ['holds'])
        wrong = source.replace('is 30.', 'is 31.')
        self.assertEqual(statuses(wrong, 'In every case'), ['fails'])

    def test_a_circle_is_refused(self):
        with self.assertRaisesRegex(EnglishError, 'circle'):
            compile_source(WARMTH + "Keep the Celsius temperature as the Fahrenheit temperature + 1, "
                                    "flowing in both directions.\n")

    def test_a_verb_written_above_is_refused(self):
        verb = "To cool:\n  Set the Celsius temperature to 0.\n"
        lines = WARMTH.splitlines(keepends=True)
        with self.assertRaisesRegex(EnglishError, 'Line 5 changes'):
            compile_source(''.join(lines[:2]) + "\n" + verb + lines[2])

    def test_other_changes_ask_for_set(self):
        source = WARMTH + ("To work, giving (number):\n  The answer is 5.\n"
                           "Work and set the Celsius temperature to the result.\n")
        with self.assertRaisesRegex(EnglishError, 'change it with "Set"'):
            compile_source(source)


class AdjustedInvoices(unittest.TestCase):
    def test_total_is_worked_back_through_the_tax(self):
        self.assertEqual(run(INVOICE + LUNCH + "Set Lunch's total to $214.\n"
                             "Say Lunch's subtotal.\nSay Lunch's tax.\nSay Lunch's total.\n"),
                         ['$200', '$14', '$214'])

    def test_a_verb_changes_any_invoice(self):
        source = INVOICE + LUNCH + ("To settle an invoice at an amount (money):\n"
                                    "  Set the invoice's total to the amount.\n"
                                    "Settle Lunch at $53.50.\nSay Lunch's subtotal.\n")
        self.assertEqual(run(source), ['$50'])

    def test_the_tax_itself_cannot_be_preserved(self):
        with self.assertRaisesRegex(EnglishError, 'preserving the tax rate'):
            compile_source(INVOICE.replace('the tax rate', 'the tax'))

    def test_what_is_held_must_be_said(self):
        source = ("An invoice has a subtotal (money), a tax (money) and a total (money).\n"
                  "Keep the invoice's total as the invoice's subtotal + the invoice's tax")
        with self.assertRaisesRegex(EnglishError, 'say which one changes'):
            compile_source(source + ", flowing in both directions.\n")
        with self.assertRaisesRegex(EnglishError, 'preserved'):
            compile_source(source + ", flowing in both directions, adjusting subtotal.\n")

    def test_the_result_is_proved(self):
        source = INVOICE + LUNCH + ("Set Lunch's total to $214.\n"
                                    "In every case, Lunch's subtotal is $200.\nIn every case, Lunch's tax is $14.\n")
        self.assertEqual(statuses(source, 'In every case'), ['holds', 'holds'])

    def test_a_new_thing_is_not_assumed_to_agree(self):
        source = INVOICE + LUNCH.replace('$107', '$0') + "In every case, Lunch's total is $0.\n"
        self.assertNotIn('holds', statuses(source, 'In every case'))
        self.assertEqual(run(INVOICE + LUNCH.replace('$107', '$0') + "Say Lunch's total.\n"), ['$107'])

    def test_rules_are_checked_once_everything_has_changed(self):
        rule = "An invoice's total is never less than its subtotal.\n"
        first, rest = INVOICE.split('\n', 1)
        source = first + '\n' + rule + rest + LUNCH
        self.assertEqual(run(source + "Set Lunch's total to $214.\nSay Lunch's subtotal.\n"), ['$200'])

    def test_a_refused_change_leaves_everything_as_it_was(self):
        rule = "An invoice's subtotal is never more than $150.\n"
        first, rest = INVOICE.split('\n', 1)
        source = first + '\n' + rule + rest + LUNCH
        self.assertEqual(run(source + "Try:\n  Set Lunch's total to $214.\nIf that fails:\n"
                             "  Say Lunch's subtotal.\n  Say Lunch's tax.\n  Say Lunch's total.\n"),
                         ['$100', '$7', '$107'])

    def test_a_reaction_runs_once_and_sees_the_new_values(self):
        first, rest = INVOICE.split('\n', 1)
        source = first + "\nAn invoice is large when its total is more than $200.\n" + rest + LUNCH + (
            "Whenever an invoice becomes large:\n  Say the invoice's subtotal.\n"
            "Set Lunch's total to $214.\n")
        self.assertEqual(run(source), ['$200'])

    def test_the_rules_come_before_the_two_way_sentence(self):
        source = ("An invoice has a subtotal (money), a tax (money) and a total (money).\n"
                  "Keep each invoice's total as its subtotal + its tax, flowing in both directions, "
                  "adjusting subtotal and preserving tax.\n"
                  "Keep each invoice's tax as 7% of its subtotal.\n")
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn('above', caught.exception.hint)

    def test_a_thing_that_may_be_the_kept_one_is_refused(self):
        source = ("A reading has a celsius (number) and a fahrenheit (number).\n"
                  "There is a reading called Meter whose celsius is 0 and whose fahrenheit is 32.\n"
                  "Keep Meter's fahrenheit as Meter's celsius * 1.8 + 32, flowing in both directions.\n"
                  "To heat a reading:\n  Set the reading's fahrenheit to 70.\n")
        with self.assertRaisesRegex(EnglishError, 'may be kept in both directions'):
            compile_source(source)


if __name__ == '__main__':
    unittest.main()
