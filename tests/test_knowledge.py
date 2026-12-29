import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source, prove_source
from englishscript._knowledge import as_far_as_we_know, current_value, disputed, is_current, known, schedule_expiry, status, unknown
from englishscript.runtime import Strands, World


class KnowledgeValueTests(unittest.TestCase):
    def test_existing_variable_and_choice_words_keep_their_meanings(self):
        output = []
        source = '''Let known be 3.
Let unknown be 4.
Say known.
Say unknown.
'''
        compile_source(source).run(out=output.append, testing=True)
        self.assertEqual(output, ["3", "4"])
        output.clear()
        choices = '''A state is one of unknown or disputed or known.
Let current be unknown.
Say current.
'''
        compile_source(choices).run(out=output.append, testing=True)
        self.assertEqual(output, ["unknown"])

    def test_public_known_types_compile_and_metadata_is_not_printable(self):
        compile_source("A customer has a debt status (known yes or no).\n")
        source = 'Let debt be known no from "credit report" for 1 day.\nSay debt.\n'
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_source_status_predicates_and_default_assumption(self):
        source = '''Let debt be known no from "credit report" for 1 day.
If debt is current:
  Say "current".
If debt is known:
  Say "known".
If debt is known no:
  Say "known no".
If debt is known to be no:
  Say "known to be no".
If debt is known yes:
  Say "wrong known yes".
If As far as we know, debt is no:
  Say "assumed no".
Wait for 1 day.
If debt is stale:
  Say "stale".
If debt is current:
  Say "wrong current".
If As far as we know, debt is no:
  Say "stale assumed no".
'''
        output = []
        compile_source(source).run(out=output.append, testing=True)
        self.assertEqual(output, ["current", "known", "known no", "known to be no", "assumed no", "stale", "stale assumed no"])
        epistemic = '''Let amount (known number) be unknown.
If amount is unknown:
  Say "unknown amount".
If amount is current:
  Say "wrong current".
If As far as we know, amount is 5:
  Say "assumed five".
Let conflict (known number) be disputed.
If conflict is disputed:
  Say "disputed amount".
If As far as we know, conflict is 5:
  Say "wrong disputed assumption".
'''
        output.clear()
        compile_source(epistemic).run(out=output.append, testing=True)
        self.assertEqual(output, ["unknown amount", "assumed five", "disputed amount"])

    def test_private_knowledge_status_stays_protected_as_control_flow(self):
        source = '''A user has a private salary (known number).
There is a user called Ada whose salary is known 100 from "payroll" for 1 day.
If Ada's salary is current:
  Ask the model "Decision?" about (the current value of Ada's salary) and let answer (text) be the reply.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("private", caught.exception.message.lower())

    def test_default_assumption_cannot_authorize_or_decide_policy(self):
        authority = '''EnglishScript 1.9.
A person has a pin (known number).
There is a person called Alice whose pin is unknown.
To log:
  Say "logged".
A person may log when As far as we know, the person's pin is 3.
'''
        with self.assertRaises(EnglishError) as authority_error:
            compile_source(authority)
        self.assertIn("authority rule", authority_error.exception.message.lower())
        policy = '''EnglishScript 1.28.
An expense has an amount (known number).
Policy for the approval needed (yes or no) of an expense:
  If As far as we know, the expense's amount is 5, the answer is yes.
  Normally, the answer is no.
'''
        with self.assertRaises(EnglishError) as policy_error:
            compile_source(policy)
        self.assertIn("closed and pure", policy_error.exception.message.lower())

    def test_status_predicates_are_not_promoted_to_verified_facts(self):
        proofs, _, _ = prove_source("Let amount (known number) be unknown.\nIn every case, amount is current.\n")
        self.assertTrue(proofs)
        self.assertTrue(all(proof.status != "holds" for proof in proofs), proofs)
        self.assertEqual(proofs[0].status, "unknown")

    def test_public_current_value_is_explicit_and_fails_closed(self):
        source = '''Let debt be known no from "credit report" for 1 day.
