import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from englishscript import EnglishError, compile_source, prove_source
from englishscript import _generators
from englishscript._generators import PullStream


class GeneratorTests(unittest.IsolatedAsyncioTestCase):
    def run_source(self, source):
        output = []
        compile_source(source).run(out=output.append)
        return output

    def test_explicit_values_are_pulled_in_order(self):
        source = '''To produce letters, giving each (text):
  Give the next value "A".
  Give the next value "B".
  Give the next value "C".
For each letter in produce letters:
  Say the letter.
'''
        self.assertEqual(self.run_source(source), ["A", "B", "C"])

    def test_generator_can_lazily_walk_an_existing_list(self):
        source = '''Let letters be a list of "A", "B", and "C".
To produce letters, giving each (text):
  For each letter in letters:
    Give the next value the letter.
For each letter in produce letters:
  Say the letter.
'''
        self.assertEqual(self.run_source(source), ["A", "B", "C"])

    def test_generator_loop_preserves_position_binding(self):
        source = '''Let letters be a list of "A", "B", and "C".
To produce positions, giving each (number):
  For each letter at place in letters:
    Give the next value place.
For each position in produce positions:
  Say the position.
'''
        self.assertEqual(self.run_source(source), ["1", "2", "3"])

    def test_generator_gives_a_limited_number_of_values(self):
        source = '''Let letters be a list of "A" and "B".
To produce letters, giving each (text):
  For each letter in letters:
    Give the next value the letter.
For each letter in produce letters:
  Say the letter.
'''
        output = []
        with patch.object(_generators, "MAX_GENERATOR_VALUES", 1):
            with self.assertRaises(EnglishError) as caught:
                compile_source(source).run(out=output.append)
        self.assertEqual(output, ["A"])
        self.assertEqual(caught.exception.key, "loop_form")

    def test_stop_does_not_fetch_the_next_value(self):
        source = '''To produce numbers, giving each (number):
  Give the next value 1.
  Give the next value 1 / 0.
For each item in produce numbers:
  Say the item.
  Stop repeating.
'''
        self.assertEqual(self.run_source(source), ["1"])

    def test_generator_may_read_an_external_file_lazily(self):
        source = '''To read lines, giving each (text):
  For each line in the lines of the file "notes.txt":
    Give the next value the line.
For each line in read lines:
  Say the line.
'''
        compile_source(source)

    def test_generator_may_keep_local_state(self):
        source = '''To produce values, giving each (number):
  Let count be 0.
  Set count to the count + 1.
  Give the next value the count.
For each item in produce values:
  Say the item.
'''
        compile_source(source)

    def test_generator_cannot_mutate_global_state(self):
        source = '''Let the total be 0.
To produce numbers, giving each (number):
  Set the total to the total + 1.
  Give the next value the total.
For each item in produce numbers:
  Say the item.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "loop_form")
        self.assertIn("cannot change world state", caught.exception.message)

    def test_generator_cannot_hide_transitive_global_writes(self):
        source = '''Let the total be 0.
To change total:
  Set the total to the total + 1.
To produce numbers, giving each (number):
  Change total.
  Give the next value the total.
For each item in produce numbers:
  Say the item.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "loop_form")
        self.assertIn("cannot change world state", caught.exception.message)

    def test_generator_cannot_record_an_attributed_claim(self):
        source = '''A package can be delivered.
A package has a delivery status (text).
A participant has a private secret (text).
Let the parcel be a new package whose delivery status is "pending".
Let the customer be a new participant whose secret is "classified".
To produce labels, giving each (text):
  According to the customer, the parcel is delivered.
  Give the next value "label".
For each label in produce labels:
  Say the label.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "loop_form")
        self.assertIn("cannot change world state", caught.exception.message)

    def test_generator_cannot_hide_an_attributed_claim_in_a_helper(self):
        source = '''A package can be delivered.
A package has a delivery status (text).
A participant has a private secret (text).
Let the parcel be a new package whose delivery status is "pending".
Let the customer be a new participant whose secret is "classified".
To claim delivery:
  According to the customer, the parcel is delivered.
To produce labels, giving each (text):
  Claim delivery.
  Give the next value "label".
