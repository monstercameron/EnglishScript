import unittest

from englishscript import EnglishError, compile_source


ACCOUNT = '''An account has a balance (money) and a fee count (number).
An account's balance is never less than $0.
There is an account called Main whose balance is $100 and whose fee count is 0.
'''
CHARGE = '''To charge an account (account) with a fee (money):
  This verb may be rewritten.
  This verb works only when the fee is at least $0 and the account's balance is at least the fee.
  This verb changes only the account's balance.
  This verb produces no external effects.
  This verb never fails.
  By the end, the account's balance is at least $0.
  Subtract the fee from the account's balance.
'''
USE = '''If Main's balance is at least $10:
  Charge Main with $10.
Say Main's balance.
'''


def revision(*lines):
    return "A revision called gentle fees for charge:\n" + "".join(f"  {line}\n" for line in lines)


GENTLE = revision(
    "If the fee is at most $5:",
    "  Subtract the fee from the account's balance.",
    "Otherwise:",
    "  Subtract $5 from the account's balance.",
)
SWITCH = USE + "Install gentle fees.\n" + USE + "Restore charge to the original.\n" + USE


def run(source):
    output = []
    compile_source(source).run(out=output.append)
    return output


class StateRevisionTests(unittest.TestCase):
    def assert_refused(self, source, *words):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        for word in words:
            self.assertIn(word, caught.exception.message)

    def test_a_verb_that_changes_a_balance_is_replaced_and_restored(self):
        self.assertEqual(run(ACCOUNT + CHARGE + GENTLE + SWITCH), ["$90", "$85", "$75"])

    def test_a_rewrite_that_breaks_a_kind_rule_is_refused(self):
        self.assert_refused(
            ACCOUNT + CHARGE + revision("Subtract $200 from the account's balance.") + SWITCH,
            "never less than $0",
        )

    def test_a_rewrite_may_not_break_a_rule_on_the_way_to_a_good_result(self):
        body = revision("Subtract $200 from the account's balance.", "Set the account's balance to $1.")
        self.assert_refused(ACCOUNT + CHARGE + body + SWITCH, "never less than $0")

    def test_a_rule_written_below_the_verb_still_binds_the_rewrite(self):
        body = revision("Set the account's balance to $5000.")
        rule = "An account's balance is never more than $1000.\n"
        self.assert_refused(ACCOUNT + CHARGE + body + SWITCH + rule, "never more than $1000")

    def test_a_rewrite_changes_only_what_the_contract_lists(self):
        self.assert_refused(
            ACCOUNT + CHARGE + revision("Set the account's fee count to 3.") + SWITCH, "fee count"
        )

    def test_a_rewrite_may_not_talk_to_the_user(self):
        self.assert_refused(ACCOUNT + CHARGE + revision('Say "charged".') + SWITCH, "no external effects")

    def test_a_rewrite_sees_only_its_inputs(self):
        self.assert_refused(ACCOUNT + CHARGE + revision("Set Main's balance to $1.") + SWITCH, "Main")

    def test_a_caller_may_rely_only_on_the_contract(self):
        unguarded = "Charge Main with $10.\nCharge Main with $10.\n"
        self.assert_refused(ACCOUNT + CHARGE + GENTLE + unguarded, "may not hold")

    def test_a_kept_value_is_refused(self):
        kept = "Keep each account's fee count as its balance / $1.\n"
        self.assert_refused(ACCOUNT + kept + CHARGE + GENTLE + SWITCH, '"Keep"')

    def test_a_reaction_to_the_changed_kind_is_refused(self):
        reaction = "Whenever an account's balance changes:\n  Set the account's fee count to 1.\n"
        both = CHARGE.replace("only the account's balance", "only the account's balance and the account's fee count")
        for source in (ACCOUNT + reaction + both + GENTLE, ACCOUNT + CHARGE + GENTLE + reaction):
            with self.subTest(source=source):
                self.assert_refused(source)

    def test_a_family_of_kinds_is_refused(self):
        family = ACCOUNT.replace("There is", "A savings account is a kind of account.\nThere is")
        self.assert_refused(family + CHARGE + GENTLE, "an account belongs to a family of kinds")

    def test_a_private_input_is_refused(self):
        person = "A person has a private pay (money).\nThere is a person called Ada whose pay is $5.\n"
        use = "If Main's balance is at least $10:\n  Charge Main with Ada's pay.\n"
        self.assert_refused(person + ACCOUNT + CHARGE + GENTLE + use, "private")

    def test_a_lifecycle_is_refused(self):
        source = '''A status is one of open or closed.
A status begins as open.
A status may move from open to closed.
An account has a balance (money) and a status (status).
There is an account called Main whose balance is $100 and whose status is open.
'''
        self.assert_refused(source + CHARGE + GENTLE, "lifecycle")

    def test_a_named_value_is_not_a_property(self):
        source = '''Let total be $0.
To record a fee (money):
  This verb may be rewritten.
  This verb changes only total.
  This verb produces no external effects.
  This verb never fails.
  By the end, total is the fee.
  Set total to the fee.
'''
        self.assert_refused(source, "only stored properties of things")

    def test_a_verb_can_change_a_value_and_answer(self):
        verb = CHARGE.replace("fee (money):", "fee (money), giving (money):").replace(
            "  Subtract", "  By the end, the answer is at least $0.\n  Subtract"
        ) + "  The answer is the fee.\n"
        use = '''Install gentle fees.
If Main's balance is at least $10:
  Charge Main with $10 and let paid be the result.
  Say paid.
Say Main's balance.
'''
        self.assertEqual(run(ACCOUNT + verb + revision("The answer is $3.") + use), ["$3", "$100"])

    def test_a_failed_attempt_undoes_the_rewritten_change(self):
        source = ACCOUNT + CHARGE + GENTLE + '''Install gentle fees.
Try:
  If Main's balance is at least $10:
    Charge Main with $10.
  Say Main's balance.
  Fail because "The payment was cancelled.".
If that fails:
  Say Main's balance.
'''
        self.assertEqual(run(source), ["$95", "$100"])

    def test_an_adjective_and_a_choice_are_part_of_the_proof(self):
        source = '''A mood is one of calm or angry.
An account has a balance (money) and a mood (mood).
An account's balance is never less than $0.
An account is healthy when its balance is at least $50.
There is an account called Main whose balance is $100 and whose mood is calm.
''' + CHARGE.replace("only the account's balance", "only the account's balance and the account's mood")
        body = revision("If the account is healthy:", "  Set the account's mood to angry.")
        self.assertEqual(run(source + body + "Install gentle fees.\n" + USE + "Say Main's mood.\n"), ["$100", "angry"])


if __name__ == "__main__":
    unittest.main()
