import asyncio
import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError
from englishscript.prover import SAssign, SIf


class DeterministicFallbackTests(unittest.TestCase):
    def test_exact_date_read_does_not_call_model(self):
        calls = []
        source = '''EnglishScript 1.34.
Let raw be "2026-05-14".
Let chosen be raw as a date.
If chosen was read directly:
  Say "parsed".
'''

        def model(*args):
            calls.append(args)
            return "2026-05-15"

        output = []
        compile_source(source).run(output.append, model=model, testing=True)
        self.assertEqual(output, ["parsed"])
        self.assertEqual(calls, [])

    def test_failed_exact_read_is_not_marked_as_read(self):
        source = '''EnglishScript 1.34.
Let raw be "not a date".
Let chosen be raw as a date.
If chosen was read directly:
  Say "incorrectly parsed".
'''
        output = []
        compile_source(source).run(output.append, testing=True)
        self.assertEqual(output, [])

    def test_explicit_fallback_asks_only_when_written_and_tags_inference(self):
        calls = []
        source = '''EnglishScript 1.34.
Let raw be "the Thursday after Memorial Day".
Let chosen (date, if any) be nothing.
Interpret raw as a date using a model and set chosen to the result.
If chosen was inferred:
  Say "inferred".
'''

        def model(question, about, shape, complaint):
            calls.append((question, about, shape, complaint))
            return '"2026-05-28"'

        output = []
        compile_source(source).run(output.append, model=model, testing=True)
        self.assertEqual(output, ["inferred"])
        self.assertEqual(len(calls), 1)
        self.assertIn("the Thursday after Memorial Day", calls[0][1])

    def test_optional_nothing_reply_is_not_tagged_as_inferred(self):
        calls = []
        source = '''EnglishScript 1.34.
Let raw be "unresolvable date words".
Interpret raw as a date using a model and let chosen be the result.
If chosen was inferred:
  Say "incorrectly inferred".
Otherwise:
  Say "still unknown".
'''

        def model(*args):
            calls.append(args)
            return "nothing"

        output = []
        compile_source(source).run(output.append, model=model, testing=True)
        self.assertEqual(output, ["still unknown"])
        self.assertEqual(len(calls), 1)

    def test_interpret_is_waitable(self):
        calls = []
        source = '''EnglishScript 1.34.
Let raw be "the Thursday after Memorial Day".
Let chosen (date, if any) be nothing.
Interpret raw as a date using a model and set chosen to the result.
If chosen was inferred:
  Say "inferred".
'''

        async def model(question, about, shape, complaint):
            calls.append(about)
            return '"2026-05-28"'

        output = []
        asyncio.run(compile_source(source).run_async(output.append, model=model))
        self.assertEqual(output, ["inferred"])
        self.assertEqual(len(calls), 1)

    def test_try_rollback_restores_method_origin_without_repeating_model(self):
        calls = []
        source = '''EnglishScript 1.34.
Let raw be "the Thursday after Memorial Day".
Let chosen (date, if any) be nothing.
Try:
  Interpret raw as a date using a model and set chosen to the result.
  Fail because "roll back".
If that fails:
  If chosen was inferred:
    Say "stale origin".
  Otherwise:
    Say "rolled back".
'''

        def model(question, about, shape, complaint):
            calls.append(about)
            return '"2026-05-28"'

        output = []
        compile_source(source).run(output.append, model=model, testing=True)
        self.assertEqual(output, ["rolled back"])
        self.assertEqual(len(calls), 1)

    def test_method_origins_are_scoped_with_same_named_branch_locals(self):
        source = '''EnglishScript 1.34.
If 1 is 1:
  Let parsed be "2026-05-14" as a date.
  If parsed was read directly:
    Say "exact".
If 1 is 2:
  Let parsed be "not a date" as a date.
  If parsed was read directly:
    Say "leaked".
'''
        output = []
        compile_source(source).run(output.append, testing=True)
        self.assertEqual(output, ["exact"])

    def test_protected_source_is_rejected_before_model_effect(self):
        source = '''EnglishScript 1.34.
A user has a private secret (text).
There is a user called Ada whose secret is "the Thursday after Memorial Day".
Interpret Ada's secret as a date using a model and let chosen be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "privacy")

    def test_confirmation_is_user_driven_and_not_model_driven(self):
        source = '''EnglishScript 1.34.
Let raw be "the Thursday after Memorial Day".
Interpret raw as a date using a model and let chosen be the result.
Confirm chosen with the user.
If chosen was confirmed:
  Say "confirmed".
'''
        model_calls = []
        answers = iter(["yes"])
        prompts = []

        def model(*args):
            model_calls.append(args)
            return '"2026-05-28"'

        output = []
        compile_source(source).run(
            output.append, model=model, ask=lambda prompt: prompts.append(prompt) or next(answers), testing=True,
        )
        self.assertEqual(output, ["confirmed"])
        self.assertEqual(len(model_calls), 1)
        self.assertIn("2026-05-28", prompts[0])

    def test_rejection_clears_optional_value_and_invalid_reply_does_not_confirm(self):
        source = '''EnglishScript 1.34.
