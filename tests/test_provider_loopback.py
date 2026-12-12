import json
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import patch

from englishscript import EnglishError, compile_source
from englishscript.models import Claude, OpenAIWriter


SOURCE = (
    "EnglishScript 1.7.\n"
    "To work out the shipping fee (USD) for a weight (number):\n"
    "  The answer is $5 + $2 * the weight.\n"
    'Ask the model "Estimate the shipping fee for a 3-unit parcel."\n'
    "  and let quote (USD) be the reply,\n"
    "  allowing up to 3 calls to:\n"
    "    Work out the shipping fee for a weight.\n"
    "Say quote.\n"
)


class LoopbackProvider:
    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []
        provider = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                size = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(size))
                provider.requests.append((self.path, dict(self.headers), body))
                if not provider.replies:
                    self.send_error(500, "No scripted local response")
                    return
                payload = provider.replies.pop(0)
                encoded = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def log_message(self, format, *args):
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:%d" % self.server.server_port

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def claude_client(self):
        owner = self

        def create(**body):
            request = urllib.request.Request(
                owner.url + "/v1/messages", data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST",
            )
            with urllib.request.urlopen(request, timeout=5) as response:
                result = json.load(response)
            content = [SimpleNamespace(**block) for block in result.get("content", [])]
            usage = SimpleNamespace(**result.get("usage", {}))
            return SimpleNamespace(stop_reason=result.get("stop_reason"), content=content, usage=usage)

        return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))

    def openai_urlopen(self, request, *args, **kwargs):
        url = request.full_url
        if url != "https://api.openai.com/v1/responses":
            raise AssertionError("Unexpected provider URL: " + url)
        local = urllib.request.Request(
            self.url + "/v1/responses", data=request.data,
            headers=dict(request.header_items()), method=request.get_method(),
        )
        return REAL_URLOPEN(local, *args, **kwargs)


REAL_URLOPEN = urllib.request.urlopen


def claude_tool_call():
    return {"id": "call_1", "type": "tool_use", "name": "englishscript_tool_1",
            "input": {"weight": 3}}


def claude_text(text):
    return {"type": "message", "content": [{"type": "text", "text": text}],
            "stop_reason": "end_turn", "usage": {"input_tokens": 12, "output_tokens": 3}}


def openai_tool_call():
    return {"status": "completed", "output": [{"type": "function_call",
            "name": "englishscript_tool_1", "arguments": '{"weight":3}'}]}


def openai_text(text):
    return {"status": "completed", "output": [{"type": "message", "content": [
        {"type": "output_text", "text": text}]}]}


class ProviderLoopbackTests(unittest.TestCase):
    def run_campaign(self, adapter):
        output = []
        compile_source(SOURCE).run(out=output.append, model=adapter.model)
        self.assertEqual(output, ["$11"])

    def test_claude_adapter_sends_local_multiturn_typed_tool_exchange(self):
        local = LoopbackProvider([
            {"type": "message", "content": [claude_tool_call()], "stop_reason": "tool_use",
             "usage": {"input_tokens": 10, "output_tokens": 4}},
            claude_text("$11"),
        ])
        try:
            self.run_campaign(Claude(model="local-claude", client=local.claude_client()))
        finally:
            local.close()

        self.assertEqual([item[0] for item in local.requests], ["/v1/messages", "/v1/messages"])
        first, second = [item[2] for item in local.requests]
        self.assertEqual(first["tools"][0]["input_schema"]["properties"]["weight"]["anyOf"][0]["type"], "number")
        self.assertEqual(first["messages"][-1]["role"], "user")
        self.assertEqual(second["messages"][-2]["content"][0]["type"], "tool_use")
        result = json.loads(second["messages"][-1]["content"][0]["content"])
        self.assertEqual(result, {"result": "$11", "error": None})

    def test_openai_adapter_rejects_unknown_wire_tool_from_loopback(self):
        local = LoopbackProvider([{"status": "completed", "output": [{
            "type": "function_call", "name": "englishscript_tool_99", "arguments": "{}"}]}])
        shape = {"type": "text", "tools": [{"name": "inspect audit", "params": []}],
                 "tool_history": [], "max_tool_calls": 1}
        try:
            with patch("urllib.request.urlopen", side_effect=local.openai_urlopen):
                with self.assertRaises(EnglishError) as ctx:
                    OpenAIWriter("local-gpt", api_key="local-test-key").model("Check audit", None, shape, None)
        finally:
            local.close()
        self.assertEqual(getattr(ctx.exception, "stage", None), "run")
        self.assertIn("unknown tool", str(ctx.exception))
        self.assertEqual(len(local.requests), 1)
    def test_openai_adapter_sends_local_multiturn_typed_tool_exchange(self):
        local = LoopbackProvider([openai_tool_call(), openai_text("$11")])
        try:
            with patch("urllib.request.urlopen", side_effect=local.openai_urlopen):
                self.run_campaign(OpenAIWriter("local-gpt", api_key="local-test-key"))
        finally:
            local.close()

        self.assertEqual([item[0] for item in local.requests], ["/v1/responses", "/v1/responses"])
        first, second = [item[2] for item in local.requests]
        self.assertTrue(first["tools"][0]["strict"])
        self.assertEqual(first["tools"][0]["parameters"]["properties"]["weight"]["anyOf"][0]["type"], "number")
        call, result = second["input"][-2:]
        self.assertEqual(call["type"], "function_call")
        self.assertEqual(json.loads(call["arguments"]), {"weight": "3"})
        self.assertEqual(result["type"], "function_call_output")
        self.assertEqual(json.loads(result["output"]), {"result": "$11", "error": None})


if __name__ == "__main__":
    unittest.main()
