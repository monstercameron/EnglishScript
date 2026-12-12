import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from englishscript import EnglishError, compile_source
from englishscript.models import Claude, OpenAIWriter
from englishscript._provider_tools import (
    claude_tool_reply,
    claude_tool_request,
    openai_tool_reply,
    openai_tool_request,
)


SOURCE = '''
To work out the shipping fee (USD) for a weight (number):
  This value works only when the weight is at least 0.
  The answer is $5 + $2 * the weight.
Ask the model "Quote" and let quote (USD) be the reply,
  allowing up to 1 call to:
  Work out the shipping fee for a weight.
Say quote.
'''


def claude_listener(send):
    def model(question, state, shape, complaint):
        return claude_tool_reply(send(claude_tool_request("test-claude", question, state, shape, complaint)), shape)
    return model


def openai_listener(send):
    def model(question, state, shape, complaint):
        return openai_tool_reply(send(openai_tool_request("test-openai", question, state, shape, complaint)), shape)
    return model


class ProviderToolTests(unittest.TestCase):
    def test_builtin_claude_uses_provider_tools_through_compiler(self):
        requests = []

        def create(**body):
            requests.append(body)
            if len(requests) == 1:
                return SimpleNamespace(stop_reason="tool_use", content=[SimpleNamespace(
                    type="tool_use", name="englishscript_tool_1", input={"weight": 3},
                )], usage=None)
            return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="$11")], usage=None)

        client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
        output = []
        compile_source(SOURCE).run(out=output.append, model=Claude(client=client).model)
        self.assertEqual(output, ["$11"])
        self.assertEqual(requests[0]["tools"][0]["name"], "englishscript_tool_1")
        self.assertEqual(requests[0]["tool_choice"], {"type": "auto", "disable_parallel_tool_use": True})
        self.assertEqual(requests[1]["tools"][0]["name"], "englishscript_tool_1")
        self.assertEqual(requests[1]["tool_choice"], {"type": "none"})

    def test_builtin_openai_uses_responses_tools_through_compiler(self):
        requests = []

        class Response:
            def __init__(self, payload):
                self.payload = json.dumps(payload).encode()

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self):
                return self.payload

        def urlopen(request, **kwargs):
            requests.append((json.loads(request.data), kwargs))
            if len(requests) == 1:
                return Response({"status": "completed", "output": [{
                    "type": "function_call", "name": "englishscript_tool_1", "arguments": '{"weight":3}',
                }]})
            return Response({"status": "completed", "output": [{"type": "message", "content": [
                {"type": "output_text", "text": "$11"},
            ]}]})

        output = []
        with patch("englishscript.models.urllib.request.urlopen", side_effect=urlopen):
            compile_source(SOURCE).run(out=output.append, model=OpenAIWriter("test", api_key="test").model)
        self.assertEqual(output, ["$11"])
        self.assertEqual(requests[0][0]["tools"][0]["name"], "englishscript_tool_1")
        self.assertFalse(requests[0][0]["parallel_tool_calls"])
        self.assertEqual(requests[1][0]["tool_choice"], "none")
        self.assertEqual(requests[1][0]["tools"][0]["name"], "englishscript_tool_1")

    def test_provider_context_sets_effort_and_request_deadline(self):
        context = SimpleNamespace(effort="high", remaining_seconds=7.5)
        claude_calls = []

        def create(**body):
            claude_calls.append(body)
            return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="$5")], usage=None)

        client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
        with patch("englishscript._profiles.current_provider_context", return_value=context):
            Claude(client=client).model("Q", None, {"type": "text", "tools": [{
                "name": "lookup", "params": [],
            }], "max_tool_calls": 1, "tool_history": []}, None)
        self.assertEqual(claude_calls[0]["output_config"]["effort"], "high")
        self.assertEqual(claude_calls[0]["timeout"], 7.5)

        openai_calls = []

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self):
                return json.dumps({"status": "completed", "output": [{"type": "message", "content": [
                    {"type": "output_text", "text": "$5"},
                ]}]}).encode()

        def urlopen(request, **kwargs):
            openai_calls.append((json.loads(request.data), kwargs))
            return Response()

        with patch("englishscript._profiles.current_provider_context", return_value=context), \
                patch("englishscript.models.urllib.request.urlopen", side_effect=urlopen):
            OpenAIWriter("test", api_key="test").model("Q", None, {"type": "text", "tools": [{
                "name": "lookup", "params": [],
            }], "max_tool_calls": 1, "tool_history": []}, None)
        self.assertEqual(openai_calls[0][0]["reasoning"], {"effort": "high"})
        self.assertEqual(openai_calls[0][1]["timeout"], 7.5)

    def test_provider_context_also_applies_to_ordinary_typed_requests(self):
        context = SimpleNamespace(effort="medium", remaining_seconds=4.25)
        claude_calls = []

        def create(**body):
            claude_calls.append(body)
            return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(
                type="text", text='{"reply":"done"}',
            )], usage=None)

        client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
        with patch("englishscript._profiles.current_provider_context", return_value=context):
            self.assertEqual(Claude(client=client).model("Q", None, {"type": "text"}, None), "done")
        self.assertEqual(claude_calls[0]["output_config"]["effort"], "medium")
        self.assertEqual(claude_calls[0]["timeout"], 4.25)

        openai_calls = []

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self):
                return json.dumps({"status": "completed", "output": [{"type": "message", "content": [
                    {"type": "output_text", "text": "done"},
                ]}]}).encode()

        def urlopen(request, **kwargs):
            openai_calls.append((json.loads(request.data), kwargs))
            return Response()

        with patch("englishscript._profiles.current_provider_context", return_value=context), \
                patch("englishscript.models.urllib.request.urlopen", side_effect=urlopen):
            self.assertEqual(OpenAIWriter("test", api_key="test").model("Q", None, {"type": "text"}, None), "done")
        self.assertEqual(openai_calls[0][0]["reasoning"], {"effort": "medium"})
        self.assertEqual(openai_calls[0][1]["timeout"], 4.25)

    def test_claude_request_and_tool_result_round_trip_through_compiler(self):
        requests = []

        def send(body):
            requests.append(body)
            if len(requests) == 1:
                return {"stop_reason": "tool_use", "content": [{
                    "type": "tool_use", "id": "provider-id", "name": "englishscript_tool_1",
                    "input": {"weight": 3},
                }]}
            return {"stop_reason": "end_turn", "content": [{"type": "text", "text": "$11"}]}

        output = []
        world = compile_source(SOURCE).run(out=output.append, model=claude_listener(send))
        self.assertEqual(output, ["$11"])
        self.assertEqual(world.tool_traces[-1]["tool_trace"][0]["result"], "$11")
        first = requests[0]
        self.assertEqual(first["tools"][0]["input_schema"], {
            "type": "object", "properties": {"weight": {"anyOf": [
                {"type": "number"}, {"type": "string"},
            ], "description": "A number, or its exact decimal text"}},
            "required": ["weight"], "additionalProperties": False,
        })
        self.assertEqual(requests[1]["messages"][1]["content"][0]["type"], "tool_use")
        self.assertEqual(requests[1]["messages"][1]["content"][0]["input"], {"weight": "3"})
        tool_result = requests[1]["messages"][2]["content"][0]
        self.assertTrue(tool_result["is_error"] is False)
        self.assertEqual(json.loads(tool_result["content"]), {"result": "$11", "error": None})
        self.assertEqual(requests[1]["tools"][0]["name"], "englishscript_tool_1")
        self.assertEqual(requests[1]["tool_choice"], {"type": "none"})

    def test_openai_request_and_failed_tool_result_round_trip_through_compiler(self):
        requests = []

        def send(body):
            requests.append(body)
            if len(requests) == 1:
                return {"status": "completed", "output": [{
                    "type": "function_call", "call_id": "provider-id", "name": "englishscript_tool_1",
                    "arguments": '{"weight":-1}',
                }]}
            return {"status": "completed", "output": [{"type": "message", "content": [
                {"type": "output_text", "text": "$5"},
            ]}]}

        output = []
        compile_source(SOURCE).run(out=output.append, model=openai_listener(send))
        self.assertEqual(output, ["$5"])
        self.assertEqual(requests[0]["tools"][0]["name"], "englishscript_tool_1")
        self.assertEqual(requests[0]["tools"][0]["parameters"]["additionalProperties"], False)
        self.assertEqual(requests[1]["tool_choice"], "none")
        tool_output = requests[1]["input"][2]
        self.assertEqual(tool_output["type"], "function_call_output")
        self.assertEqual(json.loads(tool_output["output"]), {
            "result": None, "error": "The tool rejected those arguments because This value works only when the weight is at least 0.",
        })

    def test_unknown_malformed_and_multiple_provider_calls_are_rejected_before_tool_execution(self):
        bad_responses = [
            {"status": "completed", "output": [{"type": "function_call", "name": "unknown", "arguments": "{}"}]},
            {"status": "completed", "output": [{"type": "function_call", "name": "englishscript_tool_1", "arguments": "[]"}]},
            {"status": "completed", "output": [
                {"type": "function_call", "name": "englishscript_tool_1", "arguments": '{"weight":1}'},
                {"type": "function_call", "name": "englishscript_tool_1", "arguments": '{"weight":2}'},
            ]},
        ]
        for response in bad_responses:
            with self.subTest(response=response):
                with self.assertRaises(EnglishError):
                    compile_source(SOURCE).run(out=lambda *_: None, model=openai_listener(lambda _: response))

    def test_unknown_claude_call_and_bad_arguments_are_rejected(self):
        for name, args in (("unknown", {}), ("englishscript_tool_1", {"other": 2})):
            with self.subTest(name=name):
                response = {"stop_reason": "tool_use", "content": [
                    {"type": "tool_use", "name": name, "input": args},
                ]}
                with self.assertRaises(EnglishError):
                    compile_source(SOURCE).run(out=lambda *_: None, model=claude_listener(lambda _: response))
        multiple = {"stop_reason": "tool_use", "content": [
            {"type": "tool_use", "name": "englishscript_tool_1", "input": {"weight": 1}},
            {"type": "tool_use", "name": "englishscript_tool_1", "input": {"weight": 2}},
        ]}
        with self.assertRaises(EnglishError):
            compile_source(SOURCE).run(out=lambda *_: None, model=claude_listener(lambda _: multiple))

    def test_rejected_tool_arguments_can_be_returned_as_provider_tool_results(self):
        requests = []

        def send(body):
            requests.append(body)
            if len(requests) == 1:
                return {"status": "completed", "output": [{
                    "type": "function_call", "name": "englishscript_tool_1", "arguments": '{"weight":"bad"}',
                }]}
            return {"status": "completed", "output": [{"type": "message", "content": [
                {"type": "output_text", "text": "$5"},
            ]}]}

        output = []
        compile_source(SOURCE).run(out=output.append, model=openai_listener(send))
        self.assertEqual(output, ["$5"])
        failed_output = requests[1]["input"][2]
        self.assertEqual(json.loads(failed_output["output"])["result"], None)
        self.assertIn("could not read", json.loads(failed_output["output"])["error"])

    def test_shape_max_tool_calls_disables_provider_tools(self):
        shape = {
            "tools": [{"name": "lookup", "params": [{"name": "key", "shape": {"type": "text"}}]}],
            "max_tool_calls": 0, "tool_history": [],
        }
        claude = claude_tool_request("claude", "Q", None, shape)
        openai = openai_tool_request("openai", "Q", None, shape)
        self.assertIn("tools", claude)
        self.assertEqual(claude["tool_choice"], {"type": "none"})
        self.assertEqual(openai["tool_choice"], "none")
        self.assertIn("tools", openai)

    def test_openai_nested_json_schema_is_normalized_for_strict_function_tools(self):
        nested = {
            "type": "object",
            "properties": {
                "person": {"type": "object", "properties": {
                    "name": {"type": "string"},
                    "nickname": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                }, "required": ["name"], "additionalProperties": False},
                "outcome": {"oneOf": [{"const": "accepted"}, {"type": "object", "properties": {
                    "reason": {"type": "string"},
                }, "required": [], "additionalProperties": False}]},
            },
            "required": ["person"], "additionalProperties": False,
            "$defs": {"memo": {"type": "object", "properties": {
                "text": {"type": "string"},
            }, "required": [], "additionalProperties": False}},
        }
        shape = {"tools": [{"name": "review", "params": [{
            "name": "payload", "shape": {"type": "json", "schema": nested},
        }]}], "max_tool_calls": 2, "tool_history": []}
        schema = openai_tool_request("test", "Q", None, shape)["tools"][0]["parameters"]["properties"]["payload"]
        self.assertEqual(schema["required"], ["person", "outcome"])
        self.assertEqual(schema["properties"]["person"]["required"], ["name", "nickname"])
        self.assertEqual(schema["properties"]["outcome"]["anyOf"][0]["enum"], ["accepted"])
        self.assertEqual(schema["$defs"]["memo"]["required"], ["text"])

        def assert_strict_objects(part):
            if not isinstance(part, dict):
                return
            if part.get("type") == "object" or "properties" in part:
                self.assertIs(part.get("additionalProperties"), False)
                self.assertEqual(set(part.get("required", [])), set(part.get("properties", {})))
            for value in part.values():
                if isinstance(value, dict):
                    assert_strict_objects(value)
                elif isinstance(value, list):
                    for item in value:
                        assert_strict_objects(item)
        assert_strict_objects(schema)

    def test_compiler_record_parameters_produce_a_valid_nested_strict_request(self):
        source = '''
A point is a record with an x (number) and a y (number).
A segment is a record with a start (point) and a finish (point).
To work out the total (number) for a segment (segment):
  The answer is the segment's start's x + the segment's finish's y.
Ask the model "What is the total?" and let result (number) be the reply,
  allowing up to 1 call to:
  Work out the total for a segment.
Say result.
'''
        requests = []

        class Response:
            def __init__(self, payload):
                self.payload = json.dumps(payload).encode()

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self):
                return self.payload

        def urlopen(request, **kwargs):
            body = json.loads(request.data)
            requests.append(body)
            if len(requests) == 1:
                return Response({"status": "completed", "output": [{
                    "type": "function_call", "name": "englishscript_tool_1",
                    "arguments": json.dumps({"segment": {
                        "start": {"x": 1, "y": 2}, "finish": {"x": 3, "y": 4},
                    }}),
                }]})
            return Response({"status": "completed", "output": [{"type": "message", "content": [
                {"type": "output_text", "text": "5"},
            ]}]})

        output = []
        with patch("englishscript.models.urllib.request.urlopen", side_effect=urlopen):
            compile_source(source).run(out=output.append, model=OpenAIWriter("test", api_key="test").model)
        self.assertEqual(output, ["5"])
        schema = requests[0]["tools"][0]["parameters"]["properties"]["segment"]
        self.assertEqual(schema["$ref"], "#/$defs/segment")
        self.assertEqual(schema["$defs"]["segment"]["required"], ["start", "finish"])
        point = schema["$defs"]["point"]
        self.assertIs(point["additionalProperties"], False)
        self.assertEqual(point["required"], ["x", "y"])
        self.assertEqual(requests[1]["tool_choice"], "none")
        self.assertEqual(requests[1]["tools"][0]["name"], "englishscript_tool_1")

    def test_provider_cannot_dispatch_a_valid_call_after_budget_reaches_zero(self):
        shape = {"tools": [{"name": "lookup", "params": [{
            "name": "key", "shape": {"type": "text"},
        }]}], "max_tool_calls": 0, "tool_history": []}
        claude_call = {"stop_reason": "tool_use", "content": [{
            "type": "tool_use", "name": "englishscript_tool_1", "input": {"key": "x"},
        }]}
        openai_call = {"status": "completed", "output": [{
            "type": "function_call", "name": "englishscript_tool_1", "arguments": '{"key":"x"}',
        }]}
        for read in (lambda: claude_tool_reply(claude_call, shape),
                     lambda: openai_tool_reply(openai_call, shape)):
            with self.assertRaises(EnglishError) as caught:
                read()
            self.assertEqual(caught.exception.problem, "model budget")

    def test_openai_refuses_unrepresentable_open_object_before_transport(self):
        shape = {"tools": [{"name": "lookup", "params": [{
            "name": "data", "shape": {"type": "json", "schema": {
                "type": "object", "additionalProperties": {"type": "string"},
            }},
        }]}], "max_tool_calls": 1, "tool_history": []}
        with self.assertRaisesRegex(EnglishError, "cannot accept open-ended"):
            openai_tool_request("test", "Q", None, shape)


if __name__ == "__main__":
    unittest.main()
