import unittest

from englishscript import EnglishError, compile_source


def run_source(source, out=None, **kwargs):
    program = compile_source(source)
    return program.run(out=out, **kwargs)


class TestSA129G14ImaginedWorlds(unittest.TestCase):
    def test_imagine_adapt_and_world_rollback(self):
        source = (
            "EnglishScript 1.29.\n"
            "An account has a balance (USD).\n"
            "A budget plan is a record with a spend (USD).\n"
            'There is an account called Alice whose balance is $100.\n'
            "Imagine ideal (budget plan):\n"
            "  Subtract $40 from Alice's balance.\n"
            "  The answer is a budget plan whose spend is Alice's balance.\n"
            "Adapt ideal to reality using (a budget plan whose spend is the smaller of ideal's spend and $30)\n"
            "  and let actual be the result.\n"
            'Say "Imagined plan: {ideal\'s spend}; adapted: {actual\'s spend}; actual balance: {Alice\'s balance}".\n'
        )
        program = compile_source(source)
        adaptation = program.compiler.adaptations[0]
        self.assertEqual(adaptation["source"], "ideal")
        self.assertEqual(adaptation["result"], "actual")
        out = []
        program.run(out=out.append)
        self.assertEqual(out, ["Imagined plan: $60; adapted: $30; actual balance: $100"])

    def test_long_imaginary_world_form_and_suppose_result_are_imagined(self):
        source = (
            "EnglishScript 1.29.\n"
            "In an imaginary world:\n"
            '  Say "Preview".\n'
            "Suppose, giving (number) and let preview be the result:\n"
            "  The answer is 42.\n"
            "Adapt preview to reality using preview and let actual be the result.\n"
            'Say "{actual}".\n'
        )
        out = []
        run_source(source, out=out.append)
        self.assertEqual(out, ["Preview", "42"])

    def test_imagined_value_cannot_be_written_to_real_state(self):
        source = (
            "EnglishScript 1.29.\n"
            "A budget plan is a record with a spend (USD).\n"
            "A board has a plan (budget plan).\n"
            'There is a board called North whose plan is a budget plan whose spend is $10.\n'
            "Imagine ideal (budget plan):\n"
            "  The answer is a budget plan whose spend is $500.\n"
            "Set North's plan to ideal.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        self.assertEqual(ctx.exception.key, "evidence")
        self.assertIn("imagined", ctx.exception.message.lower())

    def test_imagine_rolls_back_new_things_and_keeps_preview_speech(self):
        source = (
            "EnglishScript 1.29.\n"
            "An account has a balance (USD).\n"
            "A visitor is a kind of thing.\n"
            'There is an account called Alice whose balance is $100.\n'
            "Imagine preview (text):\n"
            "  Subtract $40 from Alice's balance.\n"
            '  There is a new visitor called "Ghost".\n'
            '  Say "Inside preview: {Alice\'s balance}".\n'
            '  The answer is "finished".\n'
            'Say "Actual balance: {Alice\'s balance}; result: {preview}".\n'
        )
        out = []
        world = run_source(source, out=out.append)
        self.assertEqual(out, ["Inside preview: $60", "Actual balance: $100; result: finished"])
        self.assertEqual(len(world.things.get("visitor", [])), 0)

    def test_imagine_rejects_effectful_call_inside_if(self):
        source = (
            "EnglishScript 1.29.\n"
            "To log a value (number):\n"
            '  Write "no" to the file "marker.txt".\n'
            "  Stop.\n"
            "Imagine preview (text):\n"
            "  If 1 is 1:\n"
            "    Log 1.\n"
            '  The answer is "safe".\n'
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        self.assertEqual(ctx.exception.key, "counterfactual")

    def test_imagined_values_cannot_reach_mutations_through_calls_or_copies(self):
        via_call = (
            "EnglishScript 1.25.\n"
            "A box has a size (number).\n"
            'There is a box called Parcel whose size is 1.\n'
            "To change by an amount (number):\n"
            "  Set Parcel's size to the amount.\n"
            "Imagine preview (number):\n"
            "  The answer is 4.\n"
            "Change by preview.\n"
            "Say Parcel's size.\n"
        )
        with self.assertRaises(EnglishError) as call_error:
            compile_source(via_call)
        self.assertEqual(call_error.exception.key, "evidence")

        via_copy = (
            "EnglishScript 1.25.\n"
            "A box has a size (number).\n"
            'There is a box called Parcel whose size is 1.\n'
            "Imagine preview (number):\n"
            "  The answer is 4.\n"
            "Let copied be preview.\n"
            "Set Parcel's size to copied.\n"
        )
        with self.assertRaises(EnglishError) as copy_error:
            compile_source(via_copy)
        self.assertEqual(copy_error.exception.key, "evidence")

    def test_imagined_condition_cannot_control_real_mutation(self):
        source = (
            "EnglishScript 1.25.\n"
            "A box has a size (number).\n"
            'There is a box called Parcel whose size is 1.\n'
            "Imagine preview (number):\n"
            "  The answer is 4.\n"
            "If preview is 4:\n"
            "  Set Parcel's size to 8.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        self.assertEqual(ctx.exception.key, "evidence")

    def test_imagined_value_cannot_pass_a_stop_guard_then_mutate(self):
        source = (
            "EnglishScript 1.25.\n"
            "A box has a size (number).\n"
            'There is a box called Parcel whose size is 1.\n'
            "To adjust a guess (number):\n"
            "  If guess is not 4:\n"
            "    Stop.\n"
            "  Set Parcel's size to 8.\n"
            "Imagine preview (number):\n"
            "  The answer is 4.\n"
            "Adjust preview.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        self.assertEqual(ctx.exception.key, "evidence")

    def test_imagined_value_cannot_select_real_depending_branch(self):
        source = (
            "EnglishScript 1.25.\n"
            "A box has a size (number).\n"
            'There is a box called Parcel whose size is 1.\n'
            "Imagine preview (number):\n"
            "  The answer is 4.\n"
            "Depending on preview:\n"
            "  For 4:\n"
            "    Set Parcel's size to 8.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        self.assertEqual(ctx.exception.key, "evidence")

    def test_imagined_replacement_cannot_change_a_real_collection(self):
        source = (
            "EnglishScript 1.25.\n"
            "Let scores be a list of 1.\n"
            "Imagine preview (number):\n"
            "  The answer is 4.\n"
            "Set item 1 of scores to preview.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        self.assertEqual(ctx.exception.key, "evidence")

    def test_imagined_stop_guard_taints_fallthrough(self):
        source = (
            "EnglishScript 1.25.\n"
            "A box has a size (number).\n"
            'There is a box called Parcel whose size is 1.\n'
            "Imagine preview (number):\n"
            "  The answer is 4.\n"
            "To update Parcel:\n"
            "  If preview is not 4:\n"
            "    Stop.\n"
            "  Set Parcel's size to 8.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        self.assertEqual(ctx.exception.key, "evidence")

    def test_imagined_value_cannot_be_added_to_real_collection(self):
        source = (
            "EnglishScript 1.25.\n"
            "Let scores be an empty list of numbers.\n"
            "Imagine preview (number):\n"
            "  The answer is 4.\n"
            "Add preview to scores.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        self.assertEqual(ctx.exception.key, "evidence")

    def test_imagined_return_cannot_be_set_directly_into_real_field(self):
        source = (
            "EnglishScript 1.25.\n"
            "A box has a size (number).\n"
            'There is a box called Parcel whose size is 1.\n'
            "To bump a value (number), giving (number):\n"
            "  The answer is value + 1.\n"
            "Imagine preview (number):\n"
            "  The answer is 4.\n"
            "Bump preview and set Parcel's size to the result.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        self.assertEqual(ctx.exception.key, "evidence")

    def test_adapt_word_is_left_available_to_other_verbs(self):
        source = (
            "EnglishScript 1.25.\n"
            "To adapt a value (number):\n"
            "  Say value.\n"
            "Adapt 2.\n"
        )
        out = []
        run_source(source, out=out.append)
        self.assertEqual(out, ["2"])

    def test_adapt_requires_an_imagined_source(self):
        source = (
            "EnglishScript 1.29.\n"
            "Let plan be 5.\n"
            "Adapt plan to reality using plan and let actual be the result.\n"
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        self.assertEqual(ctx.exception.key, "evidence")

    def test_imagine_rejects_unmocked_effects_and_live_entities(self):
        source = (
            "EnglishScript 1.29.\n"
            "Imagine guess (text):\n"
            '  Write "no" to the file "out.txt".\n'
            '  The answer is "no".\n'
        )
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        self.assertEqual(ctx.exception.key, "counterfactual")

        source_live = (
            "EnglishScript 1.29.\n"
            "A customer is a kind of thing.\n"
            "Imagine customer (customer):\n"
            '  The answer is a new customer called "Ghost".\n'
        )
        with self.assertRaises(EnglishError) as ctx2:
            compile_source(source_live)
        self.assertEqual(ctx2.exception.key, "counterfactual")


if __name__ == "__main__":
    unittest.main()
