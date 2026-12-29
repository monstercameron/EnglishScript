"""What a page build looks for in a program: it looks at each part once, and knows a model call from a name."""

import unittest
from itertools import islice

from englishscript import web_targets
from englishscript.compiler import compile_source


def nested(depth):
    if not depth:
        return ["Say 1."]
    inner = ["  " + line for line in nested(depth - 1)]
    return ["If Pine's status is sent:", *inner] * 3


SHARED = """An order has a stage (order status).
An order status is one of draft or sent.
An order status begins as draft.
An order status may move from draft to sent.
There is an order called Pine whose stage is draft.
To advance:
  If Pine's stage is draft:
    Set Pine's stage to sent.
""" + "To look:\n" + "".join(f"  {line}\n" for line in nested(5)).replace("status is sent", "stage is sent") + "Advance.\n"


class PageScan(unittest.TestCase):
    def test_each_part_is_looked_at_once(self):
        program = compile_source(SHARED)
        parts = list(islice(web_targets._all_program_syms(program), 200_000))
        self.assertLess(len(parts), 200_000)
        self.assertEqual(len(parts), len({id(part) for part in parts}))
        self.assertTrue(any(type(part).__name__ == "LifecycleSpec" for part in parts))
        self.assertIsNone(web_targets._line_around(program, object()))

    def test_a_name_is_not_a_model_call(self):
        for text in ('  Judge is "#8f5200".', '  Judge pale is "#fbe9c8".', '  Rank is "first"'):
            with self.subTest(text):
                self.assertIsNone(web_targets._AI_LINE_RE.match(text))
        for text in ('Judge whether it is "good".', 'Judge "is it kind" and let kind be the verdict.',
                     'Judge the tone is "kind".', 'Ask the model "x is" and let r be the reply.',
                     'Compare the first with the second.', 'Judge tone is "kind" and let x be the verdict.'):
            with self.subTest(text):
                self.assertIsNotNone(web_targets._AI_LINE_RE.match(text))


if __name__ == "__main__":
    unittest.main()
