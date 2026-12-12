import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

from englishscript import EnglishError, compile_source
from englishscript.runtime import World
from englishscript import _policy_syntax
from englishscript import models


class PolicyDependencyTests(unittest.TestCase):
    def test_authority_conditions_capture_dependencies_and_effects(self):
        source = '''EnglishScript 1.9.
A person has a title (text) and a private pin (number).
There is a person called Alice whose title is "Lead" and whose pin is 42.
Let public flag be yes.
To work out the public label (text) for a person:
  The answer is the person's title.
To log:
  Say "logged".
A person may log when the public label for the person is "Lead".
Nobody may log when Alice's pin is 42.
Nobody may log when public flag is yes.
'''
        program = compile_source(source)
        rules = program.compiler.authority_rules["log"]
        allow, deny, public_deny = rules
        self.assertTrue(any(key[0] == "field" for key, _ in allow.effects.reads))
        self.assertTrue(allow.call_deps)
        self.assertEqual(allow.effects.call_deps, allow.call_deps)
        self.assertTrue(deny.has_private_dep)
        self.assertTrue(any(key[0] == "field" for key, _ in deny.effects.reads))
        self.assertTrue(public_deny.global_deps)
        self.assertTrue(any(key[0] == "var" for key, _ in public_deny.effects.reads))

    def test_assumptions_capture_global_and_call_dependencies(self):
        source = '''EnglishScript 1.9.
A person has a private pin (number).
There is a person called Alice whose pin is 42.
Let guess box be 0.
To work out the match (text) for a guess (number):
  If the guess is Alice's pin:
    The answer is "yes".
  The answer is "no".
An assumption called secret guard is that the match for guess box is "no".
'''
        program = compile_source(source)
        assumption = program.compiler.assumptions["secret guard"]
        self.assertTrue(assumption.has_private_dep)
        self.assertTrue(assumption.global_deps)
        self.assertTrue(assumption.call_deps)
        self.assertTrue(any(key[0] == "field" for key, _ in assumption.effects.reads))
        self.assertTrue(assumption.effects.call_deps)

    def test_authority_conditions_preserve_procedure_role_dependencies(self):
        source = '''EnglishScript 1.9.
A person has a title (text).
To refund an amount (number):
  Let recorded amount be the amount.
A person may refund when the amount is more than 40.
'''
        program = compile_source(source)
        rule = program.compiler.authority_rules["refund"][0]
        self.assertEqual(rule.role_deps, frozenset({"amount"}))
        self.assertEqual(rule.effects.role_deps, frozenset({"amount"}))

    def test_authority_check_runs_and_denies(self):
        source = '''EnglishScript 1.9.
A person has a title (text).
There is a person called Alice whose title is "Lead".
There is a person called Bob whose title is "Guest".
To log:
  Say "logged".
A person may log when the person's title is "Lead".
Acting as Alice:
  Log.
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["logged"])

        denied = source.replace("Acting as Alice:", "Acting as Bob:")
        with self.assertRaises(EnglishError) as ctx:
            compile_source(denied).run(out=lambda _: None)
        self.assertEqual(ctx.exception.key, "unauthorized_action")

    def test_model_tainted_authority_denial_is_generic(self):
        source = '''EnglishScript 1.9.
A person has a private pin (number).
There is a person called Alice whose pin is 42.
To log:
  Say "logged".
Nobody may log when Alice's pin is 42.
'''
        program = compile_source(source)
        compiler = program.compiler
        proc = compiler.procs["log"]
        world = program.run(out=lambda _: None)
        world.model_tainted = True
        world.actor_stack.append(next(iter(world.named.values())))
        with self.assertRaises(EnglishError) as ctx:
            _policy_syntax.evaluate_authority_for_call(
                world, proc, {}, compiler.authority_rules["log"], proc.line
            )
        self.assertEqual(ctx.exception.message, "This call is not authorized.")
        self.assertNotIn("pin", ctx.exception.message)

    def test_generated_cases_reject_replay_directly_and_through_a_helper(self):
        direct = '''EnglishScript 1.9.
A quantity is a whole number between 1 and 5.
For 2 generated cases with a qty (quantity):
  Using the replay "fixed.jsonl" as the model:
    Say "ready".
  For example, qty is at least 1.
'''
        with self.assertRaises(EnglishError) as direct_error:
            compile_source(direct)
        self.assertIn("Select a replay transcript before", direct_error.exception.message)

        indirect = '''EnglishScript 1.9.
A quantity is a whole number between 1 and 5.
To fetch:
  Using the replay "fixed.jsonl" as the model:
    Ask the model "Fixed question" and let got (text) be the reply.
For 2 generated cases with a qty (quantity):
  Fetch.
  For example, qty is at least 1.
'''
        with self.assertRaises(EnglishError) as indirect_error:
            compile_source(indirect)
        self.assertEqual(indirect_error.exception.key, "capability")
        self.assertIn("generated cases", indirect_error.exception.message)

    def test_fixed_replay_wrapped_around_generated_cases_is_repeatable(self):
        with tempfile.TemporaryDirectory() as tmp:
            tape = Path(tmp) / "fixed.jsonl"
            recording_source = (
                'EnglishScript 1.9.\n'
                'Let label (text) be "".\n'
                'Ask the model "Fixed question" about label and let got1 (text) be the reply.\n'
                'Set label to "a".\n'
                'Ask the model "Fixed question" about label and let got2 (text) be the reply.\n'
            )
            recorder = models.Transcript(
                tape,
                inner=(lambda question, state, *args: "answer" if state == "" else "other", None),
            )
            compile_source(recording_source).run(out=lambda _: None, model=recorder.model)
            replay_source = (
                "EnglishScript 1.9.\n"
                f'Using the replay "{tape.as_posix()}" as the model:\n'
                + "  For 2 generated cases with a label (text):\n"
                + '    Ask the model "Fixed question" about label and let got (text) be the reply.\n'
                + '    For example, got is "answer".\n'
            )
            seen_states = []
            original_next = models.Transcript._next

            def record_next(transcript, key, number):
                seen_states.append(key["state"])
                return original_next(transcript, key, number)

            with patch.object(models.Transcript, "_next", record_next):
                results = [compile_source(replay_source).test(seed=9) for _ in range(2)]
            self.assertTrue(all(not result[0].held for result in results))
            self.assertEqual(results[0][0].fact, results[1][0].fact)
            self.assertIn('label = "a"', results[0][0].fact)
            self.assertEqual(seen_states, ["", "a", "", "a"])


if __name__ == "__main__":
    unittest.main()
