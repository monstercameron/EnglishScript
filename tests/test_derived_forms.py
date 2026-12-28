import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError


TYPES = '''A profile has:
  A score (number).
  A summary (text).

A review has:
  A subject (profile).

To work out the author (profile) of a review:
  The answer is the review's subject.

To work out the report (text) of a review:
  The answer is "Reviewed".

There is a profile called Research Lead whose score is 12 and whose summary is "Stored".
There is a review called Annual Audit whose subject is Research Lead.
'''
HEADERS = ("", "Use structured English.\n")


def said(source):
    output = []
    compile_source(source).run(out=output.append)
    return output


class TestWorkedOutValuesOfAThing(unittest.TestCase):
    def check(self, program, expected):
        for header in HEADERS:
            with self.subTest(header):
                self.assertEqual(said(header + TYPES + program), expected)

    def test_reads_through_a_path_and_changes_the_stored_end(self):
        self.check('''Say "{Annual Audit's author's score}".
Set Annual Audit's author's score to 7.
Say "{Research Lead's score}".
''', ["12", "7"])

    def test_reads_after_an_article(self):
        self.check('''Let the chosen review be Annual Audit.
Say "{the chosen review's author}".
''', ["Research Lead"])

    def test_the_name_is_the_owners_as_a_property_name_is(self):
        self.check('''An office has a report (text).
There is an office called Annex whose report is "Stored".
Say Annual Audit's report.
Say Annex's report.
Say the report of Annual Audit.
Say the report of Annex.
Let author be 3.
Say author.
''', ["Reviewed", "Stored", "Reviewed", "Stored", "3"])

    def test_the_word_alone_means_the_kind(self):
        self.check('''A badge has a colour (text).
There is a badge called Boulder whose colour is "grey".
To work out the badge (text) of a review:
  The answer is "won".
For each badge:
  Say the badge's colour.
Say the badge of Annual Audit.
Say Annual Audit's badge.
''', ["grey", "won", "won"])

    def test_one_kind_cannot_own_both(self):
        types = TYPES.replace("  A subject (profile).\n", "  A subject (profile).\n  A report (text).\n")
        for header in HEADERS:
            with self.subTest(header), self.assertRaisesRegex(EnglishError, "report"):
                compile_source(header + types)
    def test_the_owner_chooses_between_a_property_and_a_library_value(self):
        program = ('Use the page and system libraries.\n'
                   'There is a router called Site whose path is "/home".\n'
                   'Say the path of "leaf" under "folder".\n'
                   "Say Site's path.\n"
                   'Say the path of Site.\n')
        self.assertEqual(said(program)[:3], ["folder/leaf", "/home", "/home"])


if __name__ == "__main__":
    unittest.main()