Let raw be "the Thursday after Memorial Day".
Let chosen (date, if any) be nothing.
Interpret raw as a date using a model and set chosen to the result.
Confirm chosen with the user.
If chosen is nothing:
  Say "cleared".
If chosen was confirmed:
  Say "confirmed".
'''
        prompts = []
        answers = iter(["maybe", "no"])

        def model(question, about, shape, complaint):
            return '"2026-05-28"'

        output = []
        compile_source(source).run(
            output.append, model=model, ask=lambda prompt: prompts.append(prompt) or next(answers), testing=True,
        )
        self.assertEqual(output, ["Please answer yes or no.", "cleared"])
        self.assertEqual(len(prompts), 2)
        self.assertTrue(all("2026-05-28" in prompt for prompt in prompts))

    def test_rejection_preserves_required_value_but_clears_confirmation_origin(self):
        source = '''EnglishScript 1.34.
Let chosen be "approved business rule".
Confirm chosen with the user.
If chosen was confirmed:
  Say "confirmed".
'''
        program = compile_source(source)
        output = []
        world = program.run(output.append, ask=lambda prompt: "no", testing=True)
        slot = program.compiler.globals.names["chosen"].slot
        self.assertEqual(world.globals.get(slot), "approved business rule")
        self.assertEqual(output, [])

    def test_optional_rejection_uses_a_conditional_compiler_assignment(self):
        source = '''EnglishScript 1.34.
Let chosen (date, if any) be "2026-05-28" as a date.
Confirm chosen with the user.
'''
        program = compile_source(source)
        symbol = program.steps[1].sym
        self.assertIsInstance(symbol, SIf)
        body = symbol.branches[0][1]
        self.assertIsInstance(body[1], SIf)
        refusal = body[1].branches[0][1][0]
        self.assertIsInstance(refusal, SAssign)
        self.assertEqual((refusal.target_kind, refusal.target), ("var", "chosen"))

    def test_refusing_fixed_optional_value_preserves_its_slot(self):
        source = '''EnglishScript 1.34.
Let chosen always be "2026-05-28" as a date.
Confirm chosen with the user.
If chosen was confirmed:
  Say "confirmed".
'''
        program = compile_source(source)
        output = []
        world = program.run(output.append, ask=lambda prompt: "no", testing=True)
        slot = program.compiler.globals.names["chosen"].slot
        self.assertEqual(str(world.globals.get(slot)), "2026-05-28")
        self.assertEqual(output, [])

    def test_async_model_interpretation_and_sync_confirmation_keep_the_value(self):
        source = '''EnglishScript 1.34.
Let raw be "the Thursday after Memorial Day".
Interpret raw as a date using a model and let chosen be the result.
Confirm chosen with the user.
If chosen was confirmed:
  Say "confirmed".
'''
        prompts = []

        async def model(question, about, shape, complaint):
            return '"2026-05-28"'

        async def ask(prompt):
            prompts.append(prompt)
            return "yes"

        output = []
        program = compile_source(source)
        world = asyncio.run(program.run_async(
            output.append,
            model=model,
            ask=ask,
        ))
        self.assertEqual(output, ["confirmed"])
        self.assertIn("2026-05-28", prompts[0])
        slot = next(binding.slot for binding in program.compiler.globals.names.values()
                    if binding.name == "chosen")
        self.assertEqual(str(world.globals.get(slot)), "2026-05-28")

    def test_async_rejection_clears_optional_value_and_invalid_reply_is_not_confirmation(self):
        source = '''EnglishScript 1.34.
Let chosen (date, if any) be "2026-05-28" as a date.
Confirm chosen with the user.
If chosen is nothing:
  Say "cleared".
If chosen was confirmed:
  Say "confirmed".
'''
        prompts = []
        answers = iter(["maybe", "no"])

        async def ask(prompt):
            prompts.append(prompt)
            return next(answers)

        output = []
        asyncio.run(compile_source(source).run_async(output.append, ask=ask))
        self.assertEqual(output, ["Please answer yes or no.", "cleared"])
        self.assertEqual(len(prompts), 2)
        self.assertTrue(all("2026-05-28" in prompt for prompt in prompts))

    def test_private_value_cannot_be_disclosed_by_confirmation_prompt(self):
        source = '''EnglishScript 1.34.
A person has a private secret (text).
There is a person called Ada whose secret is "private date".
Let chosen be Ada's secret.
Confirm chosen with the user.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "privacy")

    def test_missing_optional_value_is_not_confirmed_or_prompted(self):
        source = '''EnglishScript 1.34.
Let chosen (date, if any) be nothing.
Confirm chosen with the user.
If chosen was confirmed:
  Say "confirmed".
'''
        prompts = []
        output = []
        compile_source(source).run(
            output.append, ask=lambda prompt: prompts.append(prompt) or "yes", testing=True,
        )
        self.assertEqual(output, [])
        self.assertEqual(prompts, [])

    def test_missing_model_does_not_produce_an_inferred_value(self):
        source = '''EnglishScript 1.34.
Let raw be "the Thursday after Memorial Day".
Interpret raw as a date using a model and let chosen be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(lambda text: None, testing=True)
        self.assertEqual(caught.exception.key, "no_model")


if __name__ == "__main__":
    unittest.main()
