from __future__ import annotations

import json
import re
import unittest

from englishscript import EnglishError, compile_source


SOURCE = '''EnglishScript 1.15.
A receipt is a record with an amount (USD, if any).
Let raw be "PRIVATE-SOURCE-MARKER Invoice total is $250.00".
Extract a receipt from raw and let found be the result.
If found's amount's provenance is not nothing:
  Say "{found's amount's provenance's origin}|{found's amount's provenance's start}|{found's amount's provenance's end}".
Otherwise:
  Say "no provenance".
'''


class ExtractedProvenanceTests(unittest.TestCase):
    def test_program_exposes_opaque_origin_and_exact_span_without_source_text(self):
        class Model:
            def __call__(self, question, state, shape, complaint):
                return json.dumps({
                    "amount": {"value": "250", "passage": "$250.00", "start": 40},
                })

        output = []
        program = compile_source(SOURCE)
        program.run(out=output.append, model=Model())

        self.assertEqual(len(output), 1)
        origin, start, end = output[0].split("|")
        self.assertRegex(origin, r"^sha256:[0-9a-f]{64}$")
        self.assertEqual((start, end), ("40", "46"))
        self.assertNotIn("PRIVATE-SOURCE-MARKER", output[0])
        binding = next(item for item in program.compiler.globals.names.values() if item.name == "found")
        self.assertEqual(binding.integrity, "unverified")

    def test_origin_identifier_distinguishes_documents_at_one_extract_site(self):
        source = '''EnglishScript 1.15.
A receipt is a record with an amount (USD, if any).
To process a document (text):
  Extract a receipt from document and let found be the result.
  If found's amount's provenance is not nothing:
    Say found's amount's provenance's origin.
Process "Document ALPHA total $250.00".
Process "Document BETA total $250.00".
'''
        class Model:
            def __call__(self, question, state, shape, complaint):
                return json.dumps({"amount": {"value": "250", "passage": "$250.00", "start": None}})

        output = []
        compile_source(source).run(out=output.append, model=Model())
        self.assertEqual(len(output), 2)
        self.assertTrue(all(re.fullmatch(r"sha256:[0-9a-f]{64}", item) for item in output))
        self.assertNotEqual(output[0], output[1])
        self.assertNotIn("Document ALPHA", "".join(output))
        self.assertNotIn("Document BETA", "".join(output))

    def test_absent_value_has_no_provenance(self):
        class Model:
            def __call__(self, question, state, shape, complaint):
                return json.dumps({"amount": {"value": None, "passage": None, "start": None}})

        output = []
        compile_source(SOURCE).run(out=output.append, model=Model())
        self.assertEqual(output, ["no provenance"])

    def test_provenance_does_not_bypass_private_data_checks(self):
        source = '''EnglishScript 1.15.
A user has a private secret (text).
A receipt is a record with an amount (USD, if any).
There is a user called Ada whose secret is "Invoice for $250".
Extract a receipt from Ada's secret and let found be the result.
If found's amount's provenance is not nothing:
  Say found's amount's provenance's origin.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("private data", caught.exception.message.casefold())


if __name__ == "__main__":
    unittest.main()
