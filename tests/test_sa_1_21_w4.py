import unittest
from types import SimpleNamespace

from englishscript import EnglishError, compile_source
from englishscript import _omission
from englishscript.libraries import page


class TestW4PageOmissionAndPrivacy(unittest.TestCase):
    def test_public_page_text_sinks_are_classified(self):
        page = SimpleNamespace(kind="library", name="page")
        kind = SimpleNamespace(unit=page, word="note")
        for field in ("wording", "label", "hint", "caption", "title", "summary"):
            with self.subTest(field=field):
                self.assertTrue(_omission.is_page_text_sink(kind, field))
        self.assertFalse(_omission.is_page_text_sink(SimpleNamespace(unit=None, word="note"), "wording"))
        self.assertFalse(_omission.is_page_text_sink(kind, "look"))

    def test_nested_private_expression_is_refused_at_public_page_sink(self):
        source = '''Use the page library.
A credential has a private token (text).
A customer has a credential (credential).
There is a credential called Vault whose token is "vault-42".
There is a customer called Ada whose credential is Vault.
There is a panel called Outer.
There is a panel called Inner whose panel is Outer.
There is a note called Status whose panel is Inner.
Set Status's wording to Ada's credential's token.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("public panel", caught.exception.message.lower())
        self.assertIn("status's wording", caught.exception.message.lower())

    def test_private_source_is_refused_for_public_note(self):
        source = '''Use the page library.
