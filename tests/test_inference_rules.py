import unittest

from englishscript import compile_source
from englishscript._inference import RelationError, RelationProgram, RelationSpec, Rule, Atom, Variable
from englishscript.lexer import EnglishError


class InferenceRuleTests(unittest.TestCase):
    def test_public_source_accepts_recursive_relation_in_plain_form(self):
        source = '''A finite relation named reports from text to text has facts:
    "Maya" and "Lin".
    "Lin" and "Rin".
    A rule says reports from employee to manager when reports from employee to middle and reports from middle to manager.
If the reports relation contains ("Maya", "Rin"):
    Say "in the chain".
'''
        output = []
        compile_source(source).run(out=output.append, testing=True)
        self.assertEqual(output, ["in the chain"])

    def test_public_source_accepts_stratified_natural_negation(self):
        source = '''A finite relation named candidate from text to text has facts:
    "Maya" and "ICU".
    "Lin" and "ICU".
A finite relation named blocked from text to text has facts:
    "Lin" and "ICU".
A finite relation named allowed from text to text has facts:
    A rule says allowed from person to role when candidate from person to role and there is no blocked from person to role.
If the allowed relation contains ("Maya", "ICU"):
    Say "available".
If the allowed relation contains ("Lin", "ICU"):
    Say "unavailable".
'''
        output = []
        compile_source(source).run(out=output.append, testing=True)
        self.assertEqual(output, ["available"])

    def test_recursive_results_do_not_depend_on_rule_or_fact_order(self):
        facts = [("a", "b"), ("b", "c"), ("c", "d")]
        first = Rule(Atom("path", (Variable("from"), Variable("to"))), (
            Atom("edge", (Variable("from"), Variable("to"))),))
        recursive = Rule(Atom("path", (Variable("from"), Variable("to"))), (
            Atom("path", (Variable("from"), Variable("middle"))),
            Atom("edge", (Variable("middle"), Variable("to")))))
        left = RelationProgram((
            RelationSpec.create("edge", ("text", "text"), facts),
            RelationSpec.create("path", ("text", "text"))), (first, recursive))
        right = RelationProgram((
            RelationSpec.create("path", ("text", "text")),
            RelationSpec.create("edge", ("text", "text"), reversed(facts))), (recursive, first))
        self.assertEqual(left.evaluate(), right.evaluate())

    def test_public_source_refuses_negative_dependency_cycle(self):
        source = '''A finite relation named domain from text to text has facts:
    "Maya" and "ICU".
A finite relation named left from text to text has facts:
    A rule says left from person to role when domain from person to role and there is no right from person to role.
A finite relation named right from text to text has facts:
    A rule says right from person to role when domain from person to role and there is no left from person to role.
'''
        with self.assertRaisesRegex(EnglishError, "negative dependency cycle"):
            compile_source(source)

    def test_public_source_refuses_unsafe_negation(self):
        source = '''A finite relation named blocked from text to text has facts:
    "Lin" and "ICU".
A finite relation named allowed from text to text has facts:
    A rule says allowed from person to role when there is no blocked from person to role and candidate from person to role.
A finite relation named candidate from text to text has facts:
    "Maya" and "ICU".
'''
        with self.assertRaisesRegex(EnglishError, "already be bound"):
            compile_source(source)

    def test_unknown_relation_in_natural_rule_is_refused(self):
        source = '''A finite relation named links from text to text has facts:
    A rule says links from person to target when missing from person to target.
'''
        with self.assertRaisesRegex(EnglishError, "declared relation"):
            compile_source(source)


if __name__ == "__main__":
    unittest.main()
