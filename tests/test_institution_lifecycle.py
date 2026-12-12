import unittest

from englishscript import EnglishError, compile_source


SOURCE = '''EnglishScript 1.0.
A household is a kind of thing.
A household has a wage (money) and a wallet (money).
A community is a kind of thing.
A community has a fund (money), a contribution (money), a generation (number), and a rule version (number).
There is a community called Common whose fund is $0, whose contribution is $10, whose generation is 0, and whose rule version is 1.
There is a household called Ada whose wage is $100 and whose wallet is $300.
There is a household called Bo whose wage is $50 and whose wallet is $150.

To collect from a household:
  If the household's wallet is less than Common's contribution:
    Fail because "the household cannot afford this contribution".
  Let contribution be Common's contribution.
  Subtract contribution from the household's wallet.
  Add contribution to Common's fund.

To advance one generation:
  Add 1 to Common's generation.
  Collect from Ada.
  Collect from Bo.
  If Common's generation is 2:
    Set Common's contribution to $20.
    Add 1 to Common's rule version.
  Say "Generation {Common's generation}: contribution {Common's contribution}, fund {Common's fund}, rule {Common's rule version}.".

Repeat 3 times:
  Advance one generation.
'''


class CivilizationLifecycleTests(unittest.TestCase):
    def test_three_generations_apply_the_amended_institution_rule_deterministically(self):
        program = compile_source(SOURCE)

        def run():
            output = []
            world = program.run(output.append)
            return output, world

        output, world = run()
        repeated_output, repeated_world = run()
        self.assertEqual(output, repeated_output)
        self.assertEqual(output, [
            "Generation 1: contribution $10, fund $20, rule 1.",
            "Generation 2: contribution $20, fund $40, rule 2.",
            "Generation 3: contribution $20, fund $80, rule 2.",
        ])
        self.assertEqual(world.named["common"].fields["generation"], 3)
        self.assertEqual(world.named["common"].fields["contribution"], 20)
        self.assertEqual(world.named["common"].fields["rule version"], 2)
        self.assertEqual(world.named["common"].fields["fund"], 80)
        self.assertEqual(world.named["ada"].fields["wallet"], 260)
        self.assertEqual(world.named["bo"].fields["wallet"], 110)
        self.assertEqual(
            repeated_world.named["common"].fields["fund"],
            world.named["common"].fields["fund"],
        )
        self.assertEqual(
            world.named["common"].fields["fund"]
            + world.named["ada"].fields["wallet"]
            + world.named["bo"].fields["wallet"],
            450,
        )

    def test_generation_cannot_collect_more_than_a_household_can_pay(self):
        unsafe_source = SOURCE.replace(
            "whose contribution is $10", "whose contribution is $200"
        )
        with self.assertRaisesRegex(EnglishError, "cannot afford this contribution"):
            compile_source(unsafe_source).run(out=lambda _text: None)


if __name__ == "__main__":
    unittest.main()
