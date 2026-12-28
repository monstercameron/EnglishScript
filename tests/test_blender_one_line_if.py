import unittest

from englishscript.compiler import compile_source

PRE = 'Let the count be 0.\nTo bump:\n  Add 1 to the count.\n'
LOOPS = {
    "a Try under an If": "Repeat 3 times:\n  If the count is 0:\n    Try:\n{row}\n"
                         "    If that fails because of a failure:\n      Skip this round.\nSay the count.\n",
    "a Skip after it": "Repeat 3 times:\n  If the count is 5:\n    Skip this round.\n  If the count is 0:\n"
                       "    Try:\n{row}\n    If that fails because of a failure:\n      Skip this round.\n"
                       "Say the count.\n",
}
ROWS = {
    "one line": "      If the count is 0, bump.",
    "block": "      If the count is 0:\n        Bump.",
}


def said(source):
    out = []
    compile_source(source).run(out=out.append)
    return out


class OneLineIfTests(unittest.TestCase):
    def test_a_one_line_if_runs_in_a_loop_as_the_block_does(self):
        for loop, written in LOOPS.items():
            for form, row in ROWS.items():
                with self.subTest(loop=loop, form=form):
                    self.assertEqual(said(PRE + written.replace("{row}", row)), ["1"])


if __name__ == "__main__":
    unittest.main()
