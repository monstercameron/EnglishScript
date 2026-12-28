"""What a list kept in step reads counts against the property it is written in, not against every property."""

import unittest

from englishscript import EnglishError, compile_source

PROGRAM = ('Use the page library.\n'
           'An applicant has a tier (text), a nickname (text).\n'
           'A loan has a note (text).\n'
           'A ticket has a title (text), a tag (text), a panel (panel), a size (number).\n'
           'There is an applicant called Alice whose tier is "t" and whose nickname is "A".\n'
           'There is a loan called Home whose note is "n".\n'
           'There is a panel called Shelf.\n')
TAG = "A ticket's tag may never depend on the applicant's tier.\n"
NOTE = "A loan's note may never depend on the applicant's tier.\n"


def keep(title='"b"', tag='"a"', loans="each loan", size="1"):
    return (f"Inside Shelf:\n  Keep a ticket for {loans}:\n    title is {title}.\n    tag is {tag}.\n"
            f"    size is {size}.\n")


def read(what):
    return f"To show:\n  For each ticket:\n    Set Home's note to the ticket's {what}.\nShow.\n"


class EachPropertyOfAKeptListHasItsOwnSources(unittest.TestCase):
    def accepted(self, body):
        compile_source(PROGRAM + body)

    def refused(self, body, claim="ticket's tag"):
        with self.assertRaisesRegex(EnglishError, f"The {claim} depends on the applicant's tier"):
            compile_source(PROGRAM + body)

    def test_another_property_that_reads_it_does_not_count(self):
        self.accepted(TAG + keep(title="Alice's tier"))
        self.accepted(NOTE + keep(title="Alice's tier") + read("tag"))

    def test_the_property_itself_counts(self):
        self.refused(TAG + keep(tag="Alice's tier"))
        self.refused(NOTE + keep(title="Alice's tier") + read("title"), "loan's note")
        self.refused(NOTE + keep(tag="Alice's tier") + read("tag"), "loan's note")

    def test_what_is_later_put_where_the_property_reads_counts(self):
        self.refused(TAG + keep(tag="the loan's note") + "Set Home's note to Alice's tier.\n")

    def test_what_decides_which_things_there_are_counts_for_each_property(self):
        picked = keep(loans="each loan where its note is Alice's tier")
        self.refused(TAG + picked)
        self.refused(NOTE + picked + read("tag"), "loan's note")

    def test_a_property_that_breaks_a_rule_stops_what_comes_after(self):
        rule = "A ticket's size is never less than 1.\n"
        later = 'Set Home\'s note to "later".\n'
        self.refused(NOTE + rule + keep(size="the length of Alice's tier") + later, "loan's note")
        self.accepted(NOTE + keep(size="the length of Alice's tier") + later)


if __name__ == "__main__":
    unittest.main()
