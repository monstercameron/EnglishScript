"""A waiting "Try:" changes a thing of a narrower kind once, lists what it makes under each of its kinds, and keeps
one thing for each item of a kept list, whoever made the item."""

import unittest

from englishscript import compile_source

DOGS = '''An animal has a weight (number).
A dog is a kind of animal.
There is a dog called Rex whose weight is 10.
Meanwhile:
  Try:
{body}
  If that fails:
    Say "failed".
{meanwhile}Wait for 3 seconds.
Say "{{Rex's weight}}, {{the number of dogs}} dogs, {{the number of animals}} animals".
'''
CARDS = '''Use the page library.
An item has a title (text) and a size (number).
A big item is a kind of item.
There is an item called First whose title is "first" and whose size is 1.
There is an item called Second whose title is "second" and whose size is 1.
There is a panel called Box.
A line is a kind of card.
A line has an item (item).
Inside Box:
  Keep a line for each item whose size is more than 0:
    item is the item.
    wording is the item's title.
Meanwhile:
  Try:
{body}
  If that fails:
    Say "failed".
Wait for 0.5 seconds.
{meanwhile}Wait for 3 seconds.
For each line:
  Say "{{the line's wording}}".
Say "{{the number of lines}} of {{the number of cards}}".
'''


def said(program, body, meanwhile=()):
    out = []
    source = program.format(body="".join(f"    {line}\n" for line in body),
                            meanwhile="".join(f"{line}\n" for line in meanwhile))
    compile_source(source).run(out=out.append, simulated=True)
    return [line for line in out if line.strip() and not line.startswith(("  [", "The page"))]


class HeldKinds(unittest.TestCase):
    def test_add_counts_once(self):
        self.assertEqual(said(DOGS, ["Add 5 to Rex's weight.", "Wait for 1 second.", "Add 1 to Rex's weight.",
                                     "Wait for 1 second."]), ["16, 1 dogs, 1 animals"])

    def test_add_joins_what_others_add(self):
        self.assertEqual(said(DOGS, ["Add 5 to Rex's weight.", "Wait for 1 second."], ["Add 2 to Rex's weight."]),
                         ["17, 1 dogs, 1 animals"])

    def test_made_things_are_in_each_kind_once(self):
        self.assertEqual(said(DOGS, ["There is a new dog whose weight is 3.", "Wait for 1 second.", "Wait for 1 second."]),
                         ["10, 2 dogs, 2 animals"])

    def test_dropped_things_are_in_no_kind(self):
        self.assertEqual(said(DOGS, ["There is a new dog whose weight is 3.", "Wait for 1 second.", 'Fail because "no".']),
                         ["failed", "10, 1 dogs, 1 animals"])

    def test_removed_things_leave_every_kind(self):
        self.assertEqual(said(DOGS, ["Let extra be a new dog whose weight is 3.", "Wait for 1 second.", "Remove extra.",
                                     "Wait for 1 second."]), ["10, 1 dogs, 1 animals"])


class KeptWhileHeld(unittest.TestCase):
    def test_one_line_for_an_item_others_made(self):
        body = ['There is a new item whose title is "held" and whose size is 1.', "Wait for 1 second.", "Wait for 1 second."]
        others = ['There is a new item whose title is "outside" and whose size is 1.']
        self.assertEqual(sorted(said(CARDS, body, others)), ["4 of 4", "first", "held", "outside", "second"])

    def test_one_line_when_both_bring_the_item_in(self):
        program = CARDS.replace("more than 0", "more than 1")
        self.assertEqual(sorted(said(program, ["Set First's size to 2.", "Wait for 1 second.", "Set Second's size to 3.",
                                               "Wait for 1 second."], ["Set First's size to 5."])),
                         ["2 of 2", "first", "second"])

    def test_a_failed_block_leaves_no_line(self):
        body = ['There is a new big item whose title is "held" and whose size is 1.', "Wait for 1 second.",
                'Fail because "no".']
        self.assertEqual(sorted(said(CARDS, body)), ["2 of 2", "failed", "first", "second"])


if __name__ == "__main__":
    unittest.main()
