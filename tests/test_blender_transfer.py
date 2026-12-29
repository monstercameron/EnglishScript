"""Transfer <amount> from <property> to <property>.: one change, both sides or neither."""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source, prove_source, run_source
from englishscript.native.c_program import build_c_program
from englishscript.native.ir import UnsupportedSemanticsError
from englishscript.web_targets import build_web_app
from tests.test_blender_kept_on_pages import ENGINE, PAGE, PRESS

HEAD = """EnglishScript 1.41.
A dragon has a hoard (number) and a heat (number).
A dragon's hoard is never less than 0.
A goblin has a loot (number).
There is a dragon called Smaug whose hoard is 20 and whose heat is 1.
There is a goblin called Nib whose loot is 0.
There is a goblin called Pock whose loot is 1.
"""
SHOWN = 'Say "{Smaug\'s hoard} {Nib\'s loot}".\n'
OWN = "To transfer an amount (number) from a giver ({0}) to a taker ({1}):\n  Say \"mine\".\n"


def said(source, head=HEAD):
    out = []
    run_source(head + source, out=out.append)
    return out


def tried(sentence, before=""):
    return said(f"{before}Try:\n  {sentence}\nIf that fails:\n  Say the problem.\n{SHOWN}")


class Transfers(unittest.TestCase):
    def refused(self, source, *parts, head=HEAD):
        with self.assertRaises(EnglishError) as caught:
            compile_source(head + source)
        text = str(caught.exception.message) + " " + str(caught.exception.hint or "")
        for part in parts:
            self.assertIn(part, text)
        return caught.exception

    def test_what_leaves_one_side_arrives_at_the_other(self):
        self.assertEqual(said("Transfer 5 from Smaug's hoard to Nib's loot.\n" + SHOWN), ["15 5"])
        self.assertEqual(said("Transfer Smaug's hoard from Smaug's hoard to Nib's loot.\n" + SHOWN), ["0 20"])
        self.assertEqual(said("Transfer 5 from Smaug's hoard to Smaug's heat.\nSay Smaug's heat.\n"), ["6"])
        self.assertEqual(said("Transfer 0 from Smaug's hoard to Nib's loot.\n" + SHOWN), ["20 0"])

    def test_a_broken_rule_on_either_side_changes_neither(self):
        self.assertEqual(tried("Transfer 50 from Smaug's hoard to Nib's loot."),
                         ['That would break a rule: "A dragon\'s hoard is never less than 0."', "20 0"])
        self.assertEqual(tried("Transfer 5 from Smaug's hoard to Nib's loot.",
                               "A goblin's loot is never more than 3.\n"),
                         ['That would break a rule: "A goblin\'s loot is never more than 3."', "20 0"])
        self.assertEqual(tried("Transfer 5 from Nib's loot to Smaug's hoard.",
                               "A goblin's loot may never decrease.\nSet Nib's loot to 7.\n")[1], "20 7")

    def test_the_problem_says_what_neither_side_became(self):
        with self.assertRaises(EnglishError) as caught:
            said("A goblin's loot is never more than 3.\nTransfer 5 from Smaug's hoard to Nib's loot.\n")
        self.assertEqual(caught.exception.hint,
                         "(Nib's loot is 0 and would become 5. Neither side of the transfer changed.)")

    def test_a_type_that_does_not_fit_changes_neither(self):
        head = ("EnglishScript 1.41.\nA grade is a number between 0 and 10.\nA goblin has a loot (grade) and a nap (grade).\n"
                "There is a goblin called Nib whose loot is 5 and whose nap is 8.\n")
        for amount in (3, 7):
            out = said(f"Try:\n  Transfer {amount} from Nib's loot to Nib's nap.\nIf that fails:\n  Say \"no\".\n"
                       "Say \"{Nib's loot} {Nib's nap}\".\n", head)
            self.assertEqual(out, ["no", "5 8"])

    def test_unique_values_are_looked_at_after_both_changes(self):
        head = ("EnglishScript 1.41.\nA goblin has a loot (number).\nNo two goblins may have the same loot.\n"
                "There is a goblin called Nib whose loot is 10.\nThere is a goblin called Pock whose loot is 5.\n"
                "There is a goblin called Zed whose loot is 7.\n")
        out = said("Transfer 5 from Nib's loot to Pock's loot.\nTry:\n  Transfer 2 from Pock's loot to Nib's loot.\n"
                   "If that fails:\n  Say \"no\".\nSay \"{Nib's loot} {Pock's loot}\".\n"
                   "There is a goblin called Tim whose loot is 8.\nSay Tim's loot.\n", head)
        self.assertEqual(out, ["no", "5 10", "8"])

    def test_an_amount_below_0(self):
        self.refused("Transfer -5 from Smaug's hoard to Nib's loot.\n", "below 0", "swap the two")
        self.assertEqual(tried("Transfer Nib's loot - 4 from Smaug's hoard to Nib's loot."),
                         ["The amount to transfer is below 0.", "20 0"])

    def test_the_same_property_on_both_sides(self):
        self.refused("Transfer 5 from Smaug's hoard to Smaug's hoard.\n", "the same property")
        verb = ("To pay a taker (goblin) from a giver (goblin):\n"
                "  Transfer 1 from the giver's loot to the taker's loot.\n")
        self.assertEqual(said(verb + "Pay Pock from Pock.\nPay Nib from Pock.\nSay \"{Nib's loot} {Pock's loot}\".\n"),
                         ["1 0"])

    def test_what_does_not_go_together(self):
        self.refused("Transfer $5 from Smaug's hoard to Nib's loot.\n", "money")
        self.refused("Let the pot be 0.\nTransfer 5 from Smaug's hoard to the pot.\n", "not a property", "Subtract")
        self.refused("Transfer 5 to Nib's loot from Smaug's hoard.\n", '"from"')
        head = ("EnglishScript 1.41.\nA metre is a unit of length.\nA road has a length (length) and a width (number).\n"
                "There is a road called Elm whose length is 10 metres and whose width is 1.\n")
        self.refused("Transfer 1 metre from Elm's length to Elm's width.\n", "length", head=head)

    def test_money_keeps_its_sum(self):
        head = ("EnglishScript 1.41.\nA knight has a purse (money).\nThere is a knight called Gawain whose purse is $10.\n"
                "There is a knight called Robin whose purse is $1.\n")
        self.assertEqual(said("Transfer $10 / 3 from Gawain's purse to Robin's purse.\n"
                              "Say Gawain's purse + Robin's purse.\n", head), ["$11"])

    def test_who_is_meant_is_settled_before_anything_changes(self):
        head = ("EnglishScript 1.41.\nA goblin has a loot (number) and a friend (goblin, if any).\n"
                "There is a goblin called Nib whose loot is 9.\n"
                "There is a goblin called Pock whose loot is 1 and whose friend is Nib.\n")
        self.assertEqual(said("If Pock has a friend:\n"
                              "  Transfer Pock's friend's loot / 3 from Pock's friend's loot to Pock's loot.\n"
                              "Say \"{Nib's loot} {Pock's loot}\".\n", head), ["6 4"])

    def test_a_reaction_sees_one_change(self):
        self.assertEqual(said("Whenever Smaug's hoard changes:\n  " + SHOWN
                              + "Transfer 5 from Smaug's hoard to Nib's loot.\n"), ["15 5"])

    def test_undone_with_the_block_around_it(self):
        self.assertEqual(said("Try:\n  Transfer 5 from Smaug's hoard to Nib's loot.\n  Fail because \"no\".\n"
                              "If that fails:\n  " + SHOWN), ["20 0"])
        self.assertEqual(said("Suppose:\n  Transfer 5 from Smaug's hoard to Nib's loot.\n  " + SHOWN + SHOWN),
                         ["15 5", "20 0"])

    def test_held_changes_and_strands(self):
        self.assertEqual(said("Meanwhile:\n  Wait for 1 second.\n  Transfer 3 from Smaug's hoard to Pock's loot.\n"
                              "Try:\n  Transfer 5 from Smaug's hoard to Nib's loot.\n  Wait for 2 seconds.\n"
                              "If that fails:\n  Say the problem.\nSay \"{Smaug's hoard} {Nib's loot} {Pock's loot}\".\n"),
                         ["12 5 4"])
        self.assertEqual(said("A goblin's loot is never more than 3.\nMeanwhile:\n  Wait for 1 second.\n"
                              "  Add 3 to Smaug's hoard.\nTry:\n  Try:\n    Transfer 5 from Smaug's hoard to Nib's loot.\n"
                              "  If that fails:\n    Say \"inner\".\n  Wait for 2 seconds.\nIf that fails:\n  Say the problem.\n"
                              + SHOWN), ["inner", "23 0"])
        self.refused("At the same time:\n  Transfer 2 from Smaug's hoard to Nib's loot.\n  Set Nib's loot to 1.\n",
                     "could clash")

    def test_private_on_one_side(self):
        head = ("EnglishScript 1.41.\nA dragon has a private hoard (number) and a show (number) and a tail (number).\n"
                "A dragon's hoard is never less than 0.\n"
                "There is a dragon called Smaug whose hoard is 5 and whose show is 3 and whose tail is 2.\n")
        self.assertEqual(said("Transfer 2 from Smaug's hoard to Smaug's show.\nSay Smaug's show.\n", head), ["5"])
        self.refused("Transfer Smaug's hoard from Smaug's show to Smaug's tail.\n", "private", head=head)
        self.refused("Try:\n  Transfer 6 from Smaug's hoard to Smaug's show.\nIf that fails:\n  Say \"no\".\n",
                     "would reveal private data", head=head)
        with self.assertRaises(EnglishError) as caught:
            said("Transfer 6 from Smaug's hoard to Smaug's show.\n", head)
        self.assertNotIn("hoard is 5", caught.exception.hint)

    def test_only_the_verb_that_may_change_it(self):
        head = ("EnglishScript 1.41.\nA knight has a purse (number) and a pot (number).\n"
                "Only pay may change a knight's purse after creation.\n"
                "There is a knight called Gawain whose purse is 10 and whose pot is 1.\n"
                "To pay a knight:\n  Transfer 1 from the knight's purse to the knight's pot.\nPay Gawain.\n")
        self.assertEqual(said("Say Gawain's purse.\n", head), ["9"])
        self.refused("Transfer 1 from Gawain's pot to Gawain's purse.\n", 'Only "pay"', head=head)

    def test_changes_only_counts_both_sides(self):
        self.refused("To rob a goblin:\n  This verb changes only the goblin's loot.\n"
                     "  Transfer 1 from Smaug's hoard to the goblin's loot.\nRob Nib.\n", "Smaug's hoard")

    def test_two_places(self):
        head = ("EnglishScript 1.41.\nA catalog has a stock (number) and a shelf (number).\nA catalog lives on the server.\n"
                "A till has a drawer (number).\nA till lives on the customer device.\n"
                "There is a catalog called Main whose stock is 5 and whose shelf is 0.\n"
                "There is a till called Front whose drawer is 1.\n")
        self.refused("Transfer 1 from Main's stock to Front's drawer.\n", "two places", "network outage", head=head)
        self.assertEqual(said("Transfer 1 from Main's stock to Main's shelf.\nSay Main's shelf.\n", head), ["1"])

    def test_values_kept_in_both_directions(self):
        head = ("EnglishScript 1.41.\nA room has a warmth (number) and a pot (number).\n"
                "There is a room called Den whose warmth is 5 and whose pot is 4.\nKeep Den's pot as 10 - Den's warmth.\n"
                "When Den's pot is changed:\n  Adjust Den's warmth.\nA bag has a pot (number).\n"
                "There is a bag called Sack whose pot is 4.\n")
        self.refused("Transfer 1 from Sack's pot to Den's warmth.\n", "linked", head=head)

    def test_a_verb_of_the_program_called_transfer(self):
        self.assertEqual(said(OWN.format("dragon", "goblin") + "Transfer 5 from Smaug to Nib.\n"
                              "Transfer 5 from Smaug's hoard to Nib's loot.\n" + SHOWN), ["mine", "15 5"])
        own = OWN.format("number", "number")
        self.assertEqual(said(own + "Transfer 5 from 6 to 7.\n"), ["mine"])
        self.refused(own + "Transfer 5 from Smaug's hoard to Nib's loot.\n", 'your verb "transfer"', "Rename")

    def test_other_words_for_it(self):
        for word in ("Move", "Give", "Shift"):
            problem = self.refused(f"{word} 5 from Smaug's hoard to Nib's loot.\n", '"Transfer"')
            self.assertEqual(problem.fix["text"], "Transfer 5 from Smaug's hoard to Nib's loot.")

    def test_the_sum_stays_the_same(self):
        verb = ("To even an amount (number) from a giver (goblin) to a taker (goblin):\n{0}"
                "  By the end, the giver's loot + the taker's loot is the giver's loot as it was + the taker's loot as it was.\n"
                "  Transfer the amount from the giver's loot to the taker's loot.\n")
        safe = "  This verb works only when the amount is at least 0.\n  This verb never fails.\n"
        for given, wanted in ((safe, ["holds", "holds"]), ("  This verb never fails.\n", ["fails", "holds"])):
            found, _, _ = prove_source(HEAD + verb.format(given))
            self.assertEqual([result.status for result in found], wanted)

    def test_a_native_build_refuses_it(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(UnsupportedSemanticsError) as caught:
                build_c_program(compile_source(HEAD + "Transfer 5 from Smaug's hoard to Nib's loot.\n"), Path(folder) / "program")
        self.assertIn('"Transfer"', str(caught.exception))


@unittest.skipUnless(ENGINE, "no JavaScript engine")
class TransfersOnPages(unittest.TestCase):
    def test_a_page_moves_the_amount(self):
        change = ("Transfer Pine's weight * 2 + Oak's size from Oak's weight to Pine's weight.\n"
                  "  Try:\n    Transfer Oak's weight from Pine's weight to Oak's weight.\n"
                  "  If that fails:\n    Set Oak's word to \"below\".")
        show = 'Set Banner\'s wording to "{Pine\'s weight} {Oak\'s weight} {Oak\'s word}".'
        with tempfile.TemporaryDirectory() as folder:
            page = build_web_app(PAGE % ("", change, show)).files["app.js"].decode()
            script = Path(folder, "page.js")
            script.write_text(re.sub(r"(?m)^export ", "", page) + PRESS)
            ran = subprocess.run([ENGINE, str(script)], capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual((ran.stdout.strip(), ran.stderr), ("3 -1 below", ""))


if __name__ == "__main__":
    unittest.main()
