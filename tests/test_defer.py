import asyncio
import unittest

from englishscript import EnglishError, compile_source, prove_source
from englishscript._defer import _check_cleanup
from englishscript.lexer import read_source


class DeferredCleanupTests(unittest.TestCase):
    def test_success_runs_defers_last_in_first_out(self):
        source = '''Before leaving:
  Say "first".
Say "body".
Before leaving:
  Say "second".
Say "end".
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["body", "end", "second", "first"])

    def test_loop_round_leaves_its_own_deferred_scope(self):
        source = '''Let values be an empty list of text.
Repeat 3 times:
  Before leaving:
    Add "closed" to values.
  Say "round".
Say values joined with ",".
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["round", "round", "round", "closed,closed,closed"])

    def test_answer_exit_runs_cleanup(self):
        source = '''To work out the doubled (number) of a n (number):
  If yes is yes:
    Before leaving:
      Fail because "cleanup ran".
    The answer is 7.
  The answer is 8.
Try:
  Let result be the doubled of 1.
If that fails:
  Say "cleanup ran".
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["cleanup ran"])

    def test_failed_work_keeps_effects_visible_to_cleanup(self):
        source = '''Let count be 0.
Before leaving:
  Say count.
Add 1 to count.
Fail because "primary failed".
'''
        output = []
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(out=output.append)
        self.assertIn("primary failed", caught.exception.message)
        self.assertEqual(output, ["1"])

    def test_cleanup_failure_preserves_the_primary_failure(self):
        source = '''Before leaving:
  Fail because "cleanup failed".
Fail because "primary failed".
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(out=lambda _: None)
        self.assertIn("primary failed", caught.exception.message)
        self.assertIsInstance(caught.exception.__cause__, EnglishError)
        self.assertIn("cleanup failed", caught.exception.__cause__.message)

    def test_end_program_does_not_run_cleanup(self):
        source = '''Before leaving:
  Say "closed".
End the program.
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, [])

    def test_recoverable_failure_runs_cleanup_before_it_escapes(self):
        source = '''Try:
  Before leaving:
    Say "closed".
  Fail because "failed work".
If that fails:
  Say "caught".
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["closed", "caught"])

    def test_untrusted_comment_cannot_enable_internal_cleanup_semantics(self):
        source = '''Try:
  End the program.
Either way: # __englishscript_defer__
  Say "closed".
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, [])

    def test_cleanup_is_visible_to_proofs(self):
        source = '''Let count be 0.
If yes is yes:
  Before leaving:
    Set count to 1.
  In every case, count is 0.
In every case, count is 1.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds", "holds"])

    def test_cleanup_failure_points_to_original_source_line(self):
        source = 'Before leaving:\n  Close the sealed file.\nSay "after".\n'
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.line.number, 2)
        self.assertEqual(caught.exception.line.text.strip(), "Close the sealed file.")

    def test_cleanup_refuses_nonlocal_control_exits(self):
        for exit_sentence in ("Stop.", "Stop repeating.", "The answer is 1.",
                              "Skip this round.", "End the program."):
            source = f"Before leaving:\n  {exit_sentence}\nSay \"after\".\n"
            with self.subTest(exit_sentence=exit_sentence), self.assertRaises(EnglishError):
                compile_source(source)

    def test_cleanup_exit_detection_uses_control_syntax_not_prefix_words(self):
        for sentence in ("Stop the music.", "Skip the intro."):
            with self.subTest(sentence=sentence):
                directive = read_source(f"Before leaving:\n  {sentence}\n")[0]
                _check_cleanup(directive)


class AsyncDeferredCleanupTests(unittest.IsolatedAsyncioTestCase):
    async def test_async_recoverable_failure_runs_cleanup(self):
        async def model(*args):
            return "ready"

        source = '''Before leaving:
  Say "closed".
Ask the model "wait" and let status (text) be the reply.
Fail because "later failure".
'''
        output = []
        with self.assertRaises(EnglishError):
            await compile_source(source).run_async(out=output.append, model=model)
        self.assertEqual(output, ["closed"])

    async def test_cancellation_runs_cleanup(self):
        waiting = asyncio.Event()

        async def model(*args):
            waiting.set()
            await asyncio.Future()

        source = '''Before leaving:
  Say "closed".
Ask the model "wait" and let status (text) be the reply.
'''
        output = []
        task = asyncio.create_task(compile_source(source).run_async(out=output.append, model=model))
        await asyncio.wait_for(waiting.wait(), 1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(output, ["closed"])


if __name__ == "__main__":
    unittest.main()
