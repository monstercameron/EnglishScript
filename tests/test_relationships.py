from pathlib import Path
import tempfile
import unittest

from englishscript import EnglishError, compile_source
from englishscript._relationships import reader


def expand(source, declarations):
    rewrite = reader(declarations + "\n" + source)
    return "".join(rewrite(line) + "\n" for line in source.splitlines())


class TestNamedRelationships(unittest.TestCase):
    DECLARATIONS = '''
A device has an owner (person).
A device has a keeper (person, if any).
A person owns a device when the person is the device's owner.
A person looks after a device when the person is the device's keeper.
'''

    def test_reverse_forms_lower_to_the_declared_reference(self):
        source = '''For each device Alice owns:
  Say device's name.
Let owned be the number of devices Alice owns.
Say the number of devices Alice owns and the number of devices Bob owns.
'''
        self.assertEqual(
            expand(source, self.DECLARATIONS),
            '''For each device whose owner is Alice:
  Say device's name.
Let owned be the number of devices whose owner is Alice.
Say the number of devices whose owner is Alice and the number of devices whose owner is Bob.
''',
        )

    def test_lowering_preserves_literals_and_line_positions(self):
        source = '''A person owns a device when the person is the device's owner.
Say "the number of devices Alice owns".
Say "{the number of devices Alice owns}".
'''
        lowered = expand(source, self.DECLARATIONS)
        self.assertEqual(lowered.splitlines(), [
            "",
            'Say "the number of devices Alice owns".',
            'Say "{the number of devices whose owner is Alice}".',
        ])
        self.assertEqual(len(lowered.splitlines()), len(source.splitlines()))

    def test_literal_text_before_and_after_interpolation_is_unchanged(self):
        source = 'Say "the number of devices Alice owns: {the number of devices Alice owns} devices Alice owns".\n'
        expected = 'Say "the number of devices Alice owns: {the number of devices whose owner is Alice} devices Alice owns".\n'
        self.assertEqual(expand(source, self.DECLARATIONS), expected)

    def test_single_role_possessive_still_works(self):
        source = '''Use structured English.
A person has a title (text).
A device has an owner (person).
A person owns a device when the person is the device's owner.
There is a person called Alice whose title is "Alice".
There is a device called First whose owner is Alice.
Say the number of Alice's devices.
Say "the number of devices Alice owns: {the number of devices Alice owns} devices Alice owns".
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ['1', 'the number of devices Alice owns: 1 devices Alice owns'])

    def test_relationships_need_no_header_and_cross_chapters(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "things.english").write_text(
                "A device has an owner (person).\nA person has a title (text).\nThere is a person called Alice whose title is \"A\".\n"
                "A person owns a device when the person is the device's owner.\n"
                "There is a device called First whose owner is Alice.\n", encoding="utf-8")
            output = []
            compile_source("Use the things chapter.\nFor each device Alice owns:\n  Say the device's name.\n"
                           "If Alice owns First:\n  Say the number of devices Alice owns.\n",
                           folder).run(output.append)
        self.assertEqual(output, ["First", "1"])

    def test_relationship_words_in_if_string_are_literal(self):
        source = '''Use structured English.
