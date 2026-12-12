import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from englishscript import compile_file
from englishscript._decision_view import render_decision


class ReviewExamplesTests(unittest.TestCase):
    def source(self, folder):
        path = Path(folder) / "review.english"
        path.write_text("To inspect:\n  For example, 1 is 1.\nInspect.\n", encoding="utf-8")
        return path

    def test_declared_and_observed_examples_link_to_source(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.source(folder)
            program = compile_file(path)
            page = render_decision(program, "inspect")
            self.assertIn("Declared; no verified observation", page)
            self.assertIn('href="#source-review.english:2"', page)
            program.test()
            page = render_decision(program, "inspect")
            self.assertIn("Observed: held", page)
            self.assertIn("not universal guarantees", page)

    def test_mutated_returned_result_is_not_observed(self):
        with tempfile.TemporaryDirectory() as folder:
            program = compile_file(self.source(folder))
            results = program.test()
            results[0].held = False
            page = render_decision(program, "inspect")
            self.assertIn("Declared; no verified observation", page)
            self.assertNotIn("Observed: did not hold", page)

    def test_aborted_retry_invalidates_previous_observation(self):
        with tempfile.TemporaryDirectory() as folder:
            program = compile_file(self.source(folder))
            program.test()
            with patch.object(program, "run", side_effect=RuntimeError("stopped")):
                with self.assertRaises(RuntimeError):
                    program.test()
            self.assertNotIn("Observed: held", render_decision(program, "inspect"))

    def test_changed_source_withholds_examples_and_observations(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.source(folder)
            program = compile_file(path)
            program.test()
            path.write_text(path.read_text(encoding="utf-8").replace("1 is 1", "1 is 2"), encoding="utf-8")
            page = render_decision(program, "inspect")
            self.assertIn("Examples are withheld", page)
            self.assertNotIn("Observed: held", page)

    def test_public_parameters_report_passing_and_failing_examples(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "quantity.english"
            path.write_text('Let initial be 2.\n'
                            'To inspect a quantity (number):\n'
                            '  For example, the quantity + 1 is 3.\n'
                            '  For example, the quantity is 5.\n'
                            'Inspect initial.\n', encoding="utf-8")
            program = compile_file(path)
            program.test()
            page = render_decision(program, "inspect")
            self.assertIn('Observed: held · <a href="#source-quantity.english:3"', page)
            self.assertIn('Observed: did not hold · <a href="#source-quantity.english:4"', page)
            self.assertNotIn("In fact", page)

    def test_public_parameter_controls_an_example(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "branch.english"
            path.write_text('To inspect a quantity (number):\n'
                            '  If the quantity is at least 2:\n'
                            '    For example, the quantity + 1 is 4.\n'
                            'Inspect 3.\n', encoding="utf-8")
            program = compile_file(path)
            program.test()
            self.assertIn("Observed: held", render_decision(program, "inspect"))

    def test_protected_control_and_arguments_never_reveal_execution(self):
        prefix = ('A person has a confidential note (text).\n'
                  'There is a person called Alice whose note is "secret".\n')
        bodies = (
            'To inspect:\n  If Alice\'s note is "secret":\n'
            '    For example, 1 is 1.\nInspect.\n',
            'To inspect:\n  For example, 1 is 1.\n'
            'If Alice\'s note is "secret":\n  Inspect.\n',
            'To inspect a value (text):\n  For example, the value is "secret".\n'
            'Inspect Alice\'s note.\n',
        )
        for body in bodies:
            with self.subTest(body=body), tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "privacy.english"
                path.write_text(prefix + body, encoding="utf-8")
                program = compile_file(path)
                program.test()
                page = render_decision(program, "inspect")
                self.assertIn("Declared; no verified observation", page)
                self.assertNotIn("Observed: held", page)
                self.assertNotIn("Observed: did not hold", page)

    def test_private_example_is_not_rendered(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "private.english"
            path.write_text("A person has a confidential note (text).\n"
                            "There is a person called Alice whose note is \"secret\".\n"
                            "To inspect:\n  For example, Alice's note is \"secret\".\nInspect.\n", encoding="utf-8")
            program = compile_file(path)
            program.test()
            page = render_decision(program, "inspect")
            self.assertNotIn("secret", page)
            self.assertNotIn("Observed: held", page)


if __name__ == "__main__":
    unittest.main()
