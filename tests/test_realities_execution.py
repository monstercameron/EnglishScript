import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError


class RealitiesExecutionTests(unittest.TestCase):
    def test_executable_action_failing_in_one_reality_triggers_fallback_without_real_mutation(self):
        source = '''A parcel has a status (text).
A parcel can be refunded.
There is a parcel called Order whose status is "delivered".
Let the delivered snapshot be a snapshot of the world.
Set the status of Order to "stolen".
Let the stolen snapshot be a snapshot of the world.
Let delivery cases be these realities:
  "Delivered" uses the delivered snapshot.
  "Stolen" uses the stolen snapshot.
Let safe choices be the actions appropriate in every reality in delivery cases:
  "Issue refund":
    If the status of Order is "delivered":
      Fail because "Cannot refund a delivered parcel.".
    Now Order is refunded.
If no single action fits every reality:
  Say "Gather more evidence first.".
For each choice in safe choices:
  Say "choice:{choice}".
If Order is refunded:
  Say "mutated".
Otherwise:
  Say "untouched:{Order's status}".
'''
        out = []
        world = compile_source(source).run(out=out.append, testing=True)
        self.assertEqual(out, ["Gather more evidence first.", "untouched:stolen"])
        self.assertEqual(world.globals.vars["safe choices"], [])
        self.assertNotIn("refunded", world.named["order"].marks)

    def test_executable_action_safe_in_all_realities_skips_fallback_and_mutes_output(self):
        source = '''A parcel has a status (text).
A parcel can be flagged.
There is a parcel called Order whose status is "delivered".
Let the first snapshot be a snapshot of the world.
Set the status of Order to "delayed".
Let the second snapshot be a snapshot of the world.
Let delivery cases be these realities:
  "Delivered" uses the first snapshot.
  "Delayed" uses the second snapshot.
Let safe choices be the actions appropriate in every reality in delivery cases:
  "Issue refund":
    If the status of Order is "delivered":
      Fail because "Cannot refund a delivered parcel.".
  "Flag for review":
    Say "must stay silent during simulation".
    Now Order is flagged.
If no single action fits every reality:
  Say "fallback should not run".
For each choice in safe choices:
  Say "ok:{choice}".
If Order is flagged:
  Say "mutated".
Otherwise:
  Say "clean:{Order's status}".
'''
        out = []
        world = compile_source(source).run(out=out.append, testing=True)
        self.assertEqual(out, ["ok:Flag for review", "clean:delayed"])
        self.assertEqual(world.globals.vars["safe choices"], ["Flag for review"])
        self.assertNotIn("flagged", world.named["order"].marks)

    def test_kind_rules_post_snapshot_bindings_and_pruning_unlock_executable_action(self):
        source = '''A warehouse has a cash (USD).
A warehouse's cash is never less than $0.
There is a warehouse called Hub whose cash is $40.
Let low cash be a snapshot of the world.
Set the cash of Hub to $120.
Let high cash be a snapshot of the world.
Let refund amount be $60.
Let cases be these realities:
  "Low" uses low cash.
  "High" uses high cash.
Let first choices be the actions appropriate in every reality in cases:
  "Refund":
    Subtract refund amount from Hub's cash.
If no single action fits every reality:
  Say "need bank balance".
Keep the realities in cases where the cash of Hub is $120, according to "bank feed".
Let second choices be the actions appropriate in every reality in cases:
  "Refund":
    Subtract refund amount from Hub's cash.
If no single action fits every reality:
  Say "unexpected fallback".
For each choice in second choices:
  Say "unlocked:{choice}".
Say "real:{Hub's cash}".
'''
        out = []
        compile_source(source).run(out=out.append)
        self.assertEqual(out, ["need bank balance", "unlocked:Refund", "real:$120"])

    def test_safe_when_postcondition_and_if_none_fits_fallback(self):
        source = '''A parcel has a status (text) and a cost (USD).
There is a parcel called Order whose status is "delayed" and whose cost is $10.
Let cheap be a snapshot of the world.
Set the cost of Order to $45.
Let pricey be a snapshot of the world.
Let cases be these realities:
  "Cheap" uses cheap.
  "Pricey" uses pricey.
Let choices be the actions appropriate in every reality in cases:
  Safe when Order's cost is at most $50.
  "Add courier":
    Add $15 to Order's cost.
If none fits:
  Say "ask approval".
Say "real_cost:{Order's cost}".
'''
        out = []
        compile_source(source).run(out=out.append)
        self.assertEqual(out, ["ask approval", "real_cost:$45"])

    def test_real_world_entities_created_after_snapshot_survive_simulation(self):
        source = '''A parcel has a status (text).
A receipt has a note (text).
There is a parcel called Order whose status is "pending".
Let before be a snapshot of the world.
Set the status of Order to "delivered".
There is a receipt called Proof whose note is "signed".
Let after be a snapshot of the world.
Let cases be these realities:
  "Before" uses before.
  "After" uses after.
Let choices be the actions appropriate in every reality in cases:
  "Annotate":
    Set the status of Order to "reviewed".
If no single action fits every reality:
  Say "fallback".
Say "order:{Order's status},proof:{Proof's note}".
'''
        out = []
        compile_source(source).run(out=out.append)
        self.assertEqual(out, ["order:delivered,proof:signed"])

    def test_executable_actions_require_explicit_fallback(self):
        source = '''A parcel has a status (text).
There is a parcel called Order whose status is "delivered".
Let s1 be a snapshot of the world.
Let cases be these realities:
  "One" uses s1.
Let choices be the actions appropriate in every reality in cases:
  "Check":
    Set the status of Order to "checked".
'''
        with self.assertRaisesRegex(EnglishError, "fallback"):
            compile_source(source)

    def test_declarative_catalog_supports_optional_fallback(self):
        source = '''A parcel has a status (text).
There is a parcel called Order whose status is "delivered".
Let s1 be a snapshot of the world.
Set the status of Order to "lost".
Let s2 be a snapshot of the world.
Let cases be these realities:
  "Delivered" uses s1.
  "Lost" uses s2.
Let choices be the actions appropriate in every reality in cases:
  "Close" requires the status of Order to be "delivered".
If no single action fits every reality:
  Say "declarative fallback".
'''
        out = []
        compile_source(source).run(out=out.append)
        self.assertEqual(out, ["declarative fallback"])

    def test_external_effects_and_model_calls_are_refused_in_executable_actions(self):
        file_source = '''A parcel has a status (text).
To log a msg (text):
  Write msg to the file "/tmp/realities_forbidden.txt".
There is a parcel called Order whose status is "delivered".
Let s1 be a snapshot of the world.
Let cases be these realities:
  "One" uses s1.
Let choices be the actions appropriate in every reality in cases:
  "Leak":
    Log "nope".
If no single action fits every reality:
  Say "fallback".
'''
        with self.assertRaises(EnglishError):
            compile_source(file_source)

        model_source = '''A parcel has a status (text).
To consult a prompt (text):
  Ask the model prompt and let n (number) be the reply.
There is a parcel called Order whose status is "delivered".
Let s1 be a snapshot of the world.
Let cases be these realities:
  "One" uses s1.
Let choices be the actions appropriate in every reality in cases:
  "Ask":
    Consult "Pick".
If no single action fits every reality:
  Say "fallback".
'''
        with self.assertRaisesRegex(EnglishError, "model or judge"):
            compile_source(model_source)

    def test_private_fields_are_refused_direct_and_via_helper_verb(self):
        direct_source = '''A parcel has a status (text) and a private note (text).
There is a parcel called Order whose status is "delivered" and whose note is "vip".
Let s1 be a snapshot of the world.
Let cases be these realities:
  "One" uses s1.
Let choices be the actions appropriate in every reality in cases:
  Safe when Order's note is "vip".
  "Mark":
    Set the status of Order to "ok".
If no single action fits every reality:
  Say "fallback".
'''
        with self.assertRaisesRegex(EnglishError, "private"):
            compile_source(direct_source)

        helper_source = '''A parcel has a status (text) and a private note (text).
To inspect a p (parcel):
  Let copy be the note of p.
There is a parcel called Order whose status is "delivered" and whose note is "vip".
Let s1 be a snapshot of the world.
Let cases be these realities:
  "One" uses s1.
Let choices be the actions appropriate in every reality in cases:
  "Inspect":
    Inspect Order.
If no single action fits every reality:
  Say "fallback".
'''
        with self.assertRaisesRegex(EnglishError, "private"):
            compile_source(helper_source)

    def test_executable_action_results_cannot_launder_unverified_integrity(self):
        source = '''EnglishScript 1.9.
A parcel has a status (text) and a verified decision (verified evidence of text, if any).
There is a parcel called Order whose status is "delivered".
Let s1 be a snapshot of the world.
Let cases be these realities:
  "One" uses s1.
Let choices be the actions appropriate in every reality in cases:
  "Close":
    Set the status of Order to "closed".
If no single action fits every reality:
  Say "fallback".
Let chosen action be the first of choices.
If chosen action is not nothing:
  Establish Order's verified decision using chosen action.
'''
        with self.assertRaisesRegex(EnglishError, "unverified"):
            compile_source(source)

    def test_sixteen_realities_executable_check_works_and_duplicates_are_refused(self):
        tags = [chr(ord("a") + i) * 2 for i in range(16)]
        lines = [
            "A sensor has a reading (number).",
            "There is a sensor called Probe whose reading is 1.",
            f"Let snap {tags[0]} be a snapshot of the world.",
        ]
        for idx in range(1, 16):
            lines.append(f"Set the reading of Probe to {idx + 1}.")
            lines.append(f"Let snap {tags[idx]} be a snapshot of the world.")
        lines.append("Let cases be these realities:")
        for idx, tag in enumerate(tags, 1):
            lines.append(f'  "Case {idx}" uses snap {tag}.')
        lines.extend([
            "Let choices be the actions appropriate in every reality in cases:",
            '  "Low only":',
            "    If the reading of Probe is greater than 10:",
            '      Fail because "too high".',
            '  "Log reading":',
            "    Add 1 to the reading of Probe.",
            "If no single action fits every reality:",
            '  Say "none".',
            "For each item in choices:",
            '  Say "fit:{item}".',
            'Say "real:{Probe\'s reading}".',
        ])
        out = []
        compile_source("\n".join(lines) + "\n").run(out=out.append)
        self.assertEqual(out, ["fit:Log reading", "real:16"])

        dup_source = '''A parcel has a status (text).
There is a parcel called Order whose status is "ok".
Let s1 be a snapshot of the world.
Let cases be these realities:
  "One" uses s1.
Let choices be the actions appropriate in every reality in cases:
  "Same":
    Set the status of Order to "a".
  "Same":
    Set the status of Order to "b".
If no single action fits every reality:
  Say "fallback".
'''
        with self.assertRaisesRegex(EnglishError, "unique"):
            compile_source(dup_source)


if __name__ == "__main__":
    unittest.main()
