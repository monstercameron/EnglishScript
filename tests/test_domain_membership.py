import unittest

from englishscript import EnglishError, compile_source, prove_source


HEADER = "EnglishScript 1.41.\n"
ACCOUNT = HEADER + ("A customer has a balance (money).\n"
                    "A customer's balance belongs to [$0, ∞).\n"
                    "There is a customer called Ann whose balance is $5.\n")
WARMTH = HEADER + ("A kelvin is an affine unit of temperature.\n"
                   "A degree Celsius (plural degrees Celsius) is 1 kelvin with zero at 273.15 kelvins.\n"
                   "A warmth belongs to [-273.15, ∞) in Celsius.\n")


def run(source):
    output = []
    compile_source(source).run(output.append)
    return output


class DomainMembershipTests(unittest.TestCase):
    def test_a_name_can_stand_for_a_domain(self):
        source = HEADER + "A quantity is ℕ₀.\nLet left (quantity) be "
        self.assertEqual(run(source + "0.\nSay left.\n"), ["0"])
        for value in ("-1", "1.5"):
            with self.subTest(value=value), self.assertRaises(EnglishError):
                compile_source(source + value + ".\n")

    def test_a_property_belongs_to_an_interval(self):
        self.assertEqual(run(ACCOUNT + "Set Ann's balance to $0.\nSay Ann's balance.\n"), ["$0"])
        with self.assertRaisesRegex(EnglishError, "break a rule"):
            run(ACCOUNT + "Set Ann's balance to $0 - $1.\n")

    def test_the_prover_uses_and_checks_the_interval(self):
        verb = ("To charge a customer with an amount (money):\n"
                "  Set the customer's balance to the customer's balance - the amount.\n")
        guarded = verb.replace(":\n", ":\n  This verb works only when the amount is at most the customer's balance.\n", 1)
        self.assertTrue([each for each in prove_source(ACCOUNT + verb)[0] if each.rule_text])
        self.assertFalse([each for each in prove_source(ACCOUNT + guarded)[0] if each.rule_text])

    def test_whole_domains_apply_to_a_number_property(self):
        source = HEADER + ("A shelf has a stock (number).\nA shelf's stock belongs to ℕ₀.\n"
                           "There is a shelf called Top whose stock is 1.\nSet Top's stock to 1.5.\n")
        with self.assertRaisesRegex(EnglishError, "break a rule"):
            run(source)

    def test_exact_money_does_not_belong_to_the_reals(self):
        source = HEADER + "A customer has a balance (money).\nA customer's balance belongs to ℝ≥0.\n"
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("exact", caught.exception.message)
        self.assertIn("[$0, ∞)", caught.exception.hint)

    def test_a_domain_of_another_type_is_refused(self):
        source = HEADER + "A customer has a balance (money).\nA customer's balance belongs to [0%, 10%].\n"
        with self.assertRaisesRegex(EnglishError, "this domain holds"):
            compile_source(source)

    def test_the_degree_sign_reads_as_degrees(self):
        source = HEADER + "A degree is a unit of turning.\nAn angle belongs to [0°, 360°).\nLet turn (angle) be "
        self.assertEqual(run(source + "90°.\nSay turn shown in degrees.\n"), ["90 degrees"])
        with self.assertRaisesRegex(EnglishError, "360° does not fit"):
            compile_source(source + "360°.\n")

    def test_one_unit_covers_both_endpoints(self):
        self.assertEqual(run(WARMTH + "Let heat (warmth) be 20 degrees Celsius.\nSay heat shown in degrees Celsius.\n"),
                         ["20 degrees Celsius"])
        with self.assertRaisesRegex(EnglishError, "-300 degrees Celsius does not fit"):
            compile_source(WARMTH + "Let heat (warmth) be -300 degrees Celsius.\n")
        with self.assertRaisesRegex(EnglishError, "don't know the unit"):
            compile_source(HEADER + "A warmth belongs to [-273.15, ∞) in Celsius.\n")


if __name__ == "__main__":
    unittest.main()