A customer has a private routing key (text).
There is a customer called Ada whose routing key is "vault-42".
There is a note called Status whose wording is "ready".
Set Status's wording to Ada's routing key.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("public panel", caught.exception.message.lower())
        self.assertIn("status's wording", caught.exception.message.lower())

    def test_page_element_can_be_omitted_without_being_hidden(self):
        source = '''Use the page library.
There is a button called Secret whose label is "Remove".
Now Secret is omitted.
'''
        world = compile_source(source).run(lambda _: None)
        secret = next(thing for thing in world.named.values() if getattr(thing, "name", None) == "Secret")
        self.assertIn("omitted", secret.marks)
        self.assertNotIn("hidden", secret.marks)

    def test_omitted_parent_prevents_descendants_from_entering_page_dom(self):
        source = '''Use the page library.
There is a panel called Vault.
There is a note called Secret whose panel is Vault and whose wording is "classified".
Now Vault is omitted.
'''
        world = compile_source(source).run(lambda _: None)
        state = page._state(world)
        secret = next(thing for thing in world.things["note"] if thing.name == "Secret")
        self.assertNotIn(secret.serial, state["bound"])
        self.assertNotIn("classified", page.sketch(world))

    def test_page_omission_detaches_immediately_and_can_mount_again(self):
        source = '''Use the page library.
There is a note called Secret whose wording is "classified".
Now Secret is omitted.
'''
        world = compile_source(source).run(lambda _: None)
        state = page._state(world)
        secret = next(thing for thing in world.things["note"] if thing.name == "Secret")
        self.assertNotIn(secret.serial, state["bound"])
        secret.marks.discard("omitted")
        page.sync(world)
        self.assertIn(secret.serial, state["bound"])
        binding = state["bound"][secret.serial]
        self.assertIsNotNone(binding.inside)
        secret.marks.add("omitted")
        page.sync(world)
        self.assertIsNone(binding.inside)
        self.assertNotIn(binding.node, state["backend"].root.children)

    def test_source_helper_reports_private_public_sink_and_confidential_boundary(self):
        page = SimpleNamespace(kind="library", name="page")
        note = SimpleNamespace(unit=page, word="note")
        confidential_panel = SimpleNamespace(unit=page, word="confidential panel")
        private = SimpleNamespace(protected=True, protected_from='Ada\'s private "routing key"', text="key")
        self.assertEqual(
            _omission.public_sink_error(note, "wording", private, "Status"),
            'Status\'s wording is a sink in a public panel, so it cannot show Ada\'s private "routing key".',
        )
        self.assertIsNone(_omission.public_sink_error(note, "wording", private, "Status", True))
        self.assertIsNone(_omission.public_sink_error(confidential_panel, "title", private, "Vault"))
        self.assertIsNone(_omission.public_sink_error(note, "wording", SimpleNamespace(protected=False)))

    def test_nested_confidential_panel_allows_private_sink_but_reparent_refuses_it(self):
        page = SimpleNamespace(kind="library", name="page")
        panel = SimpleNamespace(unit=page, word="confidential panel")
        ordinary_panel = SimpleNamespace(unit=page, word="panel")
        note = SimpleNamespace(unit=page, word="note")
        private = SimpleNamespace(protected=True, protected_from="a private token", text="token")
        graph = _omission.PagePrivacyGraph()
        graph.register("vault", panel)
        graph.register("inside", ordinary_panel, "vault")
        graph.register("status", note, "inside")
        self.assertIsNone(graph.disclose("status", note, "wording", private, "Status"))
        error = graph.reparent("status", None, element="Status")
        self.assertIn("confidential text", error)

    def test_confidential_subkind_and_copied_text_keep_confidentiality(self):
        page = SimpleNamespace(kind="library", name="page")
        program = SimpleNamespace(kind="program", name=None)
        panel = SimpleNamespace(name="confidential panel", word="confidential panel", unit=page, parent="panel")
        vault = SimpleNamespace(name="vault", word="vault", unit=program, parent="confidential panel")
        kinds = {"panel": SimpleNamespace(name="panel", word="panel", unit=page, parent=None),
                 "confidential panel": panel, "vault": vault}
        public_panel = SimpleNamespace(unit=page, word="panel", name="panel")
        note = SimpleNamespace(unit=page, word="note", name="note")
        self.assertTrue(_omission.is_page_kind(vault, kinds))
        self.assertTrue(_omission.is_confidential_panel_kind(vault, kinds))
        graph = _omission.PagePrivacyGraph(kinds)
        graph.register("vault-instance", vault)
        graph.register("salary", note, "vault-instance")
        private = SimpleNamespace(protected=True, protected_from="a private salary", text="salary")
        self.assertIsNone(graph.disclose("salary", note, "wording", private, "Salary"))
        source = graph.source_protection(("field", ("thing", "salary"), "wording"))
        copied = SimpleNamespace(protected=source is not None, protected_from=source, text="Salary's wording")
        graph.register("public", note)
        error = graph.disclose("public", note, "wording", copied, "Public")
        self.assertIn("public panel", error)

    def test_unknown_panel_context_fails_closed(self):
        page = SimpleNamespace(kind="library", name="page")
        note = SimpleNamespace(unit=page, word="note")
        private = SimpleNamespace(protected=True, protected_from="a private token", text="token")
        graph = _omission.PagePrivacyGraph()
        graph.register("status", note, panel_known=False)
        self.assertIsNotNone(graph.disclose("status", note, "wording", private, "Status"))

    def test_unknown_alias_is_deferred_until_sensitivity_is_possible(self):
        page = SimpleNamespace(kind="library", name="page")
        program = SimpleNamespace(kind="program", name=None)
        note = SimpleNamespace(unit=page, word="note", name="note")
        panel = SimpleNamespace(name="confidential panel", word="confidential panel", unit=page, parent="panel")
        vault_kind = SimpleNamespace(name="vault", word="vault", unit=program, parent="confidential panel")
        graph = _omission.PagePrivacyGraph({"confidential panel": panel, "vault": vault_kind})
        self.assertFalse(graph.potentially_sensitive)
        alias_key = ("var", "copied")
        graph.record_alias(alias_key, SimpleNamespace(key=("var", "unresolved-page"), protected=False))
        self.assertIsNone(graph.source_protection(alias_key, "wording"))
        self.assertIsNone(graph.reparent(alias_key, None))
        graph.note_kind(vault_kind)
        self.assertTrue(graph.potentially_sensitive)
        self.assertIs(graph.source_protection(alias_key, "wording"), _omission.UNKNOWN_PANEL)
        self.assertIsNotNone(graph.reparent(alias_key, None))

    def test_unkeyed_scalar_alias_stays_untainted_when_confidentiality_is_possible(self):
        page = SimpleNamespace(kind="library", name="page")
        program = SimpleNamespace(kind="program", name=None)
        panel = SimpleNamespace(name="confidential panel", word="confidential panel", unit=page, parent="panel")
        vault_kind = SimpleNamespace(name="vault", word="vault", unit=program, parent="confidential panel")
        graph = _omission.PagePrivacyGraph({"confidential panel": panel, "vault": vault_kind})
        alias_key = ("var", "ordinary-copy")
        graph.record_alias(alias_key, SimpleNamespace(key=None, type="text", protected=False))
        graph.note_kind(vault_kind)
        self.assertIsNone(graph.source_protection(alias_key, "wording"))

    def test_deferred_copy_audit_catches_source_that_becomes_confidential(self):
        page = SimpleNamespace(kind="library", name="page")
        program = SimpleNamespace(kind="program", name=None)
        panel = SimpleNamespace(name="confidential panel", word="confidential panel", unit=page, parent="panel")
        note = SimpleNamespace(unit=page, word="note", name="note")
        paragraph = SimpleNamespace(unit=page, word="paragraph", name="paragraph")
        graph = _omission.PagePrivacyGraph({"confidential panel": panel})
        graph.register("salary", note)
        graph.register("public", paragraph)
        source_value = SimpleNamespace(
            key=("field", ("thing", "salary"), "wording"),
            protected=False,
            text="Salary's wording",
        )
        graph.record_alias(("var", "saved-salary"), source_value)
        copy = SimpleNamespace(key=("var", "saved-salary"), protected=False, text="copied salary")
        self.assertIsNone(graph.disclose("public", paragraph, "wording", copy, "Public", line=42))
        graph.register("vault", panel)
        self.assertIsNone(graph.reparent("salary", "vault"))
        errors = graph.audit()
        self.assertEqual(len(errors), 1)
        self.assertIn("Public's wording", errors[0])
        self.assertIn("confidential wording", errors[0])
        self.assertEqual(graph.audit_findings(), ((errors[0], 42),))

    def test_confidential_subkind_accepts_private_text_in_compile_source(self):
        source = '''Use the page library.
A customer has a private routing key (text).
There is a customer called Ada whose routing key is "vault-42".
A vault is a kind of confidential panel.
There is a vault called Payroll.
There is a note called Secret whose panel is Payroll and whose wording is Ada's routing key.
'''
        compile_source(source)

    def test_copying_confidential_page_text_into_public_sink_is_refused(self):
        source = '''Use the page library.
A customer has a private routing key (text).
There is a customer called Ada whose routing key is "vault-42".
There is a confidential panel called Vault.
There is a note called Salary whose panel is Vault and whose wording is Ada's routing key.
There is a paragraph called Public.
Set Public's wording to Salary's wording.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("public panel", caught.exception.message.lower())
        self.assertIn("public's wording", caught.exception.message.lower())
        self.assertIn("private routing key", caught.exception.message.lower())

    def test_alias_of_confidential_page_text_remains_tainted(self):
        source = '''Use the page library.