A person has a title (text).
A device has an owner (person).
A person owns a device when the person is the device's owner.
If "Alice owns Tablet" is "Alice owns Tablet":
  Say "matched".
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ['matched'])

    def test_negative_relationship_membership_matches_explicit_query(self):
        base = '''Use structured English.
A person has a title (text).
A device has an owner (person) and a keeper (person, if any).
A person looks after a device when the person is the device's keeper.
There is a person called Alice whose title is "Alice".
There is a person called Bob whose title is "Bob".
There is a device called Tablet whose owner is Alice and whose keeper is Bob.
'''
        results = []
        for query in ('there is no device Bob looks after', 'there is no device whose keeper is Bob'):
            source = (base + f'If {query}:\n  Say "none before".\n'
                      "Set Tablet's keeper to nothing.\n"
                      f'If {query}:\n  Say "none after".\n')
            output = []
            compile_source(source).run(output.append)
            results.append(output)
        self.assertEqual(results, [['none after'], ['none after']])

    def test_full_combined_relationship_conditions(self):
        base = '''Use structured English.
A person has a title (text).
A device has an owner (person) and a keeper (person, if any).
A person owns a device when the person is the device's owner.
A person looks after a device when the person is the device's keeper.
There is a person called Alice whose title is "Alice".
There is a person called Bob whose title is "Bob".
There is a device called Tablet whose owner is Alice and whose keeper is Bob.
There is a device called Phone whose owner is Bob.
'''
        source = (base + 'If Alice owns Tablet and Bob looks after Tablet:\n  Say "both".\n'
                  'If Alice owns Tablet and Alice owns Phone:\n  Say "wrong and".\n'
                  'If Alice owns Tablet or Alice owns Phone:\n  Say "either".\n'
                  'If Bob owns Tablet or Alice owns Phone:\n  Say "wrong or".\n'
                  'If Alice owns Tablet and 1 is 1:\n  Say "mixed explicit".\n')
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ['both', 'either', 'mixed explicit'])
        with self.assertRaisesRegex(EnglishError, 'in full'):
            compile_source(base + 'If Alice owns Tablet or Phone:\n  Say "yes".\n')
        output = []
        compile_source(base + "If Tablet's owner is Alice and Tablet's keeper is Bob:\n  Say \"yes\".\n").run(output.append)
        self.assertEqual(output, ['yes'])

    def test_condition_matching_a_named_thing_is_not_reinterpreted(self):
        source = '''Use structured English.
A person has a title (text).
A device has an owner (person).
A person owns a device when the person is the device's owner.
There is a person called Alice whose title is "Alice".
There is a device called Tablet whose owner is Alice.
There is a device called Alice owns Tablet whose owner is Alice.
If Alice owns Tablet:
  Say "wrong".
'''
        with self.assertRaisesRegex(EnglishError, 'needs a name'):
            compile_source(source)

    def test_condition_matching_visible_value_or_verb_is_not_reinterpreted(self):
        base = '''Use structured English.
A person has a title (text).
A device has an owner (person).
A person owns a device when the person is the device's owner.
There is a person called Alice whose title is "Alice".
There is a device called Tablet whose owner is Alice.
'''
        declarations = ('Let Alice owns Tablet be no.\n', 'To Alice owns Tablet:\n  Say "command".\n',
                        'To Alice owns a parcel (device):\n  Say "command".\n')
        for declaration in declarations:
            with self.subTest(declaration=declaration), self.assertRaisesRegex(EnglishError, 'value or verb'):
                compile_source(base + declaration + 'If Alice owns Tablet:\n  Say "wrong".\n')

    def test_mixed_boolean_operators_keep_compiler_refusal(self):
        base = '''Use structured English.
A person has a title (text).
A device has an owner (person).
A person owns a device when the person is the device's owner.
There is a person called Alice whose title is "Alice".
There is a device called Tablet whose owner is Alice.
There is a device called Phone whose owner is Alice.
'''
        forms = ('Alice owns Tablet or Alice owns Phone and Alice owns Tablet',
                 "Tablet's owner is Alice or Phone's owner is Alice and Tablet's owner is Alice")
        for condition in forms:
            with self.subTest(condition=condition), self.assertRaises(EnglishError):
                compile_source(base + f'If {condition}:\n  Say "yes".\n')

    def test_compound_wrong_subject_kind_is_refused(self):
        source = '''Use structured English.
A person has a title (text).
A device has an owner (person) and a keeper (person, if any).
A person owns a device when the person is the device's owner.
A person looks after a device when the person is the device's keeper.
There is a person called Alice whose title is "Alice".
There is a person called Bob whose title is "Bob".
There is a device called Tablet whose owner is Alice and whose keeper is Bob.
If Tablet owns Tablet and Bob looks after Tablet:
  Say "wrong".
'''
        with self.assertRaisesRegex(EnglishError, "can't compare"):
            compile_source(source)

    def test_compound_private_relationship_does_not_disclose(self):
        source = '''Use structured English.
A person has a title (text).
A device has a private owner (person) and a keeper (person, if any).
A person owns a device when the person is the device's owner.
A person looks after a device when the person is the device's keeper.
There is a person called Alice whose title is "Alice".
There is a person called Bob whose title is "Bob".
There is a device called Tablet whose owner is Alice and whose keeper is Bob.
If Alice owns Tablet and Bob looks after Tablet:
  Ask the model "Q" and let answer (text) be the reply.
'''
        with self.assertRaisesRegex(EnglishError, 'private'):
            compile_source(source)

    def test_quoted_relationship_operand_is_refused(self):
        source = '''Use structured English.
A person has a title (text).
A device has an owner (person).
A person owns a device when the person is the device's owner.
There is a person called Alice whose title is "Alice".
There is a device called Tablet whose owner is Alice.
If "Alice" owns Tablet:
  Say "wrong".
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_reverse_count_refuses_subject_of_wrong_kind(self):
        source = '''Use structured English.
