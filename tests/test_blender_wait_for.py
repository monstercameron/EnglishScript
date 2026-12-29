"""One form for a wait of some length: "Wait for <time>."."""

import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError
from tests.test_blender_review_time import WORLD, Told


class WaitFor(Told):
    def test_lengths_and_values(self):
        self.check({
            "written out": ('Meanwhile:\n  Wait for 2 seconds.\n  Say "b".\nWait for 1 second.\nSay "a".\n', "a / b"),
            "a property": ("Meanwhile:\n  Wait for Nib's nap.\n  Say \"b\".\nSay \"a\".\n", "a / b"),
            "worked out": ('Wait for (1 + 1) * 1 second rounded to the nearest 1 second.\nSay "a".\n', "a"),
            "after a comma": ('If 1 is 1, wait for 1 second.\nSay "a".\n', "a"),
            "below zero": ("Wait for -1 seconds.\n", "ended: I can't wait for -1 seconds."),
        })

    def test_the_old_form_is_refused_and_can_be_changed_for_you(self):
        for old, new in (("Wait 2 seconds.", "Wait for 2 seconds."), ("Wait Nib's nap.", "Wait for Nib's nap."),
                         ("If 1 is 1, wait 2 seconds.", "If 1 is 1, wait for 2 seconds.")):
            with self.subTest(old), self.assertRaises(EnglishError) as caught:
                compile_source(WORLD + old + "\n")
            error = caught.exception
            self.assertEqual((error.message, error.fix["text"]), ('A wait says "for" before the time.', new))
            compile_source(WORLD + new + "\n")

    def test_what_is_no_length_of_time(self):
        for source, message, hint in (
                ("Wait for 3.", "doesn't say 3 of what", '"Wait for 3 seconds."'),
                ("Wait 1.", "doesn't say 1 of what", '"Wait for 1 second."'),
                ("Wait for Nib's loot.", "Nib's loot is a plain number", "Nib's loot * 1 second"),
                ("Wait for Nib.", "Nib is a goblin, not a length of time", '"Wait until Smaug is awake."'),
                ("Wait Smaug.", "Smaug is a dragon, not a length of time", '"Wait until Smaug is a'),
                ("Wait for Smaug to wake up.", "isn't a sentence", '"Wait until Smaug is awake."'),
                ("Wait for the lullaby to finish.", "isn't a sentence", 'Wait for "the lullaby" to finish.'),
                ("Wait.", "how long to wait, or for what", '"Wait until Smaug is awake."'),
                ("Wait for up to 5 seconds.", "has no limit of its own", "Try within 5 seconds:")):
            with self.subTest(source), self.assertRaises(EnglishError) as caught:
                compile_source(WORLD + source + "\n")
            self.assertIn(message, caught.exception.message)
            self.assertIn(hint, caught.exception.hint)


if __name__ == "__main__":
    unittest.main()
