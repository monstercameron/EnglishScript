import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source

HEAD = '''EnglishScript 1.41.
An applicant has a nickname (text), a spend (money) and a tier (text).
A loan has an amount (money) and a status (text).
A loan can be approved.
There is an applicant called Alice whose nickname is "Al" and whose spend is $5 and whose tier is "basic".
There is a loan called Home whose amount is $5 and whose status is "new".
'''
STATUS = "A loan's status may never depend on the applicant's nickname.\n"
APPROVED = '''Whether a loan is approved may never depend on:
  The applicant's nickname.
  An imagined outcome.
  An unconfirmed opinion.
'''
ASK = 'Ask the model "Approve?" and let guess (text) be the reply.\n'


class NeverDepends(unittest.TestCase):
    def refused(self, body, rule=STATUS, says="may never depend on"):
        with self.assertRaises(EnglishError) as caught:
            compile_source(HEAD + rule + body)
        self.assertIn(says, caught.exception.message)
        return caught.exception.message

    def test_every_route_a_value_can_take(self):
        routes = {
            "direct": "Set Home's status to Alice's nickname.\n",
            "condition": 'If Alice\'s nickname is "Al":\n  Set Home\'s status to "x".\n',
            "loop": 'Repeat the length of Alice\'s nickname times:\n  Set Home\'s status to "x".\n',
            "another property": "Set Alice's tier to Alice's nickname.\nSet Home's status to Alice's tier.\n",
            "a role": "To mark a loan with a word (text):\n  Set the loan's status to the word.\n"
                      "Mark Home with Alice's nickname.\n",
            "an answer": 'To fee an applicant, giving (text):\n  If the applicant\'s nickname is "Al":\n'
                         '    The answer is "a".\n  The answer is "b".\nFee Alice and let f be the result.\n'
                         "Set Home's status to f.\n",
            "a call under a condition": 'To mark a loan:\n  Set the loan\'s status to "x".\n'
                                        'If Alice\'s nickname is "Al":\n  Mark Home.\n',
            "a verb as a value": "To mark a t (text):\n  Set Home's status to the t.\nLet act be the verb mark.\n"
                                 "Perform act with Alice's nickname.\n",
            "an adjective": "An applicant is short when the length of its nickname is less than 3.\n"
                            'If Alice is short:\n  Set Home\'s status to "x".\n',
            "a reaction": 'An applicant is vip when its tier is "vip".\nWhenever an applicant becomes vip:\n'
                          '  Set Home\'s status to "seen".\nSet Alice\'s tier to Alice\'s nickname.\n',
            "leaving early": 'To mark an applicant:\n  If the applicant\'s nickname is "Al":\n    Stop.\n'
                             '  Set Home\'s status to "x".\nMark Alice.\n',
            "a caught failure": 'To check an applicant:\n  If the applicant\'s nickname is "Al":\n'
                                '    Fail because "no".\nTry:\n  Check Alice.\nIf that fails:\n'
                                '  Set Home\'s status to "bad".\n',
            "a count": 'Let xs be an empty list of text.\nIf Alice\'s nickname is "Al":\n  Add "a" to xs.\n'
                       'If the number of items in xs is 1:\n  Set Home\'s status to "x".\n',
            "keep": "Keep Home's status as Alice's nickname.\n",
            "a provider defined later": "A namer must know how to:\n  note a word (text).\n"
                                        "To apply a helper (namer):\n  In the helper, note Alice's nickname.\n"
                                        "Ink is a namer:\n  To note a word (text):\n"
                                        "    Set Home's status to the word.\nApply Ink.\n",
        }
        for route, body in routes.items():
            with self.subTest(route):
                self.refused(body)

    def test_what_does_not_influence_it_is_allowed(self):
        compile_source(HEAD + STATUS + '''Say Alice's nickname.
If Alice's nickname is "Al":
  Say "hi".
Set Home's status to "x".
If Alice's spend is more than $1:
  Set Home's status to "big".
''')

    def test_the_path_is_told_sentence_by_sentence(self):
        message = self.refused('If Alice\'s nickname is "Al":\n  Set Home\'s status to "x".\n')
        self.assertIn('line 9 "Set Home\'s status to "x".", reached through line 8 "If Alice\'s nickname is "Al":"',
                      message)

    def test_the_list_form_with_names_imagination_and_opinions(self):
        compile_source(HEAD + APPROVED + ASK + 'Say guess.\nNow Home is approved.\n')
        self.refused('If Alice\'s nickname is "Al":\n  Now Home is approved.\n', APPROVED)
        self.refused(ASK + 'If guess is "yes":\n  Now Home is approved.\n', APPROVED, "an unconfirmed opinion")
        self.refused(ASK + 'Set Alice\'s tier to guess.\nIf Alice\'s tier is "yes":\n  Now Home is approved.\n',
                     APPROVED, "an unconfirmed opinion")
        self.refused('''Imagine hope (number):
  The answer is 7.
Adapt hope to reality and let n be the result where:
  n is between 0 and 10.
If n is more than 1:
  Now Home is approved.
''', APPROVED, "an imagined outcome")

    def test_a_name_that_means_nothing_is_not_a_silent_pass(self):
        self.refused("", "A loan's status may never depend on the applicant's shoe size.\n", "I don't know what")
        self.refused("", "The mood may never depend on the applicant's nickname.\n", "I don't know what")

    def test_a_narrower_kind_is_read_through_the_wider_one(self):
        kinds = ('A notice has a wording (text).\nA warning is a kind of notice.\n'
                 'There is a warning called Red whose wording is "b".\n')
        spread = "Set Red's wording to Alice's nickname.\n"
        cases = {
            "a loop": spread + "For each notice:\n  Set Home's status to the notice's wording.\n",
            "a role": "To copy a notice:\n  Set Home's status to the notice's wording.\n" + spread + "Copy Red.\n",
            "a write by role": "To mark a notice with a word (text):\n  Set the notice's wording to the word.\n"
                               "Mark Red with Alice's nickname.\nSet Home's status to Red's wording.\n",
            "a write by loop": "For each notice:\n  Set the notice's wording to Alice's nickname.\n"
                               "Set Home's status to Red's wording.\n",
        }
        for route, body in cases.items():
            with self.subTest(route):
                self.refused(body, kinds + STATUS)

    def test_what_one_named_thing_is_told_is_not_read_from_another(self):
        other = 'There is an applicant called Bea whose nickname is "Bb", whose spend is $1 and whose tier is "gold".\n'
        told = "Set Alice's tier to Alice's nickname.\n"
        compile_source(HEAD + other + STATUS + told + "Set Home's status to Bea's tier.\n")
        for body in ("Set Home's status to Alice's tier.\n",
                     "For each applicant:\n  Set Home's status to the applicant's tier.\n",
                     "Let one be Alice.\nSet one's tier to Alice's nickname.\nSet Home's status to Bea's tier.\n",
                     "To copy an applicant:\n  Set Home's status to the applicant's tier.\nCopy Bea.\n"):
            with self.subTest(body):
                self.refused(other + STATUS + told + body, "")

    def test_or_lists_things_as_and_does(self):
        rule = "A loan's status may never depend on the applicant's spend or the applicant's nickname.\n"
        message = self.refused("Set Home's status to Alice's nickname.\n", rule)
        self.assertIn("depends on the applicant's nickname", message)
        compile_source(HEAD + rule + "Set Home's status to Alice's tier.\n")

    def test_the_old_wording_names_the_new_one(self):
        self.refused("", "A loan's status must never depend on the applicant's nickname.\n",
                     'write "may never depend on"')

    def test_routes_through_marks_groups_waits_and_relations(self):
        rows = 'The fees are charge, in that order:\n  "Al" has $1.\n  "Bo" has $2.\n'
        cases = {
            "a stored mark": ('An applicant can be flagged.\n', STATUS,
                              'If Alice\'s nickname is "Al":\n  Now Alice is flagged.\n'
                              'If Alice is flagged:\n  Set Home\'s status to "x".\n'),
            "the order of a loop": ("", STATUS.replace("status", "amount"),
                                    'For each applicant in order of nickname:\n'
                                    '  Set Home\'s amount to the applicant\'s spend.\n'),
            "how many there are": ('A tag has a word (text).\n', STATUS,
                                   'If Alice\'s nickname is "Al":\n  Let t be a new tag whose word is "a".\n'
                                   'Set Home\'s status to "{the number of tags}".\n'),
            "a total": ('A tag has a size (number).\n', STATUS,
                        'There is a tag called One whose size is 1.\nSet One\'s size to the length of Alice\'s nickname.\n'
                        'Set Home\'s status to "{the total size of all tags}".\n'),
            "a relation": ('A seeker (applicant) suits a deal (loan) when:\n  the seeker\'s nickname is "Al".\n',
                           STATUS, 'If Alice suits Home:\n  Set Home\'s status to "x".\n'),
            "a table key": (rows, STATUS.replace("status", "amount"),
                            "Set Home's amount to the fees for Alice's nickname's charge or else $0.\n"),
            "how long a wait is": ("", STATUS, "Wait for the length of Alice's nickname * 1 second.\n"
                                                'Set Home\'s status to "x".\n'),
            "a wait under a condition": ("", STATUS, 'If Alice\'s nickname is "Al":\n  Wait for 1 second.\n'
                                                      'Set Home\'s status to "x".\n'),
        }
        for route, (more, rule, body) in cases.items():
            with self.subTest(route):
                self.refused(body, more + rule)

    def test_the_same_constructs_are_allowed_when_nothing_flows(self):
        compile_source(HEAD + '''An applicant can be flagged.
A tag has a word (text).
A seeker (applicant) suits a deal (loan) when:
  the seeker's spend is $5.
The fees are charge, in that order:
  "Al" has $1.
''' + STATUS + '''If Alice's spend is $5:
  Now Alice is flagged.
If Alice is flagged:
  Set Home's status to "x".
If Alice suits Home:
  Set Home's status to "y".
If there is an applicant whose spend is $5:
  Set Home's status to "z".
Let t be a new tag whose word is "a".
Set Home's status to "{the number of tags}".
Set Home's amount to the fees for "Al"'s charge or else $0.
For each applicant in order of spend:
  Set Home's amount to the applicant's spend.
Keep Home's amount as $1 * the length of Home's status.
Wait for 1 second.
Set Home's status to "done".
''')

    def test_what_is_not_recorded_cannot_be_said_to_be_independent(self):
        self.refused('Use the system library.\nSet Home\'s status to the text of the file "b.txt".\n',
                     says="I can't tell whether")

    def test_removing_things_ordering_them_and_seeding_chance(self):
        more = 'There is an applicant called Bea whose nickname is "Bb", whose spend is $1 and whose tier is "gold".\n'
        cases = {
            "removing": 'If Alice\'s nickname is "Al":\n  Remove Bea.\nIf the number of applicants is 1:\n'
                        '  Set Home\'s status to "x".\n',
            "ordering": "Let xs be applicants in order of nickname.\nLet y be the first of xs or else Alice.\n"
                        "Set Home's status to y's tier.\n",
            "seeding": "Use the random library.\nSeed randomness from Alice's nickname.\n"
                       "Draw a whole number from 1 to 600 and let d be the result.\nSet Home's status to \"{d}\".\n",
        }
        for route, body in cases.items():
            with self.subTest(route):
                self.refused(more + body)
        compile_source(HEAD + STATUS + 'Use the random library.\nSeed randomness from Alice\'s tier.\n'
                       'Draw a whole number from 1 to 600 and let d be the result.\nSet Home\'s status to "{d}".\n')

    def test_a_failure_that_is_caught_decides_nothing_afterwards(self):
        check = ('To check an applicant:\n  If the applicant\'s nickname is "Al":\n    Fail because "no".\n')
        compile_source(HEAD + STATUS + check + 'Try:\n  Check Alice.\nIf that fails:\n  Say "no".\n'
                       'Set Home\'s status to "x".\n')
        for handler in ("Stop.", 'Fail because "still".'):
            with self.subTest(handler):
                self.refused(check + f'To go:\n  Try:\n    Check Alice.\n  If that fails:\n    {handler}\n'
                                     '  Set Home\'s status to "x".\nGo.\n')

    def test_a_rule_about_a_narrower_kind_is_not_about_a_named_thing_of_the_wider_one(self):
        kinds = ('EnglishScript 1.41.\nAn applicant has a nickname (text).\nA notice has a wording (text).\n'
                 'A warning is a kind of notice.\nThere is an applicant called Alice whose nickname is "Al".\n'
                 'There is a notice called Intro whose wording is "a".\n'
                 'There is a warning called Red whose wording is "b".\n'
                 "A warning's wording may never depend on the applicant's nickname.\n")
        compile_source(kinds + "Set Intro's wording to Alice's nickname.\n")
        for body in ("Set Red's wording to Alice's nickname.\n",
                     "For each notice:\n  Set the notice's wording to Alice's nickname.\n"):
            with self.subTest(body), self.assertRaisesRegex(EnglishError, "may never depend on"):
                compile_source(kinds + body)

    def test_a_path_through_another_call_says_that_calls_are_judged_together(self):
        echo = 'To echo a word (text), giving (text):\n  The answer is the word.\n'
        message = self.refused(echo + 'Echo "x" and let second be the result.\nSet Home\'s status to second.\n'
                               "Echo Alice's nickname and let first be the result.\nSay first.\n")
        self.assertIn('the call on line 12 counts for the others too', message)

    def test_a_rule_about_one_named_thing_says_to_write_it_about_the_kind(self):
        for rule in ("Home's status may never depend on the applicant's nickname.\n",
                     "A loan's status may never depend on Alice's nickname.\n"):
            with self.subTest(rule):
                self.refused("", rule, "every one of a kind")


