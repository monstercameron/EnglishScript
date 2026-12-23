import unittest

from englishscript import EnglishError, compile_source, prove_source
from englishscript._questions import web_mutation_questions
from englishscript.lexer import read_source
from englishscript.libraries import page


CONFIDENTIAL = """Use the page library.
A customer has a confidential routing key (text).
There is a customer called Ada whose routing key is "secret-99".
"""


class UIGuaranteeTests(unittest.TestCase):
    def test_issue_18_three_example_sentences_compile_and_prove(self):
        source = '''Use the page library.
No confidential value may be shown in any public panel.
A cart has an item count (number).
There is a cart called Shopping Cart whose item count is 0.
There is a button called Checkout whose label is "Pay now".
Keep Checkout disabled when Shopping Cart's item count is 0.
The Checkout button is provably always disabled when Shopping Cart's item count is 0.

A user has a title (text).
An administrator is a kind of user.
There is a user called Current User whose title is "Guest".
There is a button called Delete whose label is "Delete".
Keep Delete omitted unless Current User is an administrator.
The Delete button is provably omitted unless Current User is an administrator.
'''
        program = compile_source(source)
        results = [r for r in prove_source(source)[0] if "provably" in r.line.text]
        self.assertEqual(len(results), 2)
        self.assertTrue(all(r.status == "holds" for r in results))

        world = program.run(lambda *_: None)
        state = page._state(world)
        delete_btn = world.named[program.compiler.names["delete"].slot]
        self.assertIn("omitted", delete_btn.marks)
        self.assertNotIn(delete_btn.serial, state["bound"])

    def test_the_name_kind_target_rejects_mismatched_kind_and_missing_keep(self):
        wrong_kind = '''Use the page library.
Let item count be 0.
There is a button called Checkout whose label is "Pay now".
Keep Checkout disabled when item count is 0.
The Checkout panel is provably always disabled when item count is 0.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(wrong_kind)
        self.assertIn("button, not a panel", caught.exception.message)

        missing_keep = '''Use the page library.
Let item count be 0.
There is a button called Checkout whose label is "Pay now".
The Checkout button is provably always disabled when item count is 0.
'''
        with self.assertRaises(EnglishError) as missing_err:
            compile_source(missing_keep)
        self.assertEqual(missing_err.exception.message, "Checkout can remain enabled when item count is 0.")

    def test_privacy_declaration_still_blocks_all_public_text_sinks(self):
        for name, creation in (
            ("wording", 'There is a note called Status whose wording is Ada\'s routing key.'),
            ("label", 'There is a button called Go whose label is Ada\'s routing key.'),
            ("hint", 'There is a field called Box whose label is "Box" and whose hint is Ada\'s routing key.'),
            ("caption", 'There is a picture called Photo whose source is "/a.png" and whose caption is Ada\'s routing key.'),
            ("title", 'There is a panel called Public whose title is Ada\'s routing key.'),
            ("summary", 'There is an expander called Details whose summary is Ada\'s routing key.'),
        ):
            source = (
                "Use the page library.\n"
                "No confidential value may be shown in any public panel.\n"
                "A customer has a confidential routing key (text).\n"
                'There is a customer called Ada whose routing key is "secret-99".\n'
                f"{creation}\n"
            )
            with self.subTest(sink=name), self.assertRaises(EnglishError) as caught:
                compile_source(source)
            self.assertIn("public panel", caught.exception.message.lower())

    def test_ui_omission_proof_does_not_silence_server_authority_question(self):
        source = '''Use the page library.
Use the web library.
Let admin be no.
There is a button called Delete whose label is "Delete".
Keep Delete omitted unless admin is yes.
The Delete button is provably omitted unless admin is yes.
To delete remotely:
  Send "remove" to "https://api.example.com/delete" and let outcome (text) be the reply.
'''
        program = compile_source(source)
        self.assertTrue(any(r.status == "holds" for r in program.compiler.proof_results))
        lines = read_source(source)
        questions = web_mutation_questions(program.compiler, lines, "app.english")
        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0]["check"], "unguarded_web_mutation")
        self.assertIn("receiving server", questions[0]["question"].lower())


    def test_confidential_text_cannot_reach_a_public_note_through_a_verb(self):
        source = CONFIDENTIAL + """There is a note called Public Note whose wording is "x".
To display a secret (text) on a target (note):
  Set the target's wording to the secret.
Display {shown} on Public Note.
"""
        compile_source(source.format(shown='"hello"'))
        with self.assertRaisesRegex(EnglishError, "private data"):
            compile_source(source.format(shown="Ada's routing key"))

    def test_an_element_inside_a_confidential_panel_may_show_confidential_text(self):
        source = CONFIDENTIAL + """There is a {panel} called Vault.
Inside Vault:
  There is a note called Slip whose wording is Ada's routing key.
"""
        compile_source(source.format(panel="confidential panel"))
        with self.assertRaisesRegex(EnglishError, "public panel"):
            compile_source(source.format(panel="panel"))

    def test_mounted_only_when_leaves_the_element_out_and_is_proved_across_reactions(self):
        source = """Use the page library.
Let admin be no.
There is a button called Promote whose label is "Promote".
There is a panel called Secret Tools.
Keep Secret Tools mounted only when admin is yes.
Whenever Promote becomes pressed:
  Set admin to yes.
The Secret Tools panel is provably omitted unless admin is yes.
"""
        self.assertEqual([r.status for r in prove_source(source)[0]], ["holds"])
        world = compile_source(source).run(lambda *_: None)
        tools = world.named["secret tools"]
        self.assertIn("omitted", tools.marks)
        page.press(world, "Promote")
        self.assertNotIn("omitted", tools.marks)

    def test_a_wrong_claim_about_a_value_a_reaction_changes_is_not_proved(self):
        source = """Use the page library.
Let total be 0.
There is a button called Bump whose label is "Bump".
There is a button called Pay whose label is "Pay".
Keep Pay disabled when total is less than 0.
Whenever Bump becomes pressed:
  Set total to 5.
Pay is provably disabled when total is less than 1.
"""
        self.assertNotIn("holds", [r.status for r in prove_source(source)[0]])


if __name__ == "__main__":
    unittest.main()
