"""A subkind's rules hold when a thing is changed as one of its parent kind, and are proved only when that is certain."""
import unittest

from englishscript import EnglishError, run_source
from englishscript.compiler import prove_source
from englishscript.libraries import sandbox

KINDS = """A creature has a health (number), a goal (number), and a badge (text).
A knight is a kind of creature.
A squire is a kind of creature.
"""
RULE = "A knight's health is never less than 5."
ADA = 'There is a knight called Ada whose health is 6, whose goal is 6, and whose badge is "a".\n'
HURT = """To hurt a creature:
  Subtract 3 from the creature's health.
"""


def printed(source):
    out = []
    run_source(source, out=out.append)
    return "".join(out).split()


class SubkindRuleTests(unittest.TestCase):
    def refused(self, source, words):
        with self.assertRaises(EnglishError) as caught:
            printed(source)
        self.assertEqual("rule_broken", caught.exception.key)
        self.assertIn(words, caught.exception.message)

    def test_a_verb_for_the_parent_kind_keeps_the_rule(self):
        self.refused(f"{KINDS}{RULE}\n{ADA}{HURT}Hurt Ada.\n", RULE)

    def test_a_loop_over_the_parent_kind_keeps_the_rule(self):
        self.refused(f"{KINDS}{RULE}\n{ADA}For each creature:\n  Subtract 3 from the creature's health.\n", RULE)

    def test_a_kept_property_of_the_parent_kind_keeps_the_rule(self):
        self.refused(f"{KINDS}{RULE}\n{ADA}Keep each creature's health as the creature's goal.\nSet Ada's goal to 2.\n", RULE)

    def test_a_rule_about_the_past_is_kept(self):
        self.refused(f"{KINDS}A knight's health may never decrease.\n{ADA}{HURT}Hurt Ada.\n", "may never decrease")

    def test_a_sibling_is_free_of_the_rule(self):
        source = f'{KINDS}{RULE}\nThere is a squire called Bob whose health is 6, whose goal is 6, and whose badge is "b".\n{HURT}Hurt Bob.\nSay Bob\'s health.\n'
        self.assertEqual(["3"], printed(source))


class SubkindProofTests(unittest.TestCase):
    def test_an_unguarded_verb_is_not_called_proved(self):
        for rule in (RULE, "A knight's health may never decrease."):
            with self.subTest(rule=rule):
                results, proved, _ = prove_source(f"{KINDS}{rule}\n{HURT}")
                self.assertEqual([], proved)
                self.assertIn("when the creature is a knight", results[0].message)

    def test_a_guarded_verb_is_proved(self):
        source = f"{KINDS}{RULE}\nTo heal a creature:\n  If the creature's health is at least 5:\n    Add 1 to the creature's health.\n"
        self.assertEqual([RULE], prove_source(source)[1])

    def test_a_shared_value_is_not_called_proved(self):
        for kind in ("creature", "knight"):
            with self.subTest(kind=kind):
                source = f'{KINDS}No two knights may have the same badge.\nTo label a {kind}:\n  Set the {kind}\'s badge to "a".\n'
                _, proved, compiler = prove_source(source)
                self.assertEqual([], proved)
                self.assertEqual(["No two knights may have the same badge"], compiler.unsettled_rules)
                self.assertIn("Can't tell for every change", sandbox.value_proof_report(None, source))

    def test_values_that_differ_are_proved(self):
        source = f'{KINDS}No two knights may have the same badge.\n{ADA}Set Ada\'s badge to "c".\n'
        self.assertEqual(["No two knights may have the same badge"], prove_source(source)[1])


if __name__ == "__main__":
    unittest.main()
