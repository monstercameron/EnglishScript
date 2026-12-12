import unittest

from englishscript import compile_source
from englishscript._derived_forms import lower
from englishscript._structured import unfold


class TestDerivedForms(unittest.TestCase):
    def setUp(self):
        self.types = unfold('''
Use structured English.

A profile has:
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
''')

    def test_computed_path_reads_and_mutable_terminal_field(self):
        chapter = unfold('''
Use structured English.

Say "{Annual Audit's author's score}".
Set Annual Audit's author's score to 7.
Say "{Research Lead's score}".
''')
        program = compile_source(lower(self.types) + lower(chapter))
        output = []
        program.run(out=output.append)
        self.assertEqual(output, ["12", "7"])

    def test_article_owner_phrase_is_lowered(self):
        source = 'Say "{the chosen review\'s author}".\n'
        output = []
        compile_source(lower(self.types) + 'Let the chosen review be Annual Audit.\n' + source).run(output.append)
        self.assertEqual(output, ["Research Lead"])

    def test_computed_and_stored_names_are_scoped_to_their_owner(self):
        source = self.types + """
An office has a report (text).
There is an office called Annex whose report is "Stored".
Say Annual Audit's report.
Say Annex's report.
"""
        output = []
        compile_source(lower(source)).run(out=output.append)
        self.assertEqual(output, ["Reviewed", "Stored"])

    def test_no_computed_declarations_leaves_source_unchanged(self):
        source = 'Say "{Office\'s capacity}".\n'
        self.assertEqual(lower(source, "An office has a capacity (number).\n"), source)


if __name__ == "__main__":
    unittest.main()
