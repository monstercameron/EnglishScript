import unittest

from englishscript import EnglishError, compile_source, prove_source
from tests.features._helpers import (
    assert_clean_lint,
    assert_no_banned_words,
    assert_proof_fails,
    assert_proves,
    assert_refused,
    run_output,
)


class TestFeat22System3ProofsTerminationAndSoundness(unittest.TestCase):
    def test_in_every_case_proved_falsified_and_unknown(self):
        proved_src = (
            'Judge "High?" about "m" and let score (percent) be the chance.\n'
            "Let clamped be score clamped between 20% and 80%.\n"
            "In every case, clamped is at least 20% and clamped is at most 80%.\n"
        )
        assert_proves(self, proved_src)
        assert_clean_lint(self, proved_src)

        falsified_src = (
            'Judge "Risk?" about "m" and let risk (percent) be the chance.\n'
            "In every case, risk is less than 50%.\n"
        )
        matching, _, _ = assert_proof_fails(self, falsified_src, status="fails", fragment="risk")
        self.assertIsNotNone(matching[0].counterexample)
        self.assertTrue(any("risk" in k for k in matching[0].counterexample))
        assert_refused(self, falsified_src, fragment="doesn't hold", check_linter=False)

        known_text_src = (
            'Let word be "hello".\n'
            'In every case, word contains "ell".\n'
        )
        assert_proves(self, known_text_src)
        assert_proof_fails(self, known_text_src.replace('"ell"', '"elx"'), status="fails")

        unknown_src = (
            "To shout a word (text):\n"
            '  In every case, the word contains "ell".\n'
            "  Say the word.\n"
            'Shout "hello".\n'
        )
        assert_proof_fails(self, unknown_src, status="unknown")

    def test_works_only_when_enforced_even_inside_try_and_refused_in_derived_contexts(self):
        verb_pre = (
            "To split safe a x (number) by a y (number), giving (number):\n"
            "    This verb works only when the y is not 0.\n"
            "    The answer is the x / the y.\n"
            "Try:\n"
            "    Split safe 10 by 0 and let r be the result.\n"
            "    Say r.\n"
            "If that fails:\n"
            '    Say "caught".\n'
        )
        assert_refused(self, verb_pre, fragment="works only when", check_linter=False)

        val_base = (
            "To work out the positive double (number) of a n (number):\n"
            "    This value works only when the n is more than 0.\n"
            "    The answer is the n * 2.\n"
            "A box has a size (number) and a doubled (number).\n"
        )
        bad_adj = val_base + "A box is huge when the positive double of its size is more than 10.\n"
        assert_refused(self, bad_adj, fragment="works only when")

        bad_wprop = val_base + "The scaled of a box is the positive double of its size.\n"
        assert_refused(self, bad_wprop, fragment="works only when")

        bad_rule = val_base + "A box's doubled is never more than the positive double of its size.\n"
        assert_refused(self, bad_rule)

        bad_keeper = (
            val_base
            + "There is a box called B1 whose size is 5 and whose doubled is 10.\n"
            + "Keep each box's doubled as the positive double of its size.\n"
        )
        assert_refused(self, bad_keeper, fragment="works only when")

    def test_changes_only_direct_nested_and_transitive_whenever(self):
        ok_src = (
            "A knight has a purse (money) and a courage (number).\n"
            "To bump purse for a knight:\n"
            "    This verb changes only the knight's purse.\n"
            "    Add $5 to the knight's purse.\n"
            "To reward a knight:\n"
            "    This verb changes only the knight's purse.\n"
            "    Bump purse for the knight.\n"
            "There is a knight called Robin whose purse is $10 and whose courage is 3.\n"
            "Reward Robin.\n"
            'Say "{Robin\'s purse}".\n'
        )
        self.assertEqual(run_output(ok_src), ["$15"])
        assert_clean_lint(self, ok_src)

        bad_nested = (
            "A knight has a purse (money) and a courage (number).\n"
            "To boost courage for a knight:\n"
            "    Add 1 to the knight's courage.\n"
            "To reward a knight:\n"
            "    This verb changes only the knight's purse.\n"
            "    Add $5 to the knight's purse.\n"
            "    Boost courage for the knight.\n"
        )
        assert_refused(self, bad_nested, fragment="courage")

        bad_whenever = (
            "A knight has a purse (money) and a courage (number).\n"
            "A knight is broke when its purse is $0.\n"
            "To spend an amount (money) for a knight:\n"
            "    This verb changes only the knight's purse.\n"
            "    Subtract the amount from the knight's purse.\n"
            "Whenever a knight becomes broke:\n"
            "    Set the knight's courage to 0.\n"
        )
        assert_refused(self, bad_whenever, fragment="courage")

    def test_by_the_end_on_success_and_on_failure_with_rollback(self):
        good = (
            "An account has a balance (money) and a fee count (number).\n"
            "An account's balance is never less than $0.\n"
            "To transfer an amount (money) from a giver (account) to a taker (account):\n"
            "    This verb works only when the amount is more than $0.\n"
            "    This verb works only when the giver is not the same account as the taker.\n"
            "    This verb changes only the giver's balance and the taker's balance.\n"
            "    On success, the giver's balance is the giver's balance as it was - the amount.\n"
            "    On success, the taker's balance is the taker's balance as it was + the amount.\n"
            "    On failure, the giver's balance stayed the same.\n"
            "    On failure, the taker's balance stayed the same.\n"
            "    Together as one change:\n"
            "        If the giver's balance is less than the amount:\n"
            '            Fail because "low balance".\n'
            "        Subtract the amount from the giver's balance.\n"
            "        Add the amount to the taker's balance.\n"
            "There is an account called Alice whose balance is $50 and whose fee count is 0.\n"
            "There is an account called Bob whose balance is $10 and whose fee count is 0.\n"
            "Transfer $20 from Alice to Bob.\n"
            'Say "{Alice\'s balance}:{Bob\'s balance}".\n'
        )
        assert_proves(self, good)
        self.assertEqual(run_output(good), ["$30:$30"])

        broken_rollback = (
            "An account has a balance (money).\n"
            "To half debit an account:\n"
            "    On failure, the account's balance stayed the same.\n"
            "    Subtract $10 from the account's balance.\n"
            '    Fail because "aborted".\n'
        )
        assert_proof_fails(self, broken_rollback, status="fails")

    def test_never_fails_catches_div_zero_rule_refinement_remove_and_uncaught_calls(self):
        cases = [
            ("div_zero", (
                "To split a x (number) by a y (number), giving (number):\n"
                "    This verb never fails.\n"
                "    The answer is the x / the y.\n"
            )),
            ("broken_rule", (
                "A vault has a cash (money).\n"
                "A vault's cash is never less than $0.\n"
                "To drain a vault:\n"
                "    This verb never fails.\n"
                "    Subtract $5 from the vault's cash.\n"
            )),
            ("refinement", (
                "An age is a whole number between 0 and 150.\n"
                "To accept a raw (number):\n"
                "    This verb never fails.\n"
                "    Let years (age) be the raw.\n"
                "    Say years.\n"
            )),
            ("oob_remove", (
                "To drop from a xs (list of numbers):\n"
                "    This verb never fails.\n"
                "    Let copy be xs.\n"
                "    Remove the first item from copy.\n"
            )),
            ("uncaught_judge", (
                "To check note a s (text):\n"
                "    This verb never fails.\n"
                '    Judge "Ok?" about s and let p (percent) be the chance.\n'
                "    Say p.\n"
            )),
            ("uncaught_model", (
                "To query note a s (text):\n"
                "    This verb never fails.\n"
                '    Ask the model "Summary?" about s and let r (text) be the reply.\n'
                "    Say r.\n"
            )),
            ("uncaught_callee", (
                "To risky:\n"
                '    Say "maybe".\n'
                "To caller:\n"
                "    This verb never fails.\n"
                "    Risky.\n"
            )),
        ]
        for label, src in cases:
            with self.subTest(label):
                assert_proof_fails(self, src, status="fails")

    def test_never_fails_accepts_guarded_verb_and_value(self):
        safe_src = (
            "An age is a whole number between 0 and 150.\n"
            "To work out the safe ratio (number) of a x (number) by a y (number):\n"
            "    This value never fails.\n"
            "    If the y is 0:\n"
            "        The answer is 0.\n"
            "    The answer is the x / the y.\n"
            "To safe step a x (number) with a xs (list of numbers), giving (number):\n"
            "    This verb never fails.\n"
            "    Let copy be xs.\n"
            "    If the number of items in copy is at least 1:\n"
            "        Remove the first item from copy.\n"
            "    Let clamped (age) be (the x clamped between 0 and 150) rounded down.\n"
            "    The answer is the safe ratio of clamped by 2.\n"
            "Let nums be a list of 1 and 2.\n"
            "Safe step 40 with nums and let out be the result.\n"
            'Say "{out}".\n'
        )
        assert_proves(self, safe_src)
        self.assertEqual(run_output(safe_src), ["20"])

    def test_loop_invariants_and_termination_measures(self):
        good_loop = (
            "To sum up to a limit (number), giving (number):\n"
            "    This verb works only when the limit is a whole number and the limit is at least 0.\n"
            "    By the end, the answer is at least 0.\n"
            "    Let i be 0.\n"
            "    Let total be 0.\n"
            "    While i is less than the limit:\n"
            "        Each time round, i is a whole number and i is at least 0 and i is at most the limit and total is at least 0.\n"
            "        Each time round, the limit - i gets smaller.\n"
            "        Add 1 to i.\n"
            "        Add i to total.\n"
            "    The answer is total.\n"
            "Sum up to 5 and let res be the result.\n"
            'Say "{res}".\n'
        )
        assert_proves(self, good_loop)
        self.assertEqual(run_output(good_loop), ["15"])

        non_decreasing = (
            "To spin a limit (number):\n"
            "    This verb works only when the limit is at least 0.\n"
            "    Let i be 0.\n"
            "    While i is less than the limit:\n"
            "        Each time round, the limit - i gets smaller.\n"
            "        Say i.\n"
        )
        assert_proof_fails(self, non_decreasing, status="fails")

        potentially_negative = (
            "To dip a start (number):\n"
            "    Let x be the start.\n"
            "    While x is more than -10:\n"
            "        Each time round, x gets smaller.\n"
            "        Subtract 1 from x.\n"
        )
        assert_proof_fails(self, potentially_negative, status="fails")

    def test_recursive_termination_numeric_and_structural_and_refusals(self):
        numeric_ok = (
            "A natural is a whole number that is at least 0.\n"
            "To work out the fact sum (number) of a n (natural):\n"
            "    Each recursive call uses a smaller the n.\n"
            "    By the end, the answer is at least 0.\n"
            "    If the n is 0:\n"
            "        The answer is 0.\n"
            "    Let prev (natural) be the n - 1.\n"
            "    The answer is the n + (the fact sum of prev).\n"
            "Let four (natural) be 4.\n"
            'Say "{the fact sum of four}".\n'
        )
        assert_proves(self, numeric_ok)
        self.assertEqual(run_output(numeric_ok), ["10"])

        structural_ok = (
            "An expr tree is one of:\n"
            "    lit with a num (number).\n"
            "    pair with a left (expr tree) and a right (expr tree).\n"
            "To work out the eval (number) of a node (expr tree):\n"
            "    Each recursive call uses a smaller the node.\n"
            "    Depending on the node:\n"
            "        For lit:\n"
            "            The answer is the node's num.\n"
            "        For pair:\n"
            "            The answer is (the eval of the node's left) + (the eval of the node's right).\n"
            "Let t (expr tree) be pair whose left is (lit whose num is 10) and whose right is (lit whose num is 5).\n"
            'Say "{the eval of t}".\n'
        )
        assert_proves(self, structural_ok)
        self.assertEqual(run_output(structural_ok), ["15"])

        bad_rec = (
            "To work out the runaway (number) of a n (number):\n"
            "    Each recursive call uses a smaller the n.\n"
            "    If the n is 0:\n"
            "        The answer is 0.\n"
            "    The answer is the runaway of (the n + 1).\n"
        )
        assert_proof_fails(self, bad_rec, status="fails")

        non_subpart_rec = (
            "An expr tree is one of:\n"
            "    lit with a num (number).\n"
            "    pair with a left (expr tree) and a right (expr tree).\n"
            "To work out the bad eval (number) of a node (expr tree):\n"
            "    Each recursive call uses a smaller the node.\n"
            "    Depending on the node:\n"
            "        For lit:\n"
            "            The answer is the node's num.\n"
            "        For pair:\n"
            "            The answer is the bad eval of the node.\n"
        )
        assert_proof_fails(self, non_subpart_rec, status="fails")

    def test_provably_mandatory_invariants_fail_on_counterexample_or_unknown(self):
        good = (
            "An account has a balance (money).\n"
            "An account's balance is provably never less than $0.\n"
            "To fund an account with a sum (money):\n"
            "    This verb works only when the sum is at least $0.\n"
            "    Add the sum to the account's balance.\n"
            "There is an account called Main whose balance is $20.\n"
            "Fund Main with $15.\n"
            'Say "{Main\'s balance}".\n'
        )
        self.assertEqual(run_output(good), ["$35"])

        counterexample_bad = (
            "An account has a balance (money).\n"
            "An account's balance is provably never less than $0.\n"
            "To take a sum (money) from an account:\n"
            "    Subtract the sum from the account's balance.\n"
        )
        assert_refused(self, counterexample_bad, fragment="provably never less than $0", check_linter=False)

        unknown_bad = (
            "An account has a balance (money).\n"
            "An account's balance is provably never less than $0.\n"
            "To mystery update an account with a x (number):\n"
            "    Let root be the square root of (the absolute value of the x).\n"
            "    Set the account's balance to $1 * root.\n"
        )
        assert_refused(self, unknown_bad, check_linter=False)

    def test_provably_uniqueness_invariant(self):
        good = (
            "A member has a badge (text).\n"
            "Provably, no two members may have the same badge.\n"
            "To enroll a member with a code (text):\n"
            "    If there is no member whose badge is the code:\n"
            "        Set the member's badge to the code.\n"
            'There is a member called M1 whose badge is "B1".\n'
            'There is a member called M2 whose badge is "B2".\n'
            'Enroll M1 with "B3".\n'
            'Say "{M1\'s badge}".\n'
        )
        self.assertEqual(run_output(good), ["B3"])

        unguarded = (
            "A member has a badge (text).\n"
            "Provably, no two members may have the same badge.\n"
            "To force badge for a member to a code (text):\n"
            "    Set the member's badge to the code.\n"
        )
        assert_refused(self, unguarded, fragment="same badge", check_linter=False)

        top_collision = (
            "A member has a badge (text).\n"
            "Provably, no two members may have the same badge.\n"
            'There is a member called M1 whose badge is "DUP".\n'
            'There is a member called M2 whose badge is "DUP".\n'
        )
        assert_refused(self, top_collision, fragment="already has", check_linter=False)

    def test_capability_and_effect_declarations_transitive_and_whenever(self):
        good = (
            "To sum pair a x (number) with a y (number), giving (number):\n"
            "    This verb produces no external effects.\n"
            "    The answer is the x + the y.\n"
            "To greet a guest (text):\n"
            "    This verb uses no network.\n"
            "    This verb asks no judge.\n"
            "    This verb asks no model.\n"
            "    This verb writes no files.\n"
            "    Sum pair 2 with 3 and let total be the result.\n"
            '    Say "Hi {the guest}: {total}".\n'
            'Greet "Lin".\n'
        )
        self.assertEqual(run_output(good), ["Hi Lin: 5"])

        file_leak = (
            "To helper:\n"
            '    Write "x" to the file "tmp.txt".\n'
            "To entry:\n"
            "    This verb writes no files.\n"
            "    Helper.\n"
        )
        assert_refused(self, file_leak, fragment="file")

        judge_leak = (
            "To helper:\n"
            '    Judge "Ok?" about "hi" and let p (percent) be the chance.\n'
            "    Say p.\n"
            "To entry:\n"
            "    This verb asks no judge.\n"
            "    Helper.\n"
        )
        assert_refused(self, judge_leak, fragment="judge")

        web_leak = (
            "Use the web library.\n"
            "To helper:\n"
            '    Send "hi" to "https://example.com".\n'
            "To entry:\n"
            "    This verb uses no network.\n"
            "    Helper.\n"
        )
        assert_refused(self, web_leak, fragment="web")

        whenever_effect_leak = (
            "A switch has a label (text).\n"
            "A switch can be active.\n"
            "Whenever a switch becomes active:\n"
            '    Write "on" to the file "switch.log".\n'
            "To flip a switch:\n"
            "    This verb writes no files.\n"
            "    Now the switch is active.\n"
        )
        assert_refused(self, whenever_effect_leak, fragment="file")

        positive_perm_checked = (
            "To talk only:\n"
            "    This verb may talk to the user.\n"
            '    Say "allowed".\n'
            '    Write "blocked" to the file "a.txt".\n'
        )
        assert_refused(self, positive_perm_checked, fragment="file")

    def test_conditional_promises_with_tagged_union_payload_narrowing(self):
        source = (
            "An action is one of:\n"
            "    delay with a minutes (number).\n"
            "    cancel.\n"
            "To plan for a raw (number), giving (action):\n"
            "    By the end, if the answer is delay, the answer's minutes is between 5 and 60.\n"
            "    If the raw is less than 0:\n"
            "        The answer is cancel.\n"
            "    Let safe be the raw clamped between 5 and 60.\n"
            "    The answer is delay whose minutes is safe.\n"
            "To caller for a raw (number):\n"
            "    Plan for the raw and let act be the result.\n"
            "    Depending on act:\n"
            "        For delay:\n"
            "            In every case, act's minutes is between 5 and 60.\n"
            "        For cancel:\n"
            '            Say "cancelled".\n'
            "Caller for 99.\n"
        )
        assert_proves(self, source)
        assert_clean_lint(self, source)

    def test_symbolic_collections_and_strings(self):
        source = (
            "To work out the badge label (text) of a raw (text):\n"
            "    By the end, the length of the answer is at most 12.\n"
            "    Let clean be the raw trimmed.\n"
            "    If the length of clean is at most 12:\n"
            "        The answer is clean.\n"
            "    Let prefix be the first 9 letters of clean.\n"
            '    The answer is "{prefix}...".\n'
            "Let m be an empty map from text to number.\n"
            'Set the entry for "x" in m to 4.\n'
            'In every case, "x" is in m.\n'
            'In every case, (the entry for "x" in m or else 0) is 4.\n'
            'In every case, the number of entries in m is 1.\n'
            'Let s be a set of "a", "b" and "a".\n'
            "In every case, the number of items in s is 2.\n"
            'Let b be the badge label of "a very long label indeed".\n'
            "In every case, the length of b is at most 12.\n"
        )
        assert_proves(self, source)

    def test_bilinear_percentage_bounds(self):
        source = (
            "A discount is a percent between 0% and 100%.\n"
            "To work out the net price (money) of a base (money) with a cut (discount):\n"
            "    This value works only when the base is at least $0.\n"
            "    By the end, the answer is at least $0.\n"
            "    By the end, the answer is at most the base.\n"
            "    The answer is the base - (the cut of the base).\n"
            "Let d (discount) be 20%.\n"
            'Say "{the net price of $100 with d}".\n'
        )
        assert_proves(self, source)
        self.assertEqual(run_output(source), ["$80"])

    def test_record_construction_copy_and_equality_in_prover(self):
        source = (
            "A box is a record with a width (number) and a height (number).\n"
            "To grow a b (box), giving (box):\n"
            "    This verb works only when the b's width is at least 1 and the b's height is at least 1.\n"
            "    By the end, the answer's width is the b's width + 1.\n"
            "    By the end, the answer's height is the b's height.\n"
            "    The answer is a copy of the b whose width is the b's width + 1.\n"
            "Let start be a box whose width is 3 and whose height is 4.\n"
            "Let same be a box whose width is 3 and whose height is 4.\n"
            "In every case, start is same.\n"
            "Grow start and let wider be the result.\n"
            "In every case, wider's width is 4 and wider's height is 4.\n"
            "In every case, wider is not start.\n"
        )
        assert_proves(self, source)
        assert_clean_lint(self, source)

    def test_soundness_trap_counterexample_actually_fails_on_replay(self):
        src = (
            'Judge "Spam?" about "mail" and let spam (percent) be the chance.\n'
            'Judge "Urgent?" about "mail" and let urgent (percent) be the chance.\n'
            "Let score be spam * 0.6 + urgent * 0.4.\n"
            "Let flagged be no.\n"
            "If score is at least 50%:\n"
            "    Set flagged to yes.\n"
            "If spam is at least 70%:\n"
            "    In every case, flagged is yes.\n"
        )
        matching, _, _ = assert_proof_fails(self, src, status="fails")
        ce = matching[0].counterexample
        self.assertIsNotNone(ce)
        spam_raw = ce.get("the spam", ce.get("spam"))
        urgent_raw = ce.get("the urgent", ce.get("urgent"))
        self.assertIsNotNone(spam_raw)
        self.assertIsNotNone(urgent_raw)
        spam_val = float(spam_raw.rstrip("%")) / 100.0
        urgent_val = float(urgent_raw.rstrip("%")) / 100.0
        replay_src = src.replace("In every case, flagged is yes.", "Say flagged.")

        def fake_judge(question, _state, _choices, _meanings):
            return spam_val if "Spam" in question else urgent_val

        out = run_output(replay_src, judge=fake_judge)
        self.assertEqual(out, ["no"])
        self.assertGreaterEqual(spam_val, 0.7)

    def test_soundness_trap_unaliased_named_thing_and_try_either_way(self):
        aliasing_src = (
            "A knight has a purse (money).\n"
            "There is a knight called Gawain whose purse is $10.\n"
            "To charge a target (knight):\n"
            "    By the end, Gawain's purse is Gawain's purse as it was.\n"
            "    Subtract $1 from the target's purse.\n"
        )
        assert_proof_fails(self, aliasing_src, status="fails", fragment="Gawain")

        either_way_src = (
            "Let flag be 0.\n"
            "To run check:\n"
            "    By the end, flag is 1.\n"
            "    Set flag to 1.\n"
            "    Try:\n"
            "        Stop.\n"
            "    If that fails:\n"
            '        Say "err".\n'
            "    Either way:\n"
            "        Set flag to 2.\n"
        )
        assert_proof_fails(self, either_way_src, status="fails")


if __name__ == "__main__":
    unittest.main()
