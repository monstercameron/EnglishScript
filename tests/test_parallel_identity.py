import unittest

from englishscript import compile_source


def run_output(source):
    output = []
    compile_source(source).run(out=output.append, testing=True, simulated=True)
    return output


class ParallelIdentityTests(unittest.TestCase):
    def test_duplicate_thing_writes_with_a_wait_run_as_ordered_rounds(self):
        source = (
            "A box has a count (number).\n"
            "There is a box called B whose count is 0.\n"
            "Let selection be a list of B and B.\n"
            "For each box in selection at the same time:\n"
            "  Add 1 to the box's count.\n"
            "  Let planned be the box's count + 10.\n"
            "  Wait 1 millisecond.\n"
            "  Set the box's count to planned.\n"
            'Say "{B\'s count}".\n'
        )
        self.assertEqual(run_output(source), ["22"])

    def test_duplicate_references_remain_valid_in_a_serial_loop(self):
        source = (
            "A box has a count (number).\n"
            "There is a box called B whose count is 0.\n"
            "Let selection be a list of B and B.\n"
            "For each box in selection:\n"
            "  Add 1 to the box's count.\n"
            'Say "{B\'s count}".\n'
        )
        self.assertEqual(run_output(source), ["2"])


if __name__ == "__main__":
    unittest.main()
