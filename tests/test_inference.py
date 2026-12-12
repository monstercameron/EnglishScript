import tempfile
import unittest
from dataclasses import FrozenInstanceError
from fractions import Fraction
from pathlib import Path

from englishscript import compile_source
from englishscript._inference import Atom, FiniteRelation, RelationError, RelationProgram, RelationSpec, Rule, Variable, supported_membership
from englishscript.lexer import EnglishError


class InferenceTests(unittest.TestCase):
    def test_transitive_relation_closes_cycles(self):
        relation = FiniteRelation("reports", ("text", "text"), [("a", "b"), ("b", "c"), ("c", "a")], [
            Rule(Atom("reports", (Variable("employee"), Variable("manager"))), (
                Atom("reports", (Variable("employee"), Variable("middle"))), Atom("reports", (Variable("middle"), Variable("manager")))))
        ])
        self.assertIs(relation.contains("a", "c"), True)
        self.assertIs(relation.contains("c", "b"), True)
        self.assertIs(relation.contains("x", "b"), False)
        self.assertIsNone(relation.contains(1, "b"))

    def test_stratified_negation_and_negative_cycle_refusal(self):
        program = RelationProgram(
            [RelationSpec.create("edge", ("text", "text"), [("a", "b")]),
             RelationSpec.create("blocked", ("text",), []),
             RelationSpec.create("clear", ("text",), [])],
            [Rule(Atom("clear", (Variable("person"),)), (Atom("edge", (Variable("person"), Variable("manager"))), Atom("blocked", (Variable("person"),), True)))],
        )
        self.assertIs(program.contains("clear", "a"), True)
        with self.assertRaisesRegex(RelationError, "negative dependency cycle"):
            RelationProgram(
                [RelationSpec.create("domain", ("text",), [("a",)]),
                 RelationSpec.create("left", ("text",), []), RelationSpec.create("right", ("text",), [])],
                [Rule(Atom("left", (Variable("person"),)), (Atom("domain", (Variable("person"),)), Atom("right", (Variable("person"),), True))),
                 Rule(Atom("right", (Variable("person"),)), (Atom("domain", (Variable("person"),)), Atom("left", (Variable("person"),), True)))],
            )

    def test_negated_premise_must_follow_its_positive_binding(self):
        with self.assertRaisesRegex(RelationError, "already be bound"):
            RelationProgram(
                [RelationSpec.create("domain", ("text",), [("a",)]),
                 RelationSpec.create("blocked", ("text",), []),
                 RelationSpec.create("allowed", ("text",), [])],
                [Rule(Atom("allowed", (Variable("person"),)),
                      (Atom("blocked", (Variable("person"),), True), Atom("domain", (Variable("person"),))))],
            )

    def test_unsafe_rule_refused(self):
        with self.assertRaisesRegex(RelationError, "Unsafe"):
            FiniteRelation("pairs", ("text", "text"), [], [
                Rule(
                    Atom("pairs", (Variable("employee"), Variable("manager"))),
                    (Atom("pairs", (Variable("employee"), Variable("middle"))),),
                )
            ])

    def test_source_declaration_and_membership_condition(self):
        source = '''A finite relation named reports from text to text has facts:
    "Maya" and "Lin".
    "Lin" and "Rin".
    A rule says reports(employee, manager) when reports(employee, middle) and reports(middle, manager).
If the reports relation contains ("Maya", "Rin"):
    Say "known".
'''
        out = []
        compile_source(source).run(out=out.append, testing=True)
        self.assertEqual(out, ["known"])

    def test_quoted_question_marks_are_data_not_variables(self):
        source = '''A finite relation named links from text to text has facts:
    "a" and "?who".
    "?who" and "?".
    A rule says links(employee, manager) when links(employee, middle) and links(middle, manager).
If the links relation contains ("a", "?"):
    Say "literal strings".
'''
        out = []
        compile_source(source).run(out=out.append, testing=True)
        self.assertEqual(out, ["literal strings"])

    def test_exact_numeric_literal_and_mixed_columns_through_compiler(self):
        source = '''A finite relation named rate from number to text has facts:
    0.1 and "exact".
If the rate relation contains (0.10000000000000001, "exact"):
    Say "rounded together".
If the rate relation contains (0.1, "exact"):
    Say "exact fraction".
'''
        out = []
        compile_source(source).run(out=out.append, testing=True)
        self.assertEqual(out, ["exact fraction"])

    def test_compiler_rejects_bad_query_arity_type_and_comma(self):
        suffix = 'A finite relation named links from text to text has facts:\n    "a" and "b".\n'
        for query in (
            'If the links relation contains ("a"):\n    Say "bad".\n',
            'If the links relation contains (1, "b"):\n    Say "bad".\n',
            'If the links relation contains ("a" "b"):\n    Say "bad".\n',
        ):
            with self.subTest(query=query), self.assertRaises(EnglishError):
                compile_source(suffix + query)

    def test_compiler_rejects_interpolated_text(self):
        source = '''A finite relation named labels from text to text has facts:
    "{name}" and "hidden".
'''
        with self.assertRaisesRegex(EnglishError, "fill-ins"):
            compile_source(source)

    def test_compiler_decodes_quoted_text_with_lexer_value(self):
        source = '''A finite relation named labels from text to text has facts:
    "The word ""yes""" and "known".
If the labels relation contains ("The word ""yes""", "known"):
    Say "decoded".
'''
        out = []
        compile_source(source).run(out=out.append, testing=True)
        self.assertEqual(out, ["decoded"])

    def test_compiler_rejects_duplicate_relation_names(self):
        source = '''A finite relation named links from text to text has facts:
    "a" and "b".
A finite relation named links from text to text has facts:
    "c" and "d".
'''
        with self.assertRaisesRegex(EnglishError, "declared more than once"):
            compile_source(source)

    def test_compiler_rejects_malformed_declaration_rows(self):
        malformed = (
            '''A finite relation named links from text to text has facts extra:
    "a" and "b".
''',
            '''A finite relation named links from text to text has facts:
    "a" and "b" and.
''',
            '''A finite relation named links from text to text has facts:
    A rule says links(employee, manager) when links(employee, middle) and.
''',
        )
        for source in malformed:
            with self.subTest(source=source), self.assertRaises(EnglishError):
                compile_source(source)

    def test_chapter_cannot_see_program_relation(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "policy.english").write_text(
                'If the links relation contains ("a", "b"):\n    Say "leaked".\n', encoding="utf-8")
            source = '''A finite relation named links from text to text has facts:
    "a" and "b".
Use the policy chapter.
'''
            with self.assertRaises(EnglishError):
                compile_source(source, folder=Path(folder), name="main.english")

    def test_join_work_limit_reaches_language_error(self):
        source = '''A finite relation named links from text to text has facts:
    "a" and "b".
    A rule says links(employee, manager) when links(employee, middle) and links(middle, manager).
If the links relation contains ("a", "b"):
    Say "known".
'''
        program = compile_source(source)
        relation_program = next(iter(program.compiler.inference_programs.values()))
        relation_program.join_limit = 1
        with self.assertRaisesRegex(EnglishError, "join-work limit"):
            program.run(out=lambda _: None, testing=True)

    def test_unknown_is_explicit_for_unsupported_membership(self):
        relation = FiniteRelation("labels", ("text", "number"), [("public", Fraction(1, 3))])
        self.assertIsNone(supported_membership(relation, ("public",)))
        self.assertIsNone(supported_membership(object(), ("public", Fraction(1, 3))))
        self.assertIs(relation.contains("public", Fraction(1, 3)), True)

    def test_source_query_refuses_an_unknown_engine_result(self):
        source = '''A finite relation named labels from text to text has facts:
    "public" and "label".
If the labels relation contains ("public", "label"):
    Say "known".
'''
        program = compile_source(source)
        relation_program = next(iter(program.compiler.inference_programs.values()))
        relation_program.contains = lambda name, *values: None
        with self.assertRaisesRegex(EnglishError, "answer.*unknown"):
            program.run(out=lambda _: None, testing=True)

    def test_relation_cannot_read_globals_or_thing_fields(self):
        relation = FiniteRelation("access", ("text", "text"), [("public", "role")])
        self.assertIs(relation.contains("private person", "secret"), False)
        self.assertIs(relation.contains("public", "role"), True)
        with self.assertRaises(FrozenInstanceError):
            relation.facts = frozenset()


if __name__ == "__main__":
    unittest.main()
