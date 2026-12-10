import hashlib
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript.libraries._web_core import (
    WebPolicy,
    WebTranscript,
    build_address,
    decode_reply,
    problem,
    resolve_and_check,
    validate_address,
)
from englishscript.libraries.web import make_handler, transcript_handler
from tests.features._helpers import (
    assert_clean_lint,
    assert_error_is_clean,
    assert_no_banned_words,
    assert_proves,
    assert_refused,
    assert_runtime_error,
    run_output,
)


class LocalWebHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/weather"):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            body = f'{{"summary":"City {self.path}","apparent_temperature":19.5,"windSpeed":12}}'
            self.wfile.write(body.encode("utf-8"))
            return
        if self.path == "/gone":
            self.send_error(410)
            return
        if self.path == "/missing":
            self.send_error(404)
            return
        if self.path == "/auth":
            self.send_error(401)
            return
        if self.path == "/denied":
            self.send_error(403)
            return
        if self.path == "/boom":
            self.send_error(500)
            return
        if self.path == "/bad-redirect":
            self.send_response(302)
            self.send_header("Location", "ftp://evil.example/file")
            self.end_headers()
            return
        self.send_error(404)

    def do_POST(self):
        size = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(size)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"code":"ACK","bytes":' + str(len(raw)).encode("utf-8") + b"}")

    def log_message(self, *args):
        pass


