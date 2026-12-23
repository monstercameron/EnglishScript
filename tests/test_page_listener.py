import asyncio
import base64
import http.client
import io
import json
import re
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from englishscript import EnglishError, __main__ as cli, app_builder, models
from englishscript._page_listener import answer_question, ask_server, page_listeners
from englishscript._page_server import MOST_BYTES, QUESTIONS, page_server
from englishscript.runtime import ImageState

SIMPLE_PAGE = '''Use the page library.
There is a note called Out whose wording is "ready".
'''

ANSWER_LINE = json.dumps({
    "kind": "ask",
    "question": "Say hello.",
    "state": None,
    "answer": "Hello there.",
}) + "\n"


def decode_payload(html_text):
    match = re.search(r'<script id="es-payload"[^>]*>([^<]+)</script>', html_text)
    if match is None:
        raise AssertionError("es-payload script tag not found")
    raw = base64.b64decode(match.group(1).strip())
    return json.loads(raw.decode("utf-8"))


def raw_request(port, method, path, body=b"", headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        sent_headers = dict(headers or {})
        if "Host" not in sent_headers:
            sent_headers["Host"] = f"127.0.0.1:{port}"
        if body and "Content-Length" not in sent_headers:
            sent_headers["Content-Length"] = str(len(body))
        for key, value in sent_headers.items():
            conn.putheader(key, value)
        conn.endheaders(body)
        response = conn.getresponse()
        return response.status, response.getheader("Content-Type"), response.read()
    finally:
        conn.close()


class PageListenerTests(unittest.TestCase):
    def test_ask_server_answer_error_unreachable_and_picture_refused(self):
        seen = []

        async def fake_post(url, payload):
            seen.append((url, payload))
            mode = payload["mode"]
            if mode == "ask":
                if payload["question"] == "explode":
                    return {"error": "Model refused."}
                if payload["question"] == "malformed":
                    return {"unexpected": True}
                if payload["question"] == "offline":
                    raise ConnectionError("network down")
                return {"answer": "ok"}
            if payload.get("single"):
                return {"answer": {"yes": 0.9, "no": 0.1}}
            return {"answer": [0.8, 0.2]}

        listeners = ask_server("/api/ai", post=fake_post)

        async def scenario():
            ask_reply = await listeners[0]("Hi?", "ctx", {"type": "text"}, None)
            self.assertEqual(ask_reply, "ok")
            judge_reply = await listeners[1]("Which?", "ctx", ["yes", "no"], {"yes": "y"})
            self.assertEqual(judge_reply, {"yes": 0.9, "no": 0.1})
            batch_reply = await listeners.judges([
                {"question": "Q1", "state": "s1", "choices": None, "meanings": None, "scale": False},
                {"question": "Q2", "state": "s2", "choices": None, "meanings": None, "scale": False},
            ])
            self.assertEqual(batch_reply, [0.8, 0.2])

            with self.assertRaises(EnglishError) as err_ctx:
                await listeners[0]("explode", None, {"type": "text"}, None)
            self.assertEqual(err_ctx.exception.message, "Model refused.")
            self.assertTrue(err_ctx.exception.recoverable)

            with self.assertRaises(EnglishError) as bad_ctx:
                await listeners[0]("malformed", None, {"type": "text"}, None)
            self.assertIn("no answer", bad_ctx.exception.message.lower())

            with self.assertRaises(EnglishError) as net_ctx:
                await listeners[0]("offline", None, {"type": "text"}, None)
            self.assertIn("could not be reached", net_ctx.exception.message.lower())

            picture = ImageState(b"\x89PNG\r\n\x1a\n", "png", "photo.png")
            with self.assertRaises(EnglishError) as pic_ask:
                listeners[0]("Look", picture, {"type": "text"}, None)
            self.assertIn("text", pic_ask.exception.message.lower())
            with self.assertRaises(EnglishError) as pic_judge:
                listeners[1]("Look", picture, None, None)
            self.assertIn("text", pic_judge.exception.message.lower())
            with self.assertRaises(EnglishError) as pic_batch:
                listeners.judges([{"question": "Look", "state": picture, "choices": None, "meanings": None, "scale": False}])
            self.assertIn("text", pic_batch.exception.message.lower())

        asyncio.run(scenario())
        self.assertEqual(seen[0][0], "/api/ai")
        self.assertEqual(seen[0][1]["mode"], "ask")
        self.assertTrue(seen[1][1]["single"])
        self.assertEqual(len(seen[2][1]["requests"]), 2)

    def test_answer_question_for_ask_single_judge_and_several_judges(self):
        canned = models.Canned(
            replies=["Written reply"],
            verdicts=[{"returns": 0.9, "billing": 0.1}, 0.75, 0.25],
        )
        listeners = models.Listeners(canned.model, canned.judge, models.one_by_one(canned.judge))

        ask_result = answer_question(listeners, {
            "mode": "ask",
            "question": "Draft a note.",
            "state": "Letter",
            "shape": {"type": "text"},
            "complaint": None,
        })
        self.assertEqual(ask_result, "Written reply")

        one_result = answer_question(listeners, {
            "mode": "judge",
            "single": True,
            "requests": [{"question": "Team?", "state": "Letter", "choices": ["returns", "billing"], "meanings": None, "scale": False}],
        })
        self.assertEqual(one_result, {"returns": 0.9, "billing": 0.1})

        many_result = answer_question(listeners, {
            "mode": "judge",
            "requests": [
                {"question": "Q1", "state": "A", "choices": None, "meanings": None, "scale": False},
                {"question": "Q2", "state": "B", "choices": None, "meanings": None, "scale": False},
            ],
        })
        self.assertEqual(many_result, [0.75, 0.25])

        empty = models.Listeners(None, None, None)
        with self.assertRaises(EnglishError):
            answer_question(empty, {"mode": "ask", "question": "Q", "state": None, "shape": {"type": "text"}, "complaint": None})
        with self.assertRaises(EnglishError):
            answer_question(empty, {"mode": "judge", "requests": []})

    def test_page_listeners_selects_replay_proxy_or_empty(self):
        with tempfile.TemporaryDirectory() as folder:
            answers_file = Path(folder) / "answers.jsonl"
            answers_file.write_text(ANSWER_LINE, encoding="utf-8")
            replayed = page_listeners(str(answers_file), "")
            self.assertEqual(replayed[0]("Say hello.", None, {"type": "text"}, None), "Hello there.")
            proxied = page_listeners("", "/api/ai")
            self.assertIsNotNone(proxied[0])
            self.assertIsNotNone(proxied.judges)
            none_listening = page_listeners("", "")
            self.assertIsNone(none_listening[0])
            self.assertIsNone(none_listening[1])


class BuildAppAndServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runtime_zip = app_builder.build_runtime_zip()

    def test_build_app_with_replay_carries_answers_and_ai_proxy(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            src = root / "app.english"
            src.write_text(SIMPLE_PAGE, encoding="utf-8")
            answers = root / "answers.jsonl"
            answers.write_text(ANSWER_LINE, encoding="utf-8")
            out_html = root / "out.html"
            out_proxy = root / "proxy.html"

            with mock.patch.object(app_builder, "build_runtime_zip", return_value=self.runtime_zip):
                stdout = io.StringIO()
                with redirect_stdout(stdout):
                    code = cli.main([str(src), "--build-app", str(out_html), "--model", f"replay:{answers}"])
                self.assertEqual(code, 0)
                payload = decode_payload(out_html.read_text(encoding="utf-8"))
                self.assertEqual(payload["answers"], ANSWER_LINE)
                self.assertIsNone(payload["ai_proxy"])

                with redirect_stdout(io.StringIO()):
                    proxy_code = cli.main([str(src), "--build-app", str(out_proxy), "--ai-proxy", "/api/ai"])
                self.assertEqual(proxy_code, 0)
                proxy_payload = decode_payload(out_proxy.read_text(encoding="utf-8"))
                self.assertIsNone(proxy_payload["answers"])
                self.assertEqual(proxy_payload["ai_proxy"], "/api/ai")

    def test_build_app_refuses_non_replay_model_with_clear_message(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            src = root / "app.english"
            src.write_text(SIMPLE_PAGE, encoding="utf-8")
            out_html = root / "out.html"

            for spec in ("person", "anthropic", "jev", "openai", "jev+anthropic"):
                stderr = io.StringIO()
                with redirect_stderr(stderr), self.assertRaises(SystemExit) as ctx:
                    cli.main([str(src), "--build-app", str(out_html), "--model", spec])
                self.assertEqual(ctx.exception.code, 2)
                message = stderr.getvalue()
                self.assertIn("--build-app", message)
                self.assertIn("replay:FILE", message)
                self.assertIn("--serve", message)
                self.assertFalse(out_html.exists())

            missing_stderr = io.StringIO()
            with redirect_stderr(missing_stderr):
                code = cli.main([str(src), "--build-app", str(out_html), "--model", f"replay:{root / 'missing.jsonl'}"])
            self.assertEqual(code, 1)
            self.assertIn("recorded answers", missing_stderr.getvalue().lower())

    def test_opening_the_page_again_starts_a_recording_again(self):
        ask_body = json.dumps({
            "mode": "ask", "question": "Greet", "state": None, "shape": {"type": "text"}, "complaint": None,
        }).encode("utf-8")

        def connect():
            canned = models.Canned(replies=["Hello."], verdicts=[])
            return models.Listeners(canned.model, canned.judge, None)

        server = page_server("<!doctype html><html></html>", connect, 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            for _ in range(2):
                raw_request(server.server_port, "GET", "/")
                _, _, body = raw_request(server.server_port, "POST", QUESTIONS, ask_body, {"Content-Type": "application/json"})
                self.assertEqual(json.loads(body), {"answer": "Hello."})
        finally:
            server.shutdown()
            server.server_close()

    def test_real_page_server_answers_json_and_refuses_bad_requests(self):
        canned = models.Canned(
            replies=["Hello from server", "Still alive"],
            verdicts=[{"returns": 0.95, "billing": 0.05}],
        )
        listeners = models.Listeners(canned.model, canned.judge, models.one_by_one(canned.judge))
        server = page_server("<!doctype html><html><body>hi</body></html>", lambda: listeners, 0)
        port = server.server_port
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            status, ctype, body = raw_request(port, "GET", "/")
            self.assertEqual(status, 200)
            self.assertIn("text/html", ctype)
            self.assertIn(b"hi", body)

            status, _, _ = raw_request(port, "GET", "/missing")
            self.assertEqual(status, 404)

            status, _, _ = raw_request(port, "GET", "/", headers={"Host": f"evil.example:{port}"})
            self.assertEqual(status, 404)

            ask_body = json.dumps({
                "mode": "ask",
                "question": "Greet",
                "state": None,
                "shape": {"type": "text"},
                "complaint": None,
            }).encode("utf-8")
            status, ctype, body = raw_request(port, "POST", QUESTIONS, ask_body, {"Content-Type": "application/json"})
            self.assertEqual(status, 200)
            self.assertEqual(ctype, "application/json")
            self.assertEqual(json.loads(body.decode("utf-8")), {"answer": "Hello from server"})

            judge_body = json.dumps({
                "mode": "judge",
                "single": True,
                "requests": [{"question": "Team?", "state": "x", "choices": ["returns", "billing"], "meanings": None, "scale": False}],
            }).encode("utf-8")
            status, _, body = raw_request(port, "POST", QUESTIONS, judge_body, {"Content-Type": "application/json"})
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body.decode("utf-8")), {"answer": {"returns": 0.95, "billing": 0.05}})

            status, _, _ = raw_request(port, "POST", QUESTIONS, ask_body, {
                "Host": f"evil.example:{port}",
                "Content-Type": "application/json",
            })
            self.assertEqual(status, 400)

            status, _, _ = raw_request(port, "POST", QUESTIONS, ask_body, {"Content-Type": "text/plain"})
            self.assertEqual(status, 400)

            status, _, _ = raw_request(port, "POST", "/api/other", ask_body, {"Content-Type": "application/json"})
            self.assertEqual(status, 400)

            status, _, _ = raw_request(port, "POST", QUESTIONS, b"", {
                "Content-Type": "application/json",
                "Content-Length": str(MOST_BYTES + 1),
            })
            self.assertEqual(status, 400)

            status, _, body = raw_request(port, "POST", QUESTIONS, b"{broken", {"Content-Type": "application/json"})
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body.decode("utf-8")), {"error": "The question could not be read."})

            status, _, body = raw_request(port, "POST", QUESTIONS, b"{}", {"Content-Type": "application/json"})
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body.decode("utf-8")), {"error": "The question could not be read."})

            status, _, body = raw_request(port, "POST", QUESTIONS, ask_body, {"Content-Type": "application/json"})
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body.decode("utf-8")), {"answer": "Still alive"})

            status, _, body = raw_request(port, "POST", QUESTIONS, ask_body, {
                "Host": f"localhost:{port}",
                "Content-Type": "application/json",
            })
            self.assertEqual(status, 200)
            self.assertIn("error", json.loads(body.decode("utf-8")))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_serve_cli_wires_ai_proxy_and_serves_page(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            src = root / "app.english"
            src.write_text(SIMPLE_PAGE, encoding="utf-8")
            answers = root / "answers.jsonl"
            answers.write_text(ANSWER_LINE, encoding="utf-8")
            observed = {}

            def stop_after_check(server_self):
                port = server_self.server_port
                thread = threading.Thread(target=server_self.handle_request, daemon=True)
                thread.start()
                observed["get"] = raw_request(port, "GET", "/")
                thread.join(timeout=5)
                thread = threading.Thread(target=server_self.handle_request, daemon=True)
                thread.start()
                body = json.dumps({
                    "mode": "ask",
                    "question": "Say hello.",
                    "state": None,
                    "shape": {"type": "text"},
                    "complaint": None,
                }).encode("utf-8")
                observed["post"] = raw_request(port, "POST", QUESTIONS, body, {"Content-Type": "application/json"})
                thread.join(timeout=5)
                raise KeyboardInterrupt

            with mock.patch.object(app_builder, "build_runtime_zip", return_value=self.runtime_zip), \
                    mock.patch("englishscript._page_server.ThreadingHTTPServer.serve_forever", new=stop_after_check):
                stdout = io.StringIO()
                with redirect_stdout(stdout):
                    code = cli.main([str(src), "--serve", "0", "--model", f"replay:{answers}"])
            self.assertEqual(code, 0)
            self.assertIn("http://127.0.0.1:", stdout.getvalue())
            get_status, _, get_body = observed["get"]
            self.assertEqual(get_status, 200)
            payload = decode_payload(get_body.decode("utf-8"))
            self.assertEqual(payload["ai_proxy"], QUESTIONS)
            self.assertIsNone(payload["answers"])
            post_status, _, post_body = observed["post"]
            self.assertEqual(post_status, 200)
            self.assertEqual(json.loads(post_body.decode("utf-8")), {"answer": "Hello there."})


if __name__ == "__main__":
    unittest.main()
