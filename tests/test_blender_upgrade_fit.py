import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript._live_upgrades import stage_chapter_replace


SEATS = '''This chapter shares only seat, taken, book.
A seat has a row (number).
A seat can be taken.
To book a seat:
  Now the seat is taken.
'''

START = '''Use the calc chapter.
There is a seat called Front whose row is 1.
'''

REPLACE = 'Replace the calc chapter with "calc_v2.english".\n'
RESTORE = "Restore the calc chapter to revision 1.\n"
CHECK = "Say whether (Front is taken).\n"

BUMP = '''This chapter shares only bump.
Let tally be 0.
{}To bump:
  Add {} to tally.
  Say tally.
'''


class UpgradeCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name

    def write(self, name, text):
        Path(self.folder, f"{name}.english").write_text(text, encoding="utf-8")

    def versions(self, first, second):
        self.write("calc", first)
        self.write("calc_v2", second)

    def run_program(self, source, output=None):
        output = [] if output is None else output
        compile_source(source, folder=self.folder, name=str(Path(self.folder, "main.english"))).run(output.append)
        return output

    def refused(self, source, *words):
        output = []
        with self.assertRaises(EnglishError) as caught:
            self.run_program(source, output)
        for wanted in words:
            self.assertIn(wanted, caught.exception.message)
        return output


class EffectsCallersReliedOnTests(UpgradeCase):
    def setUp(self):
        super().setUp()
        self.versions(SEATS, SEATS + '  Say "outside".\n')

    def test_an_effect_no_caller_relied_on_is_allowed(self):
        self.assertEqual(self.run_program(START + "Book Front.\n" + REPLACE + "Book Front.\n"), ["outside"])

    def test_a_step_that_books(self):
        self.refused(START + REPLACE + 'Do as a step called "one":\n  Book Front.\n',
                     '"book" now talks to the user', '(line 5): "Book Front."')

    def test_one_change_that_books_through_another_verb(self):
        self.refused(START + "To reserve a seat:\n  Book the seat.\n" + REPLACE
                     + "Together as one change:\n  Reserve Front.\n",
                     '"book" now talks to the user', '(line 7): "Reserve Front."')

    def test_a_step_that_performs_the_verb(self):
        self.refused(START + REPLACE + 'Let job be the verb book.\nDo as a step called "one":\n  Perform job with Front.\n',
                     '"book" now talks to the user', '"Perform job with Front."')

    def test_one_change_in_a_private_verb_of_another_chapter(self):
        self.write("desk", '''This chapter shares only reserve.
Use the calc chapter.
To hold a seat:
  Together as one change:
    Book the seat.
To reserve a seat:
  Hold the seat.
''')
        self.refused(START + "Use the desk chapter.\n" + REPLACE + "Reserve Front.\n",
                     '"book" now talks to the user', "in the desk chapter", '"Book the seat."')

    def test_imagining_a_verb_that_now_waits(self):
        self.write("calc_v2", SEATS + "  Wait for 1 second.\n")
        self.refused(START + REPLACE + "Suppose:\n  Book Front.\n", '"book" now waits', '"Book Front."')

    def test_a_verb_that_now_shows_a_private_value(self):
        self.versions('''This chapter shares only log.
To log a note (text):
  Let copy be the note.
''', '''This chapter shares only log.
To log a note (text):
  Ask the model "Q {the note}" and let r (text) be the reply.
''')
        self.refused('''Use the calc chapter.
A user has a private pin (text).
There is a user called Ada whose pin is "42".
''' + REPLACE + "Log Ada's pin.\n", '"log" now', "private data", '"Log Ada\'s pin."')

    def test_a_verb_passed_as_pure_that_now_changes_something(self):
        double = "To double a n (number), giving (number):\n{}  The answer is n * 2.\n"
        self.versions(double.format(""), "Let calls be 0.\n" + double.format("  Add 1 to calls.\n"))
        self.refused('''Use the calc chapter.
To relay a job (pure verb taking (number), giving (number)):
  Perform the job with 2 and let found be the result.
  Say found.
''' + REPLACE + "Relay (the verb double).\n", '"double" now changes', '"Relay (the verb double)."')

    def test_a_new_reaction_in_the_replacement(self):
        self.write("calc_v2", SEATS + 'Whenever a seat becomes taken:\n  Say "taken".\n')
        self.refused(START + REPLACE + 'Do as a step called "one":\n  Book Front.\n', "This step can set off the reaction")

    def test_a_refusal_leaves_the_old_version_and_its_values(self):
        self.versions(BUMP.format("", 1), BUMP.format("Let extra be 7.\n", "extra"))
        source = 'Use the calc chapter.\nBump.\nTo pair:\n  Together as one change:\n    Quiet.\n'
        self.write("calc", BUMP.format("", 1).replace("only bump", "only bump, quiet") + "To quiet:\n  Add 1 to tally.\n")
        self.write("calc_v2", BUMP.format("Let extra be 7.\n", "extra").replace("only bump", "only bump, quiet")
                   + '  Say "loud".\nTo quiet:\n  Say "loud".\n')
        program = compile_source(source + REPLACE, folder=self.folder, name=str(Path(self.folder, "main.english")))
        program.steps[:] = program.steps[:-1]
        world = program.run(out=lambda _: None, testing=True)
        before = dict(world.globals.vars)
        chapter = next(iter(world.live_upgrades.chapters))
        self.assertIn('"quiet" now talks to the user', stage_chapter_replace(world, chapter, "calc_v2.english", None))
        self.assertEqual(world.live_upgrades.chapters[chapter].active_rev, 1)
        self.assertEqual(world.live_upgrades.pending_chapters, {})
        self.assertEqual(world.globals.vars, before)

    def test_a_replacement_that_shares_a_name_the_program_has_is_refused(self):
        self.versions(BUMP.format("", 1), BUMP.format("", 2).replace("only bump", "only bump, quiet")
                      + 'To quiet:\n  Say "theirs".\n')
        source = 'Use the calc chapter.\nTo quiet:\n  Say "mine".\nBump.\nQuiet.\n'
        program = compile_source(source + REPLACE, folder=self.folder, name=str(Path(self.folder, "main.english")))
        program.steps[:] = program.steps[:-1]
        output = []
        world = program.run(out=output.append, testing=True)
        before = dict(world.globals.vars)
        chapter = next(iter(world.live_upgrades.chapters))
        self.assertIn("quiet", stage_chapter_replace(world, chapter, "calc_v2.english", None))
        self.assertEqual(output, ["1", "mine"])
        self.assertEqual(world.live_upgrades.chapters[chapter].active_rev, 1)
        self.assertEqual(world.live_upgrades.pending_chapters, {})
        self.assertEqual(world.globals.vars, before)


