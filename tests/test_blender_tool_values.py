import json
import unittest

from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError

PRE = (
    "A metre is a unit of length.\n"
    "A speed is a length per time.\n"
    "A coin is a record with a value (money), a span (length).\n"
    "A way is one of:\n  walked with a fare (money), a span (length).\n  flown.\n"
    "A dog has an age (number).\n"
    "There is a dog called Rex whose age is 1.\n"
)

COIN = {"value": "$8", "span": "2 metres"}
ONE = "Let c be a coin whose value is $8 and whose span is 2 metres.\n  "

RESULTS = {
    "map": ("map from text to money",
            'Let h be an empty map from text to money.\n  Set the entry for "a" in h to $8.\n  The answer is h.',
            {"a": "$8"}),
    "map keyed by money": ("map from money to number",
                           "Let h be an empty map from money to number.\n  Set the entry for $8 in h to 1.\n"
                           "  The answer is h.", {"$8": "1"}),
    "map of records": ("map from text to coin",
                       ONE + 'Let h be an empty map from text to coin.\n  Set the entry for "a" in h to c.\n'
                       "  The answer is h.", {"a": COIN}),
    "set": ("set of money", "Let h be an empty set of money.\n  Add $8 to h.\n  The answer is h.", ["$8"]),
    "record": ("coin", ONE + "The answer is c.", COIN),
    "list of records": ("list of coins", ONE + "The answer is a list of c.", [COIN]),
    "choice with values": ("way", "The answer is walked whose fare is $8 and whose span is 2 metres.",
                           {"variant": "walked", "fare": "$8", "span": "2 metres"}),
    "choice": ("way", "The answer is flown.", "flown"),
    "measure": ("length", "The answer is 2 metres.", "2 metres"),
    "one of a measure": ("length", "The answer is 1 metre.", "1 metre"),
    "compound measure": ("speed", "The answer is 6 metres / 2 seconds.", "3 metres per second"),
    "list of measures": ("list of lengths", "The answer is a list of 1 metre and 2 metres.", ["1 metre", "2 metres"]),
    "thing": ("dog", "The answer is Rex.", "Rex"),
}


def told(source, args):
    seen = []

    def model(question, state, shape, complaint):
        seen.append(shape)
        if len(seen) == 1:
            return {"tool_call": {"name": "work out the prize", "args": args}}
        return "done"

    compile_source(source).run(out=lambda line: None, model=model)
    return seen[-1]["tool_history"][0]


class ToolValueTests(unittest.TestCase):
    def test_a_tool_answers_with_json(self):
        for name, (type_, body, expected) in RESULTS.items():
            with self.subTest(name):
                source = (PRE + f"To work out the prize ({type_}) for a count (number):\n  {body}\n"
                          'Ask the model "Quote" and let quote (text) be the reply,\n  allowing up to 1 call to:\n'
                          "  Work out the prize for a count.\nSay quote.\n")
                record = told(source, {"count": 1})
                self.assertIsNone(record["error"])
                self.assertEqual(json.loads(json.dumps(record["result"])), expected)

    def test_what_a_tool_was_given_is_kept_as_json(self):
        cases = {
            "map": ("price", "map from text to money", {"a": "$8"}),
            "set": ("price", "set of money", ["$8"]),
            "list": ("price", "list of money", ["$8"]),
        }
        for name, (role, type_, given) in cases.items():
            with self.subTest(name):
                source = (PRE + f"To work out the prize (number) for a {role} ({type_}):\n  The answer is 1.\n"
                          'Ask the model "Quote" and let quote (text) be the reply,\n  allowing up to 1 call to:\n'
                          f"  Work out the prize for a {role}.\nSay quote.\n")
                record = told(source, {role: given})
                self.assertIsNone(record["error"])
                self.assertEqual(record["args"], {role: given})

    def test_a_measure_cannot_be_passed_to_a_tool(self):
        source = (PRE + "To work out the prize (number) for a price (length):\n  The answer is 1.\n"
                  'Ask the model "Quote" and let quote (text) be the reply,\n  allowing up to 1 call to:\n'
                  "  Work out the prize for a price.\n")
        with self.assertRaisesRegex(EnglishError, "takes a length, which a model cannot pass"):
            compile_source(source)


if __name__ == "__main__":
    unittest.main()
