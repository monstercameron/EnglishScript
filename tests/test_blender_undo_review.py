"""Items 129-142 of the language review: what "Undo" already does, told with the goblins and the dragon."""
import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError

CAST = """A dragon has a hoard (number) and a roof (number).
A dragon's hoard is never more than the dragon's roof.
A goblin has a loot (number).
There is a dragon called Smaug whose hoard is 20 and whose roof is 30.
There is a goblin called Nib whose loot is 0.
There is a goblin called Pock whose loot is 0.
To pinch some coins (number) for a goblin:
  Subtract the coins from Smaug's hoard.
  Add the coins to the goblin's loot.
To show the lair:
  Say "Smaug {Smaug's hoard}, Nib {Nib's loot}, Pock {Pock's loot}, {the number of goblins} goblins".
"""


def told(source):
    said = []
    compile_source(CAST + source).run(out=lambda text: said.append(str(text)), simulated=True)
    return said


class Undone(unittest.TestCase):
    def test_134_a_goblin_recruited_in_a_step_leaves_with_it(self):
        said = told('Do as a step called "recruit":\n  There is a new goblin whose loot is 0.\n'
                    'Show the lair.\nUndo "recruit".\nShow the lair.\n')
        self.assertEqual(said, ["Smaug 20, Nib 0, Pock 0, 3 goblins", "Smaug 20, Nib 0, Pock 0, 2 goblins"])

    def test_134_a_goblin_exiled_in_a_step_comes_back(self):
        said = told('Do as a step called "exile":\n  Remove Pock.\nSay the number of goblins.\n'
                    'Undo "exile".\nShow the lair.\n')
        self.assertEqual(said, ["1", "Smaug 20, Nib 0, Pock 0, 2 goblins"])

    def test_138_a_step_in_a_loop_can_not_take_the_same_name_twice(self):
        with self.assertRaises(EnglishError) as raised:
            told('Repeat 2 times:\n  Do as a step called "grab":\n    Pinch 1 for Nib.\n')
        self.assertIn('A step called "grab" has already been recorded.', raised.exception.message)

    def test_139_a_step_done_inside_a_verb_is_undone_outside_it(self):
        said = told('To raid for a goblin:\n  Do as a step called "raid":\n    Pinch 3 for the goblin.\n'
                    'Raid for Nib.\nShow the lair.\nUndo "raid".\nShow the lair.\n')
        self.assertEqual(said, ["Smaug 17, Nib 3, Pock 0, 2 goblins", "Smaug 20, Nib 0, Pock 0, 2 goblins"])

    def test_141_an_undo_that_would_break_a_rule_changes_nothing(self):
        said = told('Do as a step called "spend":\n  Set Smaug\'s hoard to 5.\nSet Smaug\'s roof to 10.\n'
                    'Try:\n  Undo "spend".\nIf that fails:\n  Say the problem.\nShow the lair.\n')
        self.assertEqual(said, ['That would break a rule: "A dragon\'s hoard is never more than the dragon\'s roof."',
                                "Smaug 5, Nib 0, Pock 0, 2 goblins"])

    def test_142_an_undo_can_be_tried_in_a_thought_first(self):
        said = told('Do as a step called "grab":\n  Pinch 9 for Nib.\n'
                    'Suppose:\n  Undo "grab".\n  Show the lair.\nShow the lair.\n'
                    'Undo "grab".\nShow the lair.\n')
        self.assertEqual(said, ["Smaug 20, Nib 0, Pock 0, 2 goblins", "Smaug 11, Nib 9, Pock 0, 2 goblins",
                                "Smaug 20, Nib 0, Pock 0, 2 goblins"])

    def test_142_a_thought_may_not_run_a_compensation_that_goes_outside(self):
        brag = ('To brag for a goblin:\n  Add 1 to the goblin\'s loot.\n'
                'To compensate for bragging for a goblin:\n  Write "taken back" to the file "boast.txt".\n'
                'Do as a step called "boast":\n  Brag for Nib.\n')
        undo = 'Undo "boast".\n'
        thoughts = {
            "Suppose:": "Suppose:\n  " + undo,
            "Suppose: through a verb": "To take back:\n  " + undo + "Suppose:\n  Take back.\n",
            "Imagine": "Imagine better (number):\n  " + undo + "  The answer is 1.\n",
            "Look ahead:": ('Look 1 steps ahead, giving the first action (text, if any) and the outcome (number, if any):\n'
                            '  Each step:\n    Add 1 to Nib\'s loot.\n  Stay safe when Nib\'s loot is at least 0.\n'
                            '  Option "regret":\n    ' + undo + "  Score by Nib's loot.\n  Search at most 10 states.\n"),
        }
        for name, thought in thoughts.items():
            with self.subTest(thought=name):
                with self.assertRaises(EnglishError) as raised:
                    compile_source(CAST + brag + thought)
                self.assertIn('Write "taken back" to the file "boast.txt".', raised.exception.message)

    def test_142_a_thought_may_not_make_an_obligation_in_either_form(self):
        owed = "Nib owes Pock a delivery within 9 seconds.\n"
        for name, thought in (("bare", "Suppose:\n  " + owed), ("recorded", "Suppose:\n  Record that " + owed),
                              ("through a verb", "To promise:\n  " + owed + "Suppose:\n  Promise.\n")):
            with self.subTest(form=name):
                with self.assertRaisesRegex(EnglishError, "create obligations"):
                    compile_source(CAST + thought)

    def test_138_the_long_form_shows_the_short_one(self):
        for written, shown in (('Undo the step called "theft".\n', 'Undo "theft".'),
                               ('Let label be "theft".\nUndo the step called label.\n', "Undo label.")):
            with self.subTest(written=written):
                with self.assertRaises(EnglishError) as raised:
                    compile_source(CAST + 'Do as a step called "theft":\n  Pinch 10 for Nib.\n' + written)
                self.assertIn(f'is now written shorter: {shown}', raised.exception.message)
                self.assertEqual(raised.exception.fix["text"], shown)

    def test_138_a_step_that_was_never_named_keeps_the_words_written(self):
        with self.assertRaises(EnglishError) as raised:
            compile_source(CAST + "Undo the Last theft.\n")
        self.assertIn('Then write: Undo "the Last theft".', raised.exception.hint)

    def test_129_the_refusal_names_what_changed_both_values_and_the_line(self):
        said = told('Do as a step called "theft":\n  Pinch 10 for Nib.\nSubtract 5 from Nib\'s loot.\n'
                    'Try:\n  Undo "theft".\nIf that fails:\n  Say the problem.\nShow the lair.\n')
        self.assertIn("because Nib's loot was 10 when the step ended and is 5 now (line 14).", said[0])
        self.assertEqual(said[1], "Smaug 10, Nib 5, Pock 0, 2 goblins")

    def test_134_a_goblin_changed_since_the_step_made_it_stays(self):
        said = told('Do as a step called "recruit":\n  There is a goblin called Grub whose loot is 0.\n'
                    'Add 2 to Grub\'s loot.\nTry:\n  Undo "recruit".\nIf that fails:\n'
                    '  Say the problem.\nSay "{Grub\'s loot} {the number of goblins}".\n')
        self.assertIn("because Grub, which it made, has changed since: Grub's loot was 0 when the step ended "
                      "and is 2 now (line 14).", said[0])
        self.assertEqual(said[1], "2 3")

    def test_129_a_private_value_is_not_in_the_refusal(self):
        source = ('A safe has a private code (text).\nThere is a safe called Box whose code is "0".\n'
                  'Do as a step called "set":\n  Set Box\'s code to "moth".\nSet Box\'s code to "newt".\n'
                  'Undo "set".\n')
        with self.assertRaises(EnglishError) as raised:
            compile_source(source).run(out=lambda _: None)
        self.assertIn("because Box's code has changed since (line 5).", raised.exception.message)
        self.assertNotIn("moth", raised.exception.message)
        self.assertNotIn("newt", raised.exception.message)


if __name__ == "__main__":
    unittest.main()