Say the current value of debt.
'''
        output = []
        compile_source(source).run(out=output.append, testing=True)
        self.assertEqual(output, ["no"])
        arithmetic = '''Let reading be known 4 from "instrument A" for 1 day.
Say the current value of reading plus 2.
'''
        output.clear()
        compile_source(arithmetic).run(out=output.append, testing=True)
        self.assertEqual(output, ["6"])
        stale = '''Let debt be known no from "credit report" for 1 day.
Wait for 1 day.
Say the current value of debt.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(stale).run(out=lambda value: None, testing=True)
        self.assertIn("stale", caught.exception.message)
        for state in ("unknown", "disputed"):
            with self.subTest(state=state), self.assertRaises(EnglishError):
                compile_source(f"Let fact be {state}.\nSay the current value of fact.\n")

    def test_expiry_reschedules_when_the_known_fact_is_replaced(self):
        source = '''Let debt be known no from "first report" for 1 day.
Whenever debt is no longer current:
  Say "expired".
Set debt to known yes from "second report" for 2 days.
Wait for 1 day.
Say "day one".
Wait for 1 day.
'''
        output = []
        world = compile_source(source).run(out=output.append, testing=True)
        self.assertEqual(output, ["day one", "expired"])
        self.assertEqual(world.strands.clock, 172800)

    def test_public_source_known_unknown_disputed_and_expiry_reaction(self):
        source = '''Let debt be known no from "credit report" for 1 day.
Whenever debt is no longer current:
  Say "expired".
Let unchecked be unknown.
If unchecked is unknown:
  Say "unknown".
Let conflicting be disputed.
If conflicting is disputed:
  Say "disputed".
'''
        output = []
        world = compile_source(source).run(out=output.append, testing=True)
        self.assertEqual(output, ["unknown", "disputed", "expired"])
        self.assertEqual(world.strands.clock, 86400)

    def test_four_epistemic_states_and_exact_ttl_boundary(self):
        fact = known(False, Fraction(3), Fraction(5), ("credit bureau A",))
        self.assertEqual(status(fact, Fraction(8) - Fraction(1, 10)), "known")
        self.assertEqual(status(fact, 8), "stale")
        self.assertEqual(status(unknown(), 100), "unknown")
        conflict = disputed((True, False), ("bureau A", "bureau B"))
        self.assertEqual(status(conflict, 100), "disputed")

    def test_unwrap_only_accepts_current_known_value(self):
        fact = known("clear", 4, 10)
        self.assertEqual(current_value(fact, 13), "clear")
        for value, now, phrase in (
            (unknown(), 4, "unknown"),
            (disputed(("yes", "no")), 4, "disputed"),
            (fact, 14, "stale"),
        ):
            with self.subTest(phrase=phrase), self.assertRaises(EnglishError) as caught:
                current_value(value, now)
            self.assertIn(phrase, caught.exception.message)

    def test_as_far_as_we_know_treats_stale_as_unconfirmed_not_false_certainty(self):
        positive = known(True, 0, 10)
        negative = known(False, 0, 10)
        self.assertTrue(as_far_as_we_know(unknown(), False, 0))
        self.assertTrue(as_far_as_we_know(positive, True, 0))
        self.assertFalse(as_far_as_we_know(positive, False, 0))
        self.assertFalse(as_far_as_we_know(disputed((True, False)), False, 0))
        self.assertTrue(as_far_as_we_know(negative, False, 10))

    def test_expiry_uses_simulated_strands_clock_at_exact_deadline(self):
        output = []
        world = World(out=output.append, testing=True)
        strands = Strands(world, simulated=True)
        schedule_expiry(strands, Fraction(7, 3), lambda: output.append(strands.now()))
        strands.begin(self.finish())
        strands.drive()
        self.assertEqual(strands.now(), Fraction(7, 3))
        self.assertEqual(output, [Fraction(7, 3)])

    @staticmethod
    async def finish():
        return None


if __name__ == "__main__":
    unittest.main()