class TestFeat24WebFilesSystemRandomAndSandbox(unittest.TestCase):
    def start_server(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), LocalWebHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_port}"

    def test_web_ask_send_key_mapping_normalization_and_percent_encoding(self):
        base = self.start_server()
        handler = make_handler(WebPolicy(allowed_hosts=("127.0.0.1",)))
        source = (
            "Use the web library.\n"
            "A forecast has a summary (text), a feels like (number) and a wind speed (number).\n"
            'For a forecast, feels like is written "apparent_temperature".\n'
            f'Let site be "{base}".\n'
            'Let city be "Rock & Roll".\n'
            'Ask the web for "{site}/weather?city={city}" and let w (forecast) be the reply.\n'
            'Say "{w\'s summary}|{w\'s feels like}|{w\'s wind speed}".\n'
            "A note item has a label (text).\n"
            "A receipt has a code (text) and a bytes (number).\n"
            'Let item be a new note item whose label is "hello".\n'
            'Send item to "{site}/submit" and let rec (receipt) be the reply.\n'
            'Say "{rec\'s code}:{rec\'s bytes}".\n'
        )
        out = run_output(source, web=handler)
        self.assertEqual(out[0], "City /weather?city=Rock%20%26%20Roll|19.5|12")
        self.assertTrue(out[1].startswith("ACK:"))

    def test_web_status_errors_optional_missing_and_no_web(self):
        base = self.start_server()
        handler = make_handler(WebPolicy(allowed_hosts=("127.0.0.1",)))
        source = (
            "Use the web library.\n"
            f'Ask the web for "{base}/missing" and let m1 (text, if any) be the reply.\n'
            f'Ask the web for "{base}/gone" and let m2 (text, if any) be the reply.\n'
            'Say "{m1}|{m2}".\n'
            "Try:\n"
            f'    Ask the web for "{base}/missing" and let req (text) be the reply.\n'
            "If that fails because of a missing page:\n"
            '    Say "404-ok".\n'
            "Try:\n"
            f'    Ask the web for "{base}/auth" and let a1 (text) be the reply.\n'
            "If that fails because of a refused request:\n"
            '    Say "401-ok".\n'
            "Try:\n"
            f'    Ask the web for "{base}/denied" and let a2 (text) be the reply.\n'
            "If that fails because of a refused request:\n"
            '    Say "403-ok".\n'
            "Try:\n"
            f'    Ask the web for "{base}/boom" and let b1 (text) be the reply.\n'
            "If that fails because of a failed request:\n"
            '    Say "500-ok".\n'
            "Try:\n"
            f'    Ask the web for "{base}/bad-redirect" and let b2 (text) be the reply.\n'
            "If that fails because of a failed request:\n"
            '    Say "redir-ok".\n'
        )
        self.assertEqual(
            run_output(source, web=handler),
            ["nothing|nothing", "404-ok", "401-ok", "403-ok", "500-ok", "redir-ok"],
        )

        offline = (
            "Use the web library.\n"
            "Try:\n"
            '    Ask the web for "https://example.com" and let r (text) be the reply.\n'
            "If that fails because of no web:\n"
            '    Say "offline".\n'
        )
        self.assertEqual(run_output(offline), ["offline"])

    def test_web_rule_violation_rollback_ssrf_policy_and_send_number_refusal(self):
        def fake_web(method, url, body=None, content_type=None, timeout=30.0):
            return 200, "application/json", b'[{"val": 10}, {"val": -5}]'

        rollback_src = (
            "Use the web library.\n"
            "A reading has a val (number).\n"
            "A reading's val is never less than 0.\n"
            "Try:\n"
            '    Ask the web for "https://api.example/r" and let rs (list of readings) be the reply.\n'
            "If that fails because of a bad reply:\n"
            '    Say "count:{the number of readings}".\n'
        )
        self.assertEqual(run_output(rollback_src, web=fake_web), ["count:0"])

        default_policy = WebPolicy()
        for addr in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "192.168.1.1"):
            with self.subTest(addr=addr):
                with self.assertRaises(EnglishError) as caught:
                    resolve_and_check(addr, 80, default_policy)
                self.assertEqual(caught.exception.problem, "no web")
                assert_error_is_clean(self, caught.exception, "ssrf block")

        strict_policy = WebPolicy(allowed_hosts=("api.allowed.example",))
        with self.assertRaises(EnglishError) as blocked:
            resolve_and_check("1.1.1.1", 443, strict_policy)
        self.assertEqual(blocked.exception.problem, "no web")
        assert_error_is_clean(self, blocked.exception, "allowlist block")

        send_raw_num = (
            "Use the web library.\n"
            'Send 42 to "https://example.com/num".\n'
        )
        assert_refused(self, send_raw_num)

    def test_builtin_file_io_read_write_add_missing_and_workout_refusal(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = (Path(tmp) / "notes.txt").as_posix()
            missing = (Path(tmp) / "does_not_exist.txt").as_posix()
            source = (
                f'Write "first{{new line}}" to the file "{target}".\n'
                f'Add "second{{new line}}" to the file "{target}".\n'
                f'Let whole be the text of the file "{target}".\n'
                f'Let rows be the lines of the file "{target}".\n'
                'Say "{the number of items in rows}".\n'
                'Say rows joined with "|".\n'
                "Try:\n"
                f'    Let bad be the text of the file "{missing}".\n'
                "    Say bad.\n"
                "If that fails:\n"
                '    Say "missing caught".\n'
            )
            self.assertEqual(run_output(source), ["2", "first|second", "missing caught"])

        refuse_write = (
            "To work out the side (text):\n"
            '    Write "nope" to the file "x.txt".\n'
            '    The answer is "x".\n'
        )
        assert_refused(self, refuse_write)

    def test_system_library_paths_folders_env_cli_args_base64_and_sha256(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).as_posix()
            expected_sha = hashlib.sha256(b"englishscript").hexdigest()
            source = (
                "Use the system library.\n"
                'Say ((the command line arguments) joined with ",").\n'
                "If the length of (the current folder) is more than 0:\n"
                '    Say "cwd-ok".\n'
                'Say (the environment value of "ES_VISIBLE_TEST" or else "none").\n'
                'Say (the environment value of "ES_SECRET_TEST" or else "blocked").\n'
                f'Let sub be the path of "nested" under "{root}".\n'
                "If the folder sub does not exist:\n"
                "    Make the folder sub.\n"
                "If the folder sub exists:\n"
                '    Say "dir-ok".\n'
                'Let file path be the path of "sample.bin" under sub.\n'
                "If the file file path does not exist:\n"
                '    Say "not-yet".\n'
                'Let enc be the base64 of "hello world".\n'
                "Write base64 enc to the file file path.\n"
                "If the file file path exists:\n"
                '    Say (the decoded base64 of (the base64 of the file file path) or else "bad").\n'
                'Say (the decoded base64 of "!!!not-base64!!!" or else "bad-b64").\n'
                'Say (the sha256 of "englishscript").\n'
                'Say "{the filename of file path}|{the file stem of file path}|{the file extension of file path}".\n'
                "If (the parent folder of file path) contains \"nested\":\n"
                '    Say "parent-ok".\n'
                'Say ((the files under sub) joined with ",").\n'
                f'Say ((the folders under "{root}") joined with ",").\n'
            )
            os.environ["ES_VISIBLE_TEST"] = "open-val"
            os.environ["ES_SECRET_TEST"] = "top-secret"
            try:
                out = run_output(source, cli_args=("--flag", "val"), blocked_env=("ES_SECRET_TEST",))
            finally:
                os.environ.pop("ES_VISIBLE_TEST", None)
                os.environ.pop("ES_SECRET_TEST", None)
            self.assertEqual(
                out,
                [
                    "--flag,val",
                    "cwd-ok",
                    "open-val",
                    "blocked",
                    "dir-ok",
                    "not-yet",
                    "hello world",
                    "bad-b64",
                    expected_sha,
                    "sample.bin|sample|.bin",
                    "parent-ok",
                    "sample.bin",
                    "nested",
                ],
            )

    def test_random_library_determinism_replay_seed_and_pick_empty(self):
        source = (
            "Use the random library.\n"
            "Seed randomness with 123.\n"
            "Draw a whole number from 1 to 100 and let first roll be the result.\n"
            "Draw a chance and let c be the result.\n"
            'Let deck be a list of "a", "b", "c", "d".\n'
            "Shuffle deck.\n"
            "Pick from deck and let picked be the result.\n"
            "Let empty be an empty list of text.\n"
            "Pick from empty and let empty pick be the result.\n"
            'Seed randomness from "named-seed".\n'
            "Draw a whole number from 10 to 20 and let second roll be the result.\n"
            'Let joined deck be deck joined with ",".\n'
            'Let picked label be picked or else "x".\n'
            'Let empty label be empty pick or else "empty".\n'
            'Say "{first roll}|{c}|{joined deck}|{picked label}|{empty label}|{second roll}".\n'
        )
        out1 = run_output(source)
        out2 = run_output(source)
        self.assertEqual(out1, out2)
        self.assertIn("|empty|", out1[0])

        seed_src = (
            "Use the random library.\n"
            "Draw a whole number from 1 to 1000000 and let n be the result.\n"
            'Say "{n}".\n'
        )
        self.assertEqual(run_output(seed_src, seed=77), run_output(seed_src, seed=77))
        self.assertNotEqual(run_output(seed_src, seed=77), run_output(seed_src, seed=78))

    def test_random_library_errors_rollback_purity_and_system3_bounds(self):
        err_src = (
            "Use the random library.\n"
            "Try:\n"
            "    Draw a whole number from 10 to 5 and let x be the result.\n"
            "If that fails because of a bad number:\n"
            '    Say "lo>hi".\n'
            "Try:\n"
            "    Draw a whole number from 1.5 to 5 and let y be the result.\n"
            "If that fails because of a bad number:\n"
            '    Say "frac".\n'
        )
        self.assertEqual(run_output(err_src), ["lo>hi", "frac"])

        rollback_src = (
            "Use the random library.\n"
            "Seed randomness with 9.\n"
            "Try:\n"
            "    Together as one change:\n"
            "        Draw a whole number from 1 to 100000 and let x be the result.\n"
            "        Fail because \"abort\".\n"
            "If that fails:\n"
            "    Draw a whole number from 1 to 100000 and let y be the result.\n"
            "    Seed randomness with 9.\n"
            "    Draw a whole number from 1 to 100000 and let z be the result.\n"
            '    Say "{whether y is z}".\n'
        )
        self.assertEqual(run_output(rollback_src), ["yes"])

        in_workout = (
            "Use the random library.\n"
            "To work out the roll (number):\n"
            "    Draw a whole number from 1 to 6 and let r be the result.\n"
            "    The answer is r.\n"
        )
        assert_refused(self, in_workout)

        in_pure = (
            "Use the random library.\n"
            "To roll, giving (number):\n"
            "    Draw a whole number from 1 to 6 and let r be the result.\n"
            "    The answer is r.\n"
            "Let fn (pure verb taking nothing, giving (number)) be the verb roll.\n"
        )
        assert_refused(self, in_pure, fragment="pure verb")

        proof_src = (
            "Use the random library.\n"
            "Draw a whole number from 3 to 9 and let roll be the result.\n"
            "Draw a chance and let luck be the result.\n"
            "Let cards be a list of 1, 2, 3 and 4.\n"
            "Shuffle cards.\n"
            "In every case, roll is between 3 and 9.\n"
            "In every case, luck is at least 0% and luck is at most 100%.\n"
            "In every case, the number of items in cards is 4.\n"
        )
        assert_proves(self, proof_src)
        assert_clean_lint(self, proof_src)

    def test_sandbox_library_run_lint_proof_and_bundled_wording(self):
        source = (
            "Use the sandbox library.\n"
            'Let good be "Say ""hi"".".\n'
            'Let bad be "Say 1 +.".\n'
            'Let proved be "Let x be 5.{new line}In every case, x is 5.".\n'
            "Say the run status of good.\n"
            "Say the run output of good.\n"
            "Say the run status of bad.\n"
            "Say the lint report of good.\n"
            "Say the proof report of proved.\n"
            'Let missing be the bundled wording of "../outside.txt" or else "blocked".\n'
            "Say missing.\n"
            'Let readme be the bundled wording of "README.md" or else "none".\n'
            "If the length of readme is more than 0:\n"
            '    Say "bundled-ok".\n'
        )
        out = run_output(source)
        self.assertEqual(out[0], "ok")
        self.assertEqual(out[1], "hi")
        self.assertEqual(out[2], "refused")
        self.assertIn("Nothing to mend", out[3])
        self.assertIn("[holds]", out[4])
        self.assertEqual(out[5], "blocked")
        self.assertEqual(out[6], "bundled-ok")

    def test_web_leading_fillin_not_encoded_while_query_fillin_is_encoded(self):
        built = build_address([(True, "https://api.example.com"), (False, "/search?q="), (True, "a b&c=d")])
        self.assertEqual(built, "https://api.example.com/search?q=a%20b%26c%3Dd")

    def test_web_duplicate_normalized_keys_and_non_json_for_kind_rejected(self):
        kinds = {"item": {"fields": {"feels like": "number"}, "starts": {}}}
        with self.assertRaises(EnglishError) as dup_err:
            decode_reply(b'{"feelsLike": 1, "feels_like": 2}', "application/json", "item", kinds)
        self.assertEqual(dup_err.exception.problem, "bad reply")
        assert_error_is_clean(self, dup_err.exception, "dup normalized key")

        with self.assertRaises(EnglishError) as plain_err:
            decode_reply(b'{"feels_like": 1}', "text/plain", "item", kinds)
        self.assertEqual(plain_err.exception.problem, "bad reply")
        assert_error_is_clean(self, plain_err.exception, "non-json kind")

    def test_web_transcript_record_replay_and_try_within_timeout(self):
        tape = WebTranscript()
        tape.record("GET", "https://slow.example/data", status=200, body="late", at=5)
        source = (
            "Use the web library.\n"
            "Try within 1 second:\n"
            '    Ask the web for "https://slow.example/data" and let body (text) be the reply.\n'
            "    Say body.\n"
            "If that fails because of a timeout:\n"
            '    Say "timed out".\n'
        )
        self.assertEqual(
            run_output(source, web=transcript_handler(tape), simulated=True),
            ["timed out"],
        )

    def test_web_send_coexistence_and_clash_refusal(self):
        ok_src = (
            "Use the web library.\n"
            "To send a slot (number):\n"
            '    Say "slot:{the slot}".\n'
            "Send 4.\n"
        )
        self.assertEqual(run_output(ok_src), ["slot:4"])

        clash = (
            "Use the web library.\n"
            "To send a slot (number) to a target (text):\n"
            '    Say "{the slot}:{the target}".\n'
        )
        assert_refused(self, clash, fragment="web library")

    def test_builtin_file_utf8_roundtrip_and_missing_file_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = (Path(tmp) / "utf8.txt").as_posix()
            missing = (Path(tmp) / "nope.txt").as_posix()
            source = (
                f'Write "café — naïve" to the file "{path}".\n'
                f'Say the text of the file "{path}".\n'
                "Try:\n"
                f'    Let x be the lines of the file "{missing}".\n'
                '    Say "{the number of items in x}".\n'
                "If that fails because of a missing file:\n"
                '    Say "missing-file-kind".\n'
            )
            self.assertEqual(run_output(source), ["café — naïve", "missing-file-kind"])

    def test_system_library_missing_folder_and_bad_base64_write_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad_dir = (Path(tmp) / "no_such_dir").as_posix()
            bad_out = (Path(tmp) / "out.bin").as_posix()
            source = (
                "Use the system library.\n"
                "Try:\n"
                f'    Let fs be the files under "{bad_dir}".\n'
                '    Say "{the number of items in fs}".\n'
                "If that fails:\n"
                '    Say "no-dir".\n'
                "Try:\n"
                f'    Write base64 "###bad###" to the file "{bad_out}".\n'
                "If that fails:\n"
                '    Say "bad-b64-write".\n'
            )
            self.assertEqual(run_output(source), ["no-dir", "bad-b64-write"])

    def test_random_library_bad_seed_and_shuffle_preserves_multiset(self):
        source = (
            "Use the random library.\n"
            "Try:\n"
            "    Seed randomness with 2.5.\n"
            "If that fails because of a bad number:\n"
            '    Say "bad-seed".\n'
            "Seed randomness with 55.\n"
            "Let xs be a list of 10, 20, 30, 40 and 50.\n"
            "Shuffle xs.\n"
            'Say "{the total of xs}|{the number of items in xs}".\n'
        )
        self.assertEqual(run_output(source), ["bad-seed", "150|5"])

    def test_sandbox_library_explanation_and_section_outline(self):
        source = (
            "Use the sandbox library.\n"
            'Let prog be "Let n be 3.{new line}Say n.".\n'
            "Let exp be the explanation of prog.\n"
            'If exp contains "Let n be 3":\n'
            '    Say "explained".\n'
            'Let md be "## Overview{new line}Body{new line}## Deep Dive".\n'
            "Say the section outline of md.\n"
        )
        out = run_output(source)
        self.assertEqual(out[0], "explained")
        self.assertIn("[Overview](#overview)", out[1])
        self.assertIn("[Deep Dive](#deep-dive)", out[1])


if __name__ == "__main__":
    unittest.main()