class DependsOnlyThroughHelpers(unittest.TestCase):
    CUSTOMER = 'EnglishScript 1.41.\nA customer has a nickname (text), a spend (money) and a price (money).\n'

    def refused(self, body):
        with self.assertRaises(EnglishError) as caught:
            compile_source(self.CUSTOMER + body)
        self.assertIn("depends", caught.exception.message)

    def test_an_answer_that_comes_through_a_helper(self):
        self.refused('''To fee a customer, giving (money):
  If the customer's nickname is "Bob":
    The answer is $2.
  The answer is $1.
To quote a customer, giving (money):
  The answer depends only on the customer's spend.
  Fee the customer and let f be the result.
  The answer is f.
''')

    def test_a_property_written_by_a_helper(self):
        self.refused('''To mark a customer:
  If the customer's nickname is "Bob":
    Set the customer's price to $2.
To quote a customer:
  The customer's price depends only on the customer's spend.
  Mark the customer.
''')

    def test_a_subject_that_cannot_be_resolved(self):
        self.refused('''To quote a customer:
  The quote depends only on the customer's spend.
  Set the customer's price to $1 * the length of the customer's nickname.
''')

    def test_a_constant_and_a_caught_failure_are_not_dependencies(self):
        compile_source(self.CUSTOMER + '''To check a customer:
  If the customer's nickname is "Bob":
    Fail because "no".
To mark a customer:
  Set the customer's price to $2.
To quote a customer:
  The customer's price depends only on the customer's spend.
  Try:
    Check the customer.
  If that fails:
    Say "no".
  Mark the customer.
''')

    def test_a_property_written_by_a_reaction_the_verb_sets_off(self):
        program = ('A customer can be flagged.\n'
                   'Whenever a customer becomes flagged:\n  Set the customer\'s price to {VALUE}.\n'
                   'To quote a customer:\n  The customer\'s price depends only on the customer\'s spend.\n'
                   '  If the customer\'s spend is more than $1:\n    Now the customer is flagged.\n')
        self.refused(program.replace("{VALUE}", "$1 * the length of the customer's nickname"))
        compile_source(self.CUSTOMER + 'A customer is large when its spend is more than $10.\n'
                       'Whenever a customer becomes large:\n  Set the customer\'s price to the customer\'s spend.\n'
                       'To quote a customer:\n  The customer\'s price depends only on the customer\'s spend.\n'
                       '  Add $1 to the customer\'s spend.\n'
                       'A customer can be rude.\nWhenever a customer becomes rude:\n'
                       "  Set the customer's price to $1 * the length of the customer's nickname.\n")

    def test_the_claim_is_named_as_written(self):
        with self.assertRaisesRegex(EnglishError, "The customer's price also depends on"):
            compile_source(self.CUSTOMER + 'To mark a customer:\n  Set the customer\'s price to '
                           '$1 * the length of the customer\'s nickname.\nTo quote a customer:\n'
                           '  The customer\'s price depends only on the customer\'s spend.\n  Mark the customer.\n')

    def test_a_helper_that_reads_only_what_is_listed(self):
        compile_source(self.CUSTOMER + '''To fee a customer, giving (money):
  The answer is the customer's spend.
To quote a customer, giving (money):
  The answer depends only on the customer's spend.
  Fee the customer and let f be the result.
  The answer is f.
''')


