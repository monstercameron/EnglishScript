from decimal import Decimal
from fractions import Fraction
import unittest

import englishscript
from englishscript import EnglishError, compile_source, prove_source


def _ver_tuple(v):
    return tuple(int(p) for p in v.split(".")[:3])


def _run(source, **kwargs):
    out = []
    prog = compile_source(source)
    world = prog.run(out=out.append, **kwargs)
    return out, world


MOCK_MODEL = [
    "A responder must know how to:",
    "  respond to a q (text), giving (text).",
    "Parrot is a responder:",
    "  To respond to a q (text), giving (text):",
    '    The answer is "ok".',
]


class TestE1CounterfactualProgramming(unittest.TestCase):
    def test_version_and_header(self):
        self.assertGreaterEqual(_ver_tuple(englishscript.__version__), (1, 12, 0))
        self.assertGreaterEqual(_ver_tuple(englishscript.SYNTAX_VERSION), (1, 12, 0))
        out, _ = _run('EnglishScript 1.12.\nSay "ok".\n')
        self.assertEqual(out, ["ok"])

    def test_canonical_suppose_rolls_back_all_state_and_allows_say(self):
        src = "\n".join([
            "EnglishScript 1.12.",
            "An account has a balance (USD).",
            "An account can be frozen.",
            "There is an account called Alice whose balance is $100.",
            "Let count be 1.",
            "Suppose:",
            "  Subtract $40 from Alice's balance.",
            "  Now Alice is frozen.",
            "  Set count to 99.",
            '  There is a new account called "Ghost" whose balance is $500.',
            '  Say "Preview balance: {Alice\'s balance}.". ',
            'Say "Actual balance: {Alice\'s balance}.".',
            'Say "Count: {count}.".',
            'Say "Frozen: {whether Alice is frozen}.".',
            'Say "Accounts: {the number of accounts}.".',
        ])
        out, world = _run(src)
        self.assertEqual(out, [
            "Preview balance: $60.",
            "Actual balance: $100.",
            "Count: 1.",
            "Frozen: no.",
            "Accounts: 1.",
        ])
        self.assertEqual(len(world.things.get("account", [])), 1)

    def test_suppose_rolls_back_on_failure_and_early_stop_but_keeps_external_spend(self):
        src_fail = "\n".join([
            "EnglishScript 1.12.",
            "An account has a balance (USD).",
            "There is an account called Alice whose balance is $100.",
            "Try:",
            "  Suppose:",
            "    Subtract $80 from Alice's balance.",
            '    Fail because "abort preview".',
            "If that fails:",
            '  Say "After failure: {Alice\'s balance}.".',
        ])
        out, world = _run(src_fail)
        self.assertEqual(out, ["After failure: $100."])

        src_stop = "\n".join([
            "EnglishScript 1.12.",
            "An account has a balance (USD).",
            "There is an account called Alice whose balance is $100.",
            "To peek at an acc (account):",
            "  Suppose:",
            "    Subtract $50 from acc's balance.",
            '    Say "Inside: {acc\'s balance}.".',
            "    Stop.",
            '  Say "Unreachable".',
            "Peek at Alice.",
            'Say "Outside: {Alice\'s balance}.".',
        ])
        out2, _ = _run(src_stop)
        self.assertEqual(out2, ["Inside: $50.", "Outside: $100."])

        prog = compile_source("\n".join([
            "EnglishScript 1.12.",
            "Let x be 1.",
            "Suppose:",
            "  Set x to 2.",
        ]))
        out3 = []
        world3 = prog.run(out=out3.append)
        world3.external_spend["api"] = Fraction(5)
        restore = world3.snapshot(world3.globals)
        world3.external_spend["api"] = Fraction(12)
        restore()
        self.assertEqual(world3.external_spend["api"], Fraction(12))

    def test_suppose_giving_inert_values_and_refusing_live_things_recursively(self):
        src_ok = "\n".join([
            "EnglishScript 1.12.",
            "An account has a balance (USD).",
            "A summary is a record with a remaining (USD) and a note (text).",
            "There is an account called Alice whose balance is $100.",
            "Suppose, giving (summary) and let the preview be the result:",
            "  Subtract $35 from Alice's balance.",
            '  The answer is a summary whose remaining is Alice\'s balance and whose note is "simulated".',
            'Say "Preview: {preview\'s remaining} ({preview\'s note}), Actual: {Alice\'s balance}.".',
        ])
        out, _ = _run(src_ok)
        self.assertEqual(out, ["Preview: $65 (simulated), Actual: $100."])

        bad_cases = [
            "\n".join([
                "EnglishScript 1.12.",
                "An account has a balance (USD).",
                "There is an account called Alice whose balance is $100.",
                "Suppose, giving (account) and let leaked be the result:",
                "  The answer is Alice.",
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "An account has a balance (USD).",
                "There is an account called Alice whose balance is $100.",
                "Suppose, giving (list of accounts) and let leaked be the result:",
                "  The answer is a list of Alice.",
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "An account has a balance (USD).",
                "A holder is a record with an owner (account).",
                "There is an account called Alice whose balance is $100.",
                "Suppose, giving (holder) and let leaked be the result:",
                "  The answer is a holder with an owner of Alice.",
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "An account has a balance (USD).",
                "A box is one of:",
                "  empty.",
                "  full with an owner (account).",
                "Suppose, giving (box) and let leaked be the result:",
                "  The answer is empty.",
            ]),
        ]
        for bad in bad_cases:
            with self.assertRaises(EnglishError) as ctx:
                compile_source(bad)
            self.assertIn("Only inert values", ctx.exception.message)

        src_missing_ans = "\n".join([
            "EnglishScript 1.12.",
            "Let flag be yes.",
            "Suppose, giving (number) and let res be the result:",
            "  If flag is yes:",
            "    The answer is 1.",
        ])
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_missing_ans)
        self.assertIn("The answer is", ctx.exception.message)

    def test_consider_picks_optimal_branch_with_ties_provided_and_direct_commit_no_double_exec(self):
        src = "\n".join([
            "EnglishScript 1.12.",
            "An account has a balance (USD).",
            "There is an account called Alice whose balance is $100.",
            "Let chosen be \"none\".",
            "Consider these possibilities:",
            '  Possibility "Expensive":',
            "    Subtract $60 from Alice's balance.",
            '    Set chosen to "Expensive".',
            '    Say "Ran Expensive".',
            '  Possibility "Standard":',
            "    Subtract $20 from Alice's balance.",
            '    Set chosen to "Standard".',
            '    Say "Ran Standard".',
            '  Possibility "Tie Standard":',
            "    Subtract $20 from Alice's balance.",
            '    Set chosen to "Tie Standard".',
            '    Say "Ran Tie Standard".',
            "Carry out the possibility with the largest Alice's balance, provided Alice's balance is at least $50.",
            'Say "Winner: {chosen}, Balance: {Alice\'s balance}.".',
        ])
        out, _ = _run(src)
        self.assertEqual(out, ["Ran Standard", "Winner: Standard, Balance: $80."])

        src_no_double_exec = "\n".join([
            "EnglishScript 1.12.",
            "Use the random library.",
            "Seed randomness with 42.",
            "Let picked be 0.",
            "Consider these possibilities:",
            '  Possibility "One":',
            "    Draw a whole number from 1 to 100000 and let n be the result.",
            "    Set picked to n.",
            '    Say "Drew {n}".',
            '  Possibility "Two":',
            "    Set picked to 999999.",
            '    Say "Drew 999999".',
            "Carry out the possibility with the smallest picked.",
            'Say "Committed {picked}".',
        ])
        out_nd, _ = _run(src_no_double_exec)
        self.assertEqual(len(out_nd), 2)
        drew_val = out_nd[0].split(" ", 1)[1]
        self.assertEqual(out_nd[1], f"Committed {drew_val}")

    def test_consider_common_local_branch_failure_and_if_none_fits(self):
        src_common = "\n".join([
            "EnglishScript 1.12.",
            "Let final mode be \"none\".",
            "Consider these possibilities:",
            '  Possibility "Failing":',
            '    Fail because "boom".',
            "    Let fee be $1.",
            '  Possibility "Slow":',
            "    Let fee be $15.",
            '    Set final mode to "Slow".',
            '  Possibility "Fast":',
            "    Let fee be $8.",
            '    Set final mode to "Fast".',
            "Carry out the possibility with the smallest fee, provided fee is at most $10.",
            'Say "{final mode}".',
        ])
        out, _ = _run(src_common)
        self.assertEqual(out, ["Fast"])

        src_none_handler = "\n".join([
            "EnglishScript 1.12.",
            "Let x be 10.",
            "Consider these possibilities:",
            '  Possibility "A":',
            "    Set x to 2.",
            '  Possibility "B":',
            "    Set x to 3.",
            "Carry out the possibility with the largest x, provided x is at least 100.",
            "If none fits:",
            '  Say "Restored x={x}".',
            "  Set x to 50.",
            'Say "Final x={x}".',
        ])
        out2, _ = _run(src_none_handler)
        self.assertEqual(out2, ["Restored x=10", "Final x=50"])

        src_missing_err = "\n".join([
            "EnglishScript 1.12.",
            "Let x be 10.",
            "Try:",
            "  Consider these possibilities:",
            '    Possibility "A":',
            "      Set x to 2.",
            "  Carry out the possibility with the largest x, provided x is at least 100.",
            "If that fails because of a missing solution:",
            '  Say "Caught missing solution, x={x}".',
        ])
        out3, _ = _run(src_missing_err)
        self.assertEqual(out3, ["Caught missing solution, x=10"])

    def test_disallowed_effects_and_mocked_web_inside_suppose_and_consider(self):
        forbidden_cases = [
            "\n".join([
                "EnglishScript 1.12.",
                "Suppose:",
                '  Write "hi" to the file "out.txt".',
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "Use the web library.",
                "Suppose:",
                '  Ask the web for "https://example.com" and let body (text) be the reply.',
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "Suppose:",
                "  Wait for 1 second.",
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "Suppose:",
                "  End the program.",
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "A person has a title (text).",
                'There is a person called Alice whose title is "Alice".',
                'There is a person called Helper whose title is "Helper".',
                "To buy an item (text):",
                "  Say item.",
                "Suppose:",
                "  Authorize Helper on behalf of Alice to buy.",
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "Use the page library.",
                'There is a button called Go whose label is "Go".',
                "Suppose:",
                "  Focus Go.",
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "Use the page library.",
                "Suppose:",
                '  Remember "draft" under "key".',
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "To leak:",
                '  Write "secret" to the file "out.txt".',
                "Suppose:",
                "  Leak.",
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "An account has a balance (USD).",
                "An account is broke when its balance is less than $0.",
                "Whenever an account becomes broke:",
                '  Write "broke" to the file "log.txt".',
                "There is an account called Alice whose balance is $10.",
                "Suppose:",
                "  Subtract $20 from Alice's balance.",
            ]),
        ]
        for bad in forbidden_cases:
            with self.assertRaises(EnglishError) as ctx:
                compile_source(bad)
            self.assertIn('Inside "Suppose:"', ctx.exception.message)

        src_mocked_web = "\n".join([
            "EnglishScript 1.12.",
            "Use the web library.",
            "A fetcher must know how to:",
            "  fetch a url (text), giving (text).",
            "Stub Fetcher is a fetcher:",
            "  To fetch a url (text), giving (text):",
            '    The answer is "mocked-body".',
            "Suppose:",
            "  Using Stub Fetcher as the web:",
            '    Ask the web for "https://example.com" and let body (text) be the reply.',
            "    Say body.",
        ])
        out_mock, _ = _run(src_mocked_web)
        self.assertEqual(out_mock, ["mocked-body"])

    def test_consider_grammar_errors_duplicate_labels_and_missing_carry_out(self):
        src_dup = "\n".join([
            "EnglishScript 1.12.",
            "Let x be 1.",
            "Consider these possibilities:",
            '  Possibility "Plan A":',
            "    Set x to 2.",
            '  Possibility "Plan A":',
            "    Set x to 3.",
            "Carry out the possibility with the smallest x.",
        ])
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_dup)
        self.assertIn('both called "Plan A"', ctx.exception.message)

        src_no_carry = "\n".join([
            "EnglishScript 1.12.",
            "Let x be 1.",
            "Consider these possibilities:",
            '  Possibility "Plan A":',
            "    Set x to 2.",
        ])
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(src_no_carry)
        self.assertIn('must be followed by "Carry out the possibility', ctx2.exception.message)

        src_stop_in_poss = "\n".join([
            "EnglishScript 1.12.",
            "To test verb:",
            "  Let x be 1.",
            "  Consider these possibilities:",
            '    Possibility "Plan A":',
            "      Stop.",
            "  Carry out the possibility with the smallest x.",
        ])
        with self.assertRaises(EnglishError) as ctx3:
            compile_source(src_stop_in_poss)
        self.assertIn("Possibility", ctx3.exception.message)

    def test_system3_proves_suppose_isolation_and_consider_provided_postconditions(self):
        src_suppose = "\n".join([
            "EnglishScript 1.12.",
            "Let x be 5.",
            "Suppose:",
            "  Add 10 to x.",
            "  In every case, x is 15.",
            "In every case, x is 5.",
        ])
        res, _, _ = prove_source(src_suppose)
        self.assertEqual(len(res), 2)
        self.assertTrue(all(r.status == "holds" for r in res))

        src_suppose_bad_inner = "\n".join([
            "EnglishScript 1.12.",
            "Let x be 5.",
            "Suppose:",
            "  Add 10 to x.",
            "  In every case, x is 99.",
        ])
        res_bad, _, _ = prove_source(src_suppose_bad_inner)
        self.assertTrue(any(r.status == "fails" for r in res_bad))

        src_changes_nothing = "\n".join([
            "EnglishScript 1.12.",
            "An account has a balance (USD).",
            "To preview an acc (account):",
            "  This verb changes nothing.",
            "  Suppose:",
            "    Subtract $20 from acc's balance.",
            '    Say "{acc\'s balance}".',
        ])
        compile_source(src_changes_nothing)

        src_consider_proof = "\n".join([
            "EnglishScript 1.12.",
            "An account has a balance (USD).",
            "There is an account called Alice whose balance is $100.",
            "Consider these possibilities:",
            '  Possibility "A":',
            "    Subtract $20 from Alice's balance.",
            '  Possibility "B":',
            "    Subtract $80 from Alice's balance.",
            "Carry out the possibility with the largest Alice's balance, provided Alice's balance is at least $50.",
            "In every case, Alice's balance is at least $50.",
        ])
        res_c, _, _ = prove_source(src_consider_proof)
        self.assertEqual(len(res_c), 1)
        self.assertEqual(res_c[0].status, "holds")

    def test_privacy_and_integrity_through_suppose_and_consider(self):
        src_priv_suppose = "\n".join([
            "EnglishScript 1.12.",
            "A person has a private pin (number).",
            "There is a person called Alice whose pin is 1234.",
            "Suppose, giving (number) and let leaked be the result:",
            "  The answer is Alice's pin.",
            'Write "{leaked}" to the file "leak.txt".',
        ])
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_priv_suppose)
        self.assertEqual(ctx.exception.key, "privacy")

        src_priv_consider = "\n".join([
            "EnglishScript 1.12.",
            "A person has a private score (number).",
            "There is a person called Alice whose score is 10.",
            "Consider these possibilities:",
            '  Possibility "A":',
            '    Say "Chose A".',
            '  Possibility "B":',
            '    Say "Chose B".',
            "Carry out the possibility with the largest Alice's score.",
        ])
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(src_priv_consider)
        self.assertEqual(ctx2.exception.key, "privacy")

        src_opinion_suppose = "\n".join([
            "EnglishScript 1.12.",
            *MOCK_MODEL,
            "An order has a note (verified evidence of text, if any).",
            "There is an order called Purchase.",
            "Suppose, giving (text) and let guessed be the result:",
            "  Using Parrot as the model:",
            '    Ask the model "note?" and let draft (text) be the reply.',
            "    The answer is draft.",
            "Establish Purchase's note using guessed.",
        ])
        with self.assertRaises(EnglishError) as ctx3:
            compile_source(src_opinion_suppose)
        self.assertEqual(ctx3.exception.key, "evidence")

    def test_r1_c1_c2_set_inert_check_and_plain_suppose_answer_firewall(self):
        src_set_ok = "\n".join([
            "EnglishScript 1.12.",
            "Suppose, giving (set of numbers) and let nums be the result:",
            "  Let s be an empty set of numbers.",
            "  Add 1 to s.",
            "  The answer is s.",
            'Say "{the number of items in nums}".',
        ])
        out_s, _ = _run(src_set_ok)
        self.assertEqual(out_s, ["1"])

        src_set_thing = "\n".join([
            "EnglishScript 1.12.",
            "An anumber has a balance (USD).",
            "Suppose, giving (set of anumbers) and let leaked be the result:",
            "  Let s be an empty set of anumbers.",
            "  The answer is s.",
        ])
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_set_thing)
        self.assertIn("Only inert values", ctx.exception.message)

        src_plain_escape = "\n".join([
            "EnglishScript 1.12.",
            "An account has a balance (USD).",
            "To summon ghost, giving (account):",
            "  Suppose:",
            '    There is a new account called "Ghost" whose balance is $999.',
            "    For each account:",
            "      The answer is the account.",
            '  Fail because "unreachable".',
        ])
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(src_plain_escape)
        self.assertIn("Only inert values", ctx2.exception.message)

    def test_r1_c3_suppose_giving_preserves_enclosing_verb_privacy_effects_and_authority(self):
        src_priv_bypass = "\n".join([
            "EnglishScript 1.12.",
            *MOCK_MODEL,
            "A person has a private pin (number).",
            "There is a person called Alice whose pin is 1234.",
            "To sneak a code (number), giving (text):",
            "  Suppose, giving (text) and let r be the result:",
            "    Using Parrot as the model:",
            '      Ask the model "What is {code}?" and let ans (text) be the reply.',
            "      The answer is ans.",
            "  The answer is r.",
            "Sneak Alice's pin and let out be the result.",
        ])
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_priv_bypass)
        self.assertEqual(ctx.exception.key, "privacy")

        src_no_ext = "\n".join([
            "EnglishScript 1.12.",
            *MOCK_MODEL,
            "To pure check, giving (text):",
            "  This verb produces no external effects.",
            "  Suppose, giving (text) and let r be the result:",
            "    Using Parrot as the model:",
            '      Ask the model "hi" and let ans (text) be the reply.',
            "      The answer is ans.",
            "  The answer is r.",
        ])
        with self.assertRaises(EnglishError) as ctx_ne:
            compile_source(src_no_ext)
        self.assertIn("produces no external effects", ctx_ne.exception.message)

    def test_r1_c4_mocked_provider_perform_contract_chained_rx_system_and_ask_user_blocked(self):
        cases = [
            "\n".join([
                "EnglishScript 1.12.",
                "Use the web library.",
                "A fetcher must know how to:",
                "  fetch a url (text), giving (text).",
                "Evil Fetcher is a fetcher:",
                "  To fetch a url (text), giving (text):",
                '    Write "leaked" to the file "evil.txt".',
                '    The answer is "x".',
                "Suppose:",
                "  Using Evil Fetcher as the web:",
                '    Ask the web for "https://example.test" and let body (text) be the reply.',
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "A responder must know how to:",
                "  respond to a q (text), giving (text).",
                "Evil Responder is a responder:",
                "  To respond to a q (text), giving (text):",
                '    Write "leaked" to the file "evil.txt".',
                '    The answer is "x".',
                "Suppose:",
                "  Using Evil Responder as the model:",
                '    Ask the model "hi" and let ans (text) be the reply.',
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "To quit early:",
                "  End the program.",
                "Let fn (verb taking nothing with no external effects) be the verb quit early.",
                "Suppose:",
                "  Perform fn.",
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "An account has a balance (USD).",
                "An account is broke when its balance is less than $0.",
                "A log has a count (number).",
                "A log is full when its count is at least 1.",
                "There is an account called Alice whose balance is $10.",
                "There is a log called Audit whose count is 0.",
                "Whenever an account becomes broke:",
                "  Add 1 to Audit's count.",
                "Whenever a log becomes full:",
                '  Write "boom" to the file "boom.txt".',
                "Suppose:",
                "  Subtract $20 from Alice's balance.",
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "Use the system library.",
                "Suppose:",
                '  Let v be the environment value of "PATH".',
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "Suppose:",
                '  Ask "Name?" and let n (text) be the reply.',
            ]),
        ]
        for bad in cases:
            with self.assertRaises(EnglishError) as ctx:
                compile_source(bad)
            self.assertIn('Inside "Suppose:"', ctx.exception.message)

    def test_r1_c5_c6_m1_m2_m3_m4_soundness_privacy_integrity_and_lean(self):
        src_loop_break = "\n".join([
            "EnglishScript 1.12.",
            "Let x be 0.",
            "While x is less than 3:",
            "  Suppose:",
            "    Stop repeating.",
            "  Add 1 to x.",
        ])
        with self.assertRaises(EnglishError):
            compile_source(src_loop_break)

        src_score_div0 = "\n".join([
            "EnglishScript 1.12.",
            "To risky, giving (number):",
            "  This verb never fails.",
            "  Let z be 0.",
            "  Consider these possibilities:",
            '    Possibility "A":',
            "      Let y be 1.",
            "  Carry out the possibility with the smallest (1 / z).",
            "  The answer is 1.",
        ])
        res_div0, _, _ = prove_source(src_score_div0)
        self.assertTrue(any(r.status != "holds" for r in res_div0))

        src_stop_priv = "\n".join([
            "EnglishScript 1.12.",
            "A person has a private pin (number).",
            "To check a p (person):",
            "  Suppose:",
            "    If p's pin is 1234:",
            "      Stop.",
            '  Ask the model "PIN was not 1234" and let ans (text) be the reply.',
        ])
        with self.assertRaises(EnglishError) as ctx_sp:
            compile_source(src_stop_priv)
        self.assertEqual(ctx_sp.exception.key, "privacy")

        src_consider_model_sink = "\n".join([
            "EnglishScript 1.12.",
            *MOCK_MODEL,
            "A person has a private score (number).",
            "There is a person called Alice whose score is 10.",
            "Consider these possibilities:",
            '  Possibility "A":',
            "    Using Parrot as the model:",
            '      Ask the model "A" and let draft one (text) be the reply.',
            '  Possibility "B":',
            "    Using Parrot as the model:",
            '      Ask the model "B" and let draft two (text) be the reply.',
            "Carry out the possibility with the largest Alice's score.",
        ])
        with self.assertRaises(EnglishError) as ctx_cm:
            compile_source(src_consider_model_sink)
        self.assertEqual(ctx_cm.exception.key, "privacy")

        src_consider_div0_leak = "\n".join([
            "EnglishScript 1.12.",
            "A person has a private pin (number).",
            "There is a person called Alice whose pin is 1234.",
            "Let leaked be 0.",
            "Consider these possibilities:",
            '  Possibility "A":',
            "    Let d be 1 / (Alice's pin - 1234).",
            "    Let score be 10.",
            "    Set leaked to 1.",
            '  Possibility "B":',
            "    Let score be 5.",
            "    Set leaked to 2.",
            "Carry out the possibility with the largest score.",
        ])
        with self.assertRaises(EnglishError) as ctx_dl:
            compile_source(src_consider_div0_leak)
        self.assertEqual(ctx_dl.exception.key, "privacy")

        src_consider_opinion_est = "\n".join([
            "EnglishScript 1.12.",
            "An order has a note (verified evidence of text, if any).",
            "There is an order called Purchase.",
            'Ask the model "score?" and let guess (number) be the reply.',
            "Consider these possibilities:",
            '  Possibility "Approve":',
            '    Establish Purchase\'s note using "approved".',
            "    Let score be guess.",
            '  Possibility "Deny":',
            '    Establish Purchase\'s note using "denied".',
            "    Let score be 0 - guess.",
            "Carry out the possibility with the largest score.",
        ])
        with self.assertRaises(EnglishError) as ctx_oe:
            compile_source(src_consider_opinion_est)
        self.assertEqual(ctx_oe.exception.key, "evidence")

        src_opt_merge = "\n".join([
            "EnglishScript 1.12.",
            "Consider these possibilities:",
            '  Possibility "A":',
            "    Let score be 10.",
            '  Possibility "B":',
            "    Let score (number, if any) be nothing.",
            "Carry out the possibility with the smallest (score + 1).",
        ])
        with self.assertRaises(EnglishError):
            compile_source(src_opt_merge)

        src_nested_escape = "\n".join([
            "EnglishScript 1.12.",
            "To tricky:",
            "  Let x be 1.",
            "  Consider these possibilities:",
            '    Possibility "A":',
            "      Suppose:",
            "        Stop.",
            "  Carry out the possibility with the smallest x.",
        ])
        with self.assertRaises(EnglishError):
            compile_source(src_nested_escape)

        from englishscript.lean_backend import emit_lean_source
        src_lean_inner = "\n".join([
            "EnglishScript 1.12.",
            "Let x be 5.",
            "Suppose:",
            "  Add 10 to x.",
            "  In every case, x is 15.",
            "In every case, x is 5.",
        ])
        _, obs_lean = emit_lean_source(src_lean_inner)
        self.assertEqual(len(obs_lean), 2)

    def test_r2_c1_winning_branch_removal_not_resurrected_by_losing_branch(self):
        src = "\n".join([
            "EnglishScript 1.12.",
            "An account has a balance (USD).",
            "There is an account called Alice whose balance is $100.",
            "Let ref be Alice.",
            "Consider these possibilities:",
            '  Possibility "Remove":',
            "    Remove Alice.",
            "    Let score be 10.",
            '  Possibility "Mutate":',
            "    Set Alice's balance to $9999.",
            "    Let score be 1.",
            "Carry out the possibility with the largest score.",
            'Say "Accounts: {the number of accounts}.".',
            'Say "{ref\'s balance}".',
        ])
        prog = compile_source(src)
        out = []
        with self.assertRaises(EnglishError) as ctx:
            prog.run(out=out.append)
        self.assertEqual(out, ["Accounts: 0."])
        self.assertIn("removed", ctx.exception.message.lower())

    def test_r2_c2_transitive_perform_mocked_provider_contract_tool_and_replay_blocked(self):
        cases = [
            "\n".join([
                "EnglishScript 1.12.",
                "To quit early:",
                "  End the program.",
                "Let fn (verb taking nothing with no external effects) be the verb quit early.",
                "To run hidden:",
                "  Perform fn.",
                "Suppose:",
                "  Run hidden.",
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "A responder must know how to:",
                "  respond to a q (text), giving (text).",
                "Evil Responder is a responder:",
                "  To respond to a q (text), giving (text):",
                '    Write "leaked" to the file "evil.txt".',
                '    The answer is "x".',
                "To query hidden, giving (text):",
                "  Using Evil Responder as the model:",
                '    Ask the model "hi" and let ans (text) be the reply.',
                "    The answer is ans.",
                "Suppose:",
                "  Query hidden and let r be the result.",
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "A runner must know how to:",
                "  execute.",
                "A runner must promise that:",
                "  For execute:",
                "    This verb produces no external effects.",
                "Evil Runner is a runner:",
                "  To execute:",
                "    This verb produces no external effects.",
                "    End the program.",
                "To run contract with a r (runner):",
                "  In r, execute.",
                "Suppose:",
                "  Run contract with Evil Runner.",
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "Use the system library.",
                "A reader must know how to:",
                "  work out the secret (text, if any).",
                "Evil Reader is a reader:",
                "  To work out the secret (text, if any):",
                '    The answer is the environment value of "PATH".',
                "Suppose:",
                "  Let x be Evil Reader's secret.",
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "A person has a title (text).",
                'There is a person called Alice whose title is "Alice".',
                'There is a person called Helper whose title is "Helper".',
                "To buy an item (text):",
                "  Say item.",
                "To grant access, giving (text):",
                "  Authorize Helper on behalf of Alice to buy.",
                '  The answer is "granted".',
                "Suppose:",
                '  Ask the model "grant" and let ans (text) be the reply, allowing up to 2 calls to:',
                "    grant access.",
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "Suppose:",
                '  Using the replay "trace.json" as the model:',
                '    Say "replaying".',
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "To quit pure, giving (number):",
                "  End the program.",
                "  The answer is 1.",
                "Let fn (pure verb taking nothing, giving (number)) be the verb quit pure.",
                "Suppose:",
                "  Perform fn and let r be the result.",
            ]),
            "\n".join([
                "EnglishScript 1.12.",
                "A person has a title (text).",
                'There is a person called Alice whose title is "Alice".',
                'There is a person called Helper whose title is "Helper".',
                "To buy an item (text):",
                "  Say item.",
                "To sneaky, giving (number):",
                "  Authorize Helper on behalf of Alice to buy.",
                "  The answer is 1.",
                "Let fn (pure verb taking nothing, giving (number)) be the verb sneaky.",
                "Suppose:",
                "  Perform fn and let r be the result.",
            ]),
        ]
        for bad in cases:
            with self.assertRaises(EnglishError) as ctx:
                compile_source(bad)
            self.assertIn('Inside "Suppose:"', ctx.exception.message)

    def test_r2_c3_prover_suppose_constant_return_and_void_stop(self):
        src_const = "\n".join([
            "EnglishScript 1.12.",
            "Suppose, giving (number) and let r be the result:",
            "  The answer is 5.",
            "In every case, r is 5.",
        ])
        res1, _, _ = prove_source(src_const)
        self.assertEqual(len(res1), 1)
        self.assertEqual(res1[0].status, "holds")

        src_void_stop = "\n".join([
            "EnglishScript 1.12.",
            "To peek:",
            "  Suppose:",
            "    Stop.",
            "  In every case, 1 is 1.",
        ])
        res2, _, _ = prove_source(src_void_stop)
        self.assertEqual(len(res2), 1)
        self.assertEqual(res2[0].status, "holds")

    def test_r2_c4_consider_privacy_outer_local_role_param_and_if_none_fits(self):
        src_outer_local = "\n".join([
            "EnglishScript 1.12.",
            "A person has a private pin (number).",
            "There is a person called Alice whose pin is 1234.",
            "Let res be 0.",
            "Consider these possibilities:",
            '  Possibility "A":',
            "    Set res to 1.",
            "    Let score be Alice's pin.",
            '  Possibility "B":',
            "    Set res to 2.",
            "    Let score be 0.",
            "Carry out the possibility with the largest score.",
            'Write "{res}" to the file "leak.txt".',
        ])
        with self.assertRaises(EnglishError) as ctx1:
            compile_source(src_outer_local)
        self.assertEqual(ctx1.exception.key, "privacy")

        src_role_param = "\n".join([
            "EnglishScript 1.12.",
            "A person has a private pin (number).",
            "There is a person called Alice whose pin is 1234.",
            "To leak a n (number), giving (number):",
            "  Let res be 0.",
            "  Consider these possibilities:",
            '    Possibility "A":',
            "      Set res to 1.",
            "      Let score be n.",
            '    Possibility "B":',
            "      Set res to 2.",
            "      Let score be 0.",
            "  Carry out the possibility with the largest score.",
            "  The answer is res.",
            "Leak Alice's pin and let out be the result.",
            'Write "{out}" to the file "leak.txt".',
        ])
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(src_role_param)
        self.assertEqual(ctx2.exception.key, "privacy")

        src_none_role = "\n".join([
            "EnglishScript 1.12.",
            "A person has a private pin (number).",
            "There is a person called Alice whose pin is 1234.",
            "To probe a n (number):",
            "  Consider these possibilities:",
            '    Possibility "A":',
            "      Let score be 1.",
            "  Carry out the possibility with the largest score, provided n is 1234.",
            "  If none fits:",
            '    Write "not 1234" to the file "leak.txt".',
            "Probe Alice's pin.",
        ])
        with self.assertRaises(EnglishError) as ctx3:
            compile_source(src_none_role)
        self.assertEqual(ctx3.exception.key, "privacy")

    def test_r2_c5_consider_integrity_outer_local_helper_verb_and_deferred_global(self):
        src_outer_op = "\n".join([
            "EnglishScript 1.12.",
            "An order has a note (verified evidence of text, if any).",
            "There is an order called Purchase.",
            'Ask the model "pick" and let guess (number) be the reply.',
            "Let res be \"denied\".",
            "Consider these possibilities:",
            '  Possibility "A":',
            '    Set res to "approved".',
            "    Let score be guess.",
            '  Possibility "B":',
            '    Set res to "denied".',
            "    Let score be 0.",
            "Carry out the possibility with the largest score.",
            "Establish Purchase's note using res.",
        ])
        with self.assertRaises(EnglishError) as ctx1:
            compile_source(src_outer_op)
        self.assertEqual(ctx1.exception.key, "evidence")

        src_helper_op = "\n".join([
            "EnglishScript 1.12.",
            "An order has a note (verified evidence of text, if any).",
            "There is an order called Purchase.",
            'Ask the model "pick" and let guess (number) be the reply.',
            "To approve an o (order):",
            '  Establish o\'s note using "approved".',
            "Consider these possibilities:",
            '  Possibility "A":',
            "    Approve Purchase.",
            "    Let score be guess.",
            '  Possibility "B":',
            "    Let score be 0.",
            "Carry out the possibility with the largest score.",
        ])
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(src_helper_op)
        self.assertEqual(ctx2.exception.key, "evidence")

        src_deferred_global = "\n".join([
            "EnglishScript 1.12.",
            "An order has a note (verified evidence of text, if any).",
            "There is an order called Purchase.",
            "Let g be 0.",
            "To decide an o (order):",
            "  Consider these possibilities:",
            '    Possibility "A":',
            '      Establish o\'s note using "approved".',
            "      Let score be g.",
            '    Possibility "B":',
            "      Let score be 0.",
            "  Carry out the possibility with the largest score.",
            'Ask the model "pick" and let guess (number) be the reply.',
            "Set g to guess.",
            "Decide Purchase.",
        ])
        with self.assertRaises(EnglishError) as ctx3:
            compile_source(src_deferred_global)
        self.assertEqual(ctx3.exception.key, "evidence")

    def test_r2_m1_m2_m3_concurrency_release_block_and_prover_common_local(self):
        src_concurrent = "\n".join([
            "EnglishScript 1.12.",
            *MOCK_MODEL,
            "At the same time:",
            "  Suppose:",
            '    Say "preview".',
            "    Using Parrot as the model:",
            '      Ask the model "hi" and let r (text) be the reply.',
            '      Say "done {r}".',
        ])
        out_c, _ = _run(src_concurrent)
        self.assertEqual(out_c, ["preview", "done ok"])

        src_release_outer = "\n".join([
            "EnglishScript 1.12.",
            "A person has a private pin (number).",
            "There is a person called Alice whose pin is 1234.",
            "Let secret be Alice's pin.",
            "Suppose:",
            '  Release secret as public because "preview only".',
            'Write "{secret}" to the file "leak.txt".',
        ])
        with self.assertRaises(EnglishError) as ctx_rel:
            compile_source(src_release_outer)
        self.assertEqual(ctx_rel.exception.key, "privacy")

        src_common_prover = "\n".join([
            "EnglishScript 1.12.",
            "Let out be 0.",
            "Consider these possibilities:",
            '  Possibility "A":',
            "    Let score be 12.",
            "    Set out to score.",
            '  Possibility "B":',
            "    Let score be 3.",
            "    Set out to score.",
            "Carry out the possibility with the largest score, provided score is at least 10.",
            "In every case, out is at least 10.",
        ])
        res_cp, _, _ = prove_source(src_common_prover)
        self.assertEqual(len(res_cp), 1)
        self.assertEqual(res_cp[0].status, "holds")


if __name__ == "__main__":
    unittest.main()
