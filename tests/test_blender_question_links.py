import unittest

from englishscript import EnglishError, compile_source


def said(source):
    out = []
    compile_source(source).run(out=out.append, simulated=True, seed=1)
    return out


class TheLinkingWordsOfAQuestion(unittest.TestCase):
    def test_a_value_can_come_straight_after_the_verb(self):
        self.assertEqual(said('''Who paid on a day (date)?
  Answer with text.
  The answer is "Ann".

Say whoever paid on the date "2025-01-01".
'''), ['Ann'])
        self.assertEqual(said('''Who reads from a place (text)?
  Answer with text.
  The answer is place.

Say whoever reads from "York".
'''), ['York'])

    def test_a_word_no_verb_heading_links_with_is_refused_before_it_is_misread(self):
        with self.assertRaises(EnglishError) as refused:
            compile_source('''Who underpays a member in a genre (text)?
  Answer with text.
  The answer is "x".
''')
        self.assertIn('follows a linking word', str(refused.exception))


if __name__ == '__main__':
    unittest.main()
