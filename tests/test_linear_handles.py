import unittest
from pathlib import Path
import tempfile

from englishscript.compiler import EnglishError, compile_source, prove_source
from englishscript.linter import lint


TOKEN = '''A prescription token is a single-use record with:
  a patient code (text).
  a medicine (text).

To dispense a prescription (consuming prescription token) at a pharmacy (text):
  Say "Dispensing {the prescription's medicine} at {the pharmacy}."

To cancel a prescription (consuming prescription token):
  Say "Cancelled {the prescription's medicine}."
'''


class LinearHandleTests(unittest.TestCase):
    def compile(self, body):
        return compile_source(TOKEN + "\n" + body)

    def test_consuming_roles_accept_and_execute_once(self):
        output = []
        program = self.compile('''Let rx be a prescription token whose patient code is "P-14", whose medicine is "Amoxicillin".
Say "The variable name rx appears in this quotation."
Dispense rx at "North Wing".
''')
        program.run(out=output.append)
        self.assertEqual(output, ["The variable name rx appears in this quotation.", "Dispensing Amoxicillin at North Wing."])

    def test_refuses_double_consumption(self):
        source = TOKEN + '''
Let rx be a prescription token whose patient code is "P-14", whose medicine is "Amoxicillin".
Dispense rx at "North Wing".
Cancel rx.
'''
        with self.assertRaisesRegex(EnglishError, "used after consumption") as caught:
            compile_source(source)
        self.assertEqual(caught.exception.line.text.strip(), "Cancel rx.")
        with self.assertRaisesRegex(EnglishError, "used after consumption"):
            prove_source(source)
        problems = lint(source)
        self.assertTrue(any("used after consumption" in problem.message for problem in problems))

    def test_refuses_one_handle_in_two_call_roles(self):
        source = TOKEN + '''
To compare a first prescription (consuming prescription token) with a second prescription (prescription token):
  Say "Compared {the first prescription's medicine}."

Let rx be a prescription token whose patient code is "P-14", whose medicine is "Amoxicillin".
Compare rx with rx.
'''
        with self.assertRaisesRegex(EnglishError, "cannot fill two roles"):
            compile_source(source)

    def test_refuses_unconsumed_local(self):
        with self.assertRaisesRegex(EnglishError, "must be consumed before leaving"):
            self.compile('''Let rx be a prescription token whose patient code is "P-14", whose medicine is "Amoxicillin".
Say "finished".
''')

    def test_consuming_role_cannot_be_declared_for_copyable_record(self):
        source = '''A note is a record with a label (text).
To discard a note (consuming note):
  Say "Discarded {the note's label}."
'''
        with self.assertRaisesRegex(EnglishError, "single-use record"):
            compile_source(source)

    def test_every_branch_must_agree_on_consumption(self):
        with self.assertRaisesRegex(EnglishError, "every branch"):
            self.compile('''Let rx be a prescription token whose patient code is "P-14", whose medicine is "Amoxicillin".
If 1 is 1:
  Dispense rx at "North Wing".
Otherwise:
  Say "not today".
''')

    def test_branches_can_each_consume(self):
        output = []
        program = self.compile('''Let rx be a prescription token whose patient code is "P-14", whose medicine is "Amoxicillin".
If 1 is 1:
  Dispense rx at "North Wing".
Otherwise:
  Cancel rx.
''')
        program.run(out=output.append)
        self.assertEqual(len(output), 1)

    def test_refuses_aliasing_copy(self):
        with self.assertRaisesRegex(EnglishError, "cannot be copied"):
            self.compile('''Let rx be a prescription token whose patient code is "P-14", whose medicine is "Amoxicillin".
Let another be rx.
Dispense rx at "North Wing".
''')

    def test_refuses_collection_storage(self):
        with self.assertRaisesRegex(EnglishError, "cannot escape into a field, collection"):
            self.compile('''Let rx be a prescription token whose patient code is "P-14", whose medicine is "Amoxicillin".
Let receipts be a list of rx.
Dispense rx at "North Wing".
''')

    def test_cleanup_consumes_before_early_exit(self):
        with self.assertRaisesRegex(EnglishError, "must be consumed before leaving"):
            self.compile('''Let rx be a prescription token whose patient code is "P-14", whose medicine is "Amoxicillin".
Before leaving:
  Cancel rx.
End the program.
''')

    def test_cleanup_consumes_at_normal_scope_exit(self):
        output = []
        program = self.compile('''Let rx be a prescription token whose patient code is "P-14", whose medicine is "Amoxicillin".
Before leaving:
  Cancel rx.
''')
        program.run(out=output.append)
        self.assertEqual(output, ["Cancelled Amoxicillin."])

    def test_loop_cannot_consume_outer_handle(self):
        with self.assertRaisesRegex(EnglishError, "Loop cannot consume"):
            self.compile('''Let rx be a prescription token whose patient code is "P-14", whose medicine is "Amoxicillin".
Repeat 2 times:
  Dispense rx at "North Wing".
''')

    def test_refuses_read_in_condition_after_consumption(self):
        with self.assertRaisesRegex(EnglishError, "used after consumption in a condition"):
            self.compile('''Let rx be a prescription token whose patient code is "P-14", whose medicine is "Amoxicillin".
Dispense rx at "North Wing".
If the rx's medicine is "Amoxicillin":
  Say "reused".
''')

    def test_refuses_linear_value_across_strand_boundary(self):
        with self.assertRaisesRegex(EnglishError, "strand boundary"):
            self.compile('''Let rx be a prescription token whose patient code is "P-14", whose medicine is "Amoxicillin".
Meanwhile:
  Say "background work".
Dispense rx at "North Wing".
''')

    def test_borrowed_role_cannot_escape_to_consuming_nested_call(self):
        source = TOKEN + '''
To forward a prescription (prescription token):
  Cancel prescription.

Let rx be a prescription token whose patient code is "P-14", whose medicine is "Amoxicillin".
Dispense rx at "North Wing".
'''
        with self.assertRaisesRegex(EnglishError, "Borrowed single-use role"):
            compile_source(source)

    def test_consuming_role_can_delegate_to_another_consumer(self):
        source = TOKEN + '''
To forward a prescription (consuming prescription token):
  Cancel prescription.

Let rx be a prescription token whose patient code is "P-14", whose medicine is "Amoxicillin".
Forward rx.
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["Cancelled Amoxicillin."])

    def test_imported_chapter_consumers_are_matched_by_unit_and_line(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            chapter = '''A prescription token is a single-use record with:
  a patient code (text).
  a medicine (text).
To transfer a prescription (consuming prescription token):
  Say "Transferred {the prescription's medicine}."
'''
            (folder / "vault.english").write_text(chapter, encoding="utf-8")
            source = '''Use the vault chapter.


To audit a prescription (prescription token):
  Say "Audited {the prescription's medicine}."

Let rx be a prescription token whose patient code is "P-14", whose medicine is "Amoxicillin".
Audit rx.
Transfer rx.
'''
            output = []
            compile_source(source, folder=folder).run(out=output.append)
            self.assertEqual(output, ["Audited Amoxicillin.", "Transferred Amoxicillin."])

    def test_effectful_consumer_is_refused_inside_try(self):
        with self.assertRaisesRegex(EnglishError, "effectful consumer"):
            self.compile('''Let rx be a prescription token whose patient code is "P-14", whose medicine is "Amoxicillin".
Try:
  Dispense rx at "North Wing".
If that fails:
  Say "retry".
''')


if __name__ == "__main__":
    unittest.main()
