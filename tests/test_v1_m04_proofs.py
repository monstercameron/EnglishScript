import unittest

from englishscript import EnglishError, compile_source, lint, prove_source


def run_src(src):
    said = []
    compile_source(src).run(said.append)
    return said


class TestMilestone04Proofs(unittest.TestCase):
    def assertCompileFails(self, src, *, teach=None, contains=None):
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src)
        err = ctx.exception
        if teach is not None:
            self.assertEqual(err.key, teach, f"Got key={err.key!r}, message={err.message!r}")
        if contains is not None:
            self.assertIn(contains.lower(), err.message.lower(), err.message)
        return err

    def test_on_success_and_on_failure_with_atomic_block(self):
        good = (
            "An account has a balance (money).\n"
            "An account's balance is never less than $0.\n"
            "To transfer an amount (money) from a giver (account) to a taker (account):\n"
            "    This verb works only when the amount is more than $0 and the giver is not the same account as the taker.\n"
            "    On success, the giver's balance is the giver's balance as it was - the amount.\n"
            "    On success, the taker's balance is the taker's balance as it was + the amount.\n"
            "    On failure, the giver's balance stayed the same.\n"
            "    On failure, the taker's balance stayed the same.\n"
            "    Together as one change:\n"
            "        If the giver's balance is less than the amount:\n"
            '            Fail because "insufficient funds".\n'
            "        Subtract the amount from the giver's balance.\n"
            "        Add the amount to the taker's balance.\n"
            "There is an account called Alice whose balance is $100.\n"
            "There is an account called Bob whose balance is $20.\n"
            "Transfer $40 from Alice to Bob.\n"
            'Say "{Alice\'s balance}, {Bob\'s balance}".\n'
        )
        proofs, _, _ = prove_source(good)
        self.assertTrue(proofs)
        self.assertTrue(all(p.status == "holds" for p in proofs), proofs)
        self.assertEqual(run_src(good), ["$60, $60"])

        broken_failure_contract = (
            "An account has a balance (money).\n"
            "To debit a giver (account):\n"
            "    On failure, the giver's balance stayed the same.\n"
            "    Subtract $10 from the giver's balance.\n"
            '    Fail because "crash".\n'
        )
        proofs_bad, _, _ = prove_source(broken_failure_contract)
        self.assertTrue(any(p.status == "fails" for p in proofs_bad), proofs_bad)

        refuse_answer_in_on_failure = (
            "To work out the double (number) of a n (number):\n"
            "    On failure, the answer is 0.\n"
            "    The answer is the n * 2.\n"
        )
        self.assertCompileFails(refuse_answer_in_on_failure, teach="promise_form", contains="answer")

        refuse_problem_in_on_failure = (
            "To do work:\n"
            '    On failure, the problem is "bad".\n'
            '    Fail because "bad".\n'
        )
        self.assertCompileFails(refuse_problem_in_on_failure, teach="promise_form", contains="problem")

    def test_on_failure_modular_caller_and_vacuous(self):
        vacuous = (
            "An account has a balance (money).\n"
            "To peek at an account:\n"
            "    On failure, the account's balance stayed the same.\n"
            "    Stop.\n"
        )
        proofs, _, _ = prove_source(vacuous)
        self.assertEqual(len(proofs), 1)
        self.assertEqual(proofs[0].status, "holds")
        self.assertIn("never fails", proofs[0].message)

        modular = (
            "An account has a balance (money).\n"
            "To charge an amount (money) from an account:\n"
            "    This verb works only when the amount is more than $0.\n"
            "    On failure, the account's balance stayed the same.\n"
            "    Together as one change:\n"
            "        If the account's balance is less than the amount:\n"
            '            Fail because "too low".\n'
            "        Subtract the amount from the account's balance.\n"
            "To checkout an account with a price (money):\n"
            "    This verb works only when the price is more than $0.\n"
            "    On failure, the account's balance stayed the same.\n"
            "    Charge the price from the account.\n"
        )
        proofs_mod, _, _ = prove_source(modular)
        self.assertTrue(proofs_mod)
        self.assertTrue(all(p.status == "holds" for p in proofs_mod), proofs_mod)

        sneaky_caller = (
            "An account has a balance (money).\n"
            "To charge an amount (money) from an account:\n"
            "    This verb works only when the amount is more than $0.\n"
            "    On failure, the account's balance stayed the same.\n"
            "    Together as one change:\n"
            "        If the account's balance is less than the amount:\n"
            '            Fail because "too low".\n'
            "        Subtract the amount from the account's balance.\n"
            "To sneaky caller for an account with a price (money):\n"
            "    This verb works only when the price is more than $0.\n"
            "    On failure, the account's balance stayed the same.\n"
            "    Subtract $5 from the account's balance.\n"
            "    Charge the price from the account.\n"
        )
        proofs_sneaky, _, _ = prove_source(sneaky_caller)
        failed_msgs = [p.message for p in proofs_sneaky if p.status == "fails"]
        self.assertTrue(failed_msgs, proofs_sneaky)
        self.assertTrue(any("starts at $5" in m and "ends up $0" in m and "stays" not in m for m in failed_msgs), failed_msgs)

    def test_sound_bilinear_and_unit_fraction_reasoning(self):
        discount_src = (
            "A discount is a percent between 0% and 100%.\n"
            "To work out the final price (money) of a base (money) with a cut (discount):\n"
            "    This value works only when the base is at least $0.\n"
            "    On success, the answer is at least $0.\n"
            "    On success, the answer is at most the base.\n"
            "    The answer is the base - (the cut of the base).\n"
            "Let d (discount) be 25%.\n"
            'Say "{the final price of $80 with d}".\n'
        )
        proofs, _, _ = prove_source(discount_src)
        self.assertTrue(proofs)
        self.assertTrue(all(p.status == "holds" for p in proofs), proofs)
        self.assertEqual(run_src(discount_src), ["$60"])

        interval_src = (
            "To work out the area (number) of a w (number) by a h (number):\n"
            "    This value works only when the w is between 2 and 5 and the h is between 3 and 4.\n"
            "    By the end, the answer is at least 6.\n"
            "    By the end, the answer is at most 20.\n"
            "    The answer is the w * the h.\n"
        )
        proofs_int, _, _ = prove_source(interval_src)
        self.assertTrue(proofs_int)
        self.assertTrue(all(p.status == "holds" for p in proofs_int), proofs_int)

        sign_src = (
            "To work out the scaled (number) of a x (number) by a y (number):\n"
            "    This value works only when the x is more than 0 and the y is more than 0.\n"
            "    By the end, the answer is more than 0.\n"
            "    The answer is the x * the y.\n"
        )
        proofs_sign, _, _ = prove_source(sign_src)
        self.assertTrue(proofs_sign)
        self.assertTrue(all(p.status == "holds" for p in proofs_sign), proofs_sign)

    def test_recursive_termination_numeric_structural_and_inductive(self):
        numeric_src = (
            "A natural is a whole number that is never negative.\n"
            "To work out the triangular (number) of a n (natural):\n"
            "    Each recursive call uses a smaller the n.\n"
            "    By the end, the answer is at least 0.\n"
            "    If the n is 0:\n"
            "        The answer is 0.\n"
            "    Let prev (natural) be the n - 1.\n"
            "    The answer is the n + (the triangular of prev).\n"
            "Let five (natural) be 5.\n"
            'Say "{the triangular of five}".\n'
        )
        proofs, _, _ = prove_source(numeric_src)
        self.assertTrue(proofs)
        self.assertTrue(all(p.status == "holds" for p in proofs), proofs)
        self.assertEqual(run_src(numeric_src), ["15"])

        bad_recursion = (
            "To work out the loop (number) of a n (number):\n"
            "    Each recursive call uses a smaller the n.\n"
            "    If the n is 0:\n"
            "        The answer is 0.\n"
            "    The answer is the loop of (the n + 1).\n"
        )
        proofs_bad, _, _ = prove_source(bad_recursion)
        self.assertTrue(any(p.status == "fails" for p in proofs_bad), proofs_bad)

        structural_src = (
            "A tree is one of:\n"
            "    leaf with a val (number).\n"
            "    branch with a left (tree) and a right (tree).\n"
            "To work out the total (number) of a node (tree):\n"
            "    Each recursive call uses a smaller the node.\n"
            "    Depending on the node:\n"
            "        For leaf:\n"
            "            The answer is the node's val.\n"
            "        For branch:\n"
            "            The answer is (the total of the node's left) + (the total of the node's right).\n"
            "Let t (tree) be branch whose left is (leaf whose val is 3) and whose right is (leaf whose val is 4).\n"
            'Say "{the total of t}".\n'
        )
        proofs_struct, _, _ = prove_source(structural_src)
        self.assertTrue(proofs_struct)
        self.assertTrue(all(p.status == "holds" for p in proofs_struct), proofs_struct)
        self.assertEqual(run_src(structural_src), ["7"])

        mutual_src = (
            "To work out the ping (number) of a n (number):\n"
            "    This value works only when the n is at least 0 and the n is a whole number.\n"
            "    Each recursive call uses a smaller the n.\n"
            "    If the n is 0:\n"
            "        The answer is 0.\n"
            "    The answer is the pong of (the n - 1).\n"
            "To work out the pong (number) of a n (number):\n"
            "    This value works only when the n is at least 0 and the n is a whole number.\n"
            "    If the n is 0:\n"
            "        The answer is 0.\n"
            "    The answer is the ping of (the n - 1).\n"
        )
        proofs_mut, _, _ = prove_source(mutual_src)
        self.assertTrue(any(p.status == "unknown" for p in proofs_mut), proofs_mut)

        bad_measure = (
            "To work out the echo (text) of a s (text):\n"
            "    Each recursive call uses a smaller the s.\n"
            "    The answer is the s.\n"
        )
        self.assertCompileFails(bad_measure, teach="promise_form", contains="smaller")

        impure_measure = (
            'To work out the score (number) of a s (text), ask the model "Score?".\n'
            "To loop with a s (text):\n"
            "    Each recursive call uses a smaller the score of the s.\n"
            "    Stop.\n"
        )
        self.assertCompileFails(impure_measure, teach="promise_form", contains="model")

        chop_src = (
            "To work out the chop (number) of a s (text):\n"
            "    Each recursive call uses a smaller the length of the s.\n"
            "    If the length of the s is 0:\n"
            "        The answer is 0.\n"
            "    The answer is 1 + (the chop of (letters 2 to (the length of the s) of the s)).\n"
            'Say the chop of "abc".\n'
        )
        proofs_chop, _, _ = prove_source(chop_src)
        self.assertTrue(proofs_chop)
        self.assertTrue(all(p.status == "holds" for p in proofs_chop), proofs_chop)
        self.assertEqual(run_src(chop_src), ["3"])

    def test_quantified_conditions_runtime_and_proofs(self):
        runtime_src = (
            "An account has a balance (money) and a code (text).\n"
            "An account can be frozen.\n"
            'There is an account called Alice whose balance is $50 and whose code is "A1".\n'
            'There is a frozen account called Bob whose balance is $0 and whose code is "B1".\n'
            "If every account's balance is at least $0:\n"
            '    Say "all nonneg".\n'
            "If no account's balance is less than $0:\n"
            '    Say "none neg".\n'
            "If at least one account is frozen:\n"
            '    Say "has frozen".\n'
            'If there is an account whose code is "A1":\n'
            '    Say "found A1".\n'
            'If there is no account whose code is "Z9":\n'
            '    Say "no Z9".\n'
            "If the balance of every frozen account is $0:\n"
            '    Say "frozen zero".\n'
            "Let scores be a list of 10, 20 and 30.\n"
            "If every s in scores is at least 10:\n"
            '    Say "list every".\n'
            "If no s in scores is more than 50:\n"
            '    Say "list no".\n'
            "If at least one s in scores is 20:\n"
            '    Say "list some".\n'
            "If for every s in scores, s is at least 5 and s is at most 40:\n"
            '    Say "for every".\n'
            "Let empty be an empty list of numbers.\n"
            "If every x in empty is more than 99 and no x in empty is 0 and not (at least one x in empty is 0):\n"
            '    Say "empty semantics ok".\n'
            "Let every be 5.\n"
            "If every is 5:\n"
            '    Say "var every ok".\n'
        )
        self.assertEqual(run_src(runtime_src), [
            "all nonneg", "none neg", "has frozen", "found A1", "no Z9",
            "frozen zero", "list every", "list no", "list some", "for every",
            "empty semantics ok", "var every ok",
        ])

        proof_src = (
            "An account has a balance (money).\n"
            "An account's balance is never less than $0.\n"
            "In every case, every account's balance is at least $0.\n"
            "Let nums be a list of 2, 4 and 6.\n"
            "In every case, every x in nums is more than 0.\n"
        )
        proofs, _, _ = prove_source(proof_src)
        self.assertTrue(len(proofs) >= 2)
        self.assertTrue(all(p.status == "holds" for p in proofs), proofs)

        double_neg = (
            "An account has a balance (money).\n"
            "If no account's balance is not $0:\n"
            '    Say "bad".\n'
        )
        self.assertCompileFails(double_neg, contains="double negation")

    def test_uniqueness_rules_runtime_and_provably(self):
        runtime_src = (
            "An account has a code (text, if any).\n"
            "A vip account is a kind of account.\n"
            "No two accounts may have the same code.\n"
            'There is an account called A1 whose code is "X1".\n'
            "There is an account called Empty1.\n"
            "There is an account called Empty2.\n"
            "Try:\n"
            '    There is a new vip account whose code is "X1".\n'
            "If that fails:\n"
            "    If the problem is a broken rule:\n"
            '        Say "subkind duplicate blocked".\n'
            "Try:\n"
            '    Set Empty1\'s code to "X1".\n'
            "If that fails:\n"
            '    Say "set duplicate blocked".\n'
            "Remove A1.\n"
            'Set Empty1\'s code to "X1".\n'
            'Say "reused after remove: {Empty1\'s code}".\n'
        )
        self.assertEqual(run_src(runtime_src), [
            "subkind duplicate blocked",
            "set duplicate blocked",
            "reused after remove: X1",
        ])

        provably_good = (
            "An account has a code (text).\n"
            "Provably, no two accounts may have the same code.\n"
            "To register an account with a code (text):\n"
            "    If there is no account whose code is the code:\n"
            "        Set the account's code to the code.\n"
            'There is an account called A1 whose code is "C1".\n'
            'There is an account called A2 whose code is "C2".\n'
            'Register A1 with "C3".\n'
            'Say "{A1\'s code}".\n'
        )
        self.assertEqual(run_src(provably_good), ["C3"])

        provably_unguarded = (
            "An account has a code (text).\n"
            "Provably, no two accounts may have the same code.\n"
            "To register an account with a code (text):\n"
            "    Set the account's code to the code.\n"
        )
        self.assertCompileFails(provably_unguarded, teach="promise_rule", contains="same code")

        provably_top_collision = (
            "An account has a code (text).\n"
            "Provably, no two accounts may have the same code.\n"
            'There is an account called A1 whose code is "DUP".\n'
            'There is an account called A2 whose code is "DUP".\n'
        )
        self.assertCompileFails(provably_top_collision, teach="promise_rule", contains="already has")

        non_hashable_unique = (
            "A user has some tags (list of text).\n"
            "No two users may have the same tags.\n"
        )
        self.assertCompileFails(non_hashable_unique, teach="rule_form", contains="uniqueness")

        stale_across_helper = (
            "An account has a code (text).\n"
            "Provably, no two accounts may have the same code.\n"
            "To helper with a code (text):\n"
            "    If there is no account whose code is the code:\n"
            "        There is a new account whose code is the code.\n"
            "To sneaker for an account with a code (text):\n"
            "    If there is no account whose code is the code:\n"
            "        Helper with the code.\n"
            "        Set the account's code to the code.\n"
        )
        self.assertCompileFails(stale_across_helper, teach="promise_rule", contains="same code")

        stale_across_loop = (
            "An account has a code (text).\n"
            "Provably, no two accounts may have the same code.\n"
            "To loop open with a code (text):\n"
            "    If there is no account whose code is the code:\n"
            "        Repeat 2 times:\n"
            "            There is a new account whose code is the code.\n"
        )
        self.assertCompileFails(stale_across_loop, teach="promise_rule", contains="same code")

        warnings = lint(provably_good)
        self.assertEqual(warnings, [], warnings)


if __name__ == "__main__":
    unittest.main()
