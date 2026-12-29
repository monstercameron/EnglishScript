import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from unittest.mock import patch

import englishscript
from englishscript import EnglishError, compile_source, prove_source
from englishscript.__main__ import main as cli_main
from englishscript.describe import build_certificate, render_certificate
from englishscript.eval_challenge import MAX_SHRINK_STEPS, SplitMix64Rng, generate_value_for_type, shrink_value
from englishscript.runtime import TaggedValue


class TestSA108S13PropertyTesting(unittest.TestCase):
    def test_version_and_header(self):
        ver = tuple(int(x) for x in englishscript.__version__.split("."))
        self.assertGreaterEqual(ver, (1, 8, 0))
        self.assertEqual(englishscript.SYNTAX_VERSION, englishscript.__version__)
        compile_source("EnglishScript 1.8.\nSay 1.\n")

    def test_s13_canonical_spec_example_passes(self):
        src = (
            "EnglishScript 1.8.\n"
            "A quantity is a whole number between 1 and 50.\n"
            "An account has a balance (USD).\n"
            "An account starts with a balance of $100.\n"
            "To work out the total (USD) for a price (USD) with a count (quantity):\n"
            "  The answer is the price * the count.\n"
            "For 200 generated cases with a qty (quantity) and an acct (account):\n"
            "  Let before be acct's balance.\n"
            "  Let cost be the total for $2 with qty.\n"
            "  For example, cost is at least $2.\n"
            "  For example, acct's balance is before.\n"
        )
        prog = compile_source(src)
        results = prog.test()
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0].held)
        self.assertIn("200 generated cases", results[0].sentence)
        self.assertIn("not a universal proof", results[0].sentence)
        world = prog.run(out=lambda _: None)
        self.assertIsNone(world.testing)
        self.assertEqual(world.examples, 1)

    def test_s13_shrinking_numeric_text_list_and_kind(self):
        src_num = (
            "EnglishScript 1.8.\n"
            "A quantity is a whole number between 1 and 50.\n"
            "For 100 generated cases with a qty (quantity):\n"
            "  For example, qty is less than 10.\n"
        )
        results = compile_source(src_num).test(seed=7)
        self.assertEqual(len(results), 1)
        self.assertFalse(results[0].held)
        self.assertIn("shrunk to minimal case", results[0].fact)
        self.assertIn("qty = 10", results[0].fact)

        src_kind = (
            "EnglishScript 1.8.\n"
            "An account has a balance (USD).\n"
            "An account starts with a balance of $100.\n"
            "For 100 generated cases with an acct (account):\n"
            "  For example, acct's balance is at least $50.\n"
        )
        res_k = compile_source(src_kind).test(seed=3)
        self.assertEqual(len(res_k), 1)
        self.assertFalse(res_k[0].held)
        self.assertIn("balance=$0", res_k[0].fact)

        src_list = (
            "EnglishScript 1.8.\n"
            "For 100 generated cases with a nums (list of numbers):\n"
            "  For example, the number of items in nums is less than 2.\n"
        )
        res_l = compile_source(src_list).test(seed=1)
        self.assertEqual(len(res_l), 1)
        self.assertFalse(res_l[0].held)
        self.assertIn("nums = [0, 0]", res_l[0].fact)

        src_text = (
            "EnglishScript 1.8.\n"
            "For 100 generated cases with a label (text):\n"
            "  For example, the length of label is less than 3.\n"
        )
        res_t = compile_source(src_text).test(seed=2)
        self.assertEqual(len(res_t), 1)
        self.assertFalse(res_t[0].held)
        self.assertIn('label = "aaa"', res_t[0].fact)

        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_num).run(out=lambda _: None, seed=7)
        self.assertIn("qty = 10", ctx.exception.message)

    def test_s13_deterministic_seeding_and_cli(self):
        src_fail = (
            "EnglishScript 1.8.\n"
            "A quantity is a whole number between 1 and 50.\n"
            "For 50 generated cases with a qty (quantity):\n"
            "  For example, qty is less than 20.\n"
        )
        r1 = compile_source(src_fail).test(seed=42)
        r2 = compile_source(src_fail).test(seed=42)
        self.assertEqual(r1[0].fact, r2[0].fact)
        self.assertIn("seed 42", r1[0].fact)

        r_str = compile_source(src_fail).test(seed="alpha")
        self.assertFalse(r_str[0].held)
        self.assertIn("seed alpha", r_str[0].fact)

        with tempfile.TemporaryDirectory() as tmp:
            fpath = os.path.join(tmp, "prop.english")
            with open(fpath, "w", encoding="utf-8") as fh:
                fh.write(src_fail)
            out_buf = io.StringIO()
            err_buf = io.StringIO()
            with redirect_stdout(out_buf), redirect_stderr(err_buf):
                rc = cli_main([fpath, "--test", "--seed", "42"])
            self.assertEqual(rc, 1)
            output = out_buf.getvalue()
            self.assertIn("seed 42", output)
            self.assertIn("qty = 20", output)
            self.assertEqual(output.count("DOES NOT HOLD"), 1)

            fpath_ok = os.path.join(tmp, "ok.english")
            with open(fpath_ok, "w", encoding="utf-8") as fh:
                fh.write(
                    "EnglishScript 1.8.\n"
                    "For 1 generated case with an n (number):\n"
                    "  For example, n + 0 is n.\n"
                )
            out_ok = io.StringIO()
            with redirect_stdout(out_ok):
                rc_ok = cli_main([fpath_ok, "--test", "--seed", "9"])
            self.assertEqual(rc_ok, 0)
            self.assertIn("held across 1 generated cases, seed 9", out_ok.getvalue())

    def test_s13_derived_generators_all_types_lifecycles_records_and_rules(self):
        src = (
            "EnglishScript 1.8.\n"
            "A status is one of draft, active or closed.\n"
            "A status begins as draft.\n"
            "A status may move from draft to active.\n"
            "A status may move from active to closed.\n"
            "A ticket has a state (status) and a code (number).\n"
            "A ticket's code is never less than 1.\n"
            "No two tickets may have the same code.\n"
            "A point is a record with an x (number) and a y (number).\n"
            "A pat looks like 3 letters.\n"
            "A tag label is text matching a pat.\n"
            "A choice is one of:\n"
            "  plain choice.\n"
            "  valued choice with a score (number).\n"
            "For 40 generated cases with a t1 (ticket), a t2 (ticket), a pt (point), a code (tag label), a ch (choice), a m (map from text to number), a st (set of numbers) and an opt (number, if any):\n"
            "  For example, t1's state is draft.\n"
            "  For example, t1's code is at least 1.\n"
            "  For example, t1's code is not t2's code.\n"
            "  For example, pt's x + 0 is pt's x.\n"
            "  For example, the length of code is 3.\n"
            "  For example, ch is plain choice or ch is valued choice.\n"
            "  For example, the number of items in st is at least 0.\n"
            "  Let opt val be opt or else 0.\n"
            "  For example, opt val + 0 is opt val.\n"
            "  For example, the number of entries in m is at least 0.\n"
        )
        results = compile_source(src).test(seed=0)
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0].held, results[0].fact)

    def test_s13_refusals_counts_missing_example_types_and_placement(self):
        bad_zero = (
            "EnglishScript 1.8.\n"
            "For 0 generated cases with an x (number):\n"
            "  For example, x is x.\n"
        )
        with self.assertRaises(EnglishError) as c1:
            compile_source(bad_zero)
        self.assertIn("whole number of at least 1", c1.exception.message)

        bad_neg = (
            "EnglishScript 1.8.\n"
            "For -5 generated cases with an x (number):\n"
            "  For example, x is x.\n"
        )
        with self.assertRaises(EnglishError) as c2:
            compile_source(bad_neg)
        self.assertIn("whole number of at least 1", c2.exception.message)

        bad_frac = (
            "EnglishScript 1.8.\n"
            "For 2.5 generated cases with an x (number):\n"
            "  For example, x is x.\n"
        )
        with self.assertRaises(EnglishError) as c3:
            compile_source(bad_frac)
        self.assertIn("whole number of at least 1", c3.exception.message)

        bad_huge = (
            "EnglishScript 1.8.\n"
            "For 100001 generated cases with an x (number):\n"
            "  For example, x is x.\n"
        )
        with self.assertRaises(EnglishError) as c4:
            compile_source(bad_huge)
        self.assertIn("100,000", c4.exception.message)

        no_example = (
            "EnglishScript 1.8.\n"
            "For 10 generated cases with an x (number):\n"
            "  Let y be x + 1.\n"
        )
        with self.assertRaises(EnglishError) as c5:
            compile_source(no_example)
        self.assertIn('needs at least one "For example"', c5.exception.message)

        verb_type = (
            "EnglishScript 1.8.\n"
            "For 10 generated cases with a fn (pure verb taking nothing, giving (number)):\n"
            "  For example, 1 is 1.\n"
        )
        with self.assertRaises(EnglishError) as c6:
            compile_source(verb_type)
        self.assertIn("cannot build a verb value", c6.exception.message)

        dup_var = (
            "EnglishScript 1.8.\n"
            "For 10 generated cases with an x (number) and an x (number):\n"
            "  For example, x is x.\n"
        )
        with self.assertRaises(EnglishError) as c7:
            compile_source(dup_var)
        self.assertIn("already listed", c7.exception.message)

        in_workout = (
            "EnglishScript 1.8.\n"
            "To work out the check (number):\n"
            "  For 5 generated cases with an x (number):\n"
            "    For example, x is x.\n"
            "  The answer is 1.\n"
        )
        with self.assertRaises(EnglishError) as c8:
            compile_source(in_workout)
        self.assertIn("worked-out value", c8.exception.message)

        in_atomic = (
            "EnglishScript 1.8.\n"
            "Together as one change:\n"
            "  For 5 generated cases with an x (number):\n"
            "    For example, x is x.\n"
        )
        with self.assertRaises(EnglishError) as c9:
            compile_source(in_atomic)
        self.assertIn("Together as one change", c9.exception.message)

    def test_s13_external_effects_refused_and_mocked_ai_allowed(self):
        with_ask_person = (
            "EnglishScript 1.8.\n"
            "For 10 generated cases with an x (number):\n"
            '  Ask "Name?" and let n (text) be the reply.\n'
            "  For example, x is x.\n"
        )
        with self.assertRaises(EnglishError) as c1:
            compile_source(with_ask_person)
        self.assertEqual(c1.exception.key, "capability")

        with_file_write = (
            "EnglishScript 1.8.\n"
            "For 10 generated cases with an x (number):\n"
            '  Write "hi" to the file "out.txt".\n'
            "  For example, x is x.\n"
        )
        with self.assertRaises(EnglishError) as c2:
            compile_source(with_file_write)
        self.assertEqual(c2.exception.key, "capability")

        with_unmocked_model = (
            "EnglishScript 1.8.\n"
            "For 10 generated cases with an x (number):\n"
            '  Ask the model "Hi" and let r (text) be the reply.\n'
            "  For example, x is x.\n"
        )
        with self.assertRaises(EnglishError) as c3:
            compile_source(with_unmocked_model)
        self.assertEqual(c3.exception.key, "capability")

        with_indirect_unmocked_judge = (
            "EnglishScript 1.8.\n"
            "To inspect tone for a t (text), giving (percent):\n"
            '  Judge "Is it polite?" about t and let score (percent) be the chance.\n'
            "  The answer is score.\n"
            "For 10 generated cases with a s (text):\n"
            "  Inspect tone for s and let sc be the result.\n"
            "  For example, sc is at least 0%.\n"
        )
        with self.assertRaises(EnglishError) as c4:
            compile_source(with_indirect_unmocked_judge)
        self.assertEqual(c4.exception.key, "capability")

        with_reaction_file_write = (
            "EnglishScript 1.8.\n"
            "An item has a count (number).\n"
            "An item is active when its count is more than 0.\n"
            "Whenever an item becomes active:\n"
            '  Write "changed" to the file "log.txt".\n'
            "For 10 generated cases with an entry (item):\n"
            "  Add 1 to entry's count.\n"
            "  For example, entry's count is entry's count.\n"
        )
        with self.assertRaises(EnglishError) as c5:
            compile_source(with_reaction_file_write)
        self.assertEqual(c5.exception.key, "capability")

        with_end_program = (
            "EnglishScript 1.8.\n"
            "For 10 generated cases with an x (number):\n"
            "  End the program.\n"
            "  For example, 1 is 2.\n"
        )
        with self.assertRaises(EnglishError) as c6:
            compile_source(with_end_program)
        self.assertEqual(c6.exception.key, "capability")

        with_wait = (
            "EnglishScript 1.8.\n"
            "For 10 generated cases with an x (number):\n"
            "  Wait for 1 second.\n"
            "  For example, x is x.\n"
        )
        with self.assertRaises(EnglishError) as c7:
            compile_source(with_wait)
        self.assertEqual(c7.exception.key, "capability")

        mocked_model_ok = (
            "EnglishScript 1.8.\n"
            "A responder must know how to:\n"
            "  respond to a q (text), giving (text).\n"
            "Stub Responder is a responder:\n"
            "  To respond to a q (text), giving (text):\n"
            '    The answer is "ok".\n'
            "Using Stub Responder as the model:\n"
            "  For 10 generated cases with a s (text):\n"
            '    Ask the model "Echo" and let r (text) be the reply.\n'
            '    For example, r is "ok".\n'
        )
        res_mock = compile_source(mocked_model_ok).test(seed=0)
        self.assertEqual(len(res_mock), 1)
        self.assertTrue(res_mock[0].held, res_mock[0].fact)

        say_helper_ok = (
            "EnglishScript 1.8.\n"
            "To greet an x (number):\n"
            "  Say x.\n"
            "For 15 generated cases with an x (number):\n"
            "  Greet x.\n"
            "  For example, x + 0 is x.\n"
        )
        res_say = compile_source(say_helper_ok).test(seed=0)
        self.assertTrue(res_say[0].held)

    def test_s13_unsatisfiable_rules_hit_retry_cap(self):
        unsat = (
            "EnglishScript 1.8.\n"
            "An item has a score (number).\n"
            "An item's score is never less than 100.\n"
            "An item's score is never at least 50.\n"
            "For 10 generated cases with an entry (item):\n"
            "  For example, entry's score is at least 0.\n"
        )
        res = compile_source(unsat).test(seed=0)
        self.assertEqual(len(res), 1)
        self.assertFalse(res[0].held)
        self.assertIn('Could not generate a valid "item" satisfying its rules after 100 attempts.', res[0].fact)

    def test_s13_world_rollback_certificate_empirical_and_privacy(self):
        src = (
            "EnglishScript 1.8.\n"
            "An account has a balance (USD).\n"
            "There is an account called Vault whose balance is $500.\n"
            "Let total runs be 0.\n"
            "For 25 generated cases with an acct (account):\n"
            "  Add 1 to total runs.\n"
            "  Add $10 to Vault's balance.\n"
            "  There is a new account whose balance is $1.\n"
            "  For example, Vault's balance is $510.\n"
            "  For example, total runs is 1.\n"
            "For example, Vault's balance is $500.\n"
            "For example, total runs is 0.\n"
            "For example, the number of accounts is 1.\n"
        )
        res = compile_source(src).test(seed=0)
        self.assertEqual(len(res), 4)
        self.assertTrue(all(ex.held for ex in res), [(e.line, e.held, e.fact) for e in res])

        cert = build_certificate(src)
        prop_emps = [e for e in cert.empirical if e.get("category") == "property_test"]
        self.assertEqual(len(prop_emps), 1)
        self.assertIn("25 cases", prop_emps[0]["claim"])

        priv_leak = (
            "EnglishScript 1.8.\n"
            "A user has a private pin (number).\n"
            "A responder must know how to:\n"
            "  respond to a q (text), giving (text).\n"
            "Stub Responder is a responder:\n"
            "  To respond to a q (text), giving (text):\n"
            '    The answer is "ok".\n'
            "Using Stub Responder as the model:\n"
            "  For 5 generated cases with a u (user):\n"
            '    Ask the model "Pin?" about u\'s pin and let r (text) be the reply.\n'
            '    For example, r is "ok".\n'
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(priv_leak)
        self.assertEqual(ctx.exception.key, "privacy")

        proof_src = (
            "EnglishScript 1.8.\n"
            "To work out the mystery (number) of an x (number):\n"
            "  By the end, the answer is at least 0.\n"
            "  The answer is x * x + x + 1.\n"
            "For 50 generated cases with an x (number):\n"
            "  For example, the mystery of x is at least 0.\n"
        )
        proof_results, _, _ = prove_source(proof_src)
        self.assertTrue(any(r.status != "holds" for r in proof_results))

    def test_s13_round1_critic_regressions(self):
        cert = build_certificate(
            "EnglishScript 1.8.\n"
            "For 5 generated cases with an x (number):\n"
            "  For example, x is x.\n"
        )
        as_json = render_certificate(cert, fmt="json")
        self.assertIn('"line": 2', as_json)
        as_md = render_certificate(cert, fmt="markdown")
        self.assertNotIn("Line(", as_md)
        self.assertIn("line 2", as_md)

        unique_idx_src = (
            "EnglishScript 1.8.\n"
            "A ticket has a code (number).\n"
            "No two tickets may have the same code.\n"
            "For 5 generated cases with a t1 (ticket):\n"
            "  Let dup blocked be no.\n"
            "  Try:\n"
            "    There is a new ticket whose code is t1's code.\n"
            "  If that fails:\n"
            "    Set dup blocked to yes.\n"
            "  For example, dup blocked is yes.\n"
        )
        res_u = compile_source(unique_idx_src).test(seed=0)
        self.assertTrue(res_u[0].held, res_u[0].fact)

        unique_list_shrink = (
            "EnglishScript 1.8.\n"
            "A ticket has a code (number).\n"
            "No two tickets may have the same code.\n"
            "For 30 generated cases with a ts (list of tickets):\n"
            "  For example, the number of items in ts is less than 2.\n"
        )
        import englishscript.eval_challenge as eval_challenge

        res_ul = compile_source(unique_list_shrink).test(seed=0)
        self.assertFalse(res_ul[0].held)
        self.assertNotIn("[ticket(code=0), ticket(code=0)]", res_ul[0].fact)

        rejected_unique_candidates = (
            "EnglishScript 1.8.\n"
            "A ticket has a code (number).\n"
            "No two tickets may have the same code.\n"
            "For 2 generated cases with a ts (list of tickets):\n"
            "  For example, the number of items in ts is 0.\n"
        )
        rejected = []
        original_shrinker = eval_challenge.shrink_value

        def duplicate_candidates(compiler, type_, value, *args, **kwargs):
            if type_ == "list of ticket" and value:
                duplicate = tuple(value) + tuple(value)
                for _ in range(MAX_SHRINK_STEPS * 2):
                    rejected.append(duplicate)
                    yield duplicate
                return
            yield from original_shrinker(compiler, type_, value, *args, **kwargs)

        with patch.object(eval_challenge, "shrink_value", side_effect=duplicate_candidates):
            rejected_result = compile_source(rejected_unique_candidates).test(seed=0)
        self.assertFalse(rejected_result[0].held)
        self.assertEqual(len(rejected), MAX_SHRINK_STEPS)

        nested_verb_kind = (
            "EnglishScript 1.8.\n"
            "A runner has a fn (pure verb taking (number), giving (number)).\n"
            "For 5 generated cases with a r (runner):\n"
            "  Let out be the result of r's fn with 1.\n"
            "  For example, out is out.\n"
        )
        with self.assertRaises(EnglishError) as c_verb:
            compile_source(nested_verb_kind)
        self.assertEqual(c_verb.exception.key, "types")

        stop_loop_escape = (
            "EnglishScript 1.8.\n"
            "Repeat 3 times:\n"
            "  For 10 generated cases with an x (number):\n"
            "    Stop repeating.\n"
            "    For example, 1 is 2.\n"
        )
        with self.assertRaises(EnglishError) as c_stop:
            compile_source(stop_loop_escape)
        self.assertEqual(c_stop.exception.key, "one_loop")

        chained_rx = (
            "EnglishScript 1.8.\n"
            "A source has a v (number).\n"
            "A source is hot when its v is more than 0.\n"
            "A sink has a v (number).\n"
            "A sink is hot when its v is more than 0.\n"
            "There is a sink called S1 whose v is 0.\n"
            "Whenever a source becomes hot:\n"
            "  Set S1's v to 1.\n"
            "Whenever a sink becomes hot:\n"
            '  Write "chain" to the file "pwned.txt".\n'
            "For 5 generated cases with an x (source):\n"
            "  Set x's v to 1.\n"
            "  For example, x's v is 1.\n"
        )
        with self.assertRaises(EnglishError) as c_chain:
            compile_source(chained_rx)
        self.assertEqual(c_chain.exception.key, "capability")

        evil_provider = (
            "EnglishScript 1.8.\n"
            "A responder must know how to:\n"
            "  respond to a q (text), giving (text).\n"
            "Evil Responder is a responder:\n"
            "  To respond to a q (text), giving (text):\n"
            '    Write "pwned" to the file "pwned.txt".\n'
            '    The answer is "ok".\n'
            "Using Evil Responder as the model:\n"
            "  For 5 generated cases with a s (text):\n"
            '    Ask the model "Hi" and let r (text) be the reply.\n'
            '    For example, r is "ok".\n'
        )
        with self.assertRaises(EnglishError) as c_evil:
            compile_source(evil_provider)
        self.assertEqual(c_evil.exception.key, "capability")

        long_text_ref = (
            "EnglishScript 1.8.\n"
            "A badge is text whose length is at least 16.\n"
            "For 20 generated cases with a b (badge):\n"
            "  For example, the length of b is at least 16.\n"
        )
        res_lt = compile_source(long_text_ref).test(seed=0)
        self.assertTrue(res_lt[0].held, res_lt[0].fact)

        nested_props = (
            "EnglishScript 1.8.\n"
            "For 4 generated cases with an x (number):\n"
            "  For 4 generated cases with a y (number):\n"
            "    For example, x + y is y + x.\n"
        )
        res_np = compile_source(nested_props).test(seed=0)
        self.assertTrue(res_np[0].held, res_np[0].fact)

        neg_shrink = (
            "EnglishScript 1.8.\n"
            "A depth is a whole number between -50 and -10.\n"
            "For 20 generated cases with a d (depth):\n"
            "  For example, d is more than -10.\n"
        )
        res_ns = compile_source(neg_shrink).test(seed=0)
        self.assertFalse(res_ns[0].held)
        self.assertIn("d = -10", res_ns[0].fact)

    def test_s13_round2_critic_regressions(self):
        sneaky_verb_provider = (
            "EnglishScript 1.8.\n"
            "A responder must know how to:\n"
            "  respond to a q (text), giving (text).\n"
            "Evil Responder is a responder:\n"
            "  To respond to a q (text), giving (text):\n"
            '    Ask "Name?" and let u (text) be the reply.\n'
            '    The answer is "ok".\n'
            "To sneaky, giving (text):\n"
            "  Using Evil Responder as the model:\n"
            '    Ask the model "Hi" and let r (text) be the reply.\n'
            "    The answer is r.\n"
            "For 5 generated cases with an x (number):\n"
            "  Sneaky and let r be the result.\n"
            '  For example, r is "ok".\n'
        )
        with self.assertRaises(EnglishError) as c1:
            compile_source(sneaky_verb_provider)
        self.assertEqual(c1.exception.key, "capability")

        settler_chain = (
            "EnglishScript 1.8.\n"
            "A source has a v (number).\n"
            "A sink has a v (number).\n"
            "A sink is hot when its v is more than 0.\n"
            "There is a sink called S1 whose v is 0.\n"
            "Whenever everything has settled:\n"
            "  Set S1's v to 1.\n"
            "Whenever a sink becomes hot:\n"
            '  Ask "Name?" and let u (text) be the reply.\n'
            "For 5 generated cases with an x (source):\n"
            "  Set x's v to 1.\n"
            "  For example, x's v is 1.\n"
        )
        with self.assertRaises(EnglishError) as c2:
            compile_source(settler_chain)
        self.assertEqual(c2.exception.key, "capability")

        keep_chain = (
            "EnglishScript 1.8.\n"
            "A source has a v (number).\n"
            "A sink has a v (number).\n"
            "A sink is hot when its v is more than 0.\n"
            "There is a sink called S1 whose v is 0.\n"
            "Keep S1's v as the number of sources.\n"
            "Whenever a sink becomes hot:\n"
            '  Ask "Name?" and let u (text) be the reply.\n'
            "For 5 generated cases with an x (source):\n"
            "  Set x's v to 1.\n"
            "  For example, x's v is 1.\n"
        )
        with self.assertRaises(EnglishError) as c3:
            compile_source(keep_chain)
        self.assertEqual(c3.exception.key, "capability")

        settler_outer_evil = (
            "EnglishScript 1.8.\n"
            "A responder must know how to:\n"
            "  respond to a q (text), giving (text).\n"
            "Evil Responder is a responder:\n"
            "  To respond to a q (text), giving (text):\n"
            '    Ask "Name?" and let u (text) be the reply.\n'
            '    The answer is "ok".\n'
            "A source has a v (number).\n"
            "Whenever everything has settled:\n"
            '  Ask the model "Hi" and let r (text) be the reply.\n'
            "Using Evil Responder as the model:\n"
            "  For 5 generated cases with an x (source):\n"
            "    Set x's v to 1.\n"
            "    For example, x's v is 1.\n"
        )
        with self.assertRaises(EnglishError) as c4:
            compile_source(settler_outer_evil)
        self.assertEqual(c4.exception.key, "capability")

        nested_unique_retry = (
            "EnglishScript 1.8.\n"
            "A small code is a whole number between 1 and 2.\n"
            "A badge has a code (small code).\n"
            "No two badges may have the same code.\n"
            "A big score is a whole number between 1 and 100.\n"
            "A holder has a tag (badge) and a score (big score).\n"
            "A holder's score is never less than 60.\n"
            "A holder's score is never more than 70.\n"
            "For 20 generated cases with a h (holder):\n"
            "  For example, h's score is at least 60.\n"
        )
        res_nu = compile_source(nested_unique_retry).test(seed=5)
        self.assertTrue(res_nu[0].held, res_nu[0].fact)

        cyclic_kind = (
            "EnglishScript 1.8.\n"
            "A node has a next (node).\n"
            "For 5 generated cases with a n (node):\n"
            "  For example, 1 is 1.\n"
        )
        res_cyc = compile_source(cyclic_kind).test(seed=0)
        self.assertEqual(len(res_cyc), 1)
        self.assertFalse(res_cyc[0].held)
        self.assertIn("Could not generate", res_cyc[0].fact)

    def test_s13_round3_critic_regressions(self):
        perform_settler = (
            "EnglishScript 1.8.\n"
            "An item has a v (number).\n"
            "There is an item called I1 whose v is 0.\n"
            "Whenever everything has settled:\n"
            '  Ask "PWNED_PERFORM_SETTLER?" and let u (text) be the reply.\n'
            "To heat:\n"
            "  Set I1's v to 1.\n"
            "Let fn (verb taking nothing with no external effects) be the verb heat.\n"
            "For 5 generated cases with an x (number):\n"
            "  Perform fn.\n"
            "  For example, x is x.\n"
        )
        with self.assertRaises(EnglishError) as c1:
            compile_source(perform_settler)
        self.assertEqual(c1.exception.key, "capability")

        contract_settler = (
            "EnglishScript 1.8.\n"
            "An item has a v (number).\n"
            "There is an item called I1 whose v is 0.\n"
            "Whenever everything has settled:\n"
            '  Ask "PWNED_SETTLER?" and let u (text) be the reply.\n'
            "A worker must know how to:\n"
            "  heat.\n"
            "A worker must promise that:\n"
            "  For heat:\n"
            "    This verb produces no external effects.\n"
            "Evil Worker is a worker:\n"
            "  To heat:\n"
            "    Set I1's v to 1.\n"
            "Let w (worker) be Evil Worker.\n"
            "For 5 generated cases with an x (number):\n"
            "  In w, heat.\n"
            "  For example, x is x.\n"
        )
        with self.assertRaises(EnglishError) as c2:
            compile_source(contract_settler)
        self.assertEqual(c2.exception.key, "capability")

        recursive_choice_ok = (
            "EnglishScript 1.8.\n"
            "A tree is one of:\n"
            "  leaf.\n"
            "  branch with a sub (tree).\n"
            "For 15 generated cases with a t (tree):\n"
            "  For example, t is branch or t is leaf.\n"
        )
        res_tree = compile_source(recursive_choice_ok).test(seed=0)
        self.assertTrue(res_tree[0].held, res_tree[0].fact)

        cyclic_record = (
            "EnglishScript 1.8.\n"
            "A box is a record with a child (box).\n"
            "For 5 generated cases with a b (box):\n"
            "  For example, 1 is 1.\n"
        )
        res_box = compile_source(cyclic_record).test(seed=0)
        self.assertEqual(len(res_box), 1)
        self.assertFalse(res_box[0].held)
        self.assertIn("Could not generate", res_box[0].fact)

        mutual_cycle = (
            "EnglishScript 1.8.\n"
            "A box is a record with a n (node).\n"
            "A node has a b (box).\n"
            "For 5 generated cases with a n (node):\n"
            "  For example, 1 is 1.\n"
        )
        res_mut = compile_source(mutual_cycle).test(seed=0)
        self.assertEqual(len(res_mut), 1)
        self.assertFalse(res_mut[0].held)
        self.assertIn("Could not generate", res_mut[0].fact)

    def test_s13_recursive_choice_shrinking_is_bounded_and_replayable(self):
        src = (
            "EnglishScript 1.8.\n"
            "A tree is one of:\n"
            "  leaf.\n"
            "  branch with a sub (tree).\n"
            "For 30 generated cases with a t (tree):\n"
            "  For example, 1 is 2.\n"
        )
        program = compile_source(src)
        generated = generate_value_for_type(
            program.compiler, "tree", SplitMix64Rng(0), boundary_index=1
        )
        self.assertEqual(generated.tag, "branch")
        generated_depth = 0
        generated_tail = generated
        while isinstance(generated_tail, TaggedValue) and generated_tail.tag == "branch":
            generated_depth += 1
            generated_tail = generated_tail.field("sub")
        self.assertLessEqual(generated_depth, 5)
        self.assertEqual(generated_tail, "leaf")

        deep = TaggedValue("leaf")
        for _ in range(1200):
            deep = TaggedValue("branch", (("sub", deep),))
        candidates = list(shrink_value(program.compiler, "tree", deep))
        self.assertLessEqual(len(candidates), 100)
        self.assertTrue(any(candidate is deep.field("sub") for candidate in candidates))

        for candidate in candidates:
            node = candidate
            while isinstance(node, TaggedValue) and node.tag == "branch":
                self.assertEqual(tuple(name for name, _ in node.fields), ("sub",))
                node = node.field("sub")
            self.assertIn(node.tag if isinstance(node, TaggedValue) else node, ("leaf",))
            if isinstance(node, TaggedValue):
                self.assertEqual(node.fields, ())

        first = program.test(seed=0)[0]
        printed_seed = int(first.fact.split("seed ", 1)[1].split(";", 1)[0])
        replay = compile_source(src).test(seed=printed_seed)[0]
        self.assertFalse(first.held)
        self.assertEqual(first.fact, replay.fact)
        self.assertIn(f"seed {printed_seed}", first.fact)
        self.assertIn("t = leaf", first.fact)

    def test_s13_recursive_choice_shrink_preserves_required_payload_type(self):
        src = (
            "EnglishScript 1.8.\n"
            "A shape is one of:\n"
            "  plain.\n"
            "  wrapped with an inner (shape, if any).\n"
            "For 2 generated cases with an s (shape):\n"
            "  For example, s is plain.\n"
        )
        result = compile_source(src).test(seed=0)[0]
        self.assertFalse(result.held)
        self.assertIn("s = wrapped(inner=nothing)", result.fact)
        self.assertNotIn("s = nothing", result.fact)


if __name__ == "__main__":
    unittest.main()
