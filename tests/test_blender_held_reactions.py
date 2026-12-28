"""A reaction set off inside a "Try:" that holds its changes runs once, as if its sentences were written there; one
that asks, waits or needs stillness starts once the changes are applied, and never if they are dropped."""

import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source

WORLD = '''A jar has a total (number).
A tally has a count (number).
There is a jar called Main whose total is 0.
There is a tally called Seen whose count is 0.
'''

COUNT = '''Whenever a jar's total changes:
  Add 1 to Seen's count.
'''

HOLDING = '''At the same time:
  Wait 1 second.
  Wait 2 seconds.
'''

END = 'Say "end {Main\'s total} {Seen\'s count}".\n'


def tried(body, fail=False, after=""):
    lines = body.splitlines() + ["Wait 1 second."] + (['Fail because "no".'] if fail else [])
    return "Try:\n" + "".join("  " + line + "\n" for line in lines) + 'If that fails:\n  Say "dropped".\n' + after


def ran(source, header="Use structured English.", folder=None):
    said, asked, sent = [], [], []

    def model(question, state, shape, complaint):
        asked.append(question)
        return "ok"

    def web(method, url, body=None, content_type=None, timeout=30.0):
        sent.append(url)
        return 200, "text/plain", b"ok"

    compile_source(header + "\n" + source, folder).run(out=said.append, model=model, web=web, simulated=True)
    return said, asked, sent


class PlainReactionsRunOnce(unittest.TestCase):
    def reaction(self, sentence, fail):
        return ran(WORLD + "Whenever a jar's total changes:\n  " + sentence + "\n" + HOLDING
                   + tried("Add 6 to Main's total.", fail, END))[0]

    def test_a_change_is_counted_once_or_not_at_all(self):
        self.assertEqual(self.reaction("Add 1 to Seen's count.", False), ["end 6 1"])
        self.assertEqual(self.reaction("Add 1 to Seen's count.", True), ["dropped", "end 0 0"])

    def test_what_is_said_is_said_once_and_stays(self):
        self.assertEqual(self.reaction('Say "noticed".', False), ["noticed", "end 6 0"])
        self.assertEqual(self.reaction('Say "noticed".', True), ["noticed", "dropped", "end 0 0"])

    def test_a_file_is_saved_once_and_stays(self):
        for fail in (False, True):
            with self.subTest(fail=fail), tempfile.TemporaryDirectory() as folder:
                log = Path(folder, "log.txt")
                ran(WORLD + f'Whenever a jar\'s total changes:\n  Add "x" to the file "{log.as_posix()}".\n' + HOLDING
                    + tried("Add 6 to Main's total.", fail), folder=folder)
                self.assertEqual(log.read_text(encoding="utf-8").count("x"), 1)

    def test_a_charge_is_made_once_and_returned_with_the_work(self):
        world = WORLD + '''To pay a total (money):
  This verb spends the total.
Whenever a jar's total changes:
  Pay $30.
''' + HOLDING
        probe = 'Try:\n  Pay $20.\n  Say "once".\nIf that fails:\n  Say "twice".\n'
        for fail, left in ((False, ["once"]), (True, ["dropped", "once"])):
            body = tried("Add 6 to Main's total.", fail, probe)
            source = world + "Within an allowance of $50:\n" + "".join("  " + line + "\n" for line in body.splitlines())
            self.assertEqual(ran(source)[0], left)
        body = tried("Add 6 to Main's total.", True, 'Pay $50.\nSay "all of it".\n')
        source = world + "Within an allowance of $50:\n" + "".join("  " + line + "\n" for line in body.splitlines())
        self.assertEqual(ran(source)[0], ["dropped", "all of it"])

    def test_a_chain_of_reactions_runs_once(self):
        source = WORLD + '''A log has a size (number).
There is a log called Book whose size is 0.
''' + COUNT + '''Whenever a tally's count changes:
  Add 1 to Book's size.
  If Seen's count is less than 3:
    Add 1 to Main's total.
''' + HOLDING + tried("Add 1 to Main's total.", False, 'Say "{Main\'s total} {Seen\'s count} {Book\'s size}".\n')
        self.assertEqual(ran(source)[0], ["3 3 3"])

    def test_a_block_that_only_supposes_leaves_the_reaction_to_run(self):
        source = WORLD + COUNT + HOLDING + tried(
            'Suppose:\n  Add 1 to Main\'s total.\n  Say "supposed {Seen\'s count}".\nAdd 1 to Main\'s total.',
            False, END)
        self.assertEqual(ran(source)[0], ["supposed 1", "end 1 1"])

    def test_a_reaction_to_a_private_change_runs_once(self):
        source = '''A squire has a private code (number) and a private tries (number).
There is a squire called Ann whose code is 0 and whose tries is 0.
Whenever a squire's code changes:
  Add 1 to the squire's tries.
''' + HOLDING + tried("Add 1 to Ann's code.")
        for fail, times in ((False, 1), (True, 0)):
            program = source if not fail else source.replace('  Wait 1 second.\nIf that fails:',
                                                             '  Wait 1 second.\n  Fail because "no".\nIf that fails:')
            world = compile_source("Use structured English.\n" + program).run(out=lambda text: None, simulated=True)
            (ann,), = world.things.values()
            self.assertEqual(ann.fields["tries"], times)

    def test_a_chapter_reaction_runs_once(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "pantry.english").write_text(WORLD + COUNT, encoding="utf-8")
            source = "Use the pantry chapter.\n" + HOLDING + tried("Add 1 to Main's total.", False, END)
            self.assertEqual(ran(source, folder=folder)[0], ["end 1 1"])

    def test_a_step_can_be_undone_afterwards(self):
        source = WORLD + COUNT + HOLDING + tried(
            'Do as a step called "pour":\n  Add 5 to Main\'s total.', False,
            'Undo the step called "pour".\n' + END)
        self.assertEqual(ran(source)[0], ["end 0 0"])


