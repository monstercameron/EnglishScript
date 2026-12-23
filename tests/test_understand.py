import asyncio
import json
import unittest

from englishscript import EnglishError, compile_source, prove_source
from englishscript.prover import SUnderstood


SOURCE = '''EnglishScript 1.15.
A complaint is a record with:
  a customer issue (text).
  an urgency (percent).
A complaint is understood from a message (text), grounded in its passages, where:
  its urgency must be between 20% and 80%.
  it should faithfully represent the message (at least 85%).
Let message be "The delivery is late; urgency is 70%.".
Understand message as a complaint and let extracted be the result.
Say extracted's customer issue's value.
'''


def payload(urgency="70%", passage="70%"):
    return json.dumps({
        "customer issue": {"value": "delivery is late", "passage": "delivery is late", "start": 5},
        "urgency": {"value": urgency, "passage": passage, "start": 32},
    })


class UnderstandTests(unittest.TestCase):
    def test_understand_uses_grounded_extract_then_soft_judge(self):
        calls = []
        program = compile_source(SOURCE)
        output = []
        self.assertTrue(program.compiler.asks)
        program.run(output.append,
                    model=lambda question, state, shape, complaint: payload(),
                    judge=lambda question, state, choices, meanings: calls.append((question, state)) or 0.9)
        self.assertEqual(output, ["delivery is late"])
        self.assertEqual(len(calls), 1)
        self.assertIn("faithfully represent", calls[0][0])
        self.assertIn("Source:", calls[0][1])

    def test_understand_supports_async_model_and_judge(self):
        async def model(question, state, shape, complaint):
            return payload()

        async def judge(question, state, choices, meanings):
            return 0.9

        output = []
        asyncio.run(compile_source(SOURCE).run_async(output.append, model=model, judge=judge))
        self.assertEqual(output, ["delivery is late"])

    def test_understand_refuses_unquoted_or_unsupported_evidence(self):
        program = compile_source(SOURCE)
        with self.assertRaises(EnglishError) as caught:
            program.run(lambda _: None,
                        model=lambda question, state, shape, complaint: payload(passage="late delivery"),
                        judge=lambda *args: 0.9)
        self.assertEqual(caught.exception.problem, "ungrounded extraction")

    def test_understand_enforces_declared_must_range(self):
        program = compile_source(SOURCE.replace("70%", "90%"))
        with self.assertRaises(EnglishError) as caught:
            program.run(lambda _: None,
                        model=lambda question, state, shape, complaint: payload("90%", "90%"),
                        judge=lambda *args: 0.9)
        self.assertEqual(caught.exception.problem, "must rule")
        self.assertIn('"urgency"', caught.exception.message)

    def test_missing_nonoptional_must_field_is_rejected(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(SOURCE).run(lambda _: None,
                                       model=lambda *args: json.dumps({
                                           "customer issue": {"value": "delivery is late", "passage": "delivery is late", "start": 5},
                                           "urgency": {"value": None, "passage": None, "start": None},
                                       }), judge=lambda *args: 0.9)
        self.assertEqual(caught.exception.problem, "must rule")
        self.assertIn("is required", caught.exception.message)

    def test_should_threshold_is_empirical_and_requires_explicit_judge(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(SOURCE).run(lambda _: None, model=lambda *args: payload())
        self.assertEqual(caught.exception.problem, "missing judge")
        with self.assertRaises(EnglishError) as caught:
            compile_source(SOURCE).run(lambda _: None,
                                       model=lambda *args: payload(), judge=lambda *args: 0.84)
        self.assertEqual(caught.exception.problem, "quality goal")

    def test_understand_refuses_private_source_before_model_dispatch(self):
        source = '''EnglishScript 1.15.
A person has a private message (text).
A complaint is a record with a customer issue (text).
A complaint is understood from a message (text), grounded in its passages, where:
  it should faithfully represent the message (at least 85%).
There is a person called Ada whose message is "private".
Understand Ada's message as a complaint and let extracted be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("private data", caught.exception.message)

    def test_should_check_is_a_fallible_effect_in_proofs(self):
        source = '''EnglishScript 1.15.
A complaint is a record with a customer issue (text) and an urgency (percent).
A complaint is understood from a message (text), grounded in its passages, where:
  its urgency must be between 0% and 100%.
  it should faithfully represent the message (at least 85%).
To interpret a message (text):
  This verb never fails.
  Understand the message as a complaint and let extracted be the result.
'''
        results, _, _ = prove_source(source)
        self.assertTrue(any(result.status == "fails" and "asking a model can fail" in result.message
                            for result in results))
        program = compile_source(source.replace("  This verb never fails.\n", ""))
        symbol = program.compiler.procs["interpret"].body[0].sym
        reasons = [step.reason for step in symbol.steps if isinstance(step, SUnderstood)]
        self.assertIn("a hard understanding rule can fail", reasons)
        self.assertIn("assessing an empirical quality goal can fail", reasons)

    def test_optional_pattern_must_reuses_the_field_type(self):
        source = '''EnglishScript 1.15.
An order code looks like "ORD-" and 4 digits.
A complaint is a record with an affected order (order code, if any).
A complaint is understood from a message (text), grounded in its passages, where:
  its affected order, if any, must match the order code pattern.
  it should faithfully represent the message (at least 85%).
'''
        compile_source(source)
        with self.assertRaises(EnglishError) as caught:
            compile_source(source.replace("its affected order, if any,", "its affected order"))
        self.assertIn("if any, must", caught.exception.message)

    def test_plain_record_definition_has_no_model_effect(self):
        program = compile_source('''EnglishScript 1.15.
A complaint is a record with a customer issue (text).
A complaint is understood from a message (text), grounded in its passages, where:
  it should faithfully represent the message (at least 85%).
''')
        calls = []
        program.run(lambda _: None, judge=lambda *args: calls.append(args) or 1.0)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
