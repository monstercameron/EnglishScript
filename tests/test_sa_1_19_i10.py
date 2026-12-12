import asyncio
from pathlib import Path
import tempfile
import unittest

from englishscript import compile_source
from englishscript.compiler import prove_source
from englishscript.lexer import EnglishError
from englishscript.runtime import World


SOURCE = '''EnglishScript 1.19.
Ask the model for a verified calculation (money) called loyalty cut for "tiered loyalty discount":
  Inputs:
    The subtotal (money, at least $0).
    The years (number, between 0 and 50).
  In every case, the answer is between $0 and 25% of the subtotal.

Let saved be loyalty cut with subtotal as $600 and years as 5.
Say saved.
'''


class VerifiedSyntaxTests(unittest.TestCase):
    def test_model_candidate_is_verified_and_called_through_language(self):
        prompts = []

        def model(question, about, shape, complaint):
            prompts.append((question, about, complaint))
            return "The answer is 10% of the subtotal."

        out = []
        program = compile_source(SOURCE)
        world = program.run(out.append, model=model, testing=True)
        self.assertEqual(out, ["$60"])
        self.assertEqual(len(prompts), 1)
        self.assertEqual(world.globals.get("saved"), 60)

    def test_async_model_candidate_is_verified(self):
        async def model(question, about, shape, complaint):
            return "The answer is 10% of the subtotal."

        out = []
        asyncio.run(compile_source(SOURCE).run_async(out.append, model=model))
        self.assertEqual(out, ["$60"])

    def test_verified_rule_returns_a_proved_yes_or_no_value(self):
        source = '''Ask the model for a verified rule called eligible for "eligibility":
  Inputs:
    The years (number, between 0 and 50).
  In every case, the answer is yes or the answer is no.
Let valid be eligible with years as 5.
Say valid.
'''

        def model(question, about, shape, complaint):
            return "The answer is yes."

        out = []
        compile_source(source).run(out.append, model=model, testing=True)
        self.assertEqual(out, ["yes"])

    def test_unavailable_model_leaves_no_verified_value_for_a_later_call(self):
        program = compile_source(SOURCE)
        world = World(out=lambda text: None, model=None, testing=True)
        with self.assertRaises(EnglishError) as request_error:
            program.steps[0](world.globals)
        self.assertEqual(request_error.exception.key, "no_model")
        self.assertTrue(request_error.exception.recoverable)
        with self.assertRaises(EnglishError) as call_error:
            program.steps[1](world.globals)
        self.assertEqual(call_error.exception.key, "rule_broken")
        self.assertTrue(call_error.exception.recoverable)

    def test_verified_call_does_not_satisfy_a_never_fails_promise(self):
        source = SOURCE.split("Let saved be")[0] + '''
To work out the capped discount (money) of a subtotal (money) with a duration (number):
  This value works only when the subtotal is at least $0 and the duration is between 0 and 50.
  This value never fails.
  The answer is loyalty cut with subtotal as subtotal and years as duration.
'''
        with self.assertRaises(EnglishError) as raised:
            compile_source(source)
        self.assertEqual(raised.exception.stage, "compile")
        self.assertIn("does not promise that it never fails", raised.exception.message.lower())

    def test_verified_calculation_refuses_runtime_input_outside_its_bound(self):
        source = SOURCE.replace("subtotal as $600", "subtotal as -$1")

        def model(question, about, shape, complaint):
            return "The answer is 10% of the subtotal."

        with self.assertRaises(EnglishError) as raised:
            compile_source(source).run(lambda text: None, model=model, testing=True)
        self.assertEqual(raised.exception.stage, "run")
        self.assertTrue(raised.exception.recoverable)

    def test_call_names_every_required_input(self):
        source = SOURCE.replace(" and years as 5", "")
        with self.assertRaises(EnglishError) as raised:
            compile_source(source)
        self.assertEqual(raised.exception.message, '"loyalty cut" expects values for: years.')

    def test_input_types_are_checked_during_compilation(self):
        source = SOURCE.replace("subtotal (money", "subtotal (moneys")
        with self.assertRaises(EnglishError) as raised:
            compile_source(source)
        self.assertEqual(raised.exception.stage, "compile")

    def test_duplicate_inputs_are_refused_during_compilation(self):
        source = SOURCE.replace(
            "    The years (number, between 0 and 50).",
            "    The subtotal (number, between 0 and 50).",
        )
        with self.assertRaises(EnglishError) as raised:
            compile_source(source)
        self.assertIn("listed more than once", raised.exception.message)

    def test_call_transfers_its_verified_postcondition_to_system_three(self):
        source = SOURCE.split("Let saved be")[0] + '''
To work out the capped discount (money) of a subtotal (money) with a duration (number):
  This value works only when the subtotal is at least $0 and the duration is between 0 and 50.
  By the end, the answer is at most 25% of the subtotal.
  The answer is loyalty cut with subtotal as subtotal and years as duration.
'''
        results, _, _ = prove_source(source)
        self.assertTrue(results)
        self.assertTrue(all(result.status == "holds" for result in results))

    def test_shared_verified_calculation_is_visible_from_its_chapter(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "loyalty.english").write_text(
                'This chapter shares only loyalty cut.\n' + SOURCE.split("EnglishScript 1.19.\n", 1)[1].split("Let saved be")[0],
                encoding="utf-8",
            )
            source = '''Use the loyalty chapter.
Let saved be loyalty cut with subtotal as $600 and years as 5.
Say saved.
'''

            def model(question, about, shape, complaint):
                return "The answer is 10% of the subtotal."

            out = []
            compile_source(source, root, "main.english").run(out.append, model=model, testing=True)
            self.assertEqual(out, ["$60"])

    def test_shared_verified_calculation_name_clashes_with_a_local_value(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "loyalty.english").write_text(
                'This chapter shares only loyalty cut.\n' + SOURCE.split("EnglishScript 1.19.\n", 1)[1].split("Let saved be")[0],
                encoding="utf-8",
            )
            source = '''To work out the loyalty cut (money) of a subtotal (money):
  The answer is the subtotal.
Use the loyalty chapter.
'''
            with self.assertRaises(EnglishError) as raised:
                compile_source(source, root, "main.english")
            self.assertEqual(raised.exception.stage, "compile")

    def test_candidate_that_breaks_the_rule_is_retried_three_times_then_refused(self):
        replies = iter(("The answer is $30.",) * 3)
        prompts = []

        def model(question, about, shape, complaint):
            prompts.append((about, complaint))
            return next(replies)

        with self.assertRaises(EnglishError) as raised:
            compile_source(SOURCE).run(lambda text: None, model=model, testing=True)
        self.assertEqual(raised.exception.stage, "run")
        self.assertTrue(raised.exception.recoverable)
        self.assertEqual(len(prompts), 3)
        self.assertIn("previous reply was rejected", prompts[1][0])
        self.assertIn("25%", prompts[1][0])


if __name__ == "__main__":
    unittest.main()