class NestedTries(unittest.TestCase):
    def test_what_has_run_is_forgotten_with_the_inner_work(self):
        source = WORLD + '''Whenever a jar's total changes:
  Add 1 to Seen's count.
''' + HOLDING + '''Try:
  Try:
    Add 1 to Main's total.
    Wait 1 second.
    Fail because "inner".
  If that fails:
    Say "inner dropped {Seen's count}".
  Try:
    Add 1 to Main's total.
    Wait 1 second.
  If that fails:
    Say "no".
  Say "outer sees {Seen's count}".
If that fails:
  Say "dropped".
''' + END
        self.assertEqual(ran(source)[0], ["inner dropped 0", "outer sees 1", "end 1 1"])

    def test_a_slow_reaction_starts_once_after_the_outermost_and_only_for_work_that_stays(self):
        source = WORLD + '''Whenever a jar's total changes:
  Ask the model "Now {Main's total}?" and let guess (text) be the reply.
  Add 1 to Seen's count.
''' + HOLDING + '''Try:
  Try:
    Add 1 to Main's total.
    Wait 1 second.
    Fail because "inner".
  If that fails:
    Say "inner dropped".
  Try:
    Add 1 to Main's total.
    Try:
      Add 1 to Main's total.
      Fail because "quick".
    If that fails:
      Say "quick dropped".
    Wait 1 second.
  If that fails:
    Say "no".
  Wait 3 seconds.
  Say "still {Seen's count}".
If that fails:
  Say "dropped".
Wait 3 seconds.
''' + END
        said, asked, _ = ran(source)
        self.assertEqual(said, ["inner dropped", "quick dropped", "still 0", "end 1 1"])
        self.assertEqual(asked, ["Now 1?"])


class SlowReactionsWaitForTheChanges(unittest.TestCase):
    ASK = '''Whenever a jar's total changes:
  Ask the model "Now {Main's total}?" and let guess (text) be the reply.
  Add 1 to Seen's count.
'''

    def test_a_question_is_asked_once_after_the_changes_are_applied(self):
        source = WORLD + self.ASK + HOLDING + tried("Add 6 to Main's total.", False, "Wait 1 second.\n" + END)
        said, asked, _ = ran(source)
        self.assertEqual((said, asked), (["end 6 1"], ["Now 6?"]))

    def test_nothing_is_asked_when_the_changes_are_dropped(self):
        for holding in (HOLDING, ""):
            source = WORLD + self.ASK + holding + tried("Add 6 to Main's total.", True, "Wait 1 second.\n" + END)
            said, asked, _ = ran(source)
            self.assertEqual((said, asked), (["dropped", "end 0 0"], []))

    def test_a_request_is_sent_once_or_not_at_all(self):
        world = WORLD + 'Whenever a jar\'s total changes:\n  Send "x" to "https://example.com/".\n' + HOLDING
        for fail, times in ((False, 1), (True, 0)):
            sent = ran(world + tried("Add 6 to Main's total.", fail, "Wait 1 second.\n"),
                       header="Use the web library.")[2]
            self.assertEqual(len(sent), times)

    def test_stillness_is_counted_from_when_the_changes_are_applied(self):
        source = WORLD + '''Whenever a jar's total changes, after 1 second of stillness:
  Say "settled at {Main's total}".
''' + tried("Add 6 to Main's total.\nWait 3 seconds.\nSay \"still inside\".", False, "Wait 3 seconds.\n") + HOLDING
        self.assertEqual(ran(source)[0], ["still inside", "settled at 6"])

    def test_it_keeps_the_allowance_it_was_set_off_in(self):
        source = WORLD + '''To pay a total (money):
  This verb spends the total.
Whenever a jar's total changes:
  Ask the model "Hi?" and let guess (text) be the reply.
  Add 1 to Seen's count.
''' + HOLDING + '''Within an allowance of $50:
  Try:
    Add 1 to Main's total.
    Wait 1 second.
  If that fails:
    Say "dropped".
Wait 1 second.
''' + END
        said, asked, _ = ran(source)
        self.assertEqual(asked, [])
        self.assertIn("end 1 0", said)


