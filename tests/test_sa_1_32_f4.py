import asyncio
import io
import json
import tempfile
import unittest
from fractions import Fraction
from types import SimpleNamespace
from unittest.mock import patch

from englishscript import EnglishError, compile_source
from englishscript._allowance import ExecutionProfile, MeteredReply
from englishscript.models import connect
from englishscript.prover import SAssign, SNoop, SSeq


class MeteredModel:
    def __init__(self, answer="ok", input_tokens=10, output_tokens=10, profile=None):
        self.answer = answer
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.f4_profile = profile
        self.calls = 0

    def __call__(self, question, state, shape, complaint=None):
        self.calls += 1
        return MeteredReply(self.answer, self.input_tokens, self.output_tokens)


def metered_source(body, cap="$0.02", monthly="$0.05"):
    return (
        f"An allowance called Monthly AI has a limit of {monthly}.\n"
        "Try:\n"
        f"  Within an allowance of {cap} from Monthly AI:\n"
        + "\n".join("    " + line for line in body.splitlines())
        + "\nIf that fails because of an exhausted allowance:\n"
        '  Say "routed".\n'
    )


def profile():
    return ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))


class ResourceAllowanceTests(unittest.TestCase):
    def test_named_allowance_escrows_worst_case_and_refunds_validated_usage(self):
        source = metered_source(
            'Ask the model "Review" and let response (text) be the reply.\n'
            'Say response.\n'
            "If Monthly AI's remaining allowance is $0.0498:\n"
            '  Say "the refund was exact".\n'
        )
        model = MeteredModel(profile=profile())
        output = []
        world = compile_source(source).run(out=output.append, model=model)
        self.assertEqual(output, ["ok", "the refund was exact"])
        self.assertEqual(model.calls, 1)
        self.assertEqual(world.external_spend[("named-allowance", "monthly ai")], Fraction(1, 5000))

    def test_worst_case_shortfall_is_recoverable_before_the_listener_runs(self):
        source = metered_source(
            'Ask the model "Review" and let response (text) be the reply.\n'
            'Say response.\n', cap="$0.01",
        )
        model = MeteredModel(profile=profile())
        output = []
        world = compile_source(source).run(out=output.append, model=model)
        self.assertEqual(output, ["routed"])
        self.assertEqual(model.calls, 0)
        self.assertEqual(world.external_spend, {})

    def test_unknown_cost_profile_fails_closed_before_call(self):
        source = metered_source('Ask the model "Review" and let response (text) be the reply.\n')
        calls = []

        def listener(*args):
            calls.append(args)
            return "ok"

        output = []
        compile_source(source).run(out=output.append, model=listener)
        self.assertEqual(output, ["routed"])
        self.assertEqual(calls, [])

    def test_usage_above_declared_profile_is_charged_exactly_then_rejected(self):
        source = metered_source(
            'Ask the model "Review" and let response (text) be the reply.\n',
        )
        model = MeteredModel(output_tokens=1001, profile=profile())
        output = []
        world = compile_source(source).run(out=output.append, model=model)
        self.assertEqual(output, ["routed"])
        self.assertEqual(model.calls, 1)
        self.assertEqual(world.external_spend[("named-allowance", "monthly ai")], Fraction(1011, 100000))

    def test_usage_over_reservation_records_real_overrun_before_failure(self):
        source = metered_source(
            'Ask the model "Review" and let response (text) be the reply.\n',
        )
        model = MeteredModel(input_tokens=2000, output_tokens=2000, profile=profile())
        output = []
        world = compile_source(source).run(out=output.append, model=model)
        self.assertEqual(output, ["routed"])
        self.assertEqual(model.calls, 1)
        self.assertEqual(world.external_spend[("named-allowance", "monthly ai")], Fraction(1, 25))

    def test_external_spend_survives_try_rollback(self):
        source = (
            "An allowance called Monthly AI has a limit of $0.05.\n"
            "Try:\n"
            "  Within an allowance of $0.02 from Monthly AI:\n"
            '    Ask the model "Review" and let response (text) be the reply.\n'
            '    Fail because "later failure".\n'
            "If that fails:\n"
            '  Say "recovered".\n'
            "If Monthly AI's remaining allowance is $0.0498:\n"
            '  Say "the spend survived rollback".\n'
        )
        model = MeteredModel(profile=profile())
        output = []
        world = compile_source(source).run(out=output.append, model=model)
        self.assertEqual(output, ["recovered", "the spend survived rollback"])
        self.assertEqual(model.calls, 1)
        self.assertEqual(world.external_spend[("named-allowance", "monthly ai")], Fraction(1, 5000))

    def test_plain_reply_keeps_the_reserved_upper_bound(self):
        source = (
            "An allowance called Monthly AI has a limit of $0.05.\n"
            "Within an allowance of $0.02 from Monthly AI:\n"
            '  Ask the model "Review" and let response (text) be the reply.\n'
            "If Monthly AI's remaining allowance is $0.03:\n"
            '  Say "the full reservation remained charged".\n'
        )

        class UnmeteredModel(MeteredModel):
            def __call__(self, question, state, shape, complaint=None):
                self.calls += 1
                return "ok"

        model = UnmeteredModel(profile=profile())
        output = []
        world = compile_source(source).run(out=output.append, model=model)
        self.assertEqual(output, ["the full reservation remained charged"])
        self.assertEqual(model.calls, 1)
        self.assertEqual(world.external_spend[("named-allowance", "monthly ai")], Fraction(1, 50))

    def test_inner_literal_allowance_cannot_exceed_its_parent(self):
        source = (
            "Within an allowance of $1:\n"
            "  Within an allowance of $2:\n"
            '    Say "unreachable".\n'
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        self.assertIn("exceeds the enclosing allowance", ctx.exception.message)

    def test_async_listener_uses_the_same_escrow_path(self):
        source = metered_source(
            'Ask the model "Review" and let first (text) be the reply.\n'
            'Ask the model "Review again" and let second (text) be the reply.\n'
        )

        class AsyncMeteredModel(MeteredModel):
            async def __call__(self, question, state, shape, complaint=None):
                self.calls += 1
                await asyncio.sleep(0)
                return MeteredReply(self.answer, self.input_tokens, self.output_tokens)

        output = []
        model = AsyncMeteredModel(profile=profile())
        world = asyncio.run(compile_source(source).run_async(
            out=output.append, model=model,
        ))
        self.assertEqual(output, ["routed"])
        self.assertEqual(model.calls, 1)
        self.assertEqual(world.allowance_stack, [])
        self.assertEqual(world.external_spend[("named-allowance", "monthly ai")], Fraction(1, 5000))

    def test_async_shortfall_is_recoverable_before_listener_runs(self):
        source = metered_source(
            'Ask the model "Review" and let response (text) be the reply.\n', cap="$0.01",
        )

        class AsyncMeteredModel(MeteredModel):
            async def __call__(self, question, state, shape, complaint=None):
                self.calls += 1
                return MeteredReply(self.answer, self.input_tokens, self.output_tokens)

        model = AsyncMeteredModel(profile=profile())
        output = []
        world = asyncio.run(compile_source(source).run_async(out=output.append, model=model))
        self.assertEqual(output, ["routed"])
        self.assertEqual(model.calls, 0)
        self.assertEqual(world.external_spend, {})

    def test_provider_usage_from_connect_refunds_exact_usd_and_caps_output(self):
        class Client:
            def __init__(self):
                self.requests = []
                self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

            def create(self, **request):
                self.requests.append(request)
                return SimpleNamespace(
                    stop_reason="end_turn",
                    content=[SimpleNamespace(type="text", text=json.dumps({"reply": "provider answer"}))],
                    usage=SimpleNamespace(input_tokens=10, output_tokens=10),
                )

        client = Client()
        model, _ = connect("anthropic", f4_profiles={"model": profile()})
        model.__self__.client = client
        source = metered_source(
            'Ask the model "Review" and let response (text) be the reply.\n'
            'Say response.\n'
            "If Monthly AI's remaining allowance is $0.0498:\n"
            '  Say "provider usage was exact".\n'
        )
        output = []
        world = compile_source(source).run(out=output.append, model=model)
        self.assertEqual(output, ["provider answer", "provider usage was exact"])
        self.assertEqual(client.requests[0]["max_tokens"], profile().max_output_tokens)
        self.assertEqual(world.external_spend[("named-allowance", "monthly ai")], Fraction(1, 5000))

    def test_shipped_provider_has_no_assumed_profile(self):
        class Client:
            def __init__(self):
                self.calls = 0
                self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

            def create(self, **request):
                self.calls += 1
                raise AssertionError("must be blocked before dispatch")

        client = Client()
        model, _ = connect("anthropic")
        model.__self__.client = client
        output = []
        compile_source(metered_source(
            'Ask the model "Review" and let response (text) be the reply.\n',
        )).run(out=output.append, model=model)
        self.assertEqual(output, ["routed"])
        self.assertEqual(client.calls, 0)

    def test_provider_failure_retains_the_escrow_across_recovery(self):
        class Client:
            def __init__(self):
                self.calls = 0
                self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

            def create(self, **request):
                self.calls += 1
                raise RuntimeError("provider unavailable")

        client = Client()
        model, _ = connect("anthropic", f4_profiles={"model": profile()})
        model.__self__.client = client
        source = (
            "An allowance called Monthly AI has a limit of $0.05.\n"
            "Try:\n"
            "  Within an allowance of $0.02 from Monthly AI:\n"
            '    Ask the model "Review" and let response (text) be the reply.\n'
            "If that fails:\n"
            '  Say "recovered".\n'
            "If Monthly AI's remaining allowance is $0.03:\n"
            '  Say "unverified cost was retained".\n'
        )
        output = []
        world = compile_source(source).run(out=output.append, model=model)
        self.assertEqual(output, ["recovered", "unverified cost was retained"])
        self.assertEqual(client.calls, 1)
        self.assertEqual(world.external_spend[("named-allowance", "monthly ai")], Fraction(1, 50))

    def test_jev_usage_is_metered_by_the_public_listener(self):
        source = (
            "An allowance called Monthly AI has a limit of $0.05.\n"
            "Within an allowance of $0.02 from Monthly AI:\n"
            '  Judge "Is this urgent?" about "Server offline" and let urgent (percent) be the chance.\n'
            "If Monthly AI's remaining allowance is $0.0498:\n"
            '  Say "Jev usage was exact".\n'
        )
        jev = connect("jev", f4_profiles={"judge": profile()})[1]
        jev.__self__.send = lambda body: {
            "answers": {"q0": {"type": "noul", "noul": 0.9}},
            "usage": {"input_tokens": 10, "output_tokens": 10},
        }
        output = []
        world = compile_source(source).run(out=output.append, judge=jev)
        self.assertEqual(output, ["Jev usage was exact"])
        self.assertEqual(world.external_spend[("named-allowance", "monthly ai")], Fraction(1, 5000))

    def test_openai_usage_is_metered_and_request_output_is_bounded(self):
        source = metered_source(
            'Ask the model "Review" and let response (text) be the reply.\n'
            "If Monthly AI's remaining allowance is $0.0498:\n"
            '  Say "OpenAI usage was exact".\n'
        )
        model = connect("openai", f4_profiles={"model": profile()})[0]
        model.__self__.api_key = "test"
        received = []

        def open_url(request, timeout):
            received.append(json.loads(request.data))
            result = {
                "status": "completed",
                "output": [{"type": "message", "content": [{"type": "output_text", "text": "provider answer"}]}],
                "usage": {"input_tokens": 10, "output_tokens": 10},
            }
            return io.BytesIO(json.dumps(result).encode())

        output = []
        with patch("englishscript.models.urllib.request.urlopen", side_effect=open_url):
            world = compile_source(source).run(out=output.append, model=model)
        self.assertEqual(output, ["OpenAI usage was exact"])
        self.assertEqual(received[0]["max_output_tokens"], profile().max_output_tokens)
        self.assertEqual(world.external_spend[("named-allowance", "monthly ai")], Fraction(1, 5000))

    def test_recorded_provider_usage_replays_as_metered_usage(self):
        class Client:
            beta = SimpleNamespace(messages=SimpleNamespace(create=lambda **request: SimpleNamespace(
                stop_reason="end_turn",
                content=[SimpleNamespace(type="text", text=json.dumps({"reply": "recorded"}))],
                usage=SimpleNamespace(input_tokens=10, output_tokens=10),
            )))

        source = metered_source(
            'Ask the model "Review" and let response (text) be the reply.\n'
            "If Monthly AI's remaining allowance is $0.0498:\n"
            '  Say "usage replayed exactly".\n'
        )
        with tempfile.TemporaryDirectory() as folder:
            path = folder + "\\answers.jsonl"
            recorded, _ = connect(f"record:{path}:anthropic", f4_profiles={"model": profile()})
            recorded.__self__.inner[0].__self__.client = Client()
            first_output = []
            first_world = compile_source(source).run(out=first_output.append, model=recorded)
            replayed, _ = connect(f"replay:{path}", f4_profiles={"model": profile()})
            second_output = []
            second_world = compile_source(source).run(out=second_output.append, model=replayed)
        self.assertEqual(first_output, ["usage replayed exactly"])
        self.assertEqual(second_output, first_output)
        self.assertEqual(first_world.external_spend[("named-allowance", "monthly ai")], Fraction(1, 5000))
        self.assertEqual(second_world.external_spend[("named-allowance", "monthly ai")], Fraction(1, 5000))

    def test_allowance_proof_node_preserves_body_assignment(self):
        program = compile_source(
            "Let count be 0.\n"
            "Within an allowance of $1:\n"
            "  Set count to 1.\n"
        )
        node = program.steps[1].sym
        self.assertIsInstance(node, SSeq)
        self.assertEqual(len(node.steps), 1)
        self.assertIsInstance(node.steps[0], SAssign)
        self.assertNotIsInstance(node, SNoop)


if __name__ == "__main__":
    unittest.main()