class KeptAndSettledCountToo(unittest.TestCase):
    """What a "Keep" or "Whenever everything has settled" sentence works out again after a verb is part of what the
    verb's "depends only on" claim is about."""

    THINGS = ('An applicant has a tier (text), a nickname (text).\n'
              'A loan has a note (text), a fee (text), a mid (text).\n'
              'There is an applicant called Alice whose tier is "t" and whose nickname is "A".\n'
              'There is a loan called Home whose note is "" and whose fee is "" and whose mid is "".\n')

    def refused(self, top, field, source):
        verb = ('To report a loan for an applicant:\n'
                f"  The loan's {field} depends only on the loan's {field}.\n"
                "  Set Alice's tier to the applicant's nickname.\n"
                'Report Home for Alice.\n')
        with self.assertRaisesRegex(EnglishError, f"The loan's {field} also depends on {source}"):
            compile_source(self.THINGS + top + verb)

    def test_one_thing_kept(self):
        self.refused("Keep Home's note as Alice's tier.\n", "note", "the applicant's tier")
        self.refused("Keep Home's mid as Alice's tier.\nKeep Home's note as Home's mid.\n", "note", "the loan's mid")

    def test_a_reaction_to_a_kept_value(self):
        kept = "Keep Home's note as Alice's tier.\n"
        self.refused(kept + 'Whenever Home\'s note changes:\n  Set Home\'s fee to "x".\n', "fee", "the loan's note")
        self.refused(kept.replace("Home's note", "each loan's note")
                     + 'Whenever a loan\'s note changes:\n  Set the loan\'s fee to "x".\n', "fee", "the loan's note")

    def test_what_runs_once_everything_has_settled(self):
        self.refused("Whenever everything has settled:\n  Set Home's fee to Alice's tier.\n",
                     "fee", "the applicant's tier")
        self.refused("Keep Home's note as Alice's tier.\n"
                     "Whenever everything has settled:\n  Set Home's fee to Home's note.\n", "fee", "the loan's note")

    def test_a_list_kept_in_step(self):
        source = ('Use the page library.\n'
                  'An applicant has a tier (text), a nickname (text).\n'
                  'A loan has a note (text).\n'
                  'A ticket has a title (text), a panel (panel).\n'
                  'There is an applicant called Alice whose tier is "t" and whose nickname is "A".\n'
                  'There is a loan called Home whose note is "".\n'
                  'There is a panel called Shelf.\n'
                  "Inside Shelf:\n  Keep a ticket for each loan:\n    title is Alice's tier.\n"
                  'To report a loan for an applicant:\n'
                  "  The ticket's title depends only on the ticket's title.\n"
                  "  Set Alice's tier to the applicant's nickname.\n"
                  'Report Home for Alice.\n')
        with self.assertRaisesRegex(EnglishError, "The ticket's title also depends on the applicant's tier"):
            compile_source(source)