For each label in produce labels:
  Say the label.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "loop_form")
        self.assertIn("cannot change world state", caught.exception.message)

    def test_generator_cannot_hide_transitive_external_writes(self):
        source = '''To save labels:
  Write "hidden" to the file "labels.txt".
To produce labels, giving each (text):
  Save labels.
  Give the next value "label".
For each label in produce labels:
  Say the label.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "loop_form")
        self.assertIn("external effect", caught.exception.message)

    def test_generator_cannot_wait_for_listener_answers(self):
        source = '''To produce answers, giving each (text):
  Ask the model "Question?" and let result (text) be the reply.
  Give the next value the result.
For each item in produce answers:
  Say the item.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "loop_form")
        self.assertIn("cannot wait for an answer", caught.exception.message)

    def test_stream_closes_on_exhaustion(self):
        source = '''To produce letters, giving each (text):
  Give the next value "A".
For each letter in produce letters:
  Say the letter.
'''
        closed = []
        original = PullStream.close

        def close(stream):
            closed.append(stream)
            original(stream)

        with patch.object(PullStream, "close", close):
            self.assertEqual(self.run_source(source), ["A"])
        self.assertTrue(closed)
        self.assertTrue(all(stream.closed and stream.frame is None for stream in closed))

    def test_stream_closes_on_producer_error(self):
        source = '''To produce numbers, giving each (number):
  Give the next value 1.
  Give the next value 1 / 0.
For each item in produce numbers:
  Say the item.
'''
        closed = []
        original = PullStream.close

        def close(stream):
            closed.append(stream)
            original(stream)

        with patch.object(PullStream, "close", close):
            with self.assertRaises(EnglishError):
                self.run_source(source)
        self.assertTrue(closed)
        self.assertTrue(all(stream.closed and stream.frame is None for stream in closed))

    def test_stream_closes_when_consumer_stops(self):
        source = '''To produce letters, giving each (text):
  Give the next value "A".
  Give the next value "B".
For each letter in produce letters:
  Say the letter.
  Stop repeating.
'''
        closed = []
        original = PullStream.close

        def close(stream):
            closed.append(stream)
            original(stream)

        with patch.object(PullStream, "close", close):
            self.assertEqual(self.run_source(source), ["A"])
        self.assertTrue(closed)
        self.assertTrue(all(stream.closed and stream.frame is None for stream in closed))

    async def test_stream_closes_when_async_consumer_is_cancelled(self):
        source = '''Let letters be a list of "A", "B", and "C".
To produce letters, giving each (text):
  For each letter in letters:
    Give the next value the letter.
For each letter in produce letters:
  Ask the model "Describe this letter." about the letter and let description (text) be the reply.
'''
        entered = asyncio.Event()
        async def model(*args):
            entered.set()
            await asyncio.Future()
        closed = []
        original = PullStream.close
        def close(stream):
            closed.append(stream)
            original(stream)
        with patch.object(PullStream, "close", close):
            task = asyncio.create_task(compile_source(source).run_async(model=model))
            await entered.wait()
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertTrue(closed)
        self.assertTrue(all(stream.closed and stream.frame is None for stream in closed))

    def test_generator_yielding_private_data_cannot_be_said(self):
        source = '''A note has a private body (text).
There is a note called Secret whose body is "hidden".
To expose notes, giving each (text):
  For each note:
    Give the next value the note's body.
For each line in expose notes:
  Ask the model "Summarize this note." about the line and let summary (text) be the reply.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "privacy")

    def test_hidden_generator_effects_break_no_effect_promises(self):
        source = '''To produce labels, giving each (text):
  Write "hidden" to the file "labels.txt".
  Give the next value "label".
