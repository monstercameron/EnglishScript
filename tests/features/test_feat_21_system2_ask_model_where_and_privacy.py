import json
import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source, models
from englishscript.runtime import ImageState
from tests.features._helpers import (
    ROOT,
    assert_clean_lint,
    assert_error_is_clean,
    assert_no_banned_words,
    assert_proof_fails,
    assert_proves,
    assert_refused,
    assert_runtime_error,
    run_output,
)


class ScriptedModel:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, question, state, shape, complaint):
        self.calls.append((question, state, shape, complaint))
        if not self.replies:
            raise AssertionError("ScriptedModel ran out of replies")
        return self.replies.pop(0)


class TestFeat21System2AskModelWhereAndPrivacy(unittest.TestCase):
    def test_ask_model_scalar_and_choice_types(self):
        source = (
            "A mood is one of calm, very cross or cheerful.\n"
            'Ask the model "Greeting?" and let note (text) be the reply.\n'
            'Ask the model "Count?" and let count (number) be the reply.\n'
            'Ask the model "Price?" and let price (money) be the reply.\n'
            'Ask the model "Share?" and let share (percent) be the reply.\n'
            'Ask the model "Ready?" and let ready (yes or no) be the reply.\n'
            'Ask the model "Tone?" and let feeling (mood) be the reply.\n'
            'Say "{note}|{count}|{price}|{share}|{ready}|{feeling}".\n'
        )
        fake = ScriptedModel(["Hello there", "1,250.5", "$42.50", "35%", "yes", "VERY CROSS"])
        self.assertEqual(run_output(source, model=fake), ["Hello there|1,250.5|$42.50|35%|yes|very cross"])
        assert_clean_lint(self, source)

    def test_ask_model_pattern_with_captures(self):
        source = (
            'An order code looks like "#", 4 digits called the num (number), "-", and 2 letters called the tag.\n'
            'Ask the model "Order code?" and let code (order code) be the reply.\n'
            'Say "{code\'s num}:{code\'s tag}".\n'
        )
        fake = ScriptedModel(["  #4812-AB  "])
        self.assertEqual(run_output(source, model=fake), ["4,812:AB"])
        self.assertIn("pattern", fake.calls[0][2])

    def test_ask_model_lists_and_optional_nothing(self):
        source = (
            'Ask the model "Groceries?" and let groceries (list of text) be the reply.\n'
            'Ask the model "Scores?" and let scores (list of numbers) be the reply.\n'
            'Ask the model "Bonus?" and let bonus (money, if any) be the reply.\n'
            'Ask the model "Label?" and let label (text, if any) be the reply.\n'
            'Say groceries joined with ", ".\n'
            'Say the total of scores.\n'
            'Say "{bonus}|{label}".\n'
        )
        fake = ScriptedModel(["apples\n\nbananas\ncherries", "10\n20\n30", "nothing", "NOTHING"])
        self.assertEqual(run_output(source, model=fake), ["apples, bananas, cherries", "60", "nothing|nothing"])

    def test_ask_model_record_tagged_union_map_set_and_date(self):
        source = (
            "A profile is a record with a title (text) and a rank (number).\n"
            "A verdict is one of:\n"
            "    accept with a note (text).\n"
            "    reject.\n"
            'Ask the model "Profile?" and let prof (profile) be the reply.\n'
            'Ask the model "Verdict?" and let v (verdict) be the reply.\n'
            'Ask the model "Reject?" and let v2 (verdict) be the reply.\n'
            'Ask the model "Counts?" and let counts (map from text to number) be the reply.\n'
            'Ask the model "Tags?" and let tags (set of text) be the reply.\n'
            'Ask the model "Due?" and let due date (date) be the reply.\n'
            'Say "{prof\'s title}:{prof\'s rank}".\n'
            "If v is accept:\n"
            '    Say "accepted:{v\'s note}".\n'
            "If v2 is reject:\n"
            '    Say "rejected".\n'
            'Let count alpha be the entry for "a" in counts or else 0.\n'
            'Say "{count alpha}".\n'
            'Say "{the number of items in tags}".\n'
            'Say "{due date}".\n'
        )
        fake = ScriptedModel([
            json.dumps({"title": "Lead", "rank": 3}),
            "```json\n" + json.dumps({"variant": "accept", "note": "looks good"}) + "\n```",
            json.dumps("reject"),
            json.dumps({"a": 7, "b": 2}),
            json.dumps(["red", "blue", "red"]),
            json.dumps("2026-08-15"),
        ])
        self.assertEqual(
            run_output(source, model=fake),
            ["Lead:3", "accepted:looks good", "rejected", "7", "2", "2026-08-15"],
        )

    def test_about_formatting_for_things_records_unions_collections_and_images(self):
        image_path = (ROOT / "docs" / "assets" / "triangle-gpu.png").as_posix()
        source = (
            "A dragon has an age (number) and some tags (list of text).\n"
            'There is a dragon called Smaug whose age is 771.\n'
            'Add "fire" to Smaug\'s tags.\n'
            'Add "gold" to Smaug\'s tags.\n'
            "A point is a record with an x (number) and a y (number).\n"
            "Let pt be a point whose x is 3 and whose y is 4.\n"
            "A signal is one of:\n"
            "    ping with a code (number).\n"
            "    idle.\n"
            "Let sig (signal) be ping whose code is 9.\n"
            "Let m be an empty map from text to number.\n"
            'Set the entry for "k" in m to 5.\n'
            'Let s be a set of "alpha", "beta".\n'
            'Ask the model "Q1" about Smaug and let r1 (text) be the reply.\n'
            'Ask the model "Q2" about pt and let r2 (text) be the reply.\n'
            'Ask the model "Q3" about sig and let r3 (text) be the reply.\n'
            'Ask the model "Q4" about m and let r4 (text) be the reply.\n'
            'Ask the model "Q5" about s and let r5 (text) be the reply.\n'
            f'Ask the model "Q6" about the image in the file "{image_path}" and let r6 (text) be the reply.\n'
            'Say "{r1}{r2}{r3}{r4}{r5}{r6}".\n'
        )
        fake = ScriptedModel(["1", "2", "3", "4", "5", "6"])
        self.assertEqual(run_output(source, model=fake), ["123456"])
        self.assertEqual(fake.calls[0][1], "dragon called Smaug\nage: 771\ntags: a list of fire and gold")
        self.assertIn("x: 3", fake.calls[1][1])
        self.assertIn("y: 4", fake.calls[1][1])
        self.assertIn("ping", fake.calls[2][1])
        self.assertIn("code: 9", fake.calls[2][1])
        self.assertIn("k: 5", fake.calls[3][1])
        self.assertIn("alpha", fake.calls[4][1])
        self.assertIsInstance(fake.calls[5][1], ImageState)
        self.assertEqual(fake.calls[5][1].format, "png")

    def test_retry_protocol_succeeds_on_second_and_third_try(self):
        source = (
            'Ask the model "How many?" and let first (number) be the reply.\n'
            'Ask the model "How much?" and let second (money) be the reply.\n'
            'Say "{first}:{second}".\n'
        )
        fake = ScriptedModel(["not a number", "12", "free", "nope", "$9.50"])
        self.assertEqual(run_output(source, model=fake), ["12:$9.50"])
        self.assertEqual(len(fake.calls), 5)
        self.assertIsNone(fake.calls[0][3])
        self.assertIsNotNone(fake.calls[1][3])
        assert_no_banned_words(self, fake.calls[1][3], "retry complaint 1")
        self.assertIsNone(fake.calls[2][3])
        self.assertIsNotNone(fake.calls[3][3])
        self.assertIsNotNone(fake.calls[4][3])
        assert_no_banned_words(self, fake.calls[4][3], "retry complaint 2")

    def test_retry_exhaustion_and_refusal_raise_bad_reply(self):
        source = (
            "Try:\n"
            '    Ask the model "How many?" and let n (number) be the reply.\n'
            '    Say "got {n}".\n'
            "If that fails because of a bad reply:\n"
            '    Say "caught:{the problem}".\n'
        )
        fake = ScriptedModel(["one", "two", "three"])
        out = run_output(source, model=fake)
        self.assertEqual(len(fake.calls), 3)
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0].startswith("caught:"))
        assert_no_banned_words(self, out[0], "bad reply message")

        refusal = ScriptedModel([None])
        out2 = run_output(source, model=refusal)
        self.assertEqual(len(refusal.calls), 1)
        self.assertTrue(out2[0].startswith("caught:"))
        self.assertIn("no reply", out2[0].lower())
        assert_no_banned_words(self, out2[0], "refusal message")

    def test_no_model_when_unconnected_and_always_in_program_test(self):
        source = (
            "Try:\n"
            '    Ask the model "Hi" and let r (text) be the reply.\n'
            "If that fails because of no model:\n"
            '    Say "no listener".\n'
        )
        self.assertEqual(run_output(source), ["no listener"])

        uncaught = 'Ask the model "Hi" and let r (text) be the reply.\n'
        assert_runtime_error(self, uncaught, fragment="no model")

        test_source = (
            "To fetch greeting, giving (text):\n"
            "    Try:\n"
            '        Ask the model "Hi" and let r (text) be the reply.\n'
            "        The answer is r.\n"
            "    If that fails because of no model:\n"
            '        The answer is "fallback".\n'
            "Fetch greeting and let g be the result.\n"
            'For example, g is "fallback".\n'
        )
        program = compile_source(test_source)
        results = program.test()
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0].held)

    def test_constrained_where_retries_exhaustion_and_system3_assumption(self):
        source = (
            "To pick safe, giving (number):\n"
            "    This verb may ask a model.\n"
            "    By the end, the answer is between 10 and 20.\n"
            '    Ask the model "Pick" and let chosen (number) be the reply where chosen is between 10 and 20.\n'
            "    The answer is chosen.\n"
            "Pick safe and let res be the result.\n"
            'Say "{res}".\n'
        )
        assert_proves(self, source)
        fake = ScriptedModel(["5", "99", "15"])
        self.assertEqual(run_output(source, model=fake), ["15"])
        self.assertEqual(len(fake.calls), 3)
        self.assertIn("where", fake.calls[0][2])
        assert_no_banned_words(self, fake.calls[1][3], "where complaint")

        fail_source = (
            "Try:\n"
            '    Ask the model "Pick" and let chosen (number) be the reply where chosen is at least 100.\n'
            "If that fails because of a bad reply:\n"
            '    Say "failed where".\n'
        )
        exhausted = ScriptedModel(["1", "2", "3"])
        self.assertEqual(run_output(fail_source, model=exhausted), ["failed where"])
        self.assertEqual(len(exhausted.calls), 3)

        bad_proof = (
            "To pick bad, giving (number):\n"
            "    This verb may ask a model.\n"
            "    By the end, the answer is at least 50.\n"
            '    Ask the model "Pick" and let chosen (number) be the reply where chosen is between 10 and 20.\n'
            "    The answer is chosen.\n"
        )
        assert_proof_fails(self, bad_proof, status="fails")

    def test_privacy_blocked_on_kinds_across_all_sinks(self):
        base_kind = (
            "A customer has a private secret key (text), a confidential pin (text) and a label (text).\n"
            'There is a customer called Alice whose secret key is "sk-1", whose pin is "1234" and whose label is "vip".\n'
        )
        cases = [
            ("ask_model_about", base_kind + 'Ask the model "Q" about Alice\'s secret key and let r (text) be the reply.\n'),
            ("ask_model_prompt", base_kind + 'Ask the model "Check {Alice\'s pin}" and let r (text) be the reply.\n'),
            ("ask_model_where", base_kind + 'Ask the model "Guess" and let g (text) be the reply where g is Alice\'s pin.\n'),
            ("judge_about", base_kind + 'Judge "Safe?" about Alice and let c (percent) be the chance.\n'),
            ("judge_question", base_kind + 'Judge "Matches {Alice\'s pin}?" about Alice\'s label and let c (percent) be the chance.\n'),
            ("web_ask", "Use the web library.\n" + base_kind + 'Ask the web for "https://example.com/{Alice\'s pin}" and let r (text) be the reply.\n'),
            ("web_send", "Use the web library.\n" + base_kind + 'Send Alice\'s secret key to "https://example.com/api" and let r (text) be the reply.\n'),
            ("file_write", base_kind + 'Write Alice\'s secret key to the file "leak.txt".\n'),
            ("file_add", base_kind + 'Add Alice\'s pin to the file "leak.txt".\n'),
            ("json_whole", base_kind + 'Let j be the json of Alice.\nSay j.\n'),
            ("fail_because", base_kind + 'Fail because "leak {Alice\'s pin}".\n'),
            ("store_public", base_kind + "Set Alice's label to Alice's secret key.\n"),
        ]
        for name, src in cases:
            with self.subTest(name):
                assert_refused(self, src, fragment="private")

    def test_privacy_blocked_on_records_and_tagged_unions(self):
        rec_leak = (
            "A credential is a record with a private passcode (text) and a user (text).\n"
            'Let cred be a credential whose passcode is "xyz" and whose user is "bob".\n'
            'Ask the model "Hi" about cred\'s passcode and let r (text) be the reply.\n'
        )
        assert_refused(self, rec_leak, fragment="private")

        rec_whole_leak = (
            "A credential is a record with a confidential passcode (text) and a user (text).\n"
            'Let cred be a credential whose passcode is "xyz" and whose user is "bob".\n'
            'Ask the model "Hi" about cred and let r (text) be the reply.\n'
        )
        assert_refused(self, rec_whole_leak, fragment="private")

        rec_safe = (
            "A credential is a record with a private passcode (text) and a user (text).\n"
            'Let cred be a credential whose passcode is "xyz" and whose user is "bob".\n'
            'Ask the model "Greet" about cred\'s user and let r (text) be the reply.\n'
            "Say r.\n"
        )
        self.assertEqual(run_output(rec_safe, model=ScriptedModel(["Hi bob"])), ["Hi bob"])

        union_leak = (
            "A login is one of:\n"
            "    secret with a private code (text) and a label (text).\n"
            "    guest.\n"
            'Let entry (login) be secret whose code is "999" and whose label is "ops".\n'
            "If entry is secret:\n"
            '    Ask the model "Q" about entry\'s code and let r (text) be the reply.\n'
        )
        assert_refused(self, union_leak, fragment="private")

        union_safe = (
            "A login is one of:\n"
            "    secret with a private code (text) and a label (text).\n"
            "    guest.\n"
            'Let entry (login) be secret whose code is "999" and whose label is "ops".\n'
            "If entry is secret:\n"
            '    Ask the model "Q" about entry\'s label and let r (text) be the reply.\n'
            "    Say r.\n"
        )
        self.assertEqual(run_output(union_safe, model=ScriptedModel(["ok"])), ["ok"])

    def test_privacy_propagation_through_locals_fillins_and_worked_out_values(self):
        local_leak = (
            "A user has a private ssn (text).\n"
            'There is a user called Ada whose ssn is "000-00-0000".\n'
            "Let copy be Ada's ssn.\n"
            'Let wrapped be "id:{copy}".\n'
            'Write wrapped to the file "out.txt".\n'
        )
        assert_refused(self, local_leak, fragment="private")

        workout_leak = (
            "A user has a private ssn (text).\n"
            'There is a user called Ada whose ssn is "000-00-0000".\n'
            "To work out the masked (text) of a raw (text):\n"
            '    The answer is "({the raw})".\n'
            "Let m be the masked of Ada's ssn.\n"
            'Ask the model "Read" about m and let r (text) be the reply.\n'
        )
        assert_refused(self, workout_leak, fragment="private")

    def test_privacy_sibling_public_properties_allowed(self):
        source = (
            "A customer has a private password (text) and a nickname (text).\n"
            'There is a customer called Zoe whose password is "pw" and whose nickname is "Z".\n'
            'Ask the model "Greet" about Zoe\'s nickname and let r (text) be the reply.\n'
            'Judge "Friendly?" about Zoe\'s nickname and let c (percent) be the chance.\n'
            'Say "{r}:{c}".\n'
        )
        out = run_output(source, model=ScriptedModel(["Hello Z"]), judge=lambda *a: 0.8)
        self.assertEqual(out, ["Hello Z:80%"])

    def test_human_ask_valid_reprompt_and_eof_quiet_exit(self):
        source = (
            'Ask "Caller?" and let caller (text) be the reply.\n'
            'Ask "Age?" and let age (number) be the reply.\n'
            'Ask "Budget?" and let budget (money) be the reply.\n'
            'Ask "Tip?" and let tip (percent) be the reply.\n'
            'Ask "Confirm?" and let ok (yes or no) be the reply.\n'
            'Say "{caller}|{age}|{budget}|{tip}|{ok}".\n'
        )
        answers = iter(["Ada", "twenty", "20", "cheap", "$15.50", "10", "10%", "maybe", "y"])
        prompts = []

        def fake_ask(prompt):
            prompts.append(prompt)
            return next(answers)

        out = run_output(source, ask=fake_ask)
        self.assertEqual(out[-1], "Ada|20|$15.50|10%|yes")
        self.assertGreaterEqual(len(prompts), 9)
        for line in out[:-1]:
            assert_no_banned_words(self, line, "human reprompt")

        eof_source = (
            'Say "start".\n'
            'Ask "Go?" and let ans (text) be the reply.\n'
            'Say "unreachable {ans}".\n'
        )

        def eof_ask(_prompt):
            raise EOFError()

        self.assertEqual(run_output(eof_source, ask=eof_ask), ["start"])

    def test_record_and_replay_transcript_roundtrip_including_failures(self):
        source = (
            'Ask the model "Color?" and let c (text) be the reply.\n'
            "Try:\n"
            '    Ask the model "Number?" and let n (number) be the reply.\n'
            '    Say "num:{n}".\n'
            "If that fails because of a bad reply:\n"
            '    Say "bad".\n'
            'Say "color:{c}".\n'
        )
        with tempfile.TemporaryDirectory() as folder:
            tape = str(Path(folder) / "session.jsonl")
            fake = ScriptedModel(["blue", "x", "y", "z"])
            recorder = models.Transcript(tape, (fake, None))
            out_rec = run_output(source, model=recorder.model)
            self.assertEqual(out_rec, ["bad", "color:blue"])

            replayer = models.Transcript(tape)
            out_rep = run_output(source, model=replayer.model)
            self.assertEqual(out_rep, ["bad", "color:blue"])

    def test_refusals_kind_direct_ask_in_workout_and_model_shadowing(self):
        ask_kind = (
            "A dragon has an age (number).\n"
            'Ask the model "Which?" and let d (dragon) be the reply.\n'
        )
        assert_refused(self, ask_kind)

        in_workout = (
            "To work out the guess (number) of a n (number):\n"
            '    Ask the model "Guess?" and let g (number) be the reply.\n'
            "    The answer is g.\n"
        )
        assert_refused(self, in_workout)

        human_ask_in_workout = (
            "To work out the guess (number) of a n (number):\n"
            '    Ask "Guess?" and let g (number) be the reply.\n'
            "    The answer is g.\n"
        )
        assert_refused(self, human_ask_in_workout)

        shadowing = (
            'Let the model be "Which color?".\n'
            'Ask the model "Which color?" and let c (text) be the reply.\n'
        )
        assert_refused(self, shadowing, fragment="model")

    def test_model_caching_within_single_run_and_fresh_on_different_state(self):
        source = (
            'Ask the model "Tag?" about "alpha" and let a1 (text) be the reply.\n'
            'Ask the model "Tag?" about "alpha" and let a2 (text) be the reply.\n'
            'Ask the model "Tag?" about "beta" and let b1 (text) be the reply.\n'
            'Say "{a1}:{a2}:{b1}".\n'
        )
        fake = ScriptedModel(["first", "second"])
        self.assertEqual(run_output(source, model=fake), ["first:first:second"])
        self.assertEqual(len(fake.calls), 2)


if __name__ == "__main__":
    unittest.main()
