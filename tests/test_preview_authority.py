import unittest

from englishscript import EnglishError, compile_source


class PreviewAuthorityTests(unittest.TestCase):
    def test_adapted_value_must_satisfy_real_refinement_before_mutation(self):
        source = (
            "EnglishScript 1.29.\n"
            "An age is a whole number between 0 and 150.\n"
            "A person has an age (age).\n"
            "There is a person called Alice whose age is 30.\n"
            "Imagine proposal (number):\n"
            "  The answer is 42.\n"
            "Adapt proposal to reality using proposal and let actual be the result.\n"
            "Set Alice's age to actual.\n"
            "Say Alice's age.\n"
        )
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["42"])

        invalid = source.replace("The answer is 42.", "The answer is 200.")
        with self.assertRaises(EnglishError) as caught:
            compile_source(invalid).run(out=lambda _: None)
        self.assertEqual(caught.exception.key, "rule_broken")
        self.assertIn("does not fit an age", caught.exception.message)

    def test_adaptation_does_not_carry_imagined_permission_into_real_call(self):
        source = (
            "EnglishScript 1.29.\n"
            "A manager is a kind of thing.\n"
            "A guest is a kind of thing.\n"
            "A box has a size (number).\n"
            "There is a guest called Bob.\n"
            "There is a box called Parcel whose size is 1.\n"
            "To adjust by an amount (number):\n"
            "  Set Parcel's size to amount.\n"
            "Only a manager may adjust.\n"
            "Imagine proposal (number):\n"
            "  The answer is 4.\n"
            "Adapt proposal to reality using proposal and let actual be the result.\n"
            "Acting as Bob:\n"
            "  Adjust by actual.\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(source).run(out=lambda _: None)
        self.assertEqual(caught.exception.key, "unauthorized_action")
        self.assertIn("Bob is not allowed to adjust", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
