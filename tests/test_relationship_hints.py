import unittest

from englishscript import EnglishError, compile_source


class RelationshipRoleHintTests(unittest.TestCase):
    def test_ambiguous_possessive_names_explicit_and_declared_relationship_forms(self):
        source = '''Use structured English.
A person has a title (text).
A device has an owner (person) and a keeper (person, if any).
A person owns a device when the person is the device's owner.
A person looks after a device when the person is the device's keeper.
There is a person called Alice whose title is "Alice".
There is a device called One whose owner is Alice and whose keeper is Alice.
Say the number of Alice's devices.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        hint = caught.exception.hint
        for reading in (
            "devices whose owner is Alice",
            "devices whose keeper is Alice",
            "devices Alice owns",
            "devices Alice looks after",
        ):
            with self.subTest(reading=reading):
                self.assertIn(reading, hint)

    def test_single_role_and_private_role_behavior_are_unchanged(self):
        public_source = '''Use structured English.
A person has a title (text).
A device has an owner (person).
A person owns a device when the person is the device's owner.
There is a person called Alice whose title is "Alice".
There is a device called One whose owner is Alice.
Say the number of Alice's devices.
Say "the number of Alice's devices".
'''
        output = []
        compile_source(public_source).run(output.append)
        self.assertEqual(output, ["1", "the number of Alice's devices"])

        private_source = public_source.replace("an owner", "a private owner").replace(
            'Say the number of Alice\'s devices.\nSay "the number of Alice\'s devices".',
            'Ask the model "How many?" about the number of devices Alice owns and let r (text) be the reply.',
        )
        with self.assertRaisesRegex(EnglishError, "private"):
            compile_source(private_source)


if __name__ == "__main__":
    unittest.main()
