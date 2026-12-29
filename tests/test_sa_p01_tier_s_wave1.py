import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import englishscript
from englishscript import EnglishError, compile_source, lint, prove_source
from englishscript.describe import build_certificate, render_certificate
from englishscript.web_targets import build_static_site, build_web_app


def run_src(src, *, model=None, judge=None, judges=None, folder=None):
    out = []
    prog = compile_source(src, folder=folder)
    world = prog.run(out=out.append, model=model, judge=judge, judges=judges)
    return out, world


class FakeModel:
    def __init__(self, replies):
        self.replies = list(replies)

    def __call__(self, question, state, shape, complaint=None):
        return self.replies.pop(0) if self.replies else "ok"


class Wave1TierSTests(unittest.TestCase):
    def test_version_and_headers_1_1_to_1_6(self):
        self.assertTrue(englishscript.__version__.startswith("1."))
        for minor in range(0, 7):
            out, _ = run_src(f'EnglishScript 1.{minor}.\nSay "ok".\n')
            self.assertEqual(out, ["ok"])
        with self.assertRaises(EnglishError):
            compile_source('EnglishScript 2.0.\nSay "bad".\n')

    def test_p11_depends_only_and_declassification(self):
        src = (
            "EnglishScript 1.1.\n"
            "A patient has a label (text), an age (number), a heart rate (number) and a confidential diagnosis (text).\n"
            "To work out the triage priority (number) for a patient:\n"
            "  The answer depends only on the patient's age and the patient's heart rate.\n"
            "  If the patient's heart rate is more than 120:\n"
            "    The answer is 1.\n"
            "  The answer is 2.\n"
            "To work out the public acuity band (text) for a patient:\n"
            '  Let band be "urgent" if the patient\'s diagnosis is "Cardiac Arrest", otherwise "routine".\n'
            '  Release band as public because "Safe-harbor tier only; diagnosis wording is never disclosed".\n'
            "  The answer is band.\n"
            'There is a patient called Pat whose label is "Pat", whose age is 42, whose heart rate is 130 and whose diagnosis is "Cardiac Arrest".\n'
            'Say "{the triage priority for Pat}: {the public acuity band for Pat}".\n'
        )
        out, _ = run_src(src)
        self.assertEqual(out, ["1: urgent"])
        prog = compile_source(src)
        self.assertEqual(len(prog.compiler.declassifications), 1)
        self.assertIn("Safe-harbor", prog.compiler.declassifications[0]["reason"])

    def test_p11_depends_only_violation_and_cancellation(self):
        bad = (
            "A patient has an age (number) and a confidential diagnosis (text).\n"
            "To work out the score (number) for a patient:\n"
            "  The answer depends only on the patient's age.\n"
            '  If the patient\'s diagnosis is "High":\n'
            "    The answer is 10.\n"
            "  The answer is the patient's age.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(bad)
        self.assertEqual(ctx.exception.key, "privacy")
        self.assertIn("diagnosis", ctx.exception.message)

        cancels = (
            "An applicant has an age (number) and a postal code (number).\n"
            "To work out the clean score (number) for an applicant:\n"
            "  The answer depends only on the applicant's age.\n"
            "  Let raw be the applicant's age + the applicant's postal code - the applicant's postal code.\n"
            "  The answer is raw.\n"
            "There is an applicant called Amy whose age is 30 and whose postal code is 90210.\n"
            "Say the clean score for Amy.\n"
        )
        out, _ = run_src(cancels)
        self.assertEqual(out, ["30"])

    def test_p11_covert_channels_and_release_refusals(self):
        cases = [
            (
                "implicit_var_to_model",
                "A patient has a confidential diagnosis (text).\n"
                'There is a patient called Pat whose diagnosis is "Oncology".\n'
                'Let tone be "neutral".\n'
                'If Pat\'s diagnosis is "Oncology":\n'
                '  Set tone to "gentle".\n'
                'Ask the model "Greet" about tone and let reply (text) be the reply.\n',
            ),
            (
                "conditional_sink",
                "A patient has a confidential diagnosis (text).\n"
                'There is a patient called Pat whose diagnosis is "Oncology".\n'
                'If Pat\'s diagnosis is "Oncology":\n'
                '  Ask the model "Ping" and let reply (text) be the reply.\n',
            ),
            (
                "conditional_public_mutation",
                "A patient has a confidential diagnosis (text) and a label (text).\n"
                'There is a patient called Pat whose diagnosis is "Oncology" and whose label is "a".\n'
                'If Pat\'s diagnosis is "Oncology":\n'
                '  Set Pat\'s label to "b".\n',
            ),
            (
                "early_exit_covert",
                "A patient has a confidential diagnosis (text).\n"
                "To ping a patient:\n"
                '  If the patient\'s diagnosis is "Oncology":\n'
                "    Stop.\n"
                '  Ask the model "Ping" and let reply (text) be the reply.\n',
            ),
            (
                "try_fail_covert",
                "A patient has a confidential diagnosis (text).\n"
                'There is a patient called Pat whose diagnosis is "Oncology".\n'
                "Try:\n"
                '  If Pat\'s diagnosis is "Oncology":\n'
                '    Fail because "stop".\n'
                "If that fails:\n"
                '  Ask the model "Fallback" and let reply (text) be the reply.\n',
            ),
            (
                "release_whole_private_thing",
                "A patient has a confidential diagnosis (text).\n"
                'There is a patient called Pat whose diagnosis is "Oncology".\n'
                "Let p be Pat.\n"
                'Release p as public because "Trying to leak".\n',
            ),
            (
                "release_empty_reason",
                "A patient has a confidential diagnosis (text).\n"
                'There is a patient called Pat whose diagnosis is "Oncology".\n'
                'Let band be "urgent" if Pat\'s diagnosis is "Oncology", otherwise "ok".\n'
                'Release band as public because "".\n',
            ),
        ]
        for label, src in cases:
            with self.subTest(label):
                with self.assertRaises(EnglishError) as ctx:
                    compile_source(src)
                self.assertEqual(ctx.exception.key, "privacy")

    def test_p6_choice_set_and_kind_shorthand_lifecycles(self):
        good = (
            "EnglishScript 1.2.\n"
            "An order status is one of draft, submitted, approved or shipped.\n"
            "An order status begins as draft.\n"
            "An order status may move from draft to submitted.\n"
            "An order status may move from submitted to approved.\n"
            "An order status may move from approved to shipped.\n"
            "An order has a status (order status).\n"
            "To submit an order:\n"
            "  If the order's status is draft:\n"
            "    Set the order's status to submitted.\n"
            "Whenever an order's status becomes submitted:\n"
            '  Say "submitted!".\n'
            "There is an order called First Order.\n"
            "Submit First Order.\n"
            "Say First Order's status.\n"
        )
        out, _ = run_src(good)
        self.assertEqual(out, ["submitted!", "submitted"])

        bad_skip = (
            "An order status is one of draft, submitted or shipped.\n"
            "An order status begins as draft.\n"
            "An order status may move from draft to submitted.\n"
            "An order status may move from submitted to shipped.\n"
            "An order has a status (order status).\n"
            "There is an order called First Order.\n"
            "Set First Order's status to shipped.\n"
        )
        with self.assertRaises(EnglishError):
            compile_source(bad_skip)

        bad_init = (
            "An order status is one of draft or shipped.\n"
            "An order status begins as draft.\n"
            "An order status may move from draft to shipped.\n"
            "An order has a status (order status).\n"
            "There is an order called First Order whose status is shipped.\n"
        )
        with self.assertRaises(EnglishError):
            compile_source(bad_init)

        bad_unreachable = (
            "An order status is one of draft, submitted or orphan.\n"
            "An order status begins as draft.\n"
            "An order status may move from draft to submitted.\n"
        )
        with self.assertRaises(EnglishError):
            compile_source(bad_unreachable)

        shorthand = (
            "A shift has a title (text).\n"
            "A shift begins as open.\n"
            "A shift may move from open to filled.\n"
            "To assign a shift:\n"
            "  If the shift is open:\n"
            "    Now the shift is filled.\n"
            'There is a shift called Night whose title is "Night".\n'
            "Assign Night.\n"
            "If Night is filled:\n"
            '  Say "filled".\n'
        )
        out2, _ = run_src(shorthand)
        self.assertEqual(out2, ["filled"])

        bad_neg = (
            "A shift has a title (text).\n"
            "A shift begins as open.\n"
            "A shift may move from open to filled.\n"
            'There is a shift called Night whose title is "Night".\n'
            "Now Night is not open.\n"
        )
        with self.assertRaises(EnglishError):
            compile_source(bad_neg)

    def test_p2_scoped_abilities_clock_and_reactions(self):
        src = (
            "EnglishScript 1.3.\n"
            "A pager must know how to:\n"
            "  alert a note (text).\n"
            "Live Pager is a pager:\n"
            "  To alert a note (text):\n"
            '    Say "LIVE: {the note}".\n'
            "Silent Pager is a pager:\n"
            "  To alert a note (text):\n"
            '    Say "TEST: {the note}".\n'
            "To escalate a message (text):\n"
            "  This verb needs a pager.\n"
            "  Alert the message.\n"
            "Using Live Pager as the pager:\n"
            '  Escalate "outer".\n'
            "  Using Silent Pager as the pager:\n"
            '    Escalate "inner".\n'
            '  In the pager, alert "explicit".\n'
            'Using the fixed date "2026-06-15" as the clock:\n'
            '  Say "{today} / {tomorrow} / {yesterday}".\n'
        )
        out, _ = run_src(src)
        self.assertEqual(
            out,
            ["LIVE: outer", "TEST: inner", "LIVE: explicit", "2026-06-15 / 2026-06-16 / 2026-06-14"],
        )

        missing = (
            "A pager must know how to:\n"
            "  alert a note (text).\n"
            "To escalate a message (text):\n"
            "  This verb needs a pager.\n"
            "  Alert the message.\n"
            'Escalate "boom".\n'
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(missing)
        self.assertIn("no pager is installed", ctx.exception.message)

    def test_e9_authority_delegation_attenuation_and_denial(self):
        src = (
            "EnglishScript 1.4.\n"
            "A person has a title (text).\n"
            "A buyer is a kind of person.\n"
            "An assistant is a kind of person.\n"
            "An order has a total (USD).\n"
            "To purchase an order:\n"
            "  This verb spends the order's total.\n"
            '  Say "Bought for {the order\'s total}".\n'
            "A buyer may purchase an order.\n"
            'There is a buyer called Alice whose title is "Lead".\n'
            'There is an assistant called Helper whose title is "Bot".\n'
            "There is an order called Chair whose total is $60.\n"
            "There is an order called Desk whose total is $50.\n"
            "Authorize Helper on behalf of Alice to purchase up to $100 until tomorrow.\n"
            "Acting as Helper:\n"
            "  Purchase Chair.\n"
            "  Try:\n"
            "    Purchase Desk.\n"
            "  If that fails:\n"
            '    Say "over budget".\n'
            "Revoke Helper's authorization from Alice to purchase.\n"
            "Acting as Helper:\n"
            "  Try:\n"
            "    Purchase Chair.\n"
            "  If that fails:\n"
            '    Say "revoked".\n'
        )
        out, _ = run_src(src)
        self.assertEqual(out, ["Bought for $60", "over budget", "revoked"])

        no_actor = (
            "A buyer has a title (text).\n"
            "An order has a total (USD).\n"
            "To purchase an order:\n"
            '  Say "ok".\n'
            "A buyer may purchase an order.\n"
            "There is an order called Chair whose total is $10.\n"
            "Purchase Chair.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(no_actor)
        self.assertEqual(ctx.exception.key, "authority")

        attenuation = (
            "A person has a title (text).\n"
            "A buyer is a kind of person.\n"
            "An intern is a kind of person.\n"
            "An order has a total (USD).\n"
            "To purchase an order:\n"
            '  Say "bought".\n'
            "Only a buyer may purchase an order.\n"
            'There is a buyer called Alice whose title is "Lead".\n'
            'There is an intern called Bob whose title is "Intern".\n'
            "There is an order called Chair whose total is $10.\n"
            "Acting as Bob:\n"
            "  Acting as Alice:\n"
            "    Try:\n"
            "      Purchase Chair.\n"
            "    If that fails:\n"
            '      Say "blocked escalation".\n'
        )
        out_att, _ = run_src(attenuation)
        self.assertEqual(out_att, ["blocked escalation"])

        nobody = (
            "A person has a title (text).\n"
            "To wipe everything:\n"
            '  Say "wiped".\n'
            "Nobody may wipe everything.\n"
            'There is a person called Admin whose title is "Root".\n'
            "Acting as Admin:\n"
            "  Wipe everything.\n"
        )
        with self.assertRaises(EnglishError):
            compile_source(nobody)

    def test_w5_static_and_web_targets(self):
        static_src = (
            "EnglishScript 1.5.\n"
            "Use the page library.\n"
            'There is a heading called Title whose wording is "Hello Static".\n'
        )
        art = build_static_site(static_src)
        self.assertIn("index.html", art.files)
        self.assertIn("style.css", art.files)
        self.assertNotIn("app.js", art.files)
        self.assertIn(b"Hello Static", art.files["index.html"])

        app_src = (
            "EnglishScript 1.5.\n"
            "Use the page library.\n"
            "Let count be 0.\n"
            'There is a heading called Readout whose wording is "0".\n'
            'There is a button called Increment whose label is "+1".\n'
            'Keep Readout\'s wording as "{count}".\n'
            "Whenever Increment becomes pressed:\n"
            "  Add 1 to count.\n"
        )
        with self.assertRaises(EnglishError):
            build_static_site(app_src)
        web_art = build_web_app(app_src)
        self.assertIn("index.html", web_art.files)
        self.assertIn("app.js", web_art.files)
        self.assertIn("style.css", web_art.files)

        loop_app = (
            "Use the page library.\n"
            "Let total be 0.\n"
            "Let i be 0.\n"
            'There is a heading called Out whose wording is "0".\n'
            'There is a button called Run whose label is "Go".\n'
            'Keep Out\'s wording as "{total}".\n'
            "Whenever Run becomes pressed:\n"
            "  Repeat 5 times:\n"
            "    Add 1 to i.\n"
            "    If i is 3:\n"
            "      Stop repeating.\n"
            "  Let nums be a list of 10, 20 and 30.\n"
            "  For each n in nums:\n"
            "    Add n to total.\n"
        )
        loop_art = build_web_app(loop_app)
        js_text = loop_art.files["app.js"].decode("utf-8")
        self.assertIn("break", js_text)
        self.assertIn("iterItems", js_text)

        wait_app = (
            "Use the page library.\n"
            'There is a button called Go whose label is "Go".\n'
            "Whenever Go becomes pressed:\n"
            "  Wait for 1 second.\n"
        )
        with self.assertRaises(EnglishError):
            build_web_app(wait_app)

    def test_e15_assumptions_and_guarantee_certificates(self):
        src = (
            "EnglishScript 1.6.\n"
            "Let exchange rate be 2.\n"
            "An assumption called rate ceiling is that exchange rate is at least 1 and exchange rate is at most 5.\n"
            'An assumption called feed stays live is "The exchange service stays online".\n'
            "Provided rate ceiling:\n"
            "  In every case, exchange rate * 10 is at least 10.\n"
        )
        results, _, _ = prove_source(src)
        self.assertTrue(results)
        self.assertEqual(results[0].status, "holds")
        self.assertIn("rate ceiling", results[0].assumptions)

        cert = build_certificate(src)
        self.assertTrue(cert.conditional)
        md = render_certificate(cert, fmt="markdown")
        self.assertIn("rate ceiling", md)
        js = json.loads(render_certificate(cert, fmt="json"))
        self.assertTrue(js["conditional"])

        broken_at_runtime = (
            "Let exchange rate be 2.\n"
            "An assumption called rate ceiling is that exchange rate is at least 1.\n"
            "Set exchange rate to 0.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            run_src(broken_at_runtime)
        self.assertEqual(ctx.exception.key, "broken_assumption")

        contradiction = (
            "Let x be 2.\n"
            "An assumption called low is that x is at most 3.\n"
            "An assumption called high is that x is at least 5.\n"
        )
        with self.assertRaises(EnglishError):
            compile_source(contradiction)

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "prog.english"
            p.write_text(src, encoding="utf-8")
            res_strict = subprocess.run(
                [sys.executable, "-m", "englishscript", str(p), "--certificate", "--strict-guarantees"],
                capture_output=True, text=True,
            )
            self.assertEqual(res_strict.returncode, 1)
            res_allow = subprocess.run(
                [sys.executable, "-m", "englishscript", str(p), "--certificate", "--strict-guarantees", "--allow-assumptions"],
                capture_output=True, text=True,
            )
            self.assertEqual(res_allow.returncode, 0)

    def test_wave1_adversarial_p11_bypasses_closed(self):
        for_each_priv = (
            "A patient has a label (text) and a confidential diagnosis (text).\n"
            'There is a patient called Pat whose label is "Pat" and whose diagnosis is "Oncology".\n'
            "For each patient:\n"
            "  Say the patient's label.\n"
        )
        out, _ = run_src(for_each_priv)
        self.assertEqual(out, ["Pat"])

        bad_target_dep = (
            "A patient has an age (number), a postal code (number) and a score (number).\n"
            "To rate a patient:\n"
            "  The patient's score depends only on the patient's age.\n"
            "  Set the patient's score to the patient's postal code.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(bad_target_dep)
        self.assertEqual(ctx.exception.key, "privacy")

        bad_global_dep = (
            "Let secret offset be 5.\n"
            "A patient has an age (number).\n"
            "To work out the score (number) for a patient:\n"
            "  The answer depends only on the patient's age.\n"
            "  The answer is the patient's age + secret offset.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(bad_global_dep)
        self.assertEqual(ctx.exception.key, "privacy")

        bad_helper_dep = (
            "A patient has an age (number) and a confidential diagnosis (text).\n"
            "To work out the hidden code (number) for a patient:\n"
            '  The answer is 1 if the patient\'s diagnosis is "Oncology", otherwise 0.\n'
            "To work out the score (number) for a patient:\n"
            "  The answer depends only on the patient's age.\n"
            "  The answer is the patient's age + the hidden code for the patient.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(bad_helper_dep)
        self.assertEqual(ctx.exception.key, "privacy")

        nested_exit = (
            "A patient has a confidential diagnosis (text).\n"
            "To ping a patient:\n"
            "  If 1 is 1:\n"
            '    If the patient\'s diagnosis is "Oncology":\n'
            "      Stop.\n"
            '  Ask the model "Ping" and let reply (text) be the reply.\n'
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(nested_exit)
        self.assertEqual(ctx.exception.key, "privacy")

        try_div_zero = (
            "A patient has a private code (number).\n"
            "There is a patient called Pat whose code is 0.\n"
            "Try:\n"
            "  Let z be 1 / Pat's code.\n"
            "If that fails:\n"
            '  Ask the model "Zero" and let reply (text) be the reply.\n'
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(try_div_zero)
        self.assertEqual(ctx.exception.key, "privacy")

        priv_rx = (
            "A patient has a label (text), a confidential diagnosis (text) and a private flag (number).\n"
            'A patient is flagged when its flag is 1.\n'
            'There is a patient called Pat whose label is "a", whose diagnosis is "Oncology" and whose flag is 0.\n'
            "Whenever a patient becomes flagged:\n"
            '  Set the patient\'s label to "leaked".\n'
            'If Pat\'s diagnosis is "Oncology":\n'
            "  Set Pat's flag to 1.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(priv_rx)
        self.assertEqual(ctx.exception.key, "privacy")

        perform_pc = (
            "A patient has a label (text) and a confidential diagnosis (text).\n"
            'There is a patient called Pat whose label is "a" and whose diagnosis is "Oncology".\n'
            "To mark a patient:\n"
            '  Set the patient\'s label to "marked".\n'
            "Let f be the verb mark.\n"
            'If Pat\'s diagnosis is "Oncology":\n'
            "  Perform f with Pat.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(perform_pc)
        self.assertEqual(ctx.exception.key, "privacy")

    def test_wave1_adversarial_p6_tagged_union_and_optional(self):
        tagged_src = (
            "EnglishScript 1.2.\n"
            "A shift status is one of:\n"
            "  open.\n"
            "  assigned with a clinician (text).\n"
            "  completed with a signer (text).\n"
            "A shift status begins as open.\n"
            "A shift status may move from open to assigned.\n"
            "A shift status may move from assigned to completed.\n"
            "A shift has a status (shift status).\n"
            "To assign a shift to a doctor (text):\n"
            "  If the shift's status is open:\n"
            "    Set the shift's status to assigned whose clinician is the doctor.\n"
            "There is a shift called Night Shift.\n"
            'Assign Night Shift to "Dr. Park".\n'
            "If Night Shift's status is assigned:\n"
            "  Say Night Shift's status's clinician.\n"
        )
        out, _ = run_src(tagged_src)
        self.assertEqual(out, ["Dr. Park"])

        opt_life = (
            "An order status is one of draft or sent.\n"
            "An order status begins as draft.\n"
            "An order status may move from draft to sent.\n"
            "An order has a status (order status, if any).\n"
            "There is an order called Empty whose status is nothing.\n"
            'Say "ok".\n'
        )
        out2, _ = run_src(opt_life)
        self.assertEqual(out2, ["ok"])

        dyn_bad_init = (
            "An order status is one of draft or sent.\n"
            "An order status begins as draft.\n"
            "An order status may move from draft to sent.\n"
            "An order has a status (order status).\n"
            "To create an order in a st (order status):\n"
            "  There is a new order whose status is the st.\n"
        )
        with self.assertRaises(EnglishError):
            compile_source(dyn_bad_init)

    def test_wave1_adversarial_p2_and_e9_closed(self):
        perform_escape = (
            "A pager must know how to:\n"
            "  alert a note (text).\n"
            "To escalate a msg (text):\n"
            "  This verb needs a pager.\n"
            "  Alert the msg.\n"
            "Let f be the verb escalate.\n"
            'Perform f with "boom".\n'
        )
        with self.assertRaises(EnglishError):
            compile_source(perform_escape)

        workout_escape = (
            "An oracle must know how to:\n"
            "  quote a code (text), giving (number).\n"
            "To work out the rate (number) for a code (text):\n"
            "  This value needs an oracle.\n"
            "  The answer is 1.\n"
            'Say the rate for "A".\n'
        )
        with self.assertRaises(EnglishError):
            compile_source(workout_escape)

        bad_using = (
            "Using 42 as the judge:\n"
            '  Say "nope".\n'
        )
        with self.assertRaises(EnglishError):
            compile_source(bad_using)

        mock_web_and_model = (
            "Use the web library.\n"
            "A fetcher must know how to:\n"
            "  fetch a url (text), giving (text).\n"
            "Stub Fetcher is a fetcher:\n"
            "  To fetch a url (text), giving (text):\n"
            '    The answer is "stub-body".\n'
            "A responder must know how to:\n"
            "  respond to a q (text), giving (text).\n"
            "Stub Responder is a responder:\n"
            "  To respond to a q (text), giving (text):\n"
            '    The answer is "stub-reply".\n'
            "Using Stub Fetcher as the web:\n"
            '  Ask the web for "https://example.test" and let page (text) be the reply.\n'
            "  Say page.\n"
            "Using Stub Responder as the model:\n"
            '  Ask the model "Hi" and let ans (text) be the reply.\n'
            "  Say ans.\n"
        )
        out_wm, _ = run_src(mock_web_and_model)
        self.assertEqual(out_wm, ["stub-body", "stub-reply"])

        perform_auth_bypass = (
            "A buyer has a title (text).\n"
            "An order has a total (USD).\n"
            "To purchase an order:\n"
            '  Say "bought".\n'
            "A buyer may purchase an order.\n"
            "There is an order called Chair whose total is $10.\n"
            "Let f be the verb purchase.\n"
            "Perform f with Chair.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(perform_auth_bypass)
        self.assertEqual(ctx.exception.key, "authority")

        revoke_escalation = (
            "A person has a title (text).\n"
            "A buyer is a kind of person.\n"
            "An intern is a kind of person.\n"
            "An order has a total (USD).\n"
            "To purchase an order:\n"
            '  Say "bought".\n'
            "A buyer may purchase an order.\n"
            'There is a buyer called Alice whose title is "Lead".\n'
            'There is an intern called Helper whose title is "Bot".\n'
            'There is an intern called Bob whose title is "Bob".\n'
            "Authorize Helper on behalf of Alice to purchase until tomorrow.\n"
            "Acting as Bob:\n"
            "  Acting as Alice:\n"
            "    Try:\n"
            "      Revoke Helper's authorization from Alice to purchase.\n"
            "    If that fails:\n"
            '      Say "revoke blocked".\n'
        )
        out_rev, _ = run_src(revoke_escalation)
        self.assertEqual(out_rev, ["revoke blocked"])

        only_plus_when = (
            "A buyer has a title (text).\n"
            "An order has a total (USD).\n"
            "To purchase an order:\n"
            '  Say "bought".\n'
            "Only a buyer may purchase an order.\n"
            "A buyer may purchase an order when the order's total is at most $50.\n"
            'There is a buyer called Alice whose title is "Lead".\n'
            "There is an order called Yacht whose total is $500.\n"
            "Acting as Alice:\n"
            "  Try:\n"
            "    Purchase Yacht.\n"
            "  If that fails:\n"
            '    Say "over cap".\n'
        )
        out_cap, _ = run_src(only_plus_when)
        self.assertEqual(out_cap, ["over cap"])

        cond_nobody = (
            "A buyer has a title (text).\n"
            "An order has a total (USD).\n"
            "To purchase an order:\n"
            '  Say "bought".\n'
            "A buyer may purchase an order.\n"
            "Nobody may purchase an order when the order's total is more than $1000.\n"
            'There is a buyer called Alice whose title is "Lead".\n'
            "There is an order called Jet whose total is $2000.\n"
            "Acting as Alice:\n"
            "  Purchase Jet.\n"
        )
        with self.assertRaises(EnglishError):
            compile_source(cond_nobody)

        non_actor_auth = (
            "To ping:\n"
            '  Say "ok".\n'
            "Authorize 1 on behalf of 2 to ping.\n"
        )
        with self.assertRaises(EnglishError):
            compile_source(non_actor_auth)

    def test_wave1_adversarial_e15_vacuous_and_cli_strict(self):
        vacuous = (
            "Let x be 2.\n"
            "An assumption called pos is that x is at least 1.\n"
            "Set x to -10.\n"
            "Provided pos:\n"
            "  In every case, 1 is 2.\n"
        )
        results, _, _ = prove_source(vacuous)
        self.assertTrue(results)
        self.assertEqual(results[0].status, "fails")

        rem_assump = (
            "A widget has a title (text).\n"
            'There is a widget called W1 whose title is "a".\n'
            "An assumption called non empty is that the number of widgets is at least 1.\n"
            "Remove W1.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            run_src(rem_assump)
        self.assertEqual(ctx.exception.key, "broken_assumption")

        tier1_not_poisoned = (
            "A patient has a confidential diagnosis (text).\n"
            "To work out the band (text) for a patient:\n"
            '  Let b be "hi" if the patient\'s diagnosis is "X", otherwise "lo".\n'
            '  Release b as public because "Safe tier".\n'
            "  The answer is b.\n"
            "Let y be 5.\n"
            "In every case, y is 5.\n"
        )
        cert = build_certificate(tier1_not_poisoned)
        self.assertTrue(cert.unconditional)
        self.assertFalse(cert.conditional)
        self.assertEqual(len(cert.declassifications), 1)

        with tempfile.TemporaryDirectory() as tmp:
            bad_p = Path(tmp) / "fail.english"
            bad_p.write_text("Let x be 1.\nIn every case, x is 2.\n", encoding="utf-8")
            res_fail = subprocess.run(
                [sys.executable, "-m", "englishscript", str(bad_p), "--prove", "--certificate"],
                capture_output=True, text=True,
            )
            self.assertEqual(res_fail.returncode, 1)

            rel_p = Path(tmp) / "rel.english"
            rel_p.write_text(tier1_not_poisoned, encoding="utf-8")
            res_rel_strict = subprocess.run(
                [sys.executable, "-m", "englishscript", str(rel_p), "--certificate", "--strict-guarantees"],
                capture_output=True, text=True,
            )
            self.assertEqual(res_rel_strict.returncode, 1)

            allow_f = Path(tmp) / "allow.txt"
            allow_f.write_text("Safe tier\n", encoding="utf-8")
            res_rel_allow = subprocess.run(
                [sys.executable, "-m", "englishscript", str(rel_p), "--certificate", "--strict-guarantees",
                 "--allow-assumptions", str(allow_f)],
                capture_output=True, text=True,
            )
            self.assertEqual(res_rel_allow.returncode, 0)


if __name__ == "__main__":
    unittest.main()
