import asyncio
import io
import json
import os
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from englishscript import EnglishError, compile_source, lint
from englishscript.__main__ import main as cli_main
from englishscript.libraries.web import WebPolicy, WebTranscript, make_handler, problem, transcript_handler


def run(source, web=None, simulated=False):
    lines = []
    program = compile_source(source)
    world = program.run(out=lines.append, web=web, simulated=simulated)
    return lines, world


class LocalServerHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/today?city="):
            city = self.path.split("city=", 1)[1]
            if city == "Nowhere":
                self.send_error(404)
                return
            if city == "Secret":
                if self.headers.get("Authorization") != "Bearer top-secret":
                    self.send_error(403)
                    return
                body = json.dumps({"summary": "Clear", "apparent_temperature": 21.5, "warnings": ["UV"]}).encode("utf-8")
            else:
                body = json.dumps({
                    "summary": f"Sunny in {city}",
                    "apparent_temperature": 18.5,
                    "warnings": ["Wind", "Pollen"],
                }).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        if self.path == "/orders":
            order = json.loads(raw.decode("utf-8"))
            reply = json.dumps({"code": f"{order['dish']}-{order['count']}-{order['table']}", "wait": 12}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(reply)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


class Change17WebTests(unittest.TestCase):
    def test_ask_and_send_with_renaming_encoding_and_problems(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), LocalServerHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}"
        policy = WebPolicy(allowed_hosts=("127.0.0.1",), keys={"127.0.0.1": "top-secret"})
        handler = make_handler(policy)

        source = f'''
Use the web library.

A forecast has a summary (text), a feels like (number) and some warnings (list of text).
For a forecast, feels like is written "apparent_temperature".

Let the site be "{base}".
Let the city be "Rock & Roll".
Ask the web for "{{the site}}/today?city={{the city}}" and let the weather (forecast) be the reply.
Say "{{the weather's summary}}: {{the weather's feels like}} ({{the number of items in the weather's warnings}})."
Remove the weather.

Ask the web for "{{the site}}/today?city=Nowhere" and let the missing (forecast, if any) be the reply.
If the missing is nothing:
  Say "none".

Ask the web for "{{the site}}/today?city=Secret" and let the secret (forecast) be the reply.
Say "{{the secret's summary}} {{the secret's feels like}}".
Remove the secret.

An order has a dish (text), a count (number) and a table (number).
A receipt has a code (text) and a wait (number).
To place the lunch order:
  Let the order be a new order whose dish is "soup" and whose count is 2 and whose table is 5.
  Send the order to "{{the site}}/orders" and let the receipt (receipt) be the reply.
  Say "{{the receipt's code}} in {{the receipt's wait}}".
Place the lunch order.
'''
        lines, _ = run(source, web=handler)
        self.assertEqual(lines, [
            "Sunny in Rock%20%26%20Roll: 18.5 (2).",
            "none",
            "Clear 21.5",
            "soup-2-5 in 12",
        ])

    def test_no_web_by_default_and_problem_catching(self):
        source = '''
Use the web library.

Try:
  Ask the web for "https://weather.example/today" and let the body (text) be the reply.
If that fails because of no web:
  Say "offline".
'''
        lines, _ = run(source)
        self.assertEqual(lines, ["offline"])

        def fail_403(method, url, body=None, content_type=None, timeout=30.0):
            raise problem("refused request", "weather.example refused the request (HTTP 403).")

        source_403 = '''
Use the web library.

Try:
  Ask the web for "https://weather.example/today" and let the body (text) be the reply.
If that fails because of a refused request:
  Say "refused".
'''
        lines, _ = run(source_403, web=fail_403)
        self.assertEqual(lines, ["refused"])

    def test_rule_violation_rolls_back_all_things_and_raises_bad_reply(self):
        def fake_web(method, url, body=None, content_type=None, timeout=30.0):
            return 200, "application/json", b'[{"temp": 10}, {"temp": -999}]'

        source = '''
Use the web library.

A reading has a temp (number).
A reading's temp is never less than -273.

Try:
  Ask the web for "https://sensor.example/all" and let the batch (list of readings) be the reply.
If that fails because of a bad reply:
  Say "bad: {the number of readings}".
'''
        lines, _ = run(source, web=fake_web)
        self.assertEqual(lines, ["bad: 0"])

    def test_transcript_and_try_within_timeout(self):
        transcript = WebTranscript()
        transcript.record("GET", "https://slow.example/a", status=200, body="done", at=5)
        source = '''
Use the web library.

Try within 2 seconds:
  Ask the web for "https://slow.example/a" and let the body (text) be the reply.
  Say the body.
If that fails because of a timeout:
  Say "too slow".
'''
        lines, _ = run(source, web=transcript_handler(transcript), simulated=True)
        self.assertEqual(lines, ["too slow"])

    def test_run_async_with_awaitable_web_handler(self):
        async def async_web(method, url, body=None, content_type=None, timeout=30.0):
            await asyncio.sleep(0)
            return 200, "text/plain", b"42"

        source = '''
Use the web library.

Ask the web for "https://math.example/answer" and let the result (number) be the reply.
Say "got {the result}".
'''
        lines = []
        program = compile_source(source)
        asyncio.run(program.run_async(out=lines.append, web=async_web))
        self.assertEqual(lines, ["got 42"])

    def test_send_coexists_with_program_verb_without_to_and_refuses_clash(self):
        source = '''
Use the web library.

To send a slot (number):
  Say "sent slot {the slot}".

Send 3.
'''
        lines, _ = run(source)
        self.assertEqual(lines, ["sent slot 3"])

        with self.assertRaises(EnglishError) as caught:
            compile_source('''
Use the web library.

To send a slot (number) to a place (text):
  Say "{the slot} {the place}".
''')
        self.assertIn("web library", caught.exception.message)

        with self.assertRaises(EnglishError) as caught:
            compile_source('''
Use the web library.

A party has a label (text).
There is a party called Crew whose label is "A".
To send a slot (number):
  Say "{the slot}".

Send 1 to Crew.
''')
        self.assertIn('your verb "send"', caught.exception.message)

    def test_compile_checks_and_linter_warnings(self):
        with self.assertRaises(EnglishError):
            compile_source('Use the web library.\nLet the web address be "x".\n')
        with self.assertRaises(EnglishError):
            compile_source('Use the web library.\nA box has a feels like (number) and a feelslike (number).\n')
        with self.assertRaises(EnglishError):
            compile_source('Use the web library.\nSend 5 to "https://x.example/n".\n')
        with self.assertRaises(EnglishError):
            compile_source('Use the web library.\nTry:\n  Say "x".\nIf that fails because of a no web:\n  Say "y".\n')

        warnings = lint('''
Use the web library.

Ask the web for "https://api.example/data?token=abc" and let the body (text) be the reply.
Say the body.
''')
        self.assertTrue(any("key or password" in p.message for p in warnings))

        race_warnings = lint('''
Use the web library.

Whichever finishes first:
  Send "a" to "https://api.example/one".
  Send "b" to "https://api.example/two".
''')
        self.assertTrue(any("Whichever finishes first" in p.message for p in race_warnings))

    def test_cli_web_and_web_key(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), LocalServerHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}"

        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "check.english")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(f'''Use the web library.

A forecast has a summary (text), a feels like (number) and some warnings (list of text).
For a forecast, feels like is written "apparent_temperature".
Ask the web for "{base}/today?city=Secret" and let the weather (forecast) be the reply.
Say "{{the weather's summary}} {{the weather's feels like}}".
''')
            old = os.environ.get("ES_TEST_WEB_KEY")
            os.environ["ES_TEST_WEB_KEY"] = "top-secret"
            try:
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    code = cli_main([path, "--web", "127.0.0.1", "--web-key", "127.0.0.1=ES_TEST_WEB_KEY"])
                self.assertEqual(code, 0, err.getvalue())
                self.assertEqual(out.getvalue().strip(), "Clear 21.5")
            finally:
                if old is None:
                    os.environ.pop("ES_TEST_WEB_KEY", None)
                else:
                    os.environ["ES_TEST_WEB_KEY"] = old


if __name__ == "__main__":
    unittest.main()
