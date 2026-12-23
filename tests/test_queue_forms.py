import unittest

from englishscript import compile_source
from englishscript._queue_forms import lower


class QueueFormsTests(unittest.TestCase):
    def test_lowering_preserves_fifo_duplicates_and_empty_queue(self):
        proposed = '''A ledger has some lines (queue of text).
Let lines (queue of text) be an empty queue of text.
Add "same" to the back of lines.
Add "same" to the back of lines.
Take the first of lines as first line.
If lines starts with "same":
  Say "fifo".
Take the first of lines as second line.
Say "{first line},{second line}|{the number of items in lines}".
Let empty lines (queue of text) be an empty queue of text.
Try:
  Take the first of empty lines as absent.
If that fails:
  Say "empty".
Say the number of items in empty lines.
'''
        lowered = lower(proposed)
        self.assertIn("A ledger has some lines (list of text).", lowered)
        self.assertIn('Add "same" to lines.', lowered)
        self.assertIn('Let first line be item 1 of lines or else fail because "Cannot take from an empty queue.".', lowered)
        self.assertIn('Remove the first item from lines.', lowered)
        program = compile_source(lowered)
        output = []
        program.run(output.append)
        self.assertEqual(output, ["fifo", "same,same|0", "empty", "0"])

    def test_indentation_and_non_queue_lines_are_preserved(self):
        self.assertEqual(
            lower('If ready:\n  Add line to the back of Ledger\'s pending entries.\nSay "ok".\n'),
            'If ready:\n  Add line to Ledger\'s pending entries.\nSay "ok".\n',
        )

    def test_starts_with_reads_a_list_by_its_first_item_and_a_text_by_its_letters(self):
        output = []
        compile_source('''Use structured English.
Let the saying be "the fox".
If the saying starts with "the":
  Say "text".
Let names (queue of text) be an empty queue of text.
If names starts with "Ann":
  Say "wrong".
Add "Ann" to the back of names.
If names starts with "Ann" and the saying starts with "t":
  Say "list".
If names starts with "A":
  Say "wrong".
''').run(output.append)
        self.assertEqual(output, ["text", "list"])

    def test_quotes_and_object_defaults_are_not_queue_predicates(self):
        source = '''A ledger starts with no author and an empty queue of pending entries.
Say "A queue of text starts with none".
'''
        self.assertEqual(lower(source), '''A ledger starts with no author and an empty list of pending entries.
Say "A queue of text starts with none".
''')


if __name__ == "__main__":
    unittest.main()