class VerbsKeptInPlacesTests(UpgradeCase):
    """A verb kept in a list or a property is judged again when its chapter is replaced."""

    LIST = "Let jobs be a list of the verb book.\nFor each job in jobs:\n  Perform the job with Front.\n"
    DESK = "A desk has a job (verb taking (seat)).\nThere is a desk called D whose job is the verb book.\n"

    def test_a_new_effect_nobody_relied_on_is_run(self):
        self.versions(SEATS, SEATS + '  Say "outside".\n')
        self.assertEqual(self.run_program(START + self.LIST + REPLACE
                                          + "For each job in jobs:\n  Perform the job with Front.\n"), ["outside"])
        self.assertEqual(self.run_program(START + self.DESK + REPLACE + "Perform D's job with Front.\n"), ["outside"])

    def test_a_new_effect_in_one_change_is_refused(self):
        self.versions(SEATS, SEATS + '  Say "outside".\n')
        for place, use in ((self.LIST, "For each job in jobs:\n    Perform the job"), (self.DESK, "Perform D's job")):
            with self.subTest(use=use):
                self.refused(START + place + REPLACE + f"Together as one change:\n  {use} with Front.\n",
                             '"book" now talks to the user')

    def test_it_is_still_the_same_verb(self):
        self.versions(SEATS, SEATS)
        self.assertEqual(self.run_program(START + self.DESK + REPLACE + 'If D\'s job is the verb book:\n  Say "same".\n'),
                         ["same"])


class ReplacementRunsFullyTests(UpgradeCase):
    def test_what_the_replacement_changes_sets_off_the_programs_reactions(self):
        self.versions(SEATS.replace("Now the seat is taken", "Let spare be 1"), SEATS)
        self.assertEqual(self.run_program(START + 'Whenever a seat becomes taken:\n  Say "fired".\n' + REPLACE
                                          + "Book Front.\n"), ["fired"])

    def test_what_the_program_changes_sets_off_the_replacements_reactions(self):
        self.versions(SEATS, SEATS + 'Whenever a seat becomes taken:\n  Say "fired".\n')
        self.assertEqual(self.run_program(START + REPLACE + "Now Front is taken.\n"), ["fired"])

    def test_a_verb_that_waits_may_wait_in_its_replacement(self):
        double = '''This chapter shares only double.
To double a n (number), giving (number):
{}  The answer is n * {}.
'''
        self.versions(double.format("  Wait for 0.01 seconds.\n", 2), double.format("  Wait for 0.02 seconds.\n", 3))
        use = "Use the calc chapter.\n" + REPLACE + "Double 2 and let found be the result.\nSay found.\n"
        self.assertEqual(self.run_program(use), ["6"])
        self.write("calc", double.format("", 2))
        self.refused(use, '"double" now waits', '(line 3): "Double 2')

    def test_a_verb_no_one_uses_may_start_to_wait(self):
        self.versions(SEATS, SEATS + "  Wait for 0.01 seconds.\n")
        self.assertEqual(self.run_program(START + REPLACE + CHECK), ["no"])