A customer has a private routing key (text).
There is a customer called Ada whose routing key is "vault-42".
There is a confidential panel called Vault.
There is a note called Salary whose panel is Vault and whose wording is Ada's routing key.
There is a paragraph called Public.
Let copied salary be Salary's wording.
Set Public's wording to copied salary.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("public panel", caught.exception.message.lower())

    def test_confidential_reparent_is_refused_even_in_conditional_branch(self):
        source = '''Use the page library.
A customer has a private routing key (text).
There is a customer called Ada whose routing key is "vault-42".
There is a confidential panel called Vault.
There is a note called Salary whose panel is Vault and whose wording is Ada's routing key.
There is a panel called Public.
Let admin access be yes.
If admin access is yes:
  Set Salary's panel to Public.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("confidential text", caught.exception.message.lower())

    def test_later_confidential_reparent_invalidates_earlier_text_copy(self):
        source = '''Use the page library.
There is a paragraph called Public.
There is a note called Salary whose wording is "unclassified".
Let copied be Salary's wording.
Set Public's wording to copied.
There is a confidential panel called Vault.
Set Salary's panel to Vault.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("public panel", caught.exception.message.lower())
        self.assertIn("copied", caught.exception.message.lower())

    def test_omitted_is_distinct_from_hidden(self):
        self.assertTrue(_omission.is_omitted(SimpleNamespace(marks={"omitted"})))
        self.assertFalse(_omission.is_omitted(SimpleNamespace(marks={"hidden"})))


if __name__ == "__main__":
    unittest.main()
