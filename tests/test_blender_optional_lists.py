import unittest

from englishscript import EnglishError, compile_source


DOOR = """A door has a needs (number) and a log ({}, if any).
There is a door called Vault whose needs is 1.
Let pair be a list of "a" and "b".
"""
LIST, SET, MAP = "list of text", "set of text", "map from text to number"
CHANGES = (
    (LIST, 'Add "c" to Vault\'s log.'),
    (LIST, "Add each of pair to Vault's log."),
    (LIST, 'Add "c" to the back of Vault\'s log.'),
    (LIST, 'Remove "a" from Vault\'s log.'),
    (LIST, "Remove item 1 from Vault's log."),
    (LIST, "Remove the first item from Vault's log."),
    (LIST, 'Set item 1 of Vault\'s log to "c".'),
    (SET, 'Add "c" to Vault\'s log.'),
    (SET, 'Remove "a" from Vault\'s log.'),
    (MAP, 'Set the entry for "a" in Vault\'s log to 1.'),
    (MAP, 'Remove the entry for "a" from Vault\'s log.'),
)


class OptionalCollectionTests(unittest.TestCase):
    def said(self, source):
        output = []
        compile_source(source).run(output.append)
        return output

    def test_a_change_to_one_that_may_be_nothing_is_refused(self):
        for held, change in CHANGES:
            with self.subTest(held=held, change=change):
                with self.assertRaises(EnglishError) as caught:
                    compile_source(DOOR.format(held) + change + "\n")
                self.assertEqual(caught.exception.message, "Vault's log may be nothing.")

    def test_after_a_check_it_can_be_changed_again_and_again(self):
        for held, change in CHANGES:
            with self.subTest(held=held, change=change):
                self.assertEqual(self.said(
                    DOOR.format(held) + f"If Vault has a log:\n  {change}\n  {change}\nSay \"done\".\n"), ["done"])

    def test_after_it_is_set_it_can_be_changed(self):
        source = DOOR.format(LIST) + "Set Vault's log to pair.\n{}\nSay the number of items in Vault's log.\n"
        self.assertEqual(self.said(source.format('Add "c" to Vault\'s log.\nAdd "d" to Vault\'s log.')), ["4"])
        self.assertEqual(self.said(source.format("Add each of pair to Vault's log.")), ["4"])
        self.assertEqual(self.said(source.format('Remove "a" from Vault\'s log.')), ["1"])


if __name__ == "__main__":
    unittest.main()
