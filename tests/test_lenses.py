import unittest

from englishscript import EnglishError, compile_source, prove_source


BASE = ("A reading has a celsius (number) and a fahrenheit (number).\n"
        "There is a reading called Meter whose celsius is 0 and whose fahrenheit is 0.\n")
LENS = "Keep Meter's fahrenheit as Meter's celsius * 1.8 + 32, flowing in both directions.\n"


def run(source):
    output = []
    compile_source(source).run(output.append)
    return output


class TwoWayKeepTests(unittest.TestCase):
    def test_both_directions_and_no_stale_state(self):
        source = BASE + LENS + ("Set Meter's fahrenheit to 86.\nSay Meter's celsius.\nSay Meter's fahrenheit.\n"
                                "Set Meter's celsius to 20.\nSay Meter's fahrenheit.\n"
                                "Set Meter's fahrenheit to 68.\nSay Meter's celsius.\n"
                                "Set Meter's fahrenheit to 32.\nSay Meter's celsius.\n")
        self.assertEqual(run(source), ['30', '86', '68', '20', '0'])

    def test_before_activation_is_an_ordinary_write(self):
        source = BASE + "Set Meter's fahrenheit to 86.\nSay Meter's celsius.\n" + LENS + "Say Meter's fahrenheit.\n"
        self.assertEqual(run(source), ['0', '32'])

    def test_rejects_bad_formula(self):
        for expression in ("Meter's celsius * Meter's celsius", "Meter's celsius - Meter's celsius", '32',
                           "Meter's celsius + Meter's fahrenheit", "Meter's celsius / 0"):
            with self.subTest(expression=expression), self.assertRaises(EnglishError):
                compile_source(BASE + f"Keep Meter's fahrenheit as {expression}, flowing in both directions.\n")

    def test_existing_keep_still_disallows_assignment(self):
        with self.assertRaises(EnglishError):
            compile_source(BASE + "Keep Meter's fahrenheit as Meter's celsius + 32.\nSet Meter's fahrenheit to 86.\n")

    def test_rule_checks_and_rollback(self):
        source = ("A reading has a celsius (number) and a fahrenheit (number).\n"
                  "A reading's celsius is never more than 10.\n"
                  "There is a reading called Meter whose celsius is 0 and whose fahrenheit is 0.\n"
                  + LENS + "Try:\n  Set Meter's fahrenheit to 86.\nIf that fails:\n  Say Meter's celsius.\n  Say Meter's fahrenheit.\n")
        self.assertEqual(run(source), ['0', '32'])

    def test_reaction_sees_both_fields_already_updated(self):
        source = ("A reading has a celsius (number) and a fahrenheit (number).\n"
                  "A reading is warm when its celsius is more than 10.\n"
                  "There is a reading called Meter whose celsius is 0 and whose fahrenheit is 0.\n"
                  + LENS + "Whenever a reading becomes warm:\n  Say the reading's fahrenheit.\n"
                  "Set Meter's celsius to 20.\n")
        self.assertEqual(run(source), ['68'])

    def test_target_rule_failure_rolls_back_source(self):
        source = ("A reading has a celsius (number) and a fahrenheit (number).\n"
                  "A reading's fahrenheit is never more than 40.\n"
                  "There is a reading called Meter whose celsius is 0 and whose fahrenheit is 0.\n"
                  + LENS + "Try:\n  Set Meter's celsius to 20.\nIf that fails:\n"
                  "  Say Meter's celsius.\n  Say Meter's fahrenheit.\n")
        self.assertEqual(run(source), ['0', '32'])

    def test_a_verb_written_before_keep_is_refused_and_one_after_works(self):
        procedure = "To adjust:\n  Set Meter's fahrenheit to 86.\n"
        source_write = procedure.replace("fahrenheit to 86", "celsius to 30")
        for source in (BASE + procedure + LENS, BASE + source_write + LENS):
            with self.subTest(source=source), self.assertRaises(EnglishError):
                compile_source(source)
        for verb in (procedure, source_write):
            with self.subTest(verb=verb):
                shown = "Adjust.\nSay Meter's celsius.\nSay Meter's fahrenheit.\n"
                self.assertEqual(run(BASE + LENS + verb + shown), ['30', '86'])

    def test_independent_constant_proof_still_holds(self):
        results = prove_source(BASE + LENS + 'In every case, 1 is 1.\n')[0]
        self.assertEqual([result.status for result in results], ['holds', 'holds'])

    def test_a_dependent_write_updates_both_fields(self):
        dependent = "Set Meter's fahrenheit to Meter's celsius + 86.\nSay Meter's celsius.\n"
        self.assertEqual(run(BASE + LENS + dependent), ['30'])

    def test_a_public_field_cannot_follow_a_private_one(self):
        private = BASE.replace('a celsius (number)', 'a private celsius (number)')
        with self.assertRaises(EnglishError):
            compile_source(private + LENS)

    def test_unrelated_kind_and_identity_are_not_blocked(self):
        other = ("A room has a fahrenheit (number).\n"
                 "There is a room called Hall whose fahrenheit is 0.\n"
                 "To heat:\n  Set Hall's fahrenheit to 70.\n")
        for source in (BASE + other + LENS, BASE + LENS + other):
            with self.subTest(source=source):
                compile_source(source)
        sibling = ("There is a reading called Spare whose celsius is 0 and whose fahrenheit is 0.\n"
                   "To heat:\n  Set Spare's fahrenheit to 70.\n")
        compile_source(BASE + sibling + LENS)
        compile_source(BASE + LENS + sibling)

    def test_independent_failed_proof_keeps_counterexample(self):
        value = ('To work out the reciprocal (number) of a value (number):\n'
                 '  This value never fails.\n  The answer is 1 / the value.\n')
        results = prove_source(BASE + LENS + value)[0]
        self.assertEqual(results[0].status, 'fails')
        self.assertTrue(results[0].counterexample)

    def test_independent_local_calculation_proof_still_holds(self):
        value = ('To work out the increment (number) of a value (number):\n'
                 '  This value never fails.\n  The answer is the value + 1.\n')
        results = prove_source(BASE + LENS + value)[0]
        self.assertEqual([result.status for result in results], ['holds', 'holds'])

    def test_proofs_follow_both_directions(self):
        change = BASE + LENS + "Set Meter's fahrenheit to 86.\nIn every case, Meter's celsius is "
        for value, status in (('30', 'holds'), ('0', 'fails')):
            with self.subTest(value=value):
                results = prove_source(change + value + ".\n")[0]
                self.assertEqual([result.status for result in results if result.line.text.startswith('In every')],
                                 [status])


if __name__ == '__main__':
    unittest.main()
