"""A kept value read after what it is worked out from has changed, and before the turn ends, is refused."""

import unittest

from englishscript import EnglishError, compile_source

CARDS = '''A card has a size (number) and a rank (number).
A card can be done.
A card can be open.
There is a card called M whose size is 1 and whose rank is 2.
There is a card called N whose size is 3 and whose rank is 6.
Keep each card's rank as its size * 2.
Keep each card open when the card is not done.
'''
OLD = "has just made out of date"


def ran(source):
    out = []
    compile_source(source).run(out=out.append, simulated=True)
    return out

INVOICE = '''An invoice has a subtotal (money), a tax (money) and a total (money) and a tenth (money).
Keep the invoice's total as the invoice's subtotal + the invoice's tax.
Keep the invoice's tax as 7% of the invoice's subtotal.
Keep the invoice's tenth as the invoice's subtotal / 10.
When the invoice's total is changed:
  Adjust the invoice's subtotal, preserving the tax rate.
There is an invoice called Lunch whose subtotal is $100, whose tax is $7, whose total is $107 and whose tenth is $10.
'''


class Linked(unittest.TestCase):
    def test_values_linked_by_adjust_are_read_at_once(self):
        for change in ("Set Lunch's total to $214.", "Set Lunch's subtotal to $200.", "Add $107 to Lunch's total."):
            with self.subTest(change):
                said = ran(INVOICE + f'''To bill:
  {change}
  Say "{{Lunch's subtotal}} {{Lunch's tax}} {{Lunch's total}}".
Bill.
''')
                self.assertEqual(said, ["$200 $14 $214"])

    def test_a_kept_value_that_reads_a_linked_one_is_still_refused(self):
        doubled = (INVOICE.replace("and a tenth (money).", "and a tenth (money) and a double (money).")
                   .replace("whose tenth is $10.", "whose tenth is $10 and whose double is $214.")
                   .replace("When the invoice", "Keep the invoice's double as the invoice's total * 2.\nWhen the invoice"))
        for change in ("Set Lunch's subtotal to $200.", "Set Lunch's total to $214."):
            with self.subTest(change), self.assertRaises(EnglishError) as raised:
                compile_source(doubled + f"To bill:\n  {change}\n  Say Lunch's double.\nBill.\n")
            self.assertIn("This reads the invoice's double", raised.exception.message)

    def test_a_kept_value_outside_the_link_is_still_refused(self):
        with self.assertRaises(EnglishError) as raised:
            compile_source(INVOICE + '''To bill:
  Set Lunch's total to $214.
  Say Lunch's tenth.
Bill.
''')
        self.assertIn("This reads the invoice's tenth", raised.exception.message)


class Refused(unittest.TestCase):
    def refused(self, body, *says, top=CARDS):
        with self.assertRaises(EnglishError) as raised:
            compile_source(top + body)
        self.assertIn(OLD, raised.exception.message)
        for each in says:
            self.assertIn(each, raised.exception.message)

    def test_a_read_after_a_change_in_the_same_verb(self):
        self.refused('''To grow:
  Set M's size to 5.
  Say M's rank.
Grow.
''', "the card's rank", 'line 9 ("Set M\'s size to 5.")', "line 6:")

    def test_an_adjective(self):
        self.refused('''To finish:
  Now M is done.
  Say whether (M is open).
Finish.
''', 'whether the card is "open"')

    def test_counting_by_an_adjective(self):
        self.refused('''To finish:
  Now M is done.
  Say the number of open cards.
Finish.
''')

    def test_through_a_called_verb(self):
        self.refused('''To peek:
  Say M's rank.
To grow:
  Set M's size to 5.
  Peek.
Grow.
''')

    def test_in_a_reaction(self):
        self.refused('''Whenever a card's size changes:
  Say the card's rank.
Set M's size to 5.
''')

    def test_through_a_chain_of_keeps(self):
        self.refused('''To grow:
  Set M's size to 5.
  If M is noted:
    Say "noted".
Grow.
''', top=CARDS.replace("A card can be open.", "A card can be open.\nA card can be noted.")
            + "Keep each card noted when the card's rank is more than 4.\n")

    def test_in_a_loop(self):
        self.refused('''To grow:
  Repeat 2 times:
    Say M's rank.
    Set M's size to 5.
Grow.
''')

    def test_in_one_top_level_if(self):
        self.refused('''If M's size is 1:
  Set M's size to 5.
  Say M's rank.
''')

    def test_the_sentence_that_changes_it_on_its_next_round(self):
        self.refused('''To grow:
  Repeat 2 times:
    Set M's size to M's rank + 1.
Grow.
''')

    def test_a_change_written_inside_a_sentence(self):
        self.refused('''To grow:
  If M's size is 1, set M's size to 5.
  Say M's rank.
Grow.
''')

    def test_after_a_wait_that_may_not_happen(self):
        self.refused('''To grow:
  Set M's size to 5.
  If M's size is 1:
    Wait 1 second.
  Say M's rank.
Grow.
''')

    def test_inside_the_strand_that_changed_it(self):
        self.refused('''To grow:
  Set M's size to 5.
  Say M's rank.
At the same time:
  Grow.
  Say "other".
''')