To consume:
  This verb produces no external effects.
  For each label in produce labels:
    Say the label.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("files", caught.exception.message.lower())

    def test_system_three_does_not_assume_a_generator_yield(self):
        source = '''To produce numbers, giving each (number):
  Give the next value 0.
For each item in produce numbers:
  In every case, item is 0.
'''
        results, _, _ = prove_source(source)
        self.assertNotEqual([result.status for result in results], ["holds"])

    def test_stream_source_cannot_be_consumed_at_the_same_time(self):
        source = '''To produce numbers, giving each (number):
  Give the next value 1.
For each item in produce numbers at the same time:
  Say the item.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "loop_form")

    def test_a_value_can_be_given_inside_choices_and_nested_loops(self):
        source = '''To count to a limit (number), giving each (number):
  Let the step be 0.
  While the step is less than the limit:
    Add 1 to the step.
    If the step is divisible by 3:
      Skip this round.
    Otherwise if the step is 5:
      Repeat 2 times:
        Give the next value the step.
    Otherwise:
      Give the next value the step * 10.
  Give the next value 0.
For each item in count to 7:
  Say the item.
'''
        self.assertEqual(self.run_source(source), ["10", "20", "40", "5", "5", "70", "0"])

    def test_stop_ends_the_stream(self):
        source = '''To produce numbers, giving each (number):
  Let the steps be a list of 1, 2, 3 and 4.
  For each step in the steps:
    If the step is 3:
      Stop.
    Give the next value the step.
For each item in produce numbers:
  Say the item.
'''
        self.assertEqual(self.run_source(source), ["1", "2"])

    def test_give_is_refused_where_the_work_cannot_pause(self):
        source = '''To produce numbers, giving each (number):
  Try:
    Give the next value 1.
  If that fails:
    Say "failed".
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "loop_form")
        self.assertIn('inside "Try:"', caught.exception.message)

    def test_a_choice_made_on_private_data_makes_the_stream_private(self):
        source = '''A note has a private body (text).
There is a note called Secret whose body is "hidden".
To expose notes, giving each (text):
  For each note in notes:
    If the note's body is "hidden":
      Give the next value "yes".
For each line in expose notes:
  Ask the model "Summarize this." about the line and let summary (text) be the reply.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "privacy")

    def test_stopping_early_on_private_data_makes_the_stream_private(self):
        for early in ("""  If Secret's body is "hidden":
    Stop.
  Give the next value "no".
""", """  Give the next value "no".
  For each note in notes:
    If the note's body is "hidden":
      Stop.
"""):
            source = f'''A note has a private body (text).
There is a note called Secret whose body is "hidden".
To expose notes, giving each (text):
{early}For each line in expose notes:
  Ask the model "Hello." about the line and let summary (text) be the reply.
'''
            with self.subTest(early=early), self.assertRaises(EnglishError) as caught:
                compile_source(source)
            self.assertEqual(caught.exception.key, "privacy")

    def read_rows(self, content, consumer):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "big.csv"
            path.write_bytes(content)
            source = f'''To read rows from a path (text), giving each (text):
  For each line at place in the lines of the file path:
    If the place is more than 1:
      Give the next value the line.
Let the source be "{path}".
Let the count be 0.
{consumer}'''
            return self.run_source(source)

    def test_a_long_file_is_read_a_line_at_a_time(self):
        rows = b"name\r\n" + b"".join(b"row %d\n" % n for n in range(150_000)) + b"\nlast"
        consumer = '''For each row in read rows from the source:
  Add 1 to the count.
  If the count is 2:
    Say the row.
    Stop repeating.
Set the count to 0.
For each row in read rows from the source:
  Add 1 to the count.
  If the count is more than 150,000:
    Say "[{the row}]".
'''
        with patch("englishscript.compiler.read_file", side_effect=AssertionError("read whole file")):
            self.assertEqual(self.read_rows(rows, consumer), ["row 1", "[]", "[last]"])

    def test_a_file_that_changes_while_it_is_read_is_refused(self):
        consumer = '''Try:
  For each row in read rows from the source:
    Say the row.
    Write "more" to the file the source.
If that fails:
  Say the problem.
'''
        output = self.read_rows(b"name\na\nb\n", consumer)
        self.assertEqual(output[-1].endswith("changed while it was being read."), True, output)

    def test_existing_list_iteration_is_unchanged(self):
        source = '''Let letters be a list of "A", "B", and "C".
For each letter in letters:
  Say the letter.
'''
        self.assertEqual(self.run_source(source), ["A", "B", "C"])


if __name__ == "__main__":
    unittest.main()