class KindNamesAcrossFiles(unittest.TestCase):
    """A rule means the kind its own file means, not one of the same name in a chapter used under another name."""

    CHAPTER = ('A memo has a line (text) and a source (text).\n'
               'There is a memo called Board whose line is "" and whose source is "s".\n'
               'To copy a memo:\n  Set the memo\'s line to the memo\'s source.\n')
    OWN = ('Use the desk chapter as Desk.\n'
           'An applicant has a nickname (text).\n'
           'A memo has a line (text).\n'
           'There is an applicant called Alice whose nickname is "Al".\n'
           'There is a memo called Mine whose line is "".\n')

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        Path(self.folder, "desk.english").write_text(self.CHAPTER, encoding="utf-8")

    def refused(self, source, says):
        with self.assertRaisesRegex(EnglishError, says):
            compile_source(source, folder=self.folder)

    def test_the_programs_own_kind_comes_first(self):
        leak = "Set Mine's line to Alice's nickname.\n"
        self.refused(self.OWN + "A memo's line may never depend on the applicant's nickname.\n" + leak,
                     "may never depend on")
        self.refused(self.OWN + "To report a memo for an applicant:\n"
                     "  Changing only the applicant's nickname may never change the memo's line.\n"
                     "  Set the memo's line to the applicant's nickname.\nReport Mine for Alice.\n",
                     "Changing only the applicant's nickname changes")

    def test_a_chapters_kind_is_named_through_the_alias(self):
        self.refused('Use the desk chapter as Desk.\n'
                     'A loan has a note (text).\nThere is a loan called Home whose note is "".\n'
                     "A loan's note may never depend on a Desk's memo's source.\n"
                     "In Desk, copy Desk's Board.\nSet Home's note to Desk's Board's line.\n", "may never depend on")

    def test_a_variable_is_the_one_of_the_rules_own_file(self):
        Path(self.folder, "count.english").write_text("Let the tally be 7.\n", encoding="utf-8")
        program = ("Use the count chapter as Count.\nA crate has a weight (number).\n"
                   "There is a crate called Amber whose weight is 1.\nLet the tally be 4.\n"
                   "A crate's weight may never depend on {}.\nSet Amber's weight to {}.\n")
        for named, read, other in (("the tally", "the tally", "Count's tally"),
                                   ("Count's tally", "Count's tally", "the tally")):
            self.refused(program.format(named, read), "may never depend on")
            compile_source(program.format(named, other), folder=self.folder)
        Path(self.folder, "rule.english").write_text(
            "A box has a size (number).\nThere is a box called Tin whose size is 1.\nLet the tally be 7.\n"
            "A box's size may never depend on the tally.\n"
            "To fill a box to a level (number):\n  Set the box's size to the level.\n", encoding="utf-8")
        filled = "Use the rule chapter as Rule.\nLet the tally be 4.\nIn Rule, fill Rule's Tin to {}.\n"
        self.refused(filled.format("Rule's tally"), "may never depend on")
        compile_source(filled.format("the tally"), folder=self.folder)

    def test_a_variable_named_through_an_alias_keeps_its_marks(self):
        crate = "A crate has a weight (number).\nThere is a crate called Amber whose weight is 1.\n"
        for made, plain, says in (
                ("Imagine guess (number):\n  The answer is 9.\n", "guess", "imagined"),
                ("A box has a private size (number).\nThere is a box called Tin whose size is 9.\n"
                 "Let the guess be Tin's size.\n", "the guess", "private")):
            Path(self.folder, "guess.english").write_text(made, encoding="utf-8")
            for use, named in (("Use the guess chapter.\n", plain),
                               ("Use the guess chapter as Desk.\n", "Desk's guess")):
                self.refused(use + crate + f"Set Amber's weight to {named}.\n", says)
                self.refused(use + crate + f"If {named} is 9, set Amber's weight to 2.\n", says)
                compile_source(use + f"Say {named}.\n", folder=self.folder)


if __name__ == "__main__":
    unittest.main()
