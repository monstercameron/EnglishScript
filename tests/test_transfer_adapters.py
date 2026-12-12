import unittest
from math import nan

from englishscript import EnglishError, compile_source
from englishscript._residency import _check_schema_supported


class ResidencyAdapterTests(unittest.TestCase):
    def test_permitted_boundary_round_trip_is_typed_and_closed(self):
        program = compile_source('''A residency sample has a title (text) and a stock count (number).
A residency sample lives on the server for a transfer plan.
A residency sample may travel from the server to the customer device in a transfer plan.
There is a residency sample called Main whose title is "Potion" and whose stock count is 4.
The transfer plan for Main from the server to the customer device is permitted.
''')
        adapter = program.compiler.residency_adapters[
            ("residency sample", "server", "customer device")
        ]
        sent = adapter.encode({"title": "Potion", "stock count": 4})
        received = adapter.decode(sent)
        self.assertEqual(received, {"title": "Potion", "stock count": 4})
        with self.assertRaisesRegex(ValueError, "public.*schema"):
            adapter.encode({"title": "Potion", "stock count": 4, "debug": "internal"})
        with self.assertRaisesRegex(ValueError, "public.*schema"):
            adapter.decode({"title": "Potion", "stock count": "4"})
        with self.assertRaisesRegex(ValueError, "public.*schema"):
            adapter.decode({"title": "Potion", "stock count": 4, "access token": "hidden"})
        with self.assertRaises(TypeError):
            adapter.schema["properties"]["title"]["type"] = "number"
        with self.assertRaisesRegex(ValueError, "public.*schema"):
            adapter.encode({"title": "Potion", "stock count": nan})
        deep = {"title": "Potion", "stock count": 4}
        current = deep
        for _ in range(66):
            current["extra"] = {}
            current = current["extra"]
        with self.assertRaisesRegex(ValueError, "nesting depth"):
            adapter.decode(deep)
        with self.assertRaisesRegex(ValueError, "cell count"):
            adapter.encode({"title": [None] * 10001, "stock count": 4})

    def test_unknown_or_unsupported_schema_constraints_fail_closed(self):
        for schema in ({}, {"type": "string", "patternDescription": "letters only"},
                       {"type": "object"}):
            with self.subTest(schema=schema), self.assertRaises(ValueError):
                _check_schema_supported(schema)

    def test_private_field_is_rejected_before_adapter_creation(self):
        source = '''A residency sample has a title (text) and a private access token (text).
A residency sample lives on the server for a transfer plan.
A residency sample may travel from the server to the customer device in a transfer plan.
There is a residency sample called Main whose title is "Potion" and whose access token is "hidden".
The transfer plan for Main from the server to the customer device is permitted.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("cannot export protected data", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
