import unittest

from englishscript import EnglishError, compile_source

BOOKS = ('A member has some fines (money).\n'
         'A member starts with some fines of $0.\n'
         'A book has a title (text) and a borrower (member, if any).\n'
         'There is a member called Ann.\n'
         'There is a book called dune whose title is "Dune".\n')
CHORES = ('A member has a turns count (number).\n'
          'A member starts with a turns count of 0.\n'
          'A chore has a taker (member, if any).\n'
          'There is a member called Ann.\n'
          'There is a chore called dishes.\n')
TIDES = ('A tide has a historical height (number).\n'
         'There is a tide called dawn whose height is 4.2.\n')
VOTES = ('A candidate is one of Ada or Alan.\n'
         'A voter has a choice (candidate, if any).\n'
         'A voter can be voted.\n'
         'There is a voter called Sam.\n'
         'Let the votes be an empty map from candidate to number.\n')


def said(text, **run):
    lines = []
    compile_source(text).run(out=lines.append, **run)
    return lines


class FirstTries(unittest.TestCase):
    def refused(self, text, *expected):
        with self.assertRaises(EnglishError) as caught:
            compile_source(text)
        shown = caught.exception.render()
        for part in expected:
            self.assertIn(part, shown)
        return caught.exception


class Library(FirstTries):
    def test_how_a_property_is_described(self):
        self.refused('A member has some fines (money).\nA book has a borrower (member) if any.\n', '"if any" goes inside the brackets')
        self.refused('A member has some fines (money) = $0.\n', "A starting value is a sentence of its own")
        self.refused('A member has some fines (money).\nA member starts with fines of $0.\n', '"some fines"')

    def test_how_a_property_is_said(self):
        self.refused(BOOKS + 'Say Ann.fines.\n', 'writes "Ann\'s fines", not "Ann.fines"')
        self.refused(BOOKS + 'Let emma be a new book with title "Emma".\n', 'given with "whose"')
        self.refused(BOOKS + 'Undo the last step.\n', "puts back a step that was given a name")

    def test_a_property_without_its_owner(self):
        self.refused(BOOKS + 'To lend a book to a member:\n  Set the borrower to the member.\n',
                     '"borrower" is a property, so say whose it is')


class VotingBooth(FirstTries):
    def test_maps_from_another_language(self):
        self.refused(VOTES + 'Let the totals be {"a": 1}.\n', "empty map from text to number")
        self.refused(VOTES + 'Say votes[Ada].\n', "the entry for")
        self.refused(VOTES + 'For each pick in the votes:\n  Say the pick.\n', "gone through by its keys")
        self.refused(VOTES + 'For each name in votes:\n  Say "x".\n', "already has a meaning")

    def test_a_state_is_not_something_a_thing_has(self):
        self.refused(VOTES + 'If Sam has voted:\n  Say "no".\n', 'write "is voted"')

    def test_a_stated_fact_names_itself(self):
        self.refused(VOTES + 'The winner is Ada.\n', "Let the winner be")

    def test_what_is_missing_is_said_with_its_remedy(self):
        self.refused(VOTES + 'A ballot box has a count (number).\nA judge has a pick (candidate).\n'
                     'There is a judge called Jo.\n', 'without one, describe it as "pick (candidate, if any)"')
        self.refused(VOTES + 'To cast ballot by a voter:\n  Say "x".\nTo cast a paper by a voter:\n  Say "y".\n',
                     'a name ends where "a" or "an" begins')
        self.refused(VOTES + 'Say "Winner: " + Ada.\n', 'Say "')


class Dates(FirstTries):
    def test_a_date_written_bare_is_offered_in_quotes(self):
        for written in ("1 March 2026", "1st March 2026", "March 1, 2026", "2026-03-01"):
            with self.subTest(written):
                error = self.refused(f'Say {written}.\n', 'the date "2026-03-01"')
                self.assertEqual(error.fix_text, 'Say the date "2026-03-01".')
        self.refused('A tide has a day (date).\nThere is a tide called dawn whose day is "2026-03-01".\n',
                     'Write: the date "2026-03-01"')


class TideTable(FirstTries):
    def test_history_needs_no_date_phrase_elsewhere(self):
        self.assertEqual(said(TIDES + 'Say dawn\'s height.\n'), ["4.2"])
        self.assertEqual(said(TIDES + 'Set dawn\'s height to 4.5, effective on the date "2026-03-02".\n'
                              'For each entry in the history of dawn\'s height:\n  Say the entry\'s value.\n'),
                         ["4.5"])

    def test_a_correction_needs_its_date(self):
        self.refused(TIDES + 'Correct dawn\'s height to 4.7.\n', "needs an effective date",
                     "Correct dawn's height to 4.7, effective on")

    def test_a_refused_reading_shows_the_line_written(self):
        self.refused(TIDES + 'Set dawn\'s height to 4.5, effective on the date "2026-03-02".\n'
                     'Say the history of dawn\'s height.\n', "the history of dawn's height is a list", "line 4",
                     "Say the history of dawn's height.")


class Quiz(FirstTries):
    def test_how_a_reply_is_named(self):
        error = self.refused('Ask "How old?" and call the answer the age.\n', "A reply is named with")
        self.assertEqual(error.fix_text, 'Ask "How old?" and let the age be the reply.')
        self.refused('Ask the model whether it rains.\n', "A model is asked a question in quotes")
        self.refused('If the model says yes:\n  Say "y".\n', '"Ask the model" sentence gave it')


class KitchenRota(FirstTries):
    def test_words_from_another_language(self):
        claim = CHORES + 'To claim a chore (chore) for a member (member):\n'
        error = self.refused(claim + '  If the chore\'s taker is not None:\n    Say "x".\n', 'Write "nothing"')
        self.assertEqual(error.fix_text.strip(), "If the chore's taker is not nothing:")
        error = self.refused(claim + '  Raise "taken".\n', 'Fail because "taken"')
        self.assertEqual(error.fix_text.strip(), 'Fail because "taken".')
        self.refused(claim + '  Increase the member\'s turns count by 2.\n', "Add 2 to the member's turns count.")

    def test_how_things_and_optional_properties_are_written(self):
        self.refused(CHORES + 'There are members Ben and Cat.\n', "Things are made one at a time")
        error = self.refused('A chore has a note (text, optional).\n', '"if any"')
        self.assertEqual(error.fix_text, "A chore has a note (text, if any).")


class MissingCases(FirstTries):
    SIZES = 'A size is one of small, medium or large.\n'

    def test_a_verb_names_the_cases_it_lacks(self):
        error = self.refused(self.SIZES + 'To work out the cost (money) of a size (size):\n'
                             '  Depending on the size:\n'
                             '    For small:\n'
                             '      The answer is $1.\n',
                             '"Depending on the size" has no case for medium or large',
                             "For medium:", "For large:", '"Otherwise:"')
        self.assertEqual(error.line.number, 3)

    def test_a_number_can_only_be_finished_with_otherwise(self):
        self.refused('To work out the word (text) of a count (number):\n'
                     '  Depending on the count:\n'
                     '    For 1:\n'
                     '      The answer is "one".\n', 'has no "Otherwise"')

    def test_covering_every_case_offers_the_lines(self):
        self.refused(self.SIZES + 'Let the pick be large.\n'
                     'Depending on the pick, covering every case:\n'
                     '  For small:\n'
                     '    Say "s".\n', "medium and large", "For medium:", "For large:")


if __name__ == "__main__":
    unittest.main()
