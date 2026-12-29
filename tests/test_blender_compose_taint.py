import unittest

from englishscript import EnglishError, compile_source


HEADER = '''EnglishScript 1.41.
A box has a label (text).
There is a box called Real whose label is "init".
An order has a code (text).
There is an order called Lunch whose code is "ORD-42".
A customer response is text where:
  the number of words in it must be at most 20.
'''


def run_with_model(source, reply="Order ORD-42 is ready."):
    said = []
    compile_source(source).run(said.append, model=lambda *_: reply)
    return said


class BlenderComposeTaintTests(unittest.TestCase):
    def assert_imagined_rejected(self, source):
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        self.assertIn("imagined", ctx.exception.message.lower())

    def assert_private_rejected(self, source):
        with self.assertRaises(EnglishError) as ctx:
            compile_source(source)
        self.assertIn("private", ctx.exception.message.lower())

    def test_exact_repro_imagined_where_cannot_store_in_real_state(self):
        source = HEADER + '''Imagine draft code (text):
  The answer is "FAKE-99".
Compose a customer response about Lunch where it must contain draft code and let msg be the reply.
Set Real's label to msg.
Say Real's label.
'''
        self.assert_imagined_rejected(source)

    def test_imagined_where_variants_cannot_store_in_real_state(self):
        setup = HEADER + '''Imagine draft code (text):
  The answer is "FAKE-99".
Imagine draft count (number):
  The answer is 5.
'''
        clauses = (
            'it must contain "ORD" and it must not contain draft code',
            'it must contain "ORD" or it must contain draft code',
            'the number of words in it must be at most draft count',
            'it must start with "Code: {draft code}"',
        )
        for clause in clauses:
            with self.subTest(clause=clause):
                source = setup + (
                    f'Compose a customer response about Lunch where {clause} and let msg be the reply.\n'
                    "Set Real's label to msg.\n"
                )
                self.assert_imagined_rejected(source)

    def test_imagined_where_cannot_pass_to_state_changing_verb(self):
        source = HEADER + '''To store a note (text):
  Set Real's label to the note.
Imagine draft code (text):
  The answer is "FAKE-99".
Compose a customer response about Lunch where it must contain draft code and let msg be the reply.
Store msg.
'''
        self.assert_imagined_rejected(source)

    def test_imagined_where_propagates_through_let_copy(self):
        source = HEADER + '''Imagine draft code (text):
  The answer is "FAKE-99".
Compose a customer response about Lunch where it must contain draft code and let msg be the reply.
Let copy be msg.
Set Real's label to copy.
'''
        self.assert_imagined_rejected(source)

    def test_imagined_about_cannot_store_in_real_state(self):
        source = HEADER + '''Imagine draft code (text):
  The answer is "FAKE-99".
Compose a customer response about draft code and let msg be the reply.
Set Real's label to msg.
'''
        self.assert_imagined_rejected(source)

    def test_imagined_about_interpolation_cannot_store_in_real_state(self):
        source = HEADER + '''Imagine draft code (text):
  The answer is "FAKE-99".
Compose a customer response about "Order: {draft code}" and let msg be the reply.
Set Real's label to msg.
'''
        self.assert_imagined_rejected(source)

    def test_imagined_about_image_file_path_cannot_store_in_real_state(self):
        source = HEADER + '''Imagine draft path (text):
  The answer is "fake.png".
Compose a customer response about the image in the file draft path and let msg be the reply.
Set Real's label to msg.
'''
        self.assert_imagined_rejected(source)

    def test_imagined_if_branch_taints_compose_reply(self):
        inside_branch = HEADER + '''Imagine flag (yes or no):
  The answer is yes.
If flag is yes:
  Compose a customer response about Lunch and let msg be the reply.
  Set Real's label to msg.
'''
        self.assert_imagined_rejected(inside_branch)

        early_exit = HEADER + '''To draft a flag (yes or no), giving (text):
  If the flag is yes:
    The answer is "early".
  Compose a customer response about Lunch and let msg be the reply.
  The answer is msg.
Imagine flag (yes or no):
  The answer is yes.
Draft flag and let out be the result.
Set Real's label to out.
'''
        self.assert_imagined_rejected(early_exit)

        via_verb = HEADER + '''To store a note (text):
  Set Real's label to the note.
Imagine flag (yes or no):
  The answer is yes.
If flag is yes:
  Compose a customer response about Lunch and let msg be the reply.
  Store msg.
'''
        self.assert_imagined_rejected(via_verb)

    def test_non_imagined_compose_still_works(self):
        with_both = HEADER + '''Compose a customer response about Lunch where it must contain Lunch's code and let msg be the reply.
Set Real's label to msg.
Say Real's label.
'''
        self.assertEqual(run_with_model(with_both), ["Order ORD-42 is ready."])

        without_clauses = HEADER + '''Compose a customer response and let msg be the reply.
Set Real's label to msg.
Say Real's label.
'''
        self.assertEqual(run_with_model(without_clauses, "Hello customer."), ["Hello customer."])

        with_where_only = HEADER + '''Compose a customer response where it must contain Lunch's code and let msg be the reply.
Set Real's label to msg.
Say Real's label.
'''
        self.assertEqual(run_with_model(with_where_only), ["Order ORD-42 is ready."])

    def test_private_data_rejected_in_about_where_and_pc(self):
        private_header = HEADER + '''A person has a label (text) and a private secret (text).
There is a person called Alice whose label is "Alice" and whose secret is "s3cr3t".
'''
        cases = (
            "Compose a customer response about Alice's secret and let msg be the reply.\nSay msg.\n",
            "Compose a customer response about Alice and let msg be the reply.\nSay msg.\n",
            "Compose a customer response about the image in the file Alice's secret and let msg be the reply.\nSay msg.\n",
            "Compose a customer response about Lunch where it must contain Alice's secret and let msg be the reply.\nSay msg.\n",
            "Compose a customer response where it must contain Alice's secret and let msg be the reply.\nSay msg.\n",
            'If Alice\'s secret is "s3cr3t":\n  Compose a customer response about Lunch and let msg be the reply.\n  Say msg.\n',
            'If Alice\'s secret is "s3cr3t":\n  Compose a customer response where it must contain Lunch\'s code and let msg be the reply.\n  Say msg.\n',
            'If Alice\'s secret is "s3cr3t":\n  Compose a customer response and let msg be the reply.\n  Say msg.\n',
        )
        for body in cases:
            with self.subTest(body=body):
                self.assert_private_rejected(private_header + body)

    def test_private_verb_parameter_rejected_in_compose(self):
        private_header = HEADER + '''A person has a private secret (text).
There is a person called Alice whose secret is "s3cr3t".
'''
        about_case = private_header + '''To draft a note (text), giving (text):
  Compose a customer response about the note and let msg be the reply.
  The answer is msg.
Draft Alice's secret and let res be the result.
Say res.
'''
        self.assert_private_rejected(about_case)

        where_case = private_header + '''To draft a note (text), giving (text):
  Compose a customer response about Lunch where it must contain the note and let msg be the reply.
  The answer is msg.
Draft Alice's secret and let res be the result.
Say res.
'''
        self.assert_private_rejected(where_case)

        pc_case = private_header + '''To draft a note (text), giving (text):
  If the note is "s3cr3t":
    Compose a customer response and let msg be the reply.
    The answer is msg.
  The answer is "ok".
Draft Alice's secret and let res be the result.
Say res.
'''
        self.assert_private_rejected(pc_case)


if __name__ == "__main__":
    unittest.main()
