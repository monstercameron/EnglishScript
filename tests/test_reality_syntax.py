import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError


class RealitySyntaxTests(unittest.TestCase):
    def test_labeled_snapshots_evidence_pruning_and_safe_action_block(self):
        source = '''A parcel has a status (text).
There is a parcel called Order whose status is "delivered".
Let the delivered snapshot be a snapshot of the world.
Set the status of Order to "wrong".
Let the reroute snapshot be a snapshot of the world.
Let delivery cases be these realities:
  "Delivered" uses the delivered snapshot.
  "Wrong address" uses the reroute snapshot.
Keep the realities in delivery cases where the status of Order is "delivered", according to "GPS report".
Let safe choices be the actions appropriate in every reality in delivery cases:
  "Contact customer" requires the status of Order to be "wrong".
  "Close as delivered" requires the status of Order to be "delivered".
'''
        program = compile_source(source)
        world = program.run(out=lambda _: None, testing=True)
        realities = world.globals.vars["delivery cases"]
        self.assertEqual(tuple(item.label for item in realities.realities), ("Delivered",))
        self.assertEqual(tuple((item.source, item.reality, item.retained) for item in realities.provenance),
                         (("GPS report", "Delivered", True), ("GPS report", "Wrong address", False)))
        self.assertEqual(world.globals.vars["safe choices"], ["Close as delivered"])
        self.assertEqual(world.named["order"].fields["status"], "wrong")

    def test_source_syntax_rejects_private_field_inference(self):
        source = '''A parcel has a private secret (text).
There is a parcel called Order whose secret is "sealed".
Let the captured state be a snapshot of the world.
Let delivery cases be these realities:
  "Possible" uses the captured state.
Keep the realities in delivery cases where the secret of Order is "sealed", according to "internal note".
'''
        with self.assertRaisesRegex(EnglishError, "private"):
            compile_source(source)

    def test_private_field_stays_hidden_through_a_subkind(self):
        source = '''A parcel has a private secret (text).
An insured parcel is a kind of parcel.
There is an insured parcel called Order whose secret is "sealed".
Let the captured state be a snapshot of the world.
Let delivery cases be these realities:
  "Possible" uses the captured state.
Keep the realities in delivery cases where the secret of Order is "sealed", according to "internal note".
'''
        with self.assertRaisesRegex(EnglishError, "private"):
            compile_source(source)

    def test_action_clause_refuses_dynamic_or_effectful_requirements(self):
        source = '''A parcel has a status (text).
There is a parcel called Order whose status is "delivered".
Let the captured state be a snapshot of the world.
Let delivery cases be these realities:
  "Possible" uses the captured state.
Let safe choices be the actions appropriate in every reality in delivery cases:
  "Contact customer" requires the status of Order to be a random number.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_pruning_and_action_choices_cannot_launder_unverified_fields(self):
        source = '''EnglishScript 1.9.
A parcel has a status (text) and a verified decision (verified evidence of text, if any).
There is a parcel called Order whose status is "delivered".
Let the before snapshot be a snapshot of the world.
Set the status of Order to "wrong".
Let the after snapshot be a snapshot of the world.
Let delivery cases be these realities:
  "Delivered" uses the before snapshot.
  "Wrong" uses the after snapshot.
Keep the realities in delivery cases where the status of Order is "delivered", according to "GPS report".
Let safe choices be the actions appropriate in every reality in delivery cases:
  "Close" requires the status of Order to be "delivered".
Let chosen action be the first of safe choices.
If chosen action is not nothing:
  Establish Order's verified decision using chosen action.
'''
        with self.assertRaisesRegex(EnglishError, "unverified"):
            compile_source(source)

    def test_empty_evidence_result_is_recoverable_in_try(self):
        source = '''A parcel has a status (text).
There is a parcel called Order whose status is "delivered".
Let the delivered snapshot be a snapshot of the world.
Set the status of Order to "wrong".
Let the reroute snapshot be a snapshot of the world.
Let delivery cases be these realities:
  "Delivered" uses the delivered snapshot.
  "Wrong address" uses the reroute snapshot.
Try:
  Keep the realities in delivery cases where the status of Order is "stolen", according to "GPS report".
If that fails:
  Say "No candidate remains; obtain more evidence.".
'''
        output = []
        compile_source(source).run(out=output.append, testing=True)
        self.assertEqual(output, ["No candidate remains; obtain more evidence."])

    def test_saying_a_reality_set_does_not_disclose_private_values_and_nested_rows_are_rejected(self):
        source = '''A parcel has a private secret (text).
There is a parcel called Order whose secret is "sealed".
Let the captured state be a snapshot of the world.
Let delivery cases be these realities:
  "Possible" uses the captured state.
Say delivery cases.
Say "Interpolation: {delivery cases}".
Say (the json of delivery cases).
'''
        output = []
        compile_source(source).run(out=output.append, testing=True)
        self.assertEqual(output, [
            "Remaining realities: Possible",
            "Interpolation: Remaining realities: Possible",
            '["Possible"]',
        ])
        self.assertNotIn("sealed", "\n".join(output))
        nested = '''A parcel has a status (text).
There is a parcel called Order whose status is "delivered".
Let the captured state be a snapshot of the world.
Let delivery cases be these realities:
  "Possible" uses the captured state:
    Say "not a reality row".
'''
        with self.assertRaisesRegex(EnglishError, "indented block"):
            compile_source(nested)

    def test_action_requires_exact_to_be_and_global_reality_sets_cannot_be_updated_in_verbs(self):
        malformed = '''A parcel has a status (text).
There is a parcel called Order whose status is "delivered".
Let the captured state be a snapshot of the world.
Let delivery cases be these realities:
  "Possible" uses the captured state.
Let safe choices be the actions appropriate in every reality in delivery cases:
  "Close" requires the status of Order to not be "delivered".
'''
        with self.assertRaises(EnglishError):
            compile_source(malformed)
        in_verb = '''A parcel has a status (text).
There is a parcel called Order whose status is "delivered".
Let the captured state be a snapshot of the world.
Let delivery cases be these realities:
  "Possible" uses the captured state.
To prune:
  Keep the realities in delivery cases where the status of Order is "delivered", according to "report".
'''
        with self.assertRaisesRegex(EnglishError, "top level"):
            compile_source(in_verb)

    def test_snapshot_equality_cannot_disclose_private_changes(self):
        source = '''A parcel has a private secret (text).
There is a parcel called Order whose secret is "first".
Let the before snapshot be a snapshot of the world.
Set the secret of Order to "second".
Let the after snapshot be a snapshot of the world.
If before snapshot is after snapshot:
  Say "same".
Otherwise:
  Say "different".
'''
        with self.assertRaisesRegex(EnglishError, "cannot be compared directly"):
            compile_source(source)


if __name__ == "__main__":
    unittest.main()
