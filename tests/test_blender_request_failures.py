"""Whoever sends a request is told whether it was carried out, so private data may not decide that."""

import unittest

from englishscript import EnglishError, compile_source

HEAD = ('A clerk has a desk (number).\nA safe has a private pin (number) and a count (number).\n'
        'A safe lives on the server.\nThere is a safe called Box whose pin is 4821 and whose count is 0.\n')


def requests(body, helpers=""):
    return HEAD + helpers + f'''To go:
  On the customer device:
    Try:
      On the server:
        {body}
      Say "ok".
    If that fails:
      Say "no".

Go.
'''


CHECK = "To check:\n  Let y be 10 divided by (Box's pin minus 4821).\n\n"
PEEK = "To peek:\n  On the server:\n    Let y be 10 divided by (Box's pin minus 4821).\n\n"


class RequestFailures(unittest.TestCase):
    def refused(self, source):
        with self.assertRaises(EnglishError) as raised:
            compile_source(source)
        self.assertIn("is told whether it does, which would reveal it.", raised.exception.message)

    def test_a_division_by_private_data_is_refused_in_a_request(self):
        self.refused(requests("Let y be 10 divided by (Box's pin minus 4821)."))
        self.refused(requests("Let y be the square root of (0 minus Box's pin)."))

    def test_also_through_a_verb_on_either_side(self):
        self.refused(requests("Check.", CHECK))
        self.refused(HEAD + PEEK + 'To go:\n  On the customer device:\n    Try:\n      Peek.\n'
                     '    If that fails:\n      Say "no".\n\nGo.\n')

    def test_a_request_that_private_data_cant_stop_is_sent(self):
        for body in ("Add 1 to Box's count.", "Let y be 10 divided by (Box's count plus 1).",
                     "Set Box's pin to Box's pin plus 1."):
            said = []
            compile_source(requests(body)).run(out=said.append)
            self.assertEqual(said, ["ok"])

    def test_the_same_step_where_it_already_runs_is_no_request(self):
        said = []
        compile_source(HEAD + "Try:\n  Let y be 10 divided by (Box's pin minus 4821).\n"
                       'If that fails:\n  Say "no".\n').run(out=said.append)
        self.assertEqual(said, ["no"])


if __name__ == "__main__":
    unittest.main()
