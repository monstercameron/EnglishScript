import contextlib
import io
import json
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from englishscript.__main__ import main, test_program
from englishscript.runtime import Example


class CLIIntegrationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / 'program.english').write_text('Say "Hello".\n', encoding='utf-8')
        (self.root / 'project.english').write_text(
            'Project Example.\nVersion 1.0.0.\nThe main program is program.\n', encoding='utf-8')
        self.stdout = io.StringIO()
        self.stderr = io.StringIO()
        self.enterContext(contextlib.redirect_stdout(self.stdout))
        self.enterContext(contextlib.redirect_stderr(self.stderr))

    def decision_view(self):
        return types.SimpleNamespace(render_decision=lambda program, name: f'<html>{name}</html>')

    def compiled_program(self):
        return types.SimpleNamespace()

    def hybrid_target(self):
        artifact = types.SimpleNamespace(routes=['/'], warnings=[])
        calls = []

        def build(source, **kwargs):
            calls.append(kwargs)
            return artifact

        target = types.SimpleNamespace(
            build_hybrid_site=build,
            write_build_artifact=lambda item, output: ['index.html'],
            calls=calls,
        )
        return target

    def test_existing_file_check_argument_still_works(self):
        with patch('englishscript.__main__.compile_source', return_value=self.compiled_program()):
            self.assertEqual(main([str(self.root / 'program.english'), '--check']), 0)
        self.assertIn('Nothing was run.', self.stdout.getvalue())

    def test_decision_renders_read_only_view_for_file(self):
        with patch.dict('sys.modules', {'englishscript._decision_view': self.decision_view()}), \
                patch('englishscript.__main__.compile_source', return_value=self.compiled_program()):
            self.assertEqual(main([str(self.root / 'program.english'), '--decision', 'approval']), 0)
        self.assertEqual(self.stdout.getvalue(), '<html>approval</html>\n')

    def test_decision_uses_real_compiler_and_renderer(self):
        source = self.root / 'decision.english'
        source.write_text('To greet:\n  Say "Hello".\n', encoding='utf-8')
        self.assertEqual(main([str(source), '--decision', 'greet']), 0)
        self.assertIn('<!doctype html>', self.stdout.getvalue())
        self.assertIn('Decision review: greet', self.stdout.getvalue())

    def test_describe_uses_real_source_analysis_and_json_format(self):
        source = self.root / 'decision.english'
        source.write_text('To greet:\n  Say "Hello".\n', encoding='utf-8')
        self.assertEqual(main([str(source), '--describe', '--format', 'json']), 0)
        self.assertIn('"verbs"', self.stdout.getvalue())

    def test_project_describe_forwards_format_and_actor(self):
        (self.root / 'program.english').write_text('To greet a guest (text):\n  Say guest.\n', encoding='utf-8')
        self.assertEqual(main(['describe', str(self.root), '--format', 'json']), 0)
        self.assertIn('"verbs"', self.stdout.getvalue())

    def test_named_structured_scenario_runs_through_cli(self):
        source = self.root / 'scenario.english'
        source.write_text('Use structured English.\nExample "approved order":\n  For example, 1 is 1.\n', encoding='utf-8')
        self.assertEqual(main([str(source), '--test']), 0)
        output = self.stdout.getvalue()
        self.assertIn('Scenario: approved order:', output)
        self.assertIn('holds: For example, 1 is 1.', output)

    def test_questions_json_runs_real_source_analysis(self):
        source = self.root / 'program.english'
        self.assertEqual(main([str(source), '--questions', '--json']), 0)
        self.assertTrue(self.stdout.getvalue().lstrip().startswith('['))

    def test_why_and_removal_json_run_real_source_analysis(self):
        source = self.root / 'program.english'
        self.assertEqual(main([str(source), '--why', '1', '--json']), 0)
        self.assertIn('"line": 1', self.stdout.getvalue())
        self.stdout.seek(0)
        self.stdout.truncate(0)
        self.assertEqual(main([str(source), '--what-if-removed', '1', '--json']), 0)
        self.assertIn('"removed_lines"', self.stdout.getvalue())

    def test_semantic_diff_json_compares_real_files(self):
        old = self.root / 'old.english'
        new = self.root / 'new.english'
        old.write_text('To work out the doubled (number) of a n (number):\n  The answer is the n * 2.\n', encoding='utf-8')
        new.write_text('To work out the doubled (number) of a n (number):\n  The answer is the n * 3.\n', encoding='utf-8')
        self.assertEqual(main(['--diff', str(old), str(new), '--json']), 1)
        self.assertIn('"compared"', self.stdout.getvalue())

    def test_semantic_diff_reports_sampled_changes_and_removals_to_callers(self):
        old = self.root / 'old.english'
        new = self.root / 'new.english'
        source = '''To work out the total cost (USD) of a basket (list of USD):
  Let subtotal be $0.
  For each amount in the basket:
    Set subtotal to subtotal + amount.
  The answer is subtotal.
'''
        old.write_text(source, encoding='utf-8')
        for replacement, message in ((source.replace('is subtotal.', 'is subtotal + $1.'), 'Changed in sampled runs'),
                                     ('Say "Ready".\n', 'Removed worked-out value')):
            with self.subTest(message=message):
                new.write_text(replacement, encoding='utf-8')
                code = main(['--diff', str(old), str(new), '--samples', '7'])
                self.assertIn(message, self.stdout.getvalue())
                self.assertEqual(code, 1)

    def test_project_questions_and_development_memory_commands(self):
        self.assertEqual(main(['questions', str(self.root), '--json']), 0)
        self.assertTrue(self.stdout.getvalue().lstrip().startswith('['))
        self.stdout.seek(0)
        self.stdout.truncate(0)
        self.assertEqual(main(['why', '1', '--project', str(self.root), '--json']), 0)
        self.assertIn('"line": 1', self.stdout.getvalue())
        self.stdout.seek(0)
        self.stdout.truncate(0)
        self.assertEqual(main(['what-if-removed', '1', '--project', str(self.root), '--json']), 0)
        self.assertIn('"removed_lines"', self.stdout.getvalue())

    def test_project_semantic_diff_resolves_files_against_project_root(self):
        old = self.root / 'old.english'
        new = self.root / 'new.english'
        old.write_text('To work out the doubled (number) of a n (number):\n  The answer is the n * 2.\n', encoding='utf-8')
        new.write_text('To work out the doubled (number) of a n (number):\n  The answer is the n * 3.\n', encoding='utf-8')
        self.assertEqual(main(['diff', 'old.english', 'new.english', '--project', str(self.root), '--json']), 1)
        self.assertIn('"compared"', self.stdout.getvalue())

    def test_critic_requires_a_model(self):
        with self.assertRaises(SystemExit) as caught:
            main([str(self.root / 'program.english'), '--questions', '--critic'])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn('--critic needs --model', self.stderr.getvalue())

    def test_eval_requires_an_explicit_model(self):
        with self.assertRaises(SystemExit) as caught:
            main([str(self.root / 'program.english'), '--eval'])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn('--eval needs --model', self.stderr.getvalue())

    def test_eval_uses_real_evaluator_with_explicit_local_listener(self):
        source = self.root / 'concept.english'
        source.write_text(
            'A message has a body (text).\n'
            'A text is urgent according to a judge:\n'
            '  It means "needs attention soon".\n'
            '  Examples:\n'
            '    "The deadline is today.".\n'
            '  Test cases:\n'
            '    "Please respond today." is yes.\n',
            encoding='utf-8',
        )
        with patch('englishscript.models.connect', return_value=lambda *_: 0.9):
            self.assertEqual(main([str(source), '--eval', '--model', 'local-stub']), 0)
        self.assertIn('Concept: urgent', self.stdout.getvalue())
        self.assertIn('Evaluation passed.', self.stdout.getvalue())

    def test_strict_a11y_promotes_accessibility_warnings_and_stops(self):
        source = self.root / 'daybook.english'
        source.write_text(
            'Use the page library.\n'
            'A palette called Daybook has:\n'
            '  Surface is "#FFFFFF".\n'
            '  Accent is "#477A62".\n'
            '  Accent Ink is "#FFFFFF".\n'
            '  In dark mode:\n'
            '    Surface is "#181C19".\n'
            '    Accent is "#8EC5A4".\n'
            '    Accent Ink is "#FFFFFF".\n'
            'Use the palette Daybook.\n'
            'Every look meets WCAG AA contrast.\n'
            'A look called Theme Button has:\n'
            '  Background is accent.\n'
            '  Text color is accent ink.\n',
            encoding='utf-8',
        )
        self.assertEqual(main([str(source), '--strict-a11y']), 1)
        diagnostic = self.stderr.getvalue()
        self.assertIn('accessibility', diagnostic.casefold())
        self.assertIn('contrast', diagnostic.casefold())

    def test_native_subcommand_reaches_real_native_cli(self):
        source = self.root / 'native.english'
        emitted = self.root / 'native.c'
        source.write_text(
            'Let score be 1.\n'
            'If score is more than 0:\n'
            '  Set score to score + 4.\n'
            'Otherwise:\n'
            '  Set score to 0.\n'
            'Say score.\n',
            encoding='utf-8',
        )
        result = subprocess.run(
            [sys.executable, '-m', 'englishscript', 'native', str(source), '--emit-source', str(emitted)],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(emitted.is_file())
        self.assertIn('Wrote C11 source', result.stdout)
        help_result = subprocess.run(
            [sys.executable, '-m', 'englishscript', 'native', '--help'],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, check=False,
        )
        self.assertEqual(help_result.returncode, 0, help_result.stderr)
        self.assertIn('--emit-source', help_result.stdout)

    def test_challenge_reports_verified_counterexamples_and_writes_jsonl_case(self):
        source = self.root / 'challenge.english'
        source.write_text(
            'EnglishScript 1.25.\n'
            'A box has a size (number).\n'
            "A box's size is always at least 0.\n"
            'There is a box called B1 whose size is 0.\n'
            'To resize a b (box) to a n (number):\n'
            "  Set b's size to n.\n",
            encoding='utf-8',
        )
        case_file = self.root / 'exploit.jsonl'
        self.assertEqual(main([str(source), '--challenge', '--runs', '10', '--max-depth', '3',
                               '--seed', '1', '--write-case', str(case_file), '--json']), 1)
        report = json.loads(self.stdout.getvalue())
        self.assertTrue(report['exploits'][0]['verified'])
        self.assertTrue(case_file.read_text(encoding='utf-8').strip().startswith('{'))

    def test_lint_style_finds_symbols_and_keeps_json_problem_shape(self):
        source = self.root / 'style.english'
        source.write_text('EnglishScript 1.25.\nFor example, 3 ≤ 4.\n', encoding='utf-8')
        self.assertEqual(main([str(source), '--lint', '--style', 'english-only', '--json']), 0)
        problems = json.loads(self.stdout.getvalue())
        notation = [problem for problem in problems if problem['category'] == 'style']
        self.assertTrue(notation)
        self.assertEqual(notation[0]['spelling'], '≤')

    def test_project_eval_and_strict_a11y_match_file_flags(self):
        concept_source = self.root / 'program.english'
        concept_source.write_text(
            'A text is urgent according to a judge:\n'
            '  It means "needs attention soon".\n'
            '  Examples:\n'
            '    "The deadline is today.".\n'
            '  Test cases:\n'
            '    "Please respond today." is yes.\n',
            encoding='utf-8',
        )
        with patch('englishscript.models.connect', return_value=lambda *_: 0.9):
            self.assertEqual(main(['eval', str(self.root), '--model', 'local-stub', '--json']), 0,
                             self.stderr.getvalue())
        report = json.loads(self.stdout.getvalue())
        self.assertTrue(report['passed'])
        self.stdout.seek(0)
        self.stdout.truncate(0)
        self.assertEqual(main(['check', str(self.root), '--strict-a11y']), 0)
        self.assertIn('Nothing was run.', self.stdout.getvalue())

    def test_project_lint_style_matches_file_lint_style(self):
        source = self.root / 'program.english'
        source.write_text('EnglishScript 1.25.\nFor example, 3 ≤ 4.\n', encoding='utf-8')
        self.assertEqual(main(['lint', str(self.root), '--style', 'english-only', '--json']), 0)
        problems = json.loads(self.stdout.getvalue())
        self.assertTrue(any(problem['category'] == 'style' and problem['spelling'] == '≤'
                            for problem in problems))

    def test_project_challenge_matches_file_challenge(self):
        source = self.root / 'program.english'
        source.write_text(
            'EnglishScript 1.25.\n'
            'A box has a size (number).\n'
            "A box's size is always at least 0.\n"
            'There is a box called B1 whose size is 0.\n'
            'To resize a b (box) to a n (number):\n'
            "  Set b's size to n.\n",
            encoding='utf-8',
        )
        self.assertEqual(main(['challenge', str(self.root), '--runs', '10', '--max-depth', '3',
                               '--seed', '1', '--json']), 1)
        self.assertTrue(json.loads(self.stdout.getvalue())['exploits'])

    def test_project_decision_forwards_to_main_program(self):
        with patch.dict('sys.modules', {'englishscript._decision_view': self.decision_view()}), \
                patch('englishscript.__main__.compile_source', return_value=self.compiled_program()):
            self.assertEqual(main(['decision', 'approval', '--project', str(self.root)]), 0)
        self.assertEqual(self.stdout.getvalue(), '<html>approval</html>\n')

    def test_build_hybrid_for_file_forwards_spec_options(self):
        target = self.hybrid_target()
        with patch.dict('sys.modules', {'englishscript.web_targets': target}):
            self.assertEqual(main([str(self.root / 'program.english'), '--build-hybrid', 'dist',
                                   '--interactive-routes', '/playground,/proofs', '--pyodide', 'wasm/']), 0)
        self.assertIn('Built hybrid site in dist (1 files, 1 routes).', self.stdout.getvalue())

    def test_build_hybrid_uses_real_compiler_and_builder(self):
        source = self.root / 'program.english'
        output = self.root / 'dist'
        self.assertEqual(main([str(source), '--build-hybrid', str(output)]), 0)
        self.assertTrue((output / 'index.html').exists())

    def test_project_hybrid_build_uses_project_main_program(self):
        target = self.hybrid_target()
        with patch.dict('sys.modules', {'englishscript.web_targets': target}):
            self.assertEqual(main(['build-hybrid', str(self.root), '--output', 'out',
                                   '--interactive-routes', '/playground', '--web', 'trusted.example']), 0)
        self.assertIn('Built hybrid site in out (1 files, 1 routes).', self.stdout.getvalue())
        self.assertEqual(target.calls[0]['allow_hosts'], ('trusted.example',))

    def test_project_hybrid_build_does_not_grant_hosts_by_default(self):
        target = self.hybrid_target()
        with patch.dict('sys.modules', {'englishscript.web_targets': target}):
            self.assertEqual(main(['build-hybrid', str(self.root), '--output', 'out']), 0)
        self.assertEqual(target.calls[0]['allow_hosts'], ())

    def test_test_output_groups_property_cases_and_named_scenario_results(self):
        example = Example(None, 2, 'The answer is 2.', True, None)
        property_case = Example(None, 5, 'For 20 generated cases:', True,
                                'held across 20 generated cases, seed 0 — not a universal proof')
        scenario_case = Example(None, 8, 'The order is approved.', False, 'In fact, declined.')
        program = types.SimpleNamespace(
            test=lambda seed=None: [example, property_case],
            test_examples=lambda seed=None: {'when approved': [scenario_case]},
        )
        self.assertEqual(test_program(program, 'program.english'), 1)
        output = self.stdout.getvalue()
        self.assertIn('Examples:', output)
        self.assertIn('Property cases:', output)
        self.assertIn('Scenario: when approved:', output)
        self.assertIn('DOES NOT HOLD: The order is approved.', output)
        self.assertNotIn('proof:', output.casefold())


if __name__ == '__main__':
    unittest.main()
