import asyncio
import json
import unittest
from fractions import Fraction
from unittest.mock import patch

from englishscript import EnglishError, compile_source
from englishscript.compiler import Compiler
from englishscript._grounded import _ground_field
from englishscript.runtime import RecordValue
from tests.features._helpers import run_output


def candidate(value=None, passage=None, start=None):
    return RecordValue("extraction request", (
        ("value", value), ("passage", passage), ("start", start),
    ))


class GroundedExtractionTests(unittest.TestCase):
    source = '''EnglishScript 1.15.
An invoice info is a record with:
  an invoice code (text).
  an amount (USD).
  a due date (date).
Let raw be "Invoice #INV-42 for $250.00 due 2026-05-01.".
Extract an invoice info from raw and let found be the result.
Say "{found's amount's value}|{found's amount's passage}|{found's amount's start}|{found's amount's end}".
'''

    payload = {
        "invoice code": {"value": "INV-42", "passage": "#INV-42", "start": 9},
        "amount": {"value": "250", "passage": "$250.00", "start": 21},
        "due date": {"value": "2026-05-01", "passage": "2026-05-01", "start": 36},
    }

    def test_extract_compiles_infers_grounded_record_and_runs_sync(self):
        class Model:
            def __call__(self, question, state, shape, complaint):
                self.state = state
                self.shape = shape
                self.complaint = complaint
                return json.dumps(GroundedExtractionTests.payload)

        model = Model()
        self.assertEqual(run_output(self.source, model=model), ["$250|$250.00|21|27"])
        self.assertIn("$defs", model.shape["schema"])
        self.assertIn("Invoice #INV-42", model.state)

    def test_extract_retries_bad_spans_then_succeeds(self):
        class Model:
            def __init__(self):
                self.questions = []

            def __call__(self, question, state, shape, complaint):
                self.questions.append(question)
                reply = dict(GroundedExtractionTests.payload)
                if len(self.questions) < 3:
                    reply["amount"] = {"value": "250", "passage": "around $250", "start": 21}
                return json.dumps(reply)

        model = Model()
        self.assertEqual(run_output(self.source, model=model), ["$250|$250.00|21|27"])
        self.assertEqual(len(model.questions), 3)
        self.assertNotIn("Correction", model.questions[0])
        self.assertIn("word-for-word", model.questions[1])
        self.assertIn("word-for-word", model.questions[2])

    def test_extract_failure_after_three_bad_spans_is_recoverable(self):
        class Model:
            def __call__(self, question, state, shape, complaint):
                reply = dict(GroundedExtractionTests.payload)
                reply["amount"] = {"value": "250", "passage": "about $250", "start": 21}
                return json.dumps(reply)

        with self.assertRaises(EnglishError) as caught:
            run_output(self.source, model=Model())
        self.assertTrue(caught.exception.recoverable)
        self.assertEqual(caught.exception.problem, "ungrounded extraction")

    def test_extract_works_with_async_model_listener(self):
        class Model:
            async def __call__(self, question, state, shape, complaint):
                return json.dumps(GroundedExtractionTests.payload)

        program = compile_source(self.source)
        output = []
        asyncio.run(program.run_async(output.append, model=Model()))
        self.assertEqual(output, ["$250|$250.00|21|27"])

    def test_async_extract_retries_after_ungrounded_span(self):
        class Model:
            def __init__(self):
                self.questions = []

            async def __call__(self, question, state, shape, complaint):
                self.questions.append(question)
                reply = dict(GroundedExtractionTests.payload)
                if len(self.questions) == 1:
                    reply["amount"] = {"value": "250", "passage": "about $250", "start": 21}
                return json.dumps(reply)

        model = Model()
        program = compile_source(self.source)
        output = []
        asyncio.run(program.run_async(output.append, model=model))
        self.assertEqual(output, ["$250|$250.00|21|27"])
        self.assertEqual(len(model.questions), 2)
        self.assertIn("Correction", model.questions[1])

    def test_unknown_field_has_nothing_for_value_and_span(self):
        source = '''EnglishScript 1.15.
An invoice info is a record with an amount (USD).
Let raw be "No amount is shown.".
Extract an invoice info from raw and let found be the result.
Say "{found's amount's value}|{found's amount's passage}|{found's amount's start}|{found's amount's end}".
'''

        class Model:
            def __call__(self, question, state, shape, complaint):
                return json.dumps({"amount": {"value": None, "passage": None, "start": None}})

        self.assertEqual(run_output(source, model=Model()), ["nothing|nothing|nothing|nothing"])

    def test_value_presence_narrows_companion_evidence_fields(self):
        source = self.source.split("Say ")[0] + '''If found's amount's value is not nothing:
  Let excerpt (text) be found's amount's passage.
  Let start (number) be found's amount's start.
  Let finish offset (number) be found's amount's end.
  Say "{excerpt}|{start}|{finish offset}".
'''

        class Model:
            def __call__(self, question, state, shape, complaint):
                return json.dumps(GroundedExtractionTests.payload)

        self.assertEqual(run_output(source, model=Model()), ["$250.00|21|27"])

    def test_extract_refuses_non_text_and_protected_sources(self):
        non_text = (
            "EnglishScript 1.15.\n"
            "An invoice info is a record with an amount (USD).\n"
            "Let amount be 250.\n"
            "Extract an invoice info from amount and let found be the result.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(non_text)
        self.assertIn("expects text", caught.exception.message)
        private = (
            "EnglishScript 1.15.\n"
            "A user has a private secret (text).\n"
            "An invoice info is a record with an amount (USD).\n"
            'There is a user called Ada whose secret is "Invoice for $250".\n'
            "Extract an invoice info from Ada's secret and let found be the result.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(private)
        self.assertIn("private data", caught.exception.message)

    def test_private_extracted_fields_cannot_be_sent_to_a_model(self):
        source = '''EnglishScript 1.15.
An invoice info is a record with a private amount (USD).
Let raw be "Invoice for $250".
Extract an invoice info from raw and let found be the result.
Ask the model "What is the amount?" about found and let answer (text) be the reply.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("private data", caught.exception.message)

    def test_grounded_evidence_cannot_be_rebuilt_with_changed_fields(self):
        source = '''EnglishScript 1.15.
An invoice info is a record with an amount (USD).
Let raw be "Invoice for $250".
Extract an invoice info from raw and let found be the result.
Let changed be a copy of found whose amount is nothing.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("evidence must stay together", caught.exception.message)

    def test_exact_span_uses_one_based_inclusive_offsets(self):
        result, complaint = _ground_field(
            candidate(Fraction(250), "$250.00", 9),
            "Invoice #INV-42 for $250.00 due 2026-05-01.",
            "amount", "USD", {"USD": ("$", 2)},
        )
        self.assertIsNone(complaint)
        self.assertEqual(result.field("value"), Fraction(250))
        self.assertEqual(result.field("passage"), "$250.00")
        self.assertEqual(result.field("start"), 21)
        self.assertEqual(result.field("end"), 27)

    def test_approximate_offset_selects_the_nearest_matching_occurrence(self):
        result, complaint = _ground_field(
            candidate("INV-42", "INV-42", 25),
            "INV-42 was copied from INV-42.", "code", "text", {},
        )
        self.assertIsNone(complaint)
        self.assertEqual(result.field("start"), 24)
        self.assertEqual(result.field("end"), 29)

    def test_absent_field_has_no_provenance_offsets(self):
        result, complaint = _ground_field(candidate(), "No amount was given.", "amount", "USD", {})
        self.assertIsNone(complaint)
        self.assertIsNone(result.field("value"))
        self.assertIsNone(result.field("passage"))
        self.assertIsNone(result.field("start"))
        self.assertIsNone(result.field("end"))

    def test_rejects_an_approximate_quote(self):
        result, complaint = _ground_field(
            candidate(Fraction(250), "about $250", 1),
            "Invoice #INV-42 for $250.00.", "amount", "USD", {"USD": ("$", 2)},
        )
        self.assertIsNone(result)
        self.assertIn("word-for-word", complaint)

    def test_empty_text_and_false_substrings_are_not_grounded(self):
        for value, passage, source in (
            ("", "the value is blank", "the value is blank"),
            ("no", "unknown", "unknown"),
            (False, "unknown", "unknown"),
        ):
            with self.subTest(value=value, passage=passage):
                result, complaint = _ground_field(
                    candidate(value, passage), source, "label", "yes or no" if isinstance(value, bool) else "text", {},
                )
                self.assertIsNone(result)
                self.assertIn("does not support", complaint)

    def test_private_input_allowed_for_extract_still_taints_evidence(self):
        source = '''EnglishScript 1.15.
A user has a private secret (text).
There is a user called Ada whose secret is "Invoice for $250".
Let raw be Ada's secret.
An invoice info is a record with a total (USD).
Extract an invoice info from raw and let found be the result.
Ask the model "Again" about found and let answer (text) be the reply.
'''
        original = Compiler.check_disclosure_sink

        def permit_only_extract(c, s, expr, sink_name, span=None):
            if s.line.text.startswith("Extract ") and sink_name == "a model":
                return
            return original(c, s, expr, sink_name, span)

        with patch.object(Compiler, "check_disclosure_sink", permit_only_extract):
            with self.assertRaises(EnglishError) as caught:
                compile_source(source)
        self.assertIn("private data", caught.exception.message)

    def test_grounded_field_write_is_refused(self):
        source = '''EnglishScript 1.15.
An invoice info is a record with a total (USD).
Let raw be "Invoice for $250".
Extract an invoice info from raw and let found be the result.
Set found's total's passage to "invoice".
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("cannot be changed in place", caught.exception.message)

    def test_rejects_numeric_prefixes_and_currency_mismatch(self):
        for value, passage, type_ in (
            (Fraction(5), "$500", "USD"),
            (Fraction(250), "€250", "USD"),
            (Fraction(25), "25", "percent"),
        ):
            with self.subTest(passage=passage, type_=type_):
                result, complaint = _ground_field(
                    candidate(value, passage), passage, "amount", type_, {"USD": ("$", 2)},
                )
                self.assertIsNone(result)
                self.assertIn("does not support", complaint)

    def test_currency_code_matches_the_declared_currency(self):
        result, complaint = _ground_field(
            candidate(Fraction(250), "USD 250.00"), "Paid USD 250.00 today.",
            "amount", "USD", {"USD": ("$", 2)},
        )
        self.assertIsNone(complaint)
        self.assertEqual(result.field("value"), Fraction(250))


if __name__ == "__main__":
    unittest.main()