A person has a title (text).
A device has an owner (person).
A person owns a device when the person is the device's owner.
There is a person called Alice whose title is "Alice".
There is a device called Tablet whose owner is Alice.
Say the number of devices Tablet owns.
'''
        with self.assertRaisesRegex(EnglishError, "can't compare"):
            compile_source(source)

    def test_same_kind_relationships_keep_distinct_roles(self):
        source = '''For each device Alice owns:
  Say device's name.
For each device Bob looks after:
  Say device's name.
'''
        self.assertEqual(
            expand(source, self.DECLARATIONS),
            '''For each device whose owner is Alice:
  Say device's name.
For each device whose keeper is Bob:
  Say device's name.
''',
        )

    def test_issue_declaration_and_multiword_names(self):
        declarations = '''
A service ticket has a reviewer (billing clerk) and a backup reviewer (billing clerk, if any).
A billing clerk reviews a service ticket when the billing clerk is the service ticket's reviewer.
A billing clerk backs up a service ticket when the billing clerk is the service ticket's backup reviewer.
'''
        source = '''For each service ticket Morgan Lee reviews:
  Say service ticket's name.
For each service ticket Casey Park backs up:
  Say service ticket's name.
'''
        self.assertEqual(
            expand(source, declarations),
            '''For each service ticket whose reviewer is Morgan Lee:
  Say service ticket's name.
For each service ticket whose backup reviewer is Casey Park:
  Say service ticket's name.
''',
        )

    def test_an_kind_article(self):
        declarations = '''
An asset has an owner (person).
A person owns an asset when the person is the asset's owner.
'''
        self.assertEqual(
            expand("For each asset Alice owns:\n  Say asset's name.\n", declarations),
            "For each asset whose owner is Alice:\n  Say asset's name.\n",
        )

    def test_counts_in_conditions_and_multiple_interpolations(self):
        source = '''Use structured English.
A person has a title (text).
A device has an owner (person).
A person owns a device when the person is the device's owner.
There is a person called Alice whose title is "Alice".
There is a person called Bob whose title is "Bob".
There is a device called First whose owner is Alice.
There is a device called Second whose owner is Bob.
If the number of devices Alice owns is more than 0:
  Say "Alice has at least one device.".
Say "{the number of devices Alice owns} and {the number of devices Bob owns}".
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["Alice has at least one device.", "1 and 1"])

    def test_that_loop_and_direct_relationship_predicate(self):
        source = '''Use structured English.
A person has a title (text).
A device has an owner (person).
A person owns a device when the person is the device's owner.
There is a person called Alice whose title is "Alice".
There is a device called First whose owner is Alice.
If Alice owns First:
  Say "predicate matched".
For each device that Alice owns:
  Say device's name.
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["predicate matched", "First"])

    def test_ambiguous_direct_predicate_is_refused_with_property_choices(self):
        source = '''Use structured English.
A person has a title (text).
A device has an owner (person).
A building has an owner (person).
A person owns a device when the person is the device's owner.
A person owns a building when the person is the building's owner.
There is a person called Alice whose title is "Alice".
To inspect a place (thing):
  If Alice owns the place:
    Say "ambiguous".
'''
        with self.assertRaisesRegex(EnglishError, "more than one reading"):
            compile_source(source)

    def test_direct_predicate_uses_the_known_entities_kind(self):
        source = '''Use structured English.