class OnlyTheCombinedStateSetsItOff(unittest.TestCase):
    PROGRAM = '''A jar has a total (number).
A jar is full when its total is at least 10.
A bell has a count (number).
A tally has a count (number).
There is a jar called Main whose total is 0.
There is a bell called Tower whose count is 0.
There is a tally called Seen whose count is 0.
{rule}Whenever a bell's count changes:
  Ask the model "Hi?" and let guess (text) be the reply.
  Add 5 to Main's total.
Whenever a jar becomes full:
  Say "full at {{its total}}".
  Add 1 to Seen's count.
Add 1 to Tower's count.
Try:
  Add 6 to Main's total.
  Wait 2 seconds.
  Say "inside {{Main's total}} {{Seen's count}}".
If that fails:
  Say "dropped".
Wait 2 seconds.
Say "end {{Main's total}} {{Seen's count}}".
'''

    def test_it_runs_once_when_the_changes_are_applied(self):
        said = ran(self.PROGRAM.format(rule=""))[0]
        self.assertEqual(said, ["inside 11 0", "full at 11", "end 11 1"])

    def test_a_rule_it_alone_would_break_drops_the_whole_try(self):
        said = ran(self.PROGRAM.format(rule="A tally's count is never more than 0.\n"))[0]
        self.assertEqual(said, ["inside 11 0", "full at 11", "dropped", "end 5 0"])


class WhatOthersChangeWhileItWaits(unittest.TestCase):
    SHOP = '''A shop has a price (number), a fee (number), and a total (number).
There is a shop called Stall whose price is 1, whose fee is 10, and whose total is 11.
A bell has a count (number).
There is a bell called Tower whose count is 0.
A tally has a count (number).
There is a tally called Seen whose count is 0.
To work the total out:
  Let the sum be Stall's price.
  Add Stall's fee to the sum.
  Set Stall's total to the sum.
Whenever Stall's price changes or Stall's fee changes:
  Work the total out.
'''
    SLOW = '''Whenever a bell's count changes:
  Ask the model "Hi?" and let guess (text) be the reply.
  Set Stall's fee to 100.
Add 1 to Tower's count.
'''
    SHOWN = 'Say "{Stall\'s price} {Stall\'s fee} {Stall\'s total} {Seen\'s count}".\n'

    def block(self, inner="Wait 2 seconds."):
        return ("Try:\n  Set Stall's price to 2.\n" + "".join("  " + line + "\n" for line in inner.splitlines())
                + 'If that fails:\n  Say "failed: {the problem}".\nWait 2 seconds.\n')

    def test_a_value_worked_out_by_a_reaction_is_worked_out_again(self):
        for inner in ("Wait 2 seconds.", 'Try:\n  Wait 2 seconds.\nIf that fails:\n  Say "inner".'):
            with self.subTest(inner=inner):
                said = ran(self.SHOP + self.SLOW + self.block(inner) + self.SHOWN)[0]
                self.assertEqual(said, ["2 100 102 0"])

    def test_a_reaction_that_cannot_be_repeated_refuses_instead(self):
        counting = self.SHOP.replace("  Work the total out.\nWhenever", "  Work the total out.\nWhenever").replace(
            "changes:\n  Work the total out.\n", "changes:\n  Work the total out.\n  Add 1 to Seen's count.\n")
        said = ran(counting + self.SLOW + self.block() + self.SHOWN)[0]
        self.assertEqual(len(said), 2)
        self.assertIn('could clash over "fee"', said[0])
        self.assertEqual(said[1], "1 100 101 1")

    def test_nothing_runs_again_when_nobody_else_changed_anything(self):
        counting = self.SHOP.replace(
            "changes:\n  Work the total out.\n", "changes:\n  Work the total out.\n  Add 1 to Seen's count.\n")
        said = ran(counting + HOLDING + self.block() + self.SHOWN)[0]
        self.assertEqual(said, ["2 10 12 1"])


class RulesAndClashes(unittest.TestCase):
    def test_a_rule_only_the_reaction_breaks_fails_the_sentence(self):
        source = WORLD + "A tally's count is never more than 0.\n" + COUNT + HOLDING + tried(
            "Add 1 to Main's total.\nSay \"set\".", False, END)
        self.assertEqual(ran(source)[0], ["dropped", "end 0 0"])

    def test_what_a_reaction_reads_is_read_by_the_try(self):
        source = '''A jar has a total (number).
There is a jar called Main whose total is 1.
There is a jar called Other whose total is 10.
There is a jar called Sum whose total is 0.
Whenever Main's total changes:
  Set Sum's total to Main's total + Other's total.
To fill:
  Try:
    Set Main's total to 2.
    Wait 2 seconds.
  If that fails:
    Say the problem.
To move:
  Wait 1 second.
  Set Other's total to 100.
At the same time:
  Fill.
  Move.
'''
        with self.assertRaisesRegex(EnglishError, "could clash"):
            ran(source)


if __name__ == "__main__":
    unittest.main()