class Allowed(unittest.TestCase):
    def test_the_next_top_level_sentence(self):
        self.assertEqual(ran(CARDS + "Set M's size to 5.\nSay M's rank.\n"), ["10"])

    def test_a_read_before_the_change_and_a_value_saved_first(self):
        said = ran(CARDS + '''To grow:
  Say M's rank.
  Let old be M's rank.
  Set M's size to 5.
  Say old.
Grow.
''')
        self.assertEqual(said, ["2", "2"])

    def test_working_it_out_again_here(self):
        said = ran(CARDS + '''To grow:
  Set M's size to 5.
  Say M's size * 2.
Grow.
''')
        self.assertEqual(said, ["10"])

    def test_another_thing(self):
        said = ran(CARDS + '''To grow:
  Set M's size to 5.
  Say N's rank.
Grow.
''')
        self.assertEqual(said, ["6"])

    def test_a_new_thing_holds_what_it_was_made_with(self):
        said = ran(CARDS + '''To start:
  Let extra be a new card whose size is 4 and whose rank is 0.
  Set extra's size to 5.
  Say extra's rank.
Start.
''')
        self.assertEqual(said, ["0"])

    def test_each_sentence_of_the_start_block_is_a_turn(self):
        said = ran(CARDS + "When the program starts:\n  Set M's size to 5.\n  Say M's rank.\n")
        self.assertEqual(said, ["10"])

    def test_after_a_wait(self):
        said = ran(CARDS + '''To grow:
  Set M's size to 5.
  Wait 1 second.
  Say M's rank.
Grow.
''')
        self.assertEqual(said, ["10"])

    def test_waiting_until_it_is_so(self):
        said = ran(CARDS + '''Meanwhile:
  Wait 9 seconds.
To grow:
  Set M's size to 5.
  Wait until M's rank is 10.
  Say M's rank.
Grow.
''')
        self.assertEqual(said, ["10"])

    def test_after_strands(self):
        said = ran(CARDS + '''To grow:
  At the same time:
    Set M's size to 5.
    Say "other".
  Say M's rank.
Grow.
''')
        self.assertEqual(said, ["other", "10"])

    def test_after_a_change_that_is_only_supposed(self):
        said = ran(CARDS + '''To grow:
  Suppose:
    Set M's size to 5.
  Say M's rank.
Grow.
''')
        self.assertEqual(said, ["2"])

    def test_an_undo_does_not_press_the_button_it_answers(self):
        page = "Use the page library.\n" + CARDS.replace("card", "chip") + '''There is a heading called Banner whose wording is "".
There is a button called Launch whose label is "Go".
Do as a step called "first":
  Set M's size to 5.
Whenever Launch is pressed:
'''
        read, undo = '  Set Banner\'s wording to "{M\'s rank}".\n', '  Undo the step called "first".\n'
        compile_source(page + read + undo)
        with self.assertRaisesRegex(EnglishError, OLD):
            compile_source(page + undo + read)

    def test_a_kept_variable_is_fresh_at_once(self):
        said = ran('''Let width be 1.
Let double be 0.
Keep double as width * 2.
To grow:
  Set width to 5.
  Say double.
Grow.
''')
        self.assertEqual(said, ["10"])


if __name__ == "__main__":
    unittest.main()