A person has a title (text).
A device has an owner (person).
A building has an owner (person).
A person owns a device when the person is the device's owner.
A person owns a building when the person is the building's owner.
There is a person called Alice whose title is "Alice".
There is a device called First whose owner is Alice.
If Alice owns First:
  Say "device relationship".
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ["device relationship"])

    def test_direct_predicate_rejects_indirect_wrong_kind(self):
        source = '''Use structured English.
A person has a title (text).
A building has an owner (person).
A device has an owner (person).
A person owns a device when the person is the device's owner.
There is a person called Alice whose title is "Alice".
There is a building called HQ whose owner is Alice.
Let place be HQ.
If Alice owns place:
  Say "wrong".
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_direct_predicate_checks_runtime_kind_for_generic_parameter(self):
        source = '''Use structured English.
A person has a title (text).
A building has an owner (person).
A device has an owner (person).
A person owns a device when the person is the device's owner.
There is a person called Alice whose title is "Alice".
There is a building called HQ whose owner is Alice.
There is a device called Tablet whose owner is Alice.
To inspect a place (thing):
  If Alice owns place:
    Say "owned device".
  Otherwise:
    Say "not an owned device".
Inspect HQ.
Inspect Tablet.
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ['not an owned device', 'owned device'])

    def test_direct_predicate_with_typed_loop_variable(self):
        source = '''Use structured English.
A person has a title (text).
A device has an owner (person).
A person owns a device when the person is the device's owner.
There is a person called Alice whose title is "Alice".
There is a person called Bob whose title is "Bob".
There is a device called First whose owner is Alice.
There is a device called Second whose owner is Bob.
For each device:
  If Alice owns the device:
    Say the device's name.
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ['First'])

    def test_direct_predicate_with_valid_stored_alias(self):
        source = '''Use structured English.
A person has a title (text).
A device has an owner (person).
A person owns a device when the person is the device's owner.
There is a person called Alice whose title is "Alice".
There is a device called Tablet whose owner is Alice.
Let place be Tablet.
If Alice owns place:
  Say "owned".
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ['owned'])

    def test_wrong_kind_loop_variable_is_not_a_relationship(self):
        source = '''Use structured English.
A person has a title (text).
A building has an owner (person).
A device has an owner (person).
A person owns a device when the person is the device's owner.
There is a person called Alice whose title is "Alice".
There is a building called HQ whose owner is Alice.
For each building:
  If Alice owns the building:
    Say "wrong".
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_worked_out_target_is_not_evaluated_twice(self):
        source = '''Use structured English.
A person has a title (text).
A device has an owner (person).
A person owns a device when the person is the device's owner.
There is a person called Alice whose title is "Alice".
There is a device called Tablet whose owner is Alice.
To work out the chosen device (device):
  The answer is Tablet.
