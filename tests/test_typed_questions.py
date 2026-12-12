import unittest

from englishscript import EnglishError, compile_source


class TypedQuestions(unittest.TestCase):
    def run_with(self, source, *inputs):
        replies = iter(inputs)
        prompts, said = [], []
        def reply(prompt):
            prompts.append(prompt)
            return next(replies)
        compile_source(source).run(said.append, reply)
        return prompts, said

    def test_short_and_full_question_share_validation(self):
        full = 'Ask "Width?" and let the width (number) be the reply.\nSay width.'
        short = 'Ask "Width?" for the width (number).\nSay width.'
        expected = self.run_with(full, "none", "5")
        self.assertEqual(self.run_with(short, "none", "5"), expected)
        self.assertEqual(expected[0], ["Width?", "Width?"])

    def test_typed_record_collection_rejects_invalid_shape(self):
        source = '''A point is a record with a left offset (number) and a height (number).
Ask "Series" for samples (list of points) as JSON.
For each sample in samples:
  Say sample's left offset.
'''
        prompts, said = self.run_with(source, "broken", '[{"height":1}]', '[{"left offset":9,"height":1}]')
        self.assertEqual(len(prompts), 3)
        self.assertEqual(said[-1], "9")
        self.assertNotIn("broken", "".join(said))

    def test_zero_false_and_empty_are_data(self):
        source = '''Ask "Count" for total (number) as JSON.
Ask "Active" for enabled (yes or no) as JSON.
Ask "Labels" for labels (list of text) as JSON.
Say total.
Say enabled.
Say the number of items in labels.
'''
        self.assertEqual(self.run_with(source, "0", "false", "[]")[1], ["0","no","0"])

    def test_field_lists_preserve_the_original_constructor_and_copy(self):
        code = '''A reading is a record with a code (text), a low (number) and a high (number).
Let original be a reading whose code is "sample", low is 1, and high is 9.
Let changed be a copy of original whose low is 3, and high is 7.
Say the json of original.
Say the json of changed.
'''
        old = code.replace(", low is", ", whose low is").replace(", and high is", ", and whose high is")
        self.assertEqual(self.run_with(code), self.run_with(old))

    def test_bad_fields_and_unsupported_replies_still_fail(self):
        prefix = 'A span is a record with a start (number) and a finish (number).\n'
        for sentence in ('Let interval be a span whose start is 1, start is 2, and finish is 3.',
                         'Let interval be a span whose start is 1, finish is "two".',
                         'Let interval be a span whose start is 1, length is 2.',
                         'Ask "Span" for interval (span).',
                         'Ask "Span" for interval (span) as text.'):
            with self.subTest(sentence=sentence), self.assertRaises(EnglishError):
                compile_source(prefix + sentence)
