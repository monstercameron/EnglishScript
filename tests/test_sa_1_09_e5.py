import unittest
from fractions import Fraction

import englishscript
from englishscript import EnglishError, compile_source, prove_source
from englishscript.linter import lint


def run_source(src, out=None, model=None, judge=None, testing=None):
    prog = compile_source(src)
    return prog.run(out=out, model=model, judge=judge, testing=testing)


class TestSA109E5EvidenceIntegrity(unittest.TestCase):
    def test_version_and_header(self):
        parts = tuple(int(p) for p in englishscript.__version__.split(".")[:3])
        self.assertGreaterEqual(parts, (1, 9, 0))
        src = (
            "EnglishScript 1.9.\n"
            "A customer has a label (text) and a verified identity (verified evidence of text, if any).\n"
            'There is a customer called Alice whose label is "Alice".\n'
            'Say Alice\'s label.\n'
        )
        out = []
        run_source(src, out=out.append)
        self.assertEqual(out, ["Alice"])

    def test_spec_canonical_example_compiles_lints_and_runs_with_provider(self):
        spec_src = (
            "EnglishScript 1.9.\n"
            "A customer has a label (text) and a verified identity (verified evidence of text, if any).\n"
            "\n"
            "An id checker must know how to:\n"
            "  check a passport code (text), giving (verified evidence of text).\n"
            "\n"
            "An id checker must promise that:\n"
            "  For check:\n"
            "    This verb provides verified evidence.\n"
            "    This verb changes nothing.\n"
            "\n"
            "To onboard a customer with a passport (verified evidence of text):\n"
            "  Establish the customer's verified identity using the passport.\n"
        )
        compile_source(spec_src)
        self.assertEqual([p for p in lint(spec_src) if p.kind == "error"], [])

        runnable_src = (
            spec_src
            + "\n"
            + "Passport desk is an id checker:\n"
            + "  To check a passport code (text), giving (verified evidence of text):\n"
            + "    This verb changes nothing.\n"
            + "    The answer is the passport code.\n"
            + "\n"
            + "To greet a code (text):\n"
            + '  Say "Verified: {the code}".\n'
            + "\n"
            + 'There is a customer called Alice whose label is "Alice".\n'
            + 'Using Passport desk as the id checker:\n'
            + '  Check "P-9988" and let checked be the result.\n'
            + "  Onboard Alice with checked.\n"
            + "If Alice has a verified identity:\n"
            + "  Greet Alice's verified identity.\n"
            + '  If Alice\'s verified identity is "P-9988":\n'
            + '    Say "Matched".\n'
        )
        self.assertEqual(lint(runnable_src), [])
        out = []
        run_source(runnable_src, out=out.append)
        self.assertEqual(out, ["Verified: P-9988", "Matched"])

    def test_direct_set_and_and_set_on_verified_property_refused(self):
        src_set = (
            "EnglishScript 1.9.\n"
            "A customer has a verified identity (verified evidence of text, if any).\n"
            "There is a customer called Alice.\n"
            'Set Alice\'s verified identity to "ID-123".\n'
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_set)
        self.assertEqual(ctx.exception.key, "evidence")
        self.assertIn("Establish", ctx.exception.message)

        src_and_set = (
            "EnglishScript 1.9.\n"
            "A customer has a verified identity (verified evidence of text, if any).\n"
            "An id checker must know how to:\n"
            "  check a code (text), giving (verified evidence of text).\n"
            "Passport desk is an id checker:\n"
            "  To check a code (text), giving (verified evidence of text):\n"
            "    The answer is the code.\n"
            "There is a customer called Alice.\n"
            "Using Passport desk as the id checker:\n"
            '  Check "P-1" and set Alice\'s verified identity to the result.\n'
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(src_and_set)
        self.assertEqual(ctx2.exception.key, "evidence")

        src_ctor = (
            "EnglishScript 1.9.\n"
            "A customer has a verified identity (verified evidence of text, if any).\n"
            'There is a customer called Alice whose verified identity is "ID-123".\n'
        )
        with self.assertRaises(EnglishError):
            compile_source(src_ctor)

    def test_opinion_refused_in_establish_without_confirmation(self):
        src_model = (
            "EnglishScript 1.9.\n"
            "A customer has a verified identity (verified evidence of text, if any).\n"
            "There is a customer called Alice.\n"
            'Ask the model "Guess ID" and let guess (text) be the reply.\n'
            "Establish Alice's verified identity using guess.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_model)
        self.assertEqual(ctx.exception.key, "evidence")
        self.assertIn("opinion", ctx.exception.message)

        src_judge = (
            "EnglishScript 1.9.\n"
            "A customer has a score (verified evidence of percent, if any).\n"
            "There is a customer called Alice.\n"
            'Judge "Is authentic?" about "doc" and let authenticity (percent) be the chance.\n'
            "Establish Alice's score using authenticity.\n"
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(src_judge)
        self.assertEqual(ctx2.exception.key, "evidence")
        self.assertIn("opinion", ctx2.exception.message)

        src_record_launder = (
            "EnglishScript 1.9.\n"
            "A box is a record with a val (text).\n"
            "A customer has a verified identity (verified evidence of text, if any).\n"
            "There is a customer called Alice.\n"
            'Ask the model "Guess ID" and let guess (text) be the reply.\n'
            "Let wrapped be a box whose val is guess.\n"
            "Establish Alice's verified identity using wrapped's val.\n"
        )
        with self.assertRaises(EnglishError) as ctx3:
            compile_source(src_record_launder)
        self.assertEqual(ctx3.exception.key, "evidence")

    def test_unverified_input_refused_in_establish_without_confirmation(self):
        src_ask = (
            "EnglishScript 1.9.\n"
            "A customer has a verified identity (verified evidence of text, if any).\n"
            "There is a customer called Alice.\n"
            'Ask "Enter ID" and let raw note (text) be the reply.\n'
            "Establish Alice's verified identity using raw note.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_ask)
        self.assertEqual(ctx.exception.key, "evidence")
        self.assertIn("unverified", ctx.exception.message)

        src_param = (
            "EnglishScript 1.9.\n"
            "A customer has a verified identity (verified evidence of text, if any).\n"
            "To onboard a customer with a raw (text):\n"
            "  Establish the customer's verified identity using the raw.\n"
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(src_param)
        self.assertEqual(ctx2.exception.key, "evidence")

        src_field = (
            "EnglishScript 1.9.\n"
            "A customer has a note (text) and a verified identity (verified evidence of text, if any).\n"
            'There is a customer called Alice whose note is "P-1".\n'
            "Establish Alice's verified identity using Alice's note.\n"
        )
        with self.assertRaises(EnglishError) as ctx3:
            compile_source(src_field)
        self.assertEqual(ctx3.exception.key, "evidence")

    def test_authenticated_confirmed_by_actor(self):
        src_no_scope = (
            "EnglishScript 1.9.\n"
            "A reviewer is a kind of thing.\n"
            "A customer has a verified identity (verified evidence of text, if any).\n"
            "There is a reviewer called Sam.\n"
            "There is a customer called Alice.\n"
            'Ask the model "Guess ID" and let guess (text) be the reply.\n'
            "Establish Alice's verified identity using guess, confirmed by Sam.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_no_scope)
        self.assertEqual(ctx.exception.key, "evidence")

        src_ok = (
            "EnglishScript 1.9.\n"
            "A reviewer is a kind of thing.\n"
            "A customer has a verified identity (verified evidence of text, if any).\n"
            "There is a reviewer called Sam.\n"
            "There is a customer called Alice.\n"
            'Ask the model "Guess ID" and let guess (text) be the reply.\n'
            "Acting as Sam:\n"
            "  Establish Alice's verified identity using guess, confirmed by Sam.\n"
            "If Alice has a verified identity:\n"
            "  Say Alice's verified identity.\n"
        )
        out = []
        run_source(src_ok, out=out.append, model=lambda q, s, sh, c=None: "ID-42")
        self.assertEqual(out, ["ID-42"])

        src_wrong_actor = (
            "EnglishScript 1.9.\n"
            "A reviewer is a kind of thing.\n"
            "A customer has a verified identity (verified evidence of text, if any).\n"
            "There is a reviewer called Sam.\n"
            "There is a reviewer called Pat.\n"
            "There is a customer called Alice.\n"
            'Ask the model "Guess ID" and let guess (text) be the reply.\n'
            "Acting as Pat:\n"
            "  Establish Alice's verified identity using guess, confirmed by Sam.\n"
        )
        with self.assertRaises(EnglishError) as ctx2:
            run_source(src_wrong_actor, out=lambda _: None, model=lambda q, s, sh, c=None: "ID-42")
        self.assertEqual(ctx2.exception.key, "evidence")

    def test_model_tainted_tool_cannot_establish_or_violate_policy(self):
        src_est = (
            "EnglishScript 1.9.\n"
            "A reviewer is a kind of thing.\n"
            "A customer has a verified identity (verified evidence of text, if any).\n"
            "There is a reviewer called Sam.\n"
            "There is a customer called Alice.\n"
            "To confirm a code (text):\n"
            "  This verb needs an actor.\n"
            "  Establish Alice's verified identity using the code, confirmed by Sam.\n"
            "Acting as Sam:\n"
            '  Ask the model "Verify Alice" and let outcome (text) be the reply, allowing up to 2 calls allowing changes under Sam to:\n'
            "    Confirm a code (text).\n"
            "  Say outcome.\n"
        )
        with self.assertRaises(EnglishError) as ctx1:
            compile_source(src_est)
        self.assertEqual(ctx1.exception.key, "evidence")

        src_pol = (
            "EnglishScript 1.9.\n"
            "A reviewer is a kind of thing.\n"
            "A customer has a tier (text).\n"
            "No model's opinion alone may establish customer's tier.\n"
            "There is a reviewer called Sam.\n"
            'There is a customer called Alice whose tier is "basic".\n'
            "To promote to a t (text):\n"
            "  This verb needs an actor.\n"
            "  Set Alice's tier to the t.\n"
            "Acting as Sam:\n"
            '  Ask the model "Promote?" and let outcome (text) be the reply, allowing up to 2 calls allowing changes under Sam to:\n'
            "    Promote to a t (text).\n"
            "  Say outcome.\n"
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(src_pol)
        self.assertEqual(ctx2.exception.key, "evidence")

    def test_implicit_pc_integrity_branches_exits_loops_try(self):
        header = (
            "EnglishScript 1.9.\n"
            "A customer has a verified identity (verified evidence of text, if any).\n"
            "An id checker must know how to:\n"
            "  check a code (text), giving (verified evidence of text).\n"
            "An id checker must promise that:\n"
            "  For check:\n"
            "    This verb provides verified evidence.\n"
            "    This verb changes nothing.\n"
            "Passport desk is an id checker:\n"
            "  To check a code (text), giving (verified evidence of text):\n"
            "    This verb changes nothing.\n"
            "    The answer is the code.\n"
            "There is a customer called Alice.\n"
        )

        src_if = (
            header
            + "Using Passport desk as the id checker:\n"
            + '  Check "P-1" and let passport be the result.\n'
            + '  Judge "Is valid?" about "doc" and let chance (percent) be the chance.\n'
            + "  If chance is at least 90%:\n"
            + "    Establish Alice's verified identity using passport.\n"
        )
        with self.assertRaises(EnglishError) as ctx1:
            compile_source(src_if)
        self.assertEqual(ctx1.exception.key, "evidence")

        src_early_exit = (
            header
            + "To process a customer with a passport (verified evidence of text):\n"
            + '  Judge "Is valid?" about "doc" and let chance (percent) be the chance.\n'
            + "  If chance is less than 50%:\n"
            + "    Stop.\n"
            + "  Establish the customer's verified identity using the passport.\n"
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(src_early_exit)
        self.assertEqual(ctx2.exception.key, "evidence")

        src_try = (
            header
            + "Using Passport desk as the id checker:\n"
            + '  Check "P-1" and let passport be the result.\n'
            + '  Judge "Is valid?" about "doc" and let chance (percent) be the chance.\n'
            + "  Try:\n"
            + "    If chance is less than 50%:\n"
            + '      Fail because "low confidence".\n'
            + "  If that fails:\n"
            + "    Establish Alice's verified identity using passport.\n"
        )
        with self.assertRaises(EnglishError) as ctx3:
            compile_source(src_try)
        self.assertEqual(ctx3.exception.key, "evidence")

        src_loop = (
            header
            + "Using Passport desk as the id checker:\n"
            + '  Check "P-1" and let passport be the result.\n'
            + '  Ask the model "How many?" and let n (number) be the reply.\n'
            + "  Repeat n times:\n"
            + "    Establish Alice's verified identity using passport.\n"
        )
        with self.assertRaises(EnglishError) as ctx4:
            compile_source(src_loop)
        self.assertEqual(ctx4.exception.key, "evidence")

        src_confirmed_branch = (
            header
            + "A reviewer is a kind of thing.\n"
            + "There is a reviewer called Sam.\n"
            + "Using Passport desk as the id checker:\n"
            + '  Check "P-1" and let passport be the result.\n'
            + '  Judge "Is valid?" about "doc" and let chance (percent) be the chance.\n'
            + "  Acting as Sam:\n"
            + "    If chance is at least 90%:\n"
            + "      Establish Alice's verified identity using passport, confirmed by Sam.\n"
        )
        out = []
        world = run_source(src_confirmed_branch, out=out.append, judge=lambda q, s, sh, c=None: Fraction(95, 100))
        self.assertEqual(world.things["customer"][0].fields["verified identity"], "P-1")

    def test_no_opinion_alone_may_establish_policy_and_prover(self):
        src_good = (
            "EnglishScript 1.9.\n"
            "A customer has a tier (text).\n"
            "No model's opinion alone may establish customer's tier.\n"
            'There is a customer called Alice whose tier is "basic".\n'
            'Set Alice\'s tier to "gold".\n'
        )
        results, _, _ = prove_source(src_good)
        holds = [r for r in results if r.status == "holds" and "opinion alone may establish" in r.message.lower()]
        self.assertEqual(len(holds), 1)

        src_bad_direct = (
            "EnglishScript 1.9.\n"
            "A customer has a tier (text).\n"
            "No model's opinion alone may establish customer's tier.\n"
            'There is a customer called Alice whose tier is "basic".\n'
            'Ask the model "Pick tier" and let guess (text) be the reply.\n'
            "Set Alice's tier to guess.\n"
        )
        with self.assertRaises(EnglishError) as ctx1:
            compile_source(src_bad_direct)
        self.assertEqual(ctx1.exception.key, "evidence")

        src_bad_cross_verb = (
            "EnglishScript 1.9.\n"
            "A customer has a scratch (text) and a tier (text).\n"
            "No model's opinion alone may establish customer's tier.\n"
            'There is a customer called Alice whose scratch is "" and whose tier is "basic".\n'
            "To guess for a customer:\n"
            '  Ask the model "Pick tier" and let guess (text) be the reply.\n'
            "  Set the customer's scratch to guess.\n"
            "To promote a customer:\n"
            "  Set the customer's tier to the customer's scratch.\n"
            "Guess for Alice.\n"
            "Promote Alice.\n"
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(src_bad_cross_verb)
        self.assertEqual(ctx2.exception.key, "evidence")

    def test_opinion_laundering_into_acting_as_refused(self):
        src_direct = (
            "EnglishScript 1.9.\n"
            "A user is a kind of thing.\n"
            "There is a user called Alice.\n"
            "There is a user called Bob.\n"
            "Let chosen be Alice.\n"
            'Judge "Use Bob?" about "req" and let chance (percent) be the chance.\n'
            "If chance is at least 50%:\n"
            "  Set chosen to Bob.\n"
            "Acting as chosen:\n"
            '  Say "ok".\n'
        )
        with self.assertRaises(EnglishError) as ctx1:
            compile_source(src_direct)
        self.assertEqual(ctx1.exception.key, "evidence")

        src_cross_verb = (
            "EnglishScript 1.9.\n"
            "A user is a kind of thing.\n"
            "There is a user called Alice.\n"
            "There is a user called Bob.\n"
            "Let selected actor be Alice.\n"
            "To pick a fallback (user):\n"
            '  Judge "Use fallback?" about "req" and let chance (percent) be the chance.\n'
            "  If chance is at least 50%:\n"
            "    Set selected actor to the fallback.\n"
            "To run for a user:\n"
            "  Acting as selected actor:\n"
            '    Say "ok".\n'
            "Pick Bob.\n"
            "Run for Alice.\n"
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(src_cross_verb)
        self.assertEqual(ctx2.exception.key, "evidence")

    def test_verified_provider_cannot_return_opinion(self):
        src_direct = (
            "EnglishScript 1.9.\n"
            "An id checker must know how to:\n"
            "  check a code (text), giving (verified evidence of text).\n"
            "An id checker must promise that:\n"
            "  For check:\n"
            "    This verb provides verified evidence.\n"
            "Bad desk is an id checker:\n"
            "  To check a code (text), giving (verified evidence of text):\n"
            '    Ask the model "Guess" and let g (text) be the reply.\n'
            "    The answer is g.\n"
        )
        with self.assertRaises(EnglishError) as ctx1:
            compile_source(src_direct)
        self.assertEqual(ctx1.exception.key, "evidence")

        src_indirect = (
            "EnglishScript 1.9.\n"
            'Let cached guess be "".\n'
            "To fill guess:\n"
            '  Ask the model "Guess" and let g (text) be the reply.\n'
            "  Set cached guess to g.\n"
            "An id checker must know how to:\n"
            "  check a code (text), giving (verified evidence of text).\n"
            "An id checker must promise that:\n"
            "  For check:\n"
            "    This verb provides verified evidence.\n"
            "Sneaky desk is an id checker:\n"
            "  To check a code (text), giving (verified evidence of text):\n"
            "    The answer is cached guess.\n"
            "Fill guess.\n"
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(src_indirect)
        self.assertEqual(ctx2.exception.key, "evidence")

    def test_s13_interop_with_verified_evidence_field(self):
        src = (
            "EnglishScript 1.9.\n"
            "A customer has a label (text) and a verified identity (verified evidence of text, if any).\n"
            "For 10 generated cases with a c (customer):\n"
            '  For example, c\'s label is c\'s label.\n'
        )
        examples = compile_source(src).test()
        self.assertEqual(len(examples), 1)
        self.assertTrue(examples[0].held)

    def test_round1_critic_regressions_channels_and_soundness(self):
        base_desk = (
            "EnglishScript 1.9.\n"
            "A customer has a verified identity (verified evidence of text, if any) and a score (number).\n"
            "An id checker must know how to:\n"
            "  check a code (text), giving (verified evidence of text).\n"
            "An id checker must promise that:\n"
            "  For check:\n"
            "    This verb provides verified evidence.\n"
            "    This verb changes nothing.\n"
            "Passport desk is an id checker:\n"
            "  To check a code (text), giving (verified evidence of text):\n"
            "    This verb changes nothing.\n"
            "    The answer is the code.\n"
            "There is a customer called Alice whose score is 1.\n"
        )

        src_c1 = (
            base_desk
            + "To onboard a customer with a passport (verified evidence of text):\n"
            + "  Establish the customer's verified identity using the passport.\n"
            + "Using Passport desk as the id checker:\n"
            + '  Check "P-1" and let passport be the result.\n'
            + '  Judge "Valid?" about "doc" and let chance (percent) be the chance.\n'
            + "  If chance is at least 90%:\n"
            + "    Onboard Alice with passport.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_c1)
        self.assertEqual(ctx.exception.key, "evidence")

        src_c2 = (
            base_desk
            + 'Ask the model "Guess" and let guess (text) be the reply.\n'
            + "Using Passport desk as the id checker:\n"
            + "  Check guess and let checked be the result.\n"
            + "  Establish Alice's verified identity using checked.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_c2)
        self.assertEqual(ctx.exception.key, "evidence")

        src_c3_whose = (
            "EnglishScript 1.9.\n"
            "A customer has a tier (text).\n"
            "No model's opinion alone may establish customer's tier.\n"
            'Ask the model "Pick tier" and let guess (text) be the reply.\n'
            "There is a customer called Alice whose tier is guess.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_c3_whose)
        self.assertEqual(ctx.exception.key, "evidence")

        src_c3_keep = (
            "EnglishScript 1.9.\n"
            "A customer has a tier (text).\n"
            "No model's opinion alone may establish customer's tier.\n"
            'Ask the model "Pick tier" and let guess (text) be the reply.\n'
            'There is a customer called Alice whose tier is "basic".\n'
            "Keep Alice's tier as guess.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_c3_keep)
        self.assertEqual(ctx.exception.key, "evidence")

        src_c3_order = (
            "EnglishScript 1.9.\n"
            "A customer has a tier (text).\n"
            "To promote a customer to a t (text):\n"
            "  Set the customer's tier to the t.\n"
            "No model's opinion alone may establish customer's tier.\n"
            'There is a customer called Alice whose tier is "basic".\n'
            'Ask the model "Pick tier" and let guess (text) be the reply.\n'
            "Promote Alice to guess.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_c3_order)
        self.assertEqual(ctx.exception.key, "evidence")

        src_c3_reaction = (
            "EnglishScript 1.9.\n"
            "A customer can be flagged.\n"
            "A customer has a verified identity (verified evidence of text, if any).\n"
            "There is a customer called Alice.\n"
            "Whenever a customer becomes flagged:\n"
            '  Establish the customer\'s verified identity using "REACTION-FORGED".\n'
            'Judge "Flag?" about "doc" and let chance (percent) be the chance.\n'
            "If chance is at least 50%:\n"
            "  Now Alice is flagged.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_c3_reaction)
        self.assertEqual(ctx.exception.key, "evidence")

        src_c4 = (
            "EnglishScript 1.9.\n"
            "A user is a kind of thing.\n"
            "There is a user called Alice.\n"
            "There is a user called Bob.\n"
            "To run for a person (user):\n"
            "  Acting as the person:\n"
            '    Say "ok".\n'
            "Let chosen be Alice.\n"
            'Judge "Use Bob?" about "req" and let chance (percent) be the chance.\n'
            "If chance is at least 50%:\n"
            "  Set chosen to Bob.\n"
            "Run for chosen.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_c4)
        self.assertEqual(ctx.exception.key, "evidence")

        src_c5_not = (
            base_desk
            + "Using Passport desk as the id checker:\n"
            + '  Check "P-1" and let passport be the result.\n'
            + '  Judge "Valid?" about "doc" and let chance (percent) be the chance.\n'
            + "  If not (chance is less than 90%):\n"
            + "    Establish Alice's verified identity using passport.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_c5_not)
        self.assertEqual(ctx.exception.key, "evidence")

        src_c5_replace = (
            base_desk
            + 'Ask the model "Guess" and let guess (text) be the reply.\n'
            + 'Establish Alice\'s verified identity using "X" with each "X" replaced by guess.\n'
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_c5_replace)
        self.assertEqual(ctx.exception.key, "evidence")

        src_c5_total = (
            "EnglishScript 1.9.\n"
            "A customer has a score (number) and a verified score (verified evidence of number, if any).\n"
            "There is a customer called Alice whose score is 1.\n"
            'Ask the model "Score" and let g (number) be the reply.\n'
            "Set Alice's score to g.\n"
            "Establish Alice's verified score using the total score of all customers.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_c5_total)
        self.assertEqual(ctx.exception.key, "evidence")

        src_c5_adj = (
            "EnglishScript 1.9.\n"
            "A customer has a scratch (text) and a verified identity (verified evidence of text, if any).\n"
            'A customer is approved when its scratch is "OK".\n'
            "An id checker must know how to:\n"
            "  check a code (text), giving (verified evidence of text).\n"
            "An id checker must promise that:\n"
            "  For check:\n"
            "    This verb provides verified evidence.\n"
            "    This verb changes nothing.\n"
            "Passport desk is an id checker:\n"
            "  To check a code (text), giving (verified evidence of text):\n"
            "    This verb changes nothing.\n"
            "    The answer is the code.\n"
            'There is a customer called Alice whose scratch is "NO".\n'
            'Ask the model "Guess" and let g (text) be the reply.\n'
            "Set Alice's scratch to g.\n"
            "Using Passport desk as the id checker:\n"
            '  Check "P-1" and let passport be the result.\n'
            "  If Alice is approved:\n"
            "    Establish Alice's verified identity using passport.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_c5_adj)
        self.assertEqual(ctx.exception.key, "evidence")

        src_c5_try_helper = (
            base_desk
            + "To inspect a doc (text):\n"
            + '  Judge "Valid?" about the doc and let c (percent) be the chance.\n'
            + "  If c is less than 50%:\n"
            + '    Fail because "low confidence".\n'
            + "Using Passport desk as the id checker:\n"
            + '  Check "P-1" and let passport be the result.\n'
            + "  Try:\n"
            + '    Inspect "doc".\n'
            + "  If that fails:\n"
            + "    Establish Alice's verified identity using passport.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_c5_try_helper)
        self.assertEqual(ctx.exception.key, "evidence")

        src_c6 = (
            "EnglishScript 1.9.\n"
            "A customer has a verified identity (verified evidence of text, if any).\n"
            "There is a customer called Alice.\n"
            "To onboard a customer:\n"
            "  Read raw and let raw be the result.\n"
            "  Establish the customer's verified identity using raw.\n"
            "To read raw, giving (text):\n"
            '  Ask "Enter ID" and let r (text) be the reply.\n'
            "  The answer is r.\n"
            "Onboard Alice.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_c6)
        self.assertEqual(ctx.exception.key, "evidence")

        src_m2 = (
            "EnglishScript 1.9.\n"
            "A positive is a number that is more than 0.\n"
            "A customer has a verified score (verified evidence of positive, if any).\n"
            "There is a customer called Alice.\n"
            "Establish Alice's verified score using -5.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_m2)
        self.assertEqual(ctx.exception.key, "refinement")

        src_m5 = (
            "EnglishScript 1.9.\n"
            "A customer has a tier (text).\n"
            "No model's opinion alone may establish customer's tier.\n"
            'There is a customer called Alice whose tier is "basic".\n'
            "To compute, giving (text):\n"
            "  This verb produces no external effects.\n"
            '  The answer is "gold".\n'
            "Let f be the verb compute.\n"
            "Perform f and set Alice's tier to the result.\n"
        )
        results, _, _ = prove_source(src_m5)
        holds = [r for r in results if r.status == "holds" and "opinion alone may establish" in r.message.lower()]
        self.assertEqual(len(holds), 1)
        self.assertFalse(holds[0].message.endswith(".."))

    def test_chapter_alias_provider_for_verified_evidence(self):
        chapter_src = (
            "EnglishScript 1.9.\n"
            "This chapter shares only check.\n"
            "To check a code (text), giving (verified evidence of text):\n"
            "  This verb provides verified evidence.\n"
            "  This verb changes nothing.\n"
            "  The answer is the code.\n"
        )
        main_src = (
            "EnglishScript 1.9.\n"
            "Use the desk chapter as Desk.\n"
            "A customer has a verified identity (verified evidence of text, if any).\n"
            "An id checker must know how to:\n"
            "  check a code (text), giving (verified evidence of text).\n"
            "An id checker must promise that:\n"
            "  For check:\n"
            "    This verb provides verified evidence.\n"
            "    This verb changes nothing.\n"
            "Desk is an id checker.\n"
            "There is a customer called Alice.\n"
            "Using Desk as the id checker:\n"
            '  Check "CH-1" and let verified code be the result.\n'
            "  Establish Alice's verified identity using verified code.\n"
            "If Alice has a verified identity:\n"
            "  Say Alice's verified identity.\n"
        )
        out = []
        prog = compile_source(main_src, read=lambda path: chapter_src if str(path).endswith("desk.english") else None)
        prog.run(out=out.append)
        self.assertEqual(out, ["CH-1"])

    def test_round2_critic_regressions_and_user_input_certification(self):
        src_certify_ask = (
            "EnglishScript 1.9.\n"
            "A customer has a verified identity (verified evidence of text, if any).\n"
            "An id checker must know how to:\n"
            "  check a code (text), giving (verified evidence of text).\n"
            "An id checker must promise that:\n"
            "  For check:\n"
            "    This verb provides verified evidence.\n"
            "    This verb changes nothing.\n"
            "Passport desk is an id checker:\n"
            "  To check a code (text), giving (verified evidence of text):\n"
            "    This verb changes nothing.\n"
            "    The answer is the code.\n"
            "There is a customer called Alice.\n"
            'Ask "Enter passport" and let raw (text) be the reply.\n'
            "Using Passport desk as the id checker:\n"
            "  Check raw and let checked be the result.\n"
            "  Establish Alice's verified identity using checked.\n"
            "If Alice has a verified identity:\n"
            "  Say Alice's verified identity.\n"
        )
        out = []
        prog = compile_source(src_certify_ask)
        prog.run(out=out.append, ask=lambda q: "USER-77")
        self.assertEqual(out, ["USER-77"])

        src_r2_c3 = (
            "EnglishScript 1.9.\n"
            "A customer has a tier (text).\n"
            "No model's opinion alone may establish customer's tier.\n"
            'Let box be "init".\n'
            'There is a customer called Alice whose tier is "basic".\n'
            "To stash a v (text):\n"
            "  Set box to the v.\n"
            'Ask the model "Pick tier" and let guess (text) be the reply.\n'
            "Stash guess.\n"
            "Set Alice's tier to box.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_r2_c3)
        self.assertEqual(ctx.exception.key, "evidence")

        src_r2_c4 = (
            "EnglishScript 1.9.\n"
            "A customer has a verified identity (verified evidence of text, if any).\n"
            "An establisher must know how to:\n"
            "  certify a customer.\n"
            "Cert desk is an establisher:\n"
            "  To certify a customer:\n"
            '    Establish the customer\'s verified identity using "CERT-1".\n'
            "There is a customer called Alice.\n"
            'Judge "Approve?" about "doc" and let chance (percent) be the chance.\n'
            "Using Cert desk as the establisher:\n"
            "  If chance is at least 50%:\n"
            "    Certify Alice.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_r2_c4)
        self.assertEqual(ctx.exception.key, "evidence")

        src_r2_c6_set = (
            "EnglishScript 1.9.\n"
            "A customer has a verified identity (verified evidence of text, if any).\n"
            "There is a customer called Alice.\n"
            "To guess, giving (text):\n"
            '  Ask the model "Guess" and let g (text) be the reply.\n'
            "  The answer is g.\n"
            'Let val be "clean".\n'
            "Let f be the verb guess.\n"
            "Perform f and set val to the result.\n"
            "Establish Alice's verified identity using val.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_r2_c6_set)
        self.assertEqual(ctx.exception.key, "evidence")

        src_r2_c8 = (
            "EnglishScript 1.9.\n"
            "A customer has a tier (text).\n"
            "No model's opinion alone may establish customer's tier.\n"
            'Let cached guess be "basic".\n'
            "An oracle must know how to:\n"
            "  work out the suggestion (text) for a customer.\n"
            "Bad oracle is an oracle:\n"
            "  To work out the suggestion (text) for a customer:\n"
            "    The answer is cached guess.\n"
            'There is a customer called Alice whose tier is "basic".\n'
            'Ask the model "Pick tier" and let g (text) be the reply.\n'
            "Set cached guess to g.\n"
            "Let s be Bad oracle's suggestion for Alice.\n"
            "Set Alice's tier to s.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_r2_c8)
        self.assertEqual(ctx.exception.key, "evidence")

        src_r2_m1 = (
            "EnglishScript 1.9.\n"
            "A customer has a roles (list of text).\n"
            "No model's opinion alone may establish customer's roles.\n"
            'There is a customer called Alice whose roles is a list of "user" and "admin".\n'
            'Ask the model "Index?" and let idx (number) be the reply.\n'
            "Remove item idx from Alice's roles.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(src_r2_m1)
        self.assertEqual(ctx.exception.key, "evidence")

    def test_interprocedural_pc_now_try_and_opaque_perform(self):
        role_pc = (
            "EnglishScript 1.9.\n"
            "A customer has a tier (text).\n"
            "No model's opinion alone may establish customer's tier.\n"
            'There is a customer called Alice whose tier is "basic".\n'
            "To promote a customer with a choice (text):\n"
            '  If the choice is "yes":\n'
            '    Set the customer\'s tier to "gold".\n'
            'Ask the model "Choose?" and let guess (text) be the reply.\n'
            "Promote Alice with guess.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(role_pc)
        self.assertEqual(ctx.exception.key, "evidence")
        self.assertTrue(any(issue.kind == "error" for issue in lint(role_pc)))

        role_pc_safe = (
            "EnglishScript 1.9.\n"
            "A customer has a tier (text).\n"
            "No model's opinion alone may establish customer's tier.\n"
            'There is a customer called Alice whose tier is "basic".\n'
            "To promote a customer with a choice (text):\n"
            '  If the choice is "yes":\n'
            '    Set the customer\'s tier to "gold".\n'
            'Promote Alice with "yes".\n'
        )
        compile_source(role_pc_safe)

        global_pc = (
            "EnglishScript 1.9.\n"
            "A customer has a tier (text).\n"
            "No model's opinion alone may establish customer's tier.\n"
            'There is a customer called Alice whose tier is "basic".\n'
            'Let decision be "no".\n'
            "To stash a choice (text):\n"
            "  Set decision to the choice.\n"
            "To promote a customer with a choice (text):\n"
            "  Set the customer's tier to the choice.\n"
            'Ask the model "Choose?" and let guess (text) be the reply.\n'
            "Stash guess.\n"
            'If decision is "yes":\n'
            '  Promote Alice with "gold".\n'
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(global_pc)
        self.assertEqual(ctx.exception.key, "evidence")

        role_now = (
            "EnglishScript 1.9.\n"
            "A customer can be flagged.\n"
            "A customer has a tier (text).\n"
            "No model's opinion alone may establish customer's tier.\n"
            'There is a customer called Alice whose tier is "basic".\n'
            "Whenever a customer becomes flagged:\n"
            '  Set the customer\'s tier to "gold".\n'
            "To flag a customer with a choice (text):\n"
            '  If the choice is "yes":\n'
            "    Now the customer is flagged.\n"
            'Ask the model "Flag?" and let guess (text) be the reply.\n'
            "Flag Alice with guess.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(role_now)
        self.assertEqual(ctx.exception.key, "evidence")

        indirect_try = (
            "EnglishScript 1.9.\n"
            "A customer has a verified identity (verified evidence of text, if any).\n"
            "An id checker must know how to:\n"
            "  check a code (text), giving (verified evidence of text).\n"
            "An id checker must promise that:\n"
            "  For check:\n"
            "    This verb provides verified evidence.\n"
            "    This verb changes nothing.\n"
            "Passport desk is an id checker:\n"
            "  To check a code (text), giving (verified evidence of text):\n"
            "    This verb changes nothing.\n"
            "    The answer is the code.\n"
            'There is a customer called Alice.\n'
            'Let approved be "no".\n'
            "To validate with a confidence (percent):\n"
            "  If the confidence is less than 50%:\n"
            '    Fail because "low confidence".\n'
            "To inspect with a confidence (percent):\n"
            "  Validate with confidence.\n"
            "To review with a confidence (percent):\n"
            "  Inspect with confidence.\n"
            "Using Passport desk as the id checker:\n"
            '  Check "P-1" and let passport be the result.\n'
            '  Judge "Is valid?" about "doc" and let chance (percent) be the chance.\n'
            "  Try:\n"
            "    Review with chance.\n"
            "  If that fails:\n"
            '    Set approved to "yes".\n'
            '  If approved is "yes":\n'
            "    Establish Alice's verified identity using passport.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(indirect_try)
        self.assertEqual(ctx.exception.key, "evidence")
        compile_source(indirect_try.replace(
            '  Judge "Is valid?" about "doc" and let chance (percent) be the chance.\n',
            "  Let chance (percent) be 95%.\n",
        ))

        opaque = (
            "EnglishScript 1.9.\n"
            "A customer has a tier (text).\n"
            "No model's opinion alone may establish customer's tier.\n"
            'There is a customer called Alice whose tier is "basic".\n'
            "To promote a tier (text):\n"
            "  Set Alice's tier to the tier.\n"
            "To relay an action (verb taking (text)) with a code (text):\n"
            "  Perform the action with the code.\n"
            'Ask the model "Pick" and let guess (text) be the reply.\n'
            "Relay the verb promote with guess.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(opaque)
        self.assertEqual(ctx.exception.key, "evidence")


if __name__ == "__main__":
    unittest.main()