If Alice owns the chosen device:
  Say "owned".
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(output, ['owned'])
        with self.assertRaisesRegex(EnglishError, 'worked-out value'):
            compile_source(source.replace('chosen device (device)', 'chosen device (thing)'))

    def test_wrongly_typed_relationship_is_refused(self):
        declarations = self.DECLARATIONS.replace(
            "A person owns a device when the person is the device's owner.",
            "A device owns a device when the device is the device's owner.",
        )
        with self.assertRaisesRegex(EnglishError, "needs device's owner to refer to device"):
            expand("For each device Alice owns:\n  Say device's name.\n", declarations)

    def test_relationship_phrases_preserve_identity_and_property_mutations(self):
        source = '''Use structured English.
A person has a title (text).
A device has a label (text), an owner (person) and a keeper (person, if any).
A person owns a device when the person is the device's owner.
A person looks after a device when the person is the device's keeper.
There is a person called Alice whose title is "same".
There is a person called Alice Two whose title is "same".
There is a person called Bob whose title is "same".
There is a device called First whose label is "one" and whose owner is Alice and whose keeper is Bob.
There is a device called Second whose label is "two" and whose owner is Alice Two.
For each device Alice owns:
  Say device's name.
For each device Bob looks after:
  Say device's name.
There is a new device called "Third" whose label is "three" and whose owner is Alice.
For each device Alice owns:
  Say device's name.
Set First's keeper to Alice Two.
For each device Alice owns:
  Say device's name.
For each device Bob looks after:
  Say device's name.
For each device Alice Two looks after:
  Say device's name.
Try:
  Set First's owner to Alice Two.
  Let temporary owner count be the number of devices Alice Two owns.
  Say "temporary={temporary owner count}".
  Fail because "rollback the owner change".
If that fails:
  Say "rolled back".
For each device Alice owns:
  Say device's name.
Let owner count be the number of devices Alice owns.
Let keeper count be the number of devices Alice Two looks after.
Say "{owner count}:{keeper count}".
'''
        output = []
        compile_source(source).run(output.append)
        self.assertEqual(
            output,
            ["First", "First", "First", "Third", "First", "Third", "First", "temporary=2", "rolled back", "First", "Third", "2:1"],
        )

    def test_possessive_role_ambiguity_is_not_hidden(self):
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
        self.assertIn("whose owner is Alice", caught.exception.hint)
        self.assertIn("whose keeper is Alice", caught.exception.hint)

    def test_private_reverse_group_matches_property_query_privacy(self):
        declarations = '''Use structured English.
A person has a title (text).
A device has a private owner (person).
A person owns a device when the person is the device's owner.
There is a person called Alice whose title is "Alice".
There is a device called D whose owner is Alice.
'''
        direct_count = declarations + '''Let n be the number of devices whose owner is Alice.
Ask the model "How many?" about n and let r (text) be the reply.
'''
        named_count = declarations + '''Let n be the number of devices Alice owns.
Ask the model "How many?" about n and let r (text) be the reply.
'''
        direct_membership = declarations + '''If there is a device whose owner is Alice:
  Ask the model "Exists?" and let r (text) be the reply.
'''
        named_membership = declarations + '''If there is a device Alice owns:
  Ask the model "Exists?" and let r (text) be the reply.
'''
        named_absence = declarations + '''If there is no device Alice owns:
  Ask the model "Absent?" and let r (text) be the reply.
'''
        direct_absence = declarations + '''If there is no device whose owner is Alice:
  Ask the model "Absent?" and let r (text) be the reply.
'''

        def refusal(source):
            with self.assertRaises(EnglishError) as caught:
                compile_source(source)
            return caught.exception.message

        self.assertIn("private", refusal(direct_count))
        self.assertIn("private", refusal(named_count))
        self.assertIn("private check", refusal(direct_membership))
        self.assertIn("private check", refusal(named_membership))
        self.assertIn("private check", refusal(named_absence))
        self.assertIn("private check", refusal(direct_absence))

    def test_reverse_and_explicit_queries_match_through_all_mutations(self):
        start = '''Use structured English.
A person has a title (text).
A device has an owner (person) and a keeper (person, if any).
A person owns a device when the person is the device's owner.
A person looks after a device when the person is the device's keeper.
There is a person called Alice whose title is "same".
There is a person called Alice Two whose title is "same".
There is a person called Bob whose title is "same".
There is a device called First whose owner is Alice and whose keeper is Bob.
There is a device called Second whose owner is Alice Two.
There is a device called Third whose owner is Alice and whose keeper is Bob.
'''
        def report(named):
            owner = 'Alice owns' if named else 'whose owner is Alice'
            keeper = 'Bob looks after' if named else 'whose keeper is Bob'
            predicate = 'Alice owns First' if named else "First's owner is Alice"
            return (f'For each device {owner}:\n  Say "owner {{device\'s name}}".\n'
                    f'For each device {keeper}:\n  Say "keeper {{device\'s name}}".\n'
                    f'Say the number of devices {owner}.\n'
                    f'Say the number of devices {keeper}.\n'
                    f'If {predicate}:\n  Say "first belongs to Alice".\n')
        def program(named):
            return (start + report(named) + "Set First's keeper to nothing.\n" + report(named)
                    + "Set Third's keeper to Alice Two.\nSet First's owner to Alice Two.\n" + report(named)
                    + 'Try:\n  Set Third\'s owner to Bob.\n  Set Third\'s keeper to nothing.\n'
                    + '  Fail because "rollback".\nIf that fails:\n  Say "rolled back".\n'
                    + report(named) + 'Remove Third.\n' + report(named))
        outputs = []
        for named in (True, False):
            output = []
            compile_source(program(named)).run(output.append)
            outputs.append(output)
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(outputs[0], [
            'owner First', 'owner Third', 'keeper First', 'keeper Third', '2', '2', 'first belongs to Alice',
            'owner First', 'owner Third', 'keeper Third', '2', '1', 'first belongs to Alice',
            'owner Third', '1', '0',
            'rolled back', 'owner Third', '1', '0',
            '0', '0',
        ])


if __name__ == "__main__":
    unittest.main()
