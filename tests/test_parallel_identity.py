import unittest

from englishscript import compile_source, prove_source


def run_output(source, **kwargs):
    output = []
    compile_source(source).run(out=output.append, testing=True, simulated=True, **kwargs)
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
            "  Wait for 1 millisecond.\n"
            "  Set the box's count to planned.\n"
            'Say "{B\'s count}".\n'
        )
        self.assertEqual(run_output(source), ["22"])

    def test_duplicate_thing_heavy_loop_stays_in_order(self):
        source = (
            "A box has a count (number).\n"
            "There is a box called B whose count is 0.\n"
            "Let selection be a list of B, B, B, B, B, B, B and B.\n"
            "For each box at pos in selection at the same time:\n"
            "  Let step be 0.\n"
            "  Repeat 200 times:\n"
            "    Set step to step + 1.\n"
            "  Set the box's count to the box's count * 2 + pos.\n"
            'Say "{B\'s count}".\n'
        )
        expected = 0
        for pos in range(1, 9):
            expected = expected * 2 + pos
        self.assertEqual(run_output(source), [str(expected)])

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


class TogetherLoopProofTests(unittest.TestCase):
    HEAD = (
        "A box has a count (number) and a cap (number).\n"
        "A box's cap is provably never less than 0.\n"
        "There is a box called B whose count is 1 and whose cap is 5.\n"
        "To fill a box:\n"
        "  If the box's count is more than 0:\n"
        "    Set the box's cap to the box's count.\n"
    )

    def prove(self, body, claim="In every case, 1 is 1.\n"):
        results, proved, _ = prove_source(self.HEAD + body + claim)
        return [result.status for result in results if result.rule_text is None], proved

    def test_rules_stay_proved_through_a_loop_at_the_same_time(self):
        statuses, proved = self.prove("For each box at the same time:\n  Fill the box.\n")
        self.assertEqual((statuses, len(proved)), (["holds"], 1))

    def test_a_rule_broken_inside_the_loop_is_not_proved(self):
        _, proved = self.prove("For each box at the same time:\n  Set the box's cap to the box's count.\n")
        self.assertEqual(len(proved), 0)

    def test_a_changed_value_is_not_remembered(self):
        for body in ("  Set the box's count to 7.\n", "  Wait for 1 second.\n  Set the box's count to 7.\n"):
            statuses, _ = self.prove("For each box at the same time:\n" + body, "In every case, B's count is 1.\n")
            self.assertNotIn("holds", statuses)


if __name__ == "__main__":
    unittest.main()