class ValuesCarryOnTests(UpgradeCase):
    def test_a_private_variable_keeps_its_value(self):
        self.versions(BUMP.format("", 1), BUMP.format("", 10))
        self.assertEqual(self.run_program("Use the calc chapter.\nBump.\n" + REPLACE + "Bump.\nBump.\n"),
                         ["1", "11", "21"])

    def test_new_variables_over_two_upgrades_and_a_restore(self):
        self.versions(BUMP.format("", 1), BUMP.format("Let extra be 7.\n", "extra"))
        self.write("calc_v3", BUMP.format("Let extra be 9.\nLet bonus be 100.\n", "(extra + bonus)"))
        self.assertEqual(self.run_program(
            "Use the calc chapter.\nBump.\n" + REPLACE + "Bump.\n" + REPLACE.replace("v2", "v3") + "Bump.\n"
            + RESTORE + "Bump.\n"), ["1", "8", "115", "116"])

    def test_a_value_that_is_always_the_same_belongs_to_its_version(self):
        limit = "This chapter shares only show.\nLet the limit always be {}.\nTo show:\n  Say the limit.\n"
        self.versions(limit.format(3), limit.format(5))
        self.assertEqual(self.run_program("Use the calc chapter.\nShow.\n" + REPLACE + "Show.\n" + RESTORE + "Show.\n"),
                         ["3", "5", "3"])

    def test_a_private_thing_and_its_marks_are_kept(self):
        crate = '''This chapter shares only bump, show.
A box has a size (number).
A box can be full.
There is a box called Crate whose size is 1.
To bump:
  Add {} to Crate's size.
  Now Crate is full.
To show:
  Say "{{Crate's size}} {{whether (Crate is full)}}".
'''
        self.versions(crate.format(1), crate.format(10))
        self.assertEqual(self.run_program("Use the calc chapter.\nBump.\n" + REPLACE + "Show.\nBump.\nShow.\n"),
                         ["2 yes", "12 yes"])

    def test_a_variable_that_changes_type_is_refused(self):
        limit = "This chapter shares only show.\nLet limit be {}.\nTo show:\n  Say limit.\n"
        self.versions(limit.format(3), limit.format('"x"'))
        self.assertEqual(self.refused("Use the calc chapter.\nShow.\n" + REPLACE, "changes the type", '"limit"'), ["3"])

    def test_a_new_thing_in_the_replacement_is_refused(self):
        self.versions(BUMP.format("", 1), BUMP.format(
            "A box has a size (number).\nThere is a box called Crate whose size is 1.\n", 1))
        self.refused("Use the calc chapter.\n" + REPLACE, 'makes a new thing called "Crate"')


CHOSEN = '''A color is one of red or green.
An account has a balance (money), a note (text), a rate (percent), a level (number), a hue (color) and a day (date, if any).
There is an account called Main whose balance is -$5, whose note is "n", whose rate is 5%, whose level is 3 and whose hue is red.
A revision called flags for account:
  Add a flag (yes or no) starting as yes.
A revision called tiers for account:
  Add a tier (text) starting as "vip" when its {}, otherwise "standard".
Say "started".
Install flags.
Install tiers.
Say Main's tier.
'''


class StartingConditionTests(UpgradeCase):
    def test_a_value_of_the_propertys_own_type_is_compared(self):
        for condition, tier in (
                ("rate is at least 5%", "vip"), ("rate is more than 5%", "standard"), ("rate is 5%", "vip"),
                ("balance is -$5", "vip"), ("balance is less than -$5", "standard"), ("balance is at most $1,000", "vip"),
                ("level is at least 3", "vip"), ("level is -3", "standard"), ('note is "n"', "vip"), ('note is not "n"', "standard"),
                ('hue is "red"', "vip"), ("flag is yes", "vip"), ("flag is no", "standard")):
            with self.subTest(condition):
                self.assertEqual(self.run_program(CHOSEN.format(condition)), ["started", tier])

    def test_a_value_of_another_type_is_refused_before_the_program_starts(self):
        for condition, said in (
                ('balance is at least "x"', "the balance is money"), ("balance is yes", "the balance is money"),
                ("balance is 5", "the balance is money"), ("note is at least 5", "the note is text"), ("rate is 5", "the rate is a percent"),
                ("level is 3%", "the level is a"), ('hue is "blue"', "the hue is a color"), ('flag is "yes"', "the flag is a yes-or-no"),
                ('day is "x"', "the day is a date"), ('note is at least "m"', "can't be more or less"),
                ("flag is at least yes", "can't be more or less"), ("level is ,", "I can't read the condition")):
            with self.subTest(condition):
                self.assertEqual(self.refused(CHOSEN.format(condition), said), [])


if __name__ == "__main__":
    unittest.main()
