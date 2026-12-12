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


class TestE2ExplainableProgramming(unittest.TestCase):
    def test_version_and_header(self):
        self.assertGreaterEqual(_ver_tuple(englishscript.__version__), (1, 13, 0))
        self.assertGreaterEqual(_ver_tuple(englishscript.SYNTAX_VERSION), (1, 13, 0))
        out, _ = _run('EnglishScript 1.13.\nSay "ok".\n')
        self.assertEqual(out, ["ok"])

    def test_canonical_explain_why_and_recourse_example(self):
        src = "\n".join([
            "EnglishScript 1.13.",
            "An order has a total (USD) and a credit limit (USD).",
            "A decision is one of approved or declined.",
            "To decide an order, giving (decision):",
            "  If the order's total is more than the order's credit limit:",
            '    The answer is declined because "The total exceeds the credit limit.".',
            "  The answer is approved.",
            "There is an order called Purchase whose total is $1,200 and whose credit limit is $900.",
            "Decide Purchase and let verdict be the result.",
            "Explain why verdict is declined and let why be the explanation.",
            "Explain what would have to change in Purchase's credit limit for verdict to be approved and let fix be the explanation.",
            "Say why's summary.",
            "Say fix's summary.",
            "Say why.",
            'Say "Factors: {the number of items in why\'s factors}".',
        ])
        out, _ = _run(src)
        self.assertEqual(
            out[0],
            "The total exceeds the credit limit. (order's total was $1,200; order's credit limit was $900)",
        )
        self.assertEqual(out[1], "Increase Purchase's credit limit by at least $300.")
        self.assertEqual(out[2], out[0])
        self.assertEqual(out[3], "Factors: 2")

    def test_bare_explain_and_set_explanation_and_workout_with_because(self):
        src = "\n".join([
            "EnglishScript 1.13.",
            "An order has a total (USD) and a credit limit (USD).",
            "A decision is one of approved or declined.",
            "To work out the verdict (decision) for an order:",
            "  If the order's total is more than the order's credit limit:",
            '    The answer is declined because "Over limit.".',
            "  The answer is approved.",
            "There is an order called Purchase whose total is $500 and whose credit limit is $400.",
            "Let outcome be the verdict for Purchase.",
            "Explain outcome.",
            "Explain why outcome is declined.",
            "Explain what would have to change in Purchase's credit limit for outcome to be approved.",
            "Explain outcome and let saved be the explanation.",
            "Explain what would have to change in Purchase's total for outcome to be approved and set saved to the explanation.",
            "Say saved's summary.",
        ])
        out, _ = _run(src)
        self.assertEqual(out[0], "Over limit. (order's total was $500; order's credit limit was $400)")
        self.assertEqual(out[1], out[0])
        self.assertEqual(out[2], "Increase Purchase's credit limit by at least $100.")
        self.assertEqual(out[3], "Decrease Purchase's total by at least $100.")

    def test_call_time_snapshot_survives_later_mutation_and_recourse_restores_world(self):
        src = "\n".join([
            "EnglishScript 1.13.",
            "An order has a total (USD) and a credit limit (USD).",
            "A decision is one of approved or declined.",
            "To decide an order, giving (decision):",
            "  If the order's total is more than the order's credit limit:",
            '    The answer is declined because "The total exceeds the credit limit.".',
            "  The answer is approved.",
            "There is an order called Purchase whose total is $1,200 and whose credit limit is $900.",
            "Decide Purchase and let verdict be the result.",
            "Set Purchase's credit limit to $5,000.",
            "Explain why verdict is declined and let why be the explanation.",
            "Explain what would have to change in Purchase's credit limit for verdict to be approved and let fix be the explanation.",
            "Say why's summary.",
            "Say fix's summary.",
            'Say "Current limit: {Purchase\'s credit limit}".',
        ])
        out, _ = _run(src)
        self.assertIn("$900", out[0])
        self.assertNotIn("$5,000", out[0])
        self.assertEqual(out[1], "Increase Purchase's credit limit by at least $300.")
        self.assertEqual(out[2], "Current limit: $5,000")

    def test_auto_actionable_excludes_permanent_and_private_and_handles_strict_and_exact_and_already(self):
        src_auto = "\n".join([
            "EnglishScript 1.13.",
            "An order has a permanent total (USD), a private bonus (USD) and a credit limit (USD).",
            "A decision is one of approved or declined.",
            "To decide an order, giving (decision):",
            "  If the order's total is more than the order's credit limit:",
            '    The answer is declined because "Too high.".',
            "  The answer is approved.",
            "There is an order called Purchase whose total is $1,000, whose bonus is $50 and whose credit limit is $700.",
            "Decide Purchase and let verdict be the result.",
            "Explain what would have to change for verdict to be approved and let fix be the explanation.",
            "Say fix's summary.",
        ])
        out_a, _ = _run(src_auto)
        self.assertEqual(out_a, ["Increase Purchase's credit limit by at least $300."])

        src_strict = "\n".join([
            "EnglishScript 1.13.",
            "An order has a total (USD) and a credit limit (USD).",
            "A decision is one of approved or declined.",
            "To decide an order, giving (decision):",
            "  If the order's total is at least the order's credit limit:",
            "    The answer is declined.",
            "  The answer is approved.",
            "There is an order called Purchase whose total is $100 and whose credit limit is $100.",
            "Decide Purchase and let verdict be the result.",
            "Explain what would have to change in Purchase's credit limit for verdict to be approved and let fix be the explanation.",
            "Say fix's summary.",
        ])
        out_s, _ = _run(src_strict)
        self.assertIn("more than $0", out_s[0])
        self.assertIn("$100.01", out_s[0])

        src_exact = "\n".join([
            "EnglishScript 1.13.",
            "To double a n (number), giving (number):",
            "  The answer is n * 2.",
            "Let x be 3.",
            "Double x and let y be the result.",
            "Explain what would have to change in x for y to be 20 and let fix be the explanation.",
            "Say fix's summary.",
        ])
        out_e, _ = _run(src_exact)
        self.assertEqual(out_e, ["Change x to 10."])

        src_already = "\n".join([
            "EnglishScript 1.13.",
            "An order has a total (USD) and a credit limit (USD).",
            "A decision is one of approved or declined.",
            "To decide an order, giving (decision):",
            "  If the order's total is more than the order's credit limit:",
            "    The answer is declined.",
            "  The answer is approved.",
            "There is an order called Purchase whose total is $500 and whose credit limit is $900.",
            "Decide Purchase and let verdict be the result.",
            "Explain what would have to change in Purchase's credit limit for verdict to be approved and let fix be the explanation.",
            "Say fix's summary.",
        ])
        out_al, _ = _run(src_already)
        self.assertEqual(out_al, ["verdict is already approved."])

    def test_honest_mismatch_nonlinear_and_external_effect_fallbacks(self):
        src_mismatch = "\n".join([
            "EnglishScript 1.13.",
            "An order has a total (USD) and a credit limit (USD).",
            "A decision is one of approved or declined.",
            "To decide an order, giving (decision):",
            "  If the order's total is more than the order's credit limit:",
            "    The answer is declined.",
            "  The answer is approved.",
            "There is an order called Purchase whose total is $400 and whose credit limit is $900.",
            "Decide Purchase and let verdict be the result.",
            "Explain why verdict is declined and let why be the explanation.",
            "Say why's summary.",
            'Say "{the number of items in why\'s factors}".',
        ])
        out_m, _ = _run(src_mismatch)
        self.assertEqual(out_m, ["verdict is approved, not declined.", "0"])

        src_nonlin = "\n".join([
            "EnglishScript 1.13.",
            "A box has a side (number).",
            "A size is one of small or large.",
            "To classify a b (box), giving (size):",
            "  If b's side * b's side is more than 100:",
            "    The answer is large.",
            "  The answer is small.",
            "There is a box called Crate whose side is 5.",
            "Classify Crate and let s be the result.",
            "Explain what would have to change in Crate's side for s to be large and let fix be the explanation.",
            "Say fix's summary.",
            'Say "{the number of items in fix\'s factors}".',
        ])
        out_nl, _ = _run(src_nonlin)
        self.assertEqual(out_nl, ["I can't work out exact changes for this decision.", "0"])

        src_ext = "\n".join([
            "EnglishScript 1.13.",
            "An order has a total (USD) and a credit limit (USD).",
            "A decision is one of approved or declined.",
            "To decide an order, giving (decision):",
            '  Say "SIDE_EFFECT".',
            "  If the order's total is more than the order's credit limit:",
            "    The answer is declined.",
            "  The answer is approved.",
            "There is an order called Purchase whose total is $1,200 and whose credit limit is $900.",
            "Decide Purchase and let verdict be the result.",
            "Explain what would have to change in Purchase's credit limit for verdict to be approved and let fix be the explanation.",
            "Say fix's summary.",
        ])
        out_ext, _ = _run(src_ext)
        self.assertEqual(out_ext, ["SIDE_EFFECT", "I can't work out exact changes for this decision."])

    def test_compile_time_refusals_permanent_plain_binding_collision_and_type_mismatch(self):
        src_perm = "\n".join([
            "EnglishScript 1.13.",
            "An order has a permanent code (number) and a total (USD).",
            "A decision is one of approved or declined.",
            "To decide an order, giving (decision):",
            "  If the order's code is 0:",
            "    The answer is declined.",
            "  The answer is approved.",
            "There is an order called Purchase whose code is 0 and whose total is $10.",
            "Decide Purchase and let verdict be the result.",
            "Explain what would have to change in Purchase's code for verdict to be approved and let fix be the explanation.",
        ])
        with self.assertRaises(EnglishError) as ctx_p:
            compile_source(src_perm)
        self.assertIn("Purchase's code is permanent and cannot be changed, so it cannot be listed as a change target.", ctx_p.exception.message)

        src_plain = "\n".join([
            "EnglishScript 1.13.",
            "Let x be 42.",
            "Explain why x is 42 and let why be the explanation.",
        ])
        with self.assertRaises(EnglishError) as ctx_pl:
            compile_source(src_plain)
        self.assertIn('"Explain" works on a result returned by a verb, worked-out value, or policy.', ctx_pl.exception.message)

        src_collision = "\n".join([
            "EnglishScript 1.13.",
            "To explain a msg (text):",
            "  Say msg.",
            'Explain "hello".',
        ])
        with self.assertRaises(EnglishError) as ctx_c:
            compile_source(src_collision)
        self.assertEqual(ctx_c.exception.key, "ambiguous_name")

        src_type = "\n".join([
            "EnglishScript 1.13.",
            "A decision is one of approved or declined.",
            "To decide, giving (decision):",
            "  The answer is approved.",
            "Decide and let verdict be the result.",
            "Explain why verdict is 42 and let why be the explanation.",
        ])
        with self.assertRaises(EnglishError) as ctx_t:
            compile_source(src_type)
        self.assertEqual(ctx_t.exception.key, "fit")

    def test_deferred_private_dependencies_block_explain_print_but_public_helpers_work(self):
        src_private = "\n".join([
            "EnglishScript 1.13.",
            "A person has a private pin (number).",
            "There is a person called Alice whose pin is 1234.",
            "Let secret holder be 0.",
            "To decide, giving (text):",
            "  If secret holder is 1234:",
            '    The answer is "yes" because "Matched.".',
            '  The answer is "no".',
            "Decide and let verdict be the result.",
            "Explain verdict.",
            "Set secret holder to Alice's pin.",
        ])
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_private)
        self.assertEqual(ctx.exception.key, "privacy")

        src_public_helper = "\n".join([
            "EnglishScript 1.13.",
            "To decide verdict for a score (number), giving (text):",
            "  If score is more than 0:",
            '    The answer is "yes" because "Positive.".',
            '  The answer is "no".',
            "Decide verdict for 5 and let result be the result.",
            "Explain result.",
        ])
        out, _ = _run(src_public_helper)
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0].startswith("Positive."))
        self.assertIn("5", out[0])

    def test_p11_spark_privacy_and_e5_biba_integrity_on_explanations(self):
        src_priv_print = "\n".join([
            "EnglishScript 1.13.",
            "A person has a private pin (number).",
            "There is a person called Alice whose pin is 1234.",
            "To check a p (person), giving (text):",
            "  If p's pin is 1234:",
            '    The answer is "ok" because "PIN matched.".',
            '  The answer is "no".',
            "Check Alice and let verdict be the result.",
            'Explain why verdict is "ok".',
        ])
        with self.assertRaises(EnglishError) as ctx_print:
            compile_source(src_priv_print)
        self.assertEqual(ctx_print.exception.key, "privacy")

        # Explicitly saying a private value remains a deliberate user output.
        out_pin, _ = _run("\n".join([
            "EnglishScript 1.13.",
            "A person has a private pin (number).",
            "There is a person called Alice whose pin is 1234.",
            "Say Alice's pin.",
        ]))
        self.assertEqual(out_pin, ["1,234"])

        src_priv_branch = "\n".join([
            "EnglishScript 1.13.",
            "A person has a private pin (number).",
            "There is a person called Alice whose pin is 1234.",
            "To check a p (person), giving (text):",
            "  If p's pin is 1234:",
            '    The answer is "ok" because "PIN matched.".',
            '  The answer is "no".',
            "Check Alice and let verdict be the result.",
            'Explain why verdict is "ok" and let why be the explanation.',
            'Write why\'s summary to the file "leak.txt".',
        ])
        with self.assertRaises(EnglishError) as ctx1:
            compile_source(src_priv_branch)
        self.assertEqual(ctx1.exception.key, "privacy")

        src_priv_reason_only = "\n".join([
            "EnglishScript 1.13.",
            "A person has a private pin (number).",
            "There is a person called Alice whose pin is 1234.",
            "To tag a p (person), giving (text):",
            '  The answer is "ok" because "PIN was {p\'s pin}".',
            "Tag Alice and let verdict be the result.",
            "Explain verdict and let why be the explanation.",
            'Write why\'s summary to the file "leak.txt".',
        ])
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(src_priv_reason_only)
        self.assertEqual(ctx2.exception.key, "privacy")

        src_priv_released = "\n".join([
            "EnglishScript 1.13.",
            "A person has a private pin (number).",
            "There is a person called Alice whose pin is 1234.",
            "To check a p (person), giving (text):",
            "  If p's pin is 1234:",
            '    The answer is "ok" because "Matched.".',
            '  The answer is "no".',
            "Check Alice and let verdict be the result.",
            'Explain why verdict is "ok" and let why be the explanation.',
            'Release why as public because "redacted for support".',
            'Say why\'s summary.',
        ])
        out_rel, _ = _run(src_priv_released)
        self.assertTrue(len(out_rel) == 1 and "Matched." in out_rel[0])

        src_deferred_priv = "\n".join([
            "EnglishScript 1.13.",
            "A person has a private pin (number).",
            "There is a person called Alice whose pin is 1234.",
            "Let secret holder be 0.",
            "To decide, giving (text):",
            "  If secret holder is 1234:",
            '    The answer is "yes" because "Matched.".',
            '  The answer is "no".',
            "Decide and let verdict be the result.",
            "Explain verdict and let why be the explanation.",
            'Write why\'s summary to the file "leak.txt".',
            "Set secret holder to Alice's pin.",
        ])
        with self.assertRaises(EnglishError) as ctx_dp:
            compile_source(src_deferred_priv)
        self.assertEqual(ctx_dp.exception.key, "privacy")

        src_opinion_est = "\n".join([
            "EnglishScript 1.13.",
            "An order has a note (verified evidence of text, if any).",
            "There is an order called Purchase.",
            'Ask the model "score?" and let guess (number) be the reply.',
            "To decide a n (number), giving (text):",
            "  If n is more than 5:",
            '    The answer is "high" because "Above five.".',
            '  The answer is "low".',
            "Decide guess and let verdict be the result.",
            "Explain verdict and let why be the explanation.",
            "Establish Purchase's note using why's summary.",
        ])
        with self.assertRaises(EnglishError) as ctx_op:
            compile_source(src_opinion_est)
        self.assertEqual(ctx_op.exception.key, "evidence")

    def test_zero_overhead_tracing_and_suppose_isolation_and_choose_answer(self):
        src_zero = "\n".join([
            "EnglishScript 1.13.",
            "To untouched a n (number), giving (number):",
            "  The answer is n + 1.",
            "To explained a n (number), giving (number):",
            '  The answer is n + 2 because "Added two.".',
            "Untouched 1 and let r1 be the result.",
            "Explained 1 and let r2 be the result.",
            "Explain r2 and let why be the explanation.",
            "Say why's summary.",
        ])
        prog = compile_source(src_zero)
        self.assertFalse(prog.compiler.procs["untouched"].traced_for_explain)
        self.assertTrue(prog.compiler.procs["explained"].traced_for_explain)

        src_suppose_inert = "\n".join([
            "EnglishScript 1.13.",
            "An order has a total (USD) and a credit limit (USD).",
            "A decision is one of approved or declined.",
            "To decide an order, giving (decision):",
            "  If the order's total is more than the order's credit limit:",
            '    The answer is declined because "Too much.".',
            "  The answer is approved.",
            "There is an order called Purchase whose total is $1,200 and whose credit limit is $900.",
            "Suppose, giving (explanation) and let preview be the result:",
            "  Decide Purchase and let v be the result.",
            "  Explain why v is declined and let e be the explanation.",
            "  The answer is e.",
            "Say preview's summary.",
        ])
        out_si, _ = _run(src_suppose_inert)
        self.assertEqual(out_si, ["Too much. (order's total was $1,200; order's credit limit was $900)"])

        src_choose = "\n".join([
            "EnglishScript 1.13.",
            "A tier is one of basic or vip.",
            "To work out the label (text) for a t (tier):",
            "  Choose the answer by t:",
            '    For vip, use "priority" because "VIP customer.".',
            '    For basic, use "standard" because "Standard tier.".',
            "Let lbl be the label for vip.",
            "Explain lbl and let why be the explanation.",
            "Say why's summary.",
        ])
        out_ch, _ = _run(src_choose)
        self.assertIn("VIP customer.", out_ch[0])

    def test_r1_fixes_c1_c6_m1_m3_privacy_integrity_env_provenance_and_overwrite(self):
        src_c1 = "\n".join([
            "EnglishScript 1.13.",
            "A person has a private pin (number).",
            "A log has a note (explanation, if any).",
            "There is a person called Alice whose pin is 1234.",
            "There is a log called PublicLog.",
            "To tag a n (number), giving (text):",
            '  The answer is "ok" because "PIN={n}".',
            "To report a n (number):",
            "  Tag n and let v be the result.",
            "  Explain v and set PublicLog's note to the explanation.",
            "Report Alice's pin.",
        ])
        with self.assertRaises(EnglishError) as ctx_c1:
            compile_source(src_c1)
        self.assertEqual(ctx_c1.exception.key, "privacy")

        src_c2 = "\n".join([
            "EnglishScript 1.13.",
            "A person has a private pin (number).",
            "A log has a note (explanation, if any).",
            "There is a person called Alice whose pin is 1234.",
            "There is a log called PublicLog.",
            "To tag a s (text), giving (text):",
            "  The answer is s because s.",
            "To mark:",
            '  Tag "MATCHED_SECRET" and let v be the result.',
            "  Explain v and set PublicLog's note to the explanation.",
            "If Alice's pin is 1234:",
            "  Mark.",
        ])
        with self.assertRaises(EnglishError) as ctx_c2:
            compile_source(src_c2)
        self.assertEqual(ctx_c2.exception.key, "privacy")

        src_c3 = "\n".join([
            "EnglishScript 1.13.",
            "A person has a private pin (number).",
            "There is a person called Alice whose pin is 1234.",
            "Let g be 0.",
            "To outer, giving (text):",
            "  Mid and let r be the result.",
            "  The answer is r.",
            "To mid, giving (text):",
            "  Tag and let v be the result.",
            "  Explain v and let why be the explanation.",
            "  The answer is why's summary.",
            "To tag, giving (text):",
            '  The answer is "ok" because "secret={g}".',
            "Set g to Alice's pin.",
            "Outer and let leaked be the result.",
            "Let j be the json of leaked.",
            "Say j.",
        ])
        with self.assertRaises(EnglishError) as ctx_c3:
            compile_source(src_c3)
        self.assertEqual(ctx_c3.exception.key, "privacy")

        src_c4 = "\n".join([
            "EnglishScript 1.13.",
            "An order has an audit (explanation, if any).",
            "No model's opinion alone may establish order's audit.",
            "There is an order called Purchase.",
            'Ask the model "score?" and let guess (number) be the reply.',
            "To decide a n (number), giving (text):",
            "  If n is more than 5:",
            '    The answer is "high" because "Above five.".',
            '  The answer is "low".',
            "Decide guess and let v be the result.",
            "Explain v and set Purchase's audit to the explanation.",
        ])
        with self.assertRaises(EnglishError) as ctx_c4:
            compile_source(src_c4)
        self.assertEqual(ctx_c4.exception.key, "evidence")

        src_c5 = "\n".join([
            "EnglishScript 1.13.",
            "An order has a note (text).",
            "No model's opinion alone may establish order's note.",
            'There is an order called Purchase whose note is "init".',
            "To decide a n (number), giving (text):",
            "  If n is more than 5:",
            '    The answer is "high".',
            '  The answer is "low".',
            "To run:",
            '  Ask the model "score?" and let guess (number) be the reply.',
            "  Decide 1 and let v be the result.",
            '  Explain what would have to change in guess for v to be "high" and let fix be the explanation.',
            "  Set Purchase's note to fix's summary.",
            "Run.",
        ])
        with self.assertRaises(EnglishError) as ctx_c5:
            compile_source(src_c5)
        self.assertEqual(ctx_c5.exception.key, "evidence")

        src_c6 = "\n".join([
            "EnglishScript 1.13.",
            "A decision is one of approved or declined.",
            "To decide a n (number), giving (decision):",
            "  If n is more than 5:",
            '    The answer is approved because "n was over 5".',
            '  The answer is declined because "n was small".',
            "To check a mode (number):",
            "  Let v be approved.",
            "  If mode is 1:",
            "    Decide 10 and set v to the result.",
            "  Explain v and let why be the explanation.",
            "  Say why's summary.",
            "Check 1.",
            "Check 2.",
        ])
        out_c6, _ = _run(src_c6)
        self.assertIn("n was over 5", out_c6[0])
        self.assertEqual(out_c6[1], "No decision trace is recorded for v.")

        src_m1 = "\n".join([
            "EnglishScript 1.13.",
            "A decision is one of approved or declined.",
            "To decide a n (number), giving (decision):",
            "  If n is more than 5:",
            "    The answer is approved.",
            "  The answer is declined.",
            "Decide 1 and let verdict be the result.",
            "Set verdict to approved.",
            "Explain why verdict is approved and let why be the explanation.",
            "Say why's summary.",
        ])
        out_m1, _ = _run(src_m1)
        self.assertEqual(out_m1, ["No decision trace is recorded for verdict."])

    def test_whole_number_recourse_and_currency_local_assignment(self):
        src_strict_lattice = "\n".join([
            "EnglishScript 1.13.",
            "A count is a whole number that is never negative.",
            "An order has a count (count).",
            "A decision is one of approved or declined.",
            "To decide an order, giving (decision):",
            "  If 3 * the order's count is at most 7:",
            "    The answer is declined.",
            "  The answer is approved.",
            "There is an order called Purchase whose count is 0.",
            "Decide Purchase and let verdict be the result.",
            "Explain what would have to change in Purchase's count for verdict to be approved and let fix be the explanation.",
            "Say fix's summary.",
        ])
        self.assertEqual(_run(src_strict_lattice)[0], ["Increase Purchase's count by at least 3."])

        src_whole_nudge = "\n".join([
            "EnglishScript 1.13.",
            "A count is a whole number that is never negative.",
            "An order has a count (count).",
            "A decision is one of approved or declined.",
            "To decide an order, giving (decision):",
            "  If the order's count is at least 5:",
            "    The answer is approved.",
            "  The answer is declined.",
            "There is an order called Purchase whose count is 4.",
            "Decide Purchase and let verdict be the result.",
            "Explain what would have to change in Purchase's count for verdict to be approved and let fix be the explanation.",
            "Say fix's summary.",
        ])
        self.assertEqual(_run(src_whole_nudge)[0], ["Increase Purchase's count by at least 1."])

        src_refinement_limit = "\n".join([
            "EnglishScript 1.13.",
            "A count is a whole number between 0 and 10.",
            "An order has a count (count).",
            "A decision is one of approved or declined.",
            "To decide an order, giving (decision):",
            "  If the order's count is at most 10:",
            "    The answer is declined.",
            "  The answer is approved.",
            "There is an order called Purchase whose count is 9.",
            "Decide Purchase and let verdict be the result.",
            "Explain what would have to change in Purchase's count for verdict to be approved and let fix be the explanation.",
            "Say fix's summary.",
        ])
        self.assertEqual(_run(src_refinement_limit)[0], ["I can't work out exact changes for this decision."])

        src_usd_local = "\n".join([
            "EnglishScript 1.13.",
            "An order has a total (USD) and a credit limit (USD).",
            "A decision is one of approved or declined.",
            "To decide an order, giving (decision):",
            "  Let gap be the order's total - the order's credit limit.",
            "  Add $50 to gap.",
            "  If gap is more than $0:",
            "    The answer is declined.",
            "  The answer is approved.",
            "There is an order called Purchase whose total is $1,000 and whose credit limit is $900.",
            "Decide Purchase and let verdict be the result.",
            "Explain what would have to change in Purchase's credit limit for verdict to be approved and let fix be the explanation.",
            "Say fix's summary.",
        ])
        self.assertEqual(_run(src_usd_local)[0], ["Increase Purchase's credit limit by at least $150."])

        src_usd_lattice = "\n".join([
            "EnglishScript 1.13.",
            "An order has a total (USD).",
            "A decision is one of approved or declined.",
            "To decide an order, giving (decision):",
            "  If 3 * the order's total is at least $10:",
            "    The answer is approved.",
            "  The answer is declined.",
            "There is an order called Purchase whose total is $3.",
            "Decide Purchase and let verdict be the result.",
            "Explain what would have to change in Purchase's total for verdict to be approved and let fix be the explanation.",
            "Say fix's summary.",
        ])
        self.assertEqual(_run(src_usd_lattice)[0], ["Increase Purchase's total by at least $0.34."])

        src_yen_step = "\n".join([
            "EnglishScript 1.13.",
            "A payment has a balance (JPY).",
            "A decision is one of approved or declined.",
            "To decide a payment, giving (decision):",
            "  If the payment's balance is at least ¥100:",
            "    The answer is approved.",
            "  The answer is declined.",
            "There is a payment called Purchase whose balance is ¥99.",
            "Decide Purchase and let verdict be the result.",
            "Explain what would have to change in Purchase's balance for verdict to be approved and let fix be the explanation.",
            "Say fix's summary.",
        ])
        self.assertEqual(_run(src_yen_step)[0], ["Increase Purchase's balance by at least ¥1."])

    def test_explain_refuses_transitive_user_and_counterfactual_effects(self):
        src = "\n".join([
            "EnglishScript 1.13.",
            "To prompt, giving (text):",
            '  Ask "Continue?" and let note (text) be the reply.',
            "  The answer is note.",
            "To forward, giving (text):",
            "  Prompt and let note be the result.",
            "  The answer is note.",
            "To decide, giving (text):",
            "  Forward and let note be the result.",
            "  The answer is note.",
            "Decide and let verdict be the result.",
            "Explain what would have to change in verdict for verdict to be \"yes\" and let fix be the explanation.",
            "Say fix's summary.",
        ])
        out, _ = _run(src, ask=lambda _: "no")
        self.assertEqual(out, ["I can't work out exact changes for this decision."])
        prog = compile_source(src)
        decide = prog.compiler.procs["decide"]
        self.assertTrue(decide.explain_actual_asks_user)
        self.assertTrue(decide.actual_counterfactual_forbidden)

        src_opaque = "\n".join([
            "EnglishScript 1.13.",
            "To prompt, giving (text):",
            '  Ask "Continue?" and let note (text) be the reply.',
            "  The answer is note.",
            "To invoke an action (verb taking nothing, giving (text)), giving (text):",
            '  Let outcome be "".',
            "  Repeat 1 times:",
            "    Perform the action and set outcome to the result.",
            "  The answer is outcome.",
        ])
        src_opaque = src_opaque + "\n" + "\n".join([
            "Let action (verb taking nothing, giving (text)) be the verb prompt.",
            "Invoke action and let verdict be the result.",
            "Explain what would have to change in verdict for verdict to be \"yes\" and let fix be the explanation.",
            "Say fix's summary.",
        ])
        ask_calls = []
        opaque_out, opaque_world = _run(src_opaque, ask=lambda question: ask_calls.append(question) or "no")
        self.assertEqual(opaque_out, ["I can't work out exact changes for this decision."])
        self.assertEqual(len(ask_calls), 1)
        opaque_frame = opaque_world.globals.provenance["verdict"]
        self.assertTrue(opaque_frame.disallowed_for_recourse)
        opaque_prog = compile_source(src_opaque)
        opaque_decide = opaque_prog.compiler.procs["invoke"]
        self.assertTrue(opaque_decide.actual_counterfactual_forbidden)


if __name__ == "__main__":
    unittest.main()
