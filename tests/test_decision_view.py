import re
import shutil
import tempfile
import unittest
from pathlib import Path

from englishscript._decision_view import _line_text, _source_position, render_decision
from englishscript._source_map import SourceMap
from englishscript.compiler import Program, compile_file, compile_source, prove_source
from englishscript.lexer import read_source


class DecisionViewTests(unittest.TestCase):
    def test_generated_lines_use_original_spans_only_when_mapped(self):
        source = "Resolve this request from its declared rule."
        mapped = SourceMap.identity(source).replace(
            0, len(source), "Set the request's status to approved.\nStop.",
            origin_span=(1, 0, len(source)),
        )
        lines = read_source(mapped.text, source_map=mapped)
        self.assertEqual(_source_position(lines[0]), (1, source))
        self.assertEqual(_source_position(lines[1]), (1, source))

        generated = SourceMap.identity(source).replace(0, len(source), "Let an untracked helper be 1.")
        line = read_source(generated.text, source_map=generated)[0]
        number, text = _source_position(line)
        self.assertLess(number, 0)
        self.assertEqual(text, "Let an untracked helper be 1.")

    def test_compiled_decision_shows_boundary_source_and_no_claimed_results(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "pricing.english"
            path.write_text(
                'To assess:\n  If 201 is more than 200:\n    Stop.\n  Say "Continue.".\n',
                encoding="utf-8",
            )
            program = compile_file(path)
            page = render_decision(program, "assess")
            self.assertIn("To assess:", page)
            self.assertIn("If 201 is more than 200:", page)
            self.assertIn("No test, proof, or human review result is attached", page)
            self.assertIn("Source lines and spans", page)
            self.assertIn("&quot;Continue.&quot;", page)
            self.assertNotIn("<script", page.lower())

    def test_steps_come_first_and_absent_evidence_last(self):
        page = render_decision(compile_file(Path(__file__).resolve().parents[1] / "docs" / "red" / "battle.english"), "settle a duel")
        titles = re.findall(r"<h2>(.*?)</h2>", page)
        self.assertEqual(["Steps", "Boundary consequences"], titles[:2])
        self.assertEqual("Not recorded", titles[-1])
        self.assertIn("No visible compiled purpose is declared", page.split("<h2>Not recorded</h2>")[1])
        self.assertIn('<code>  If the duel&#x27;s foe&#x27;s health is less than 1:</code>', page.split("<h2>")[1])

    def test_a_limit_written_in_another_sentence_is_pointed_out(self):
        page = render_decision(compile_file(Path(__file__).resolve().parents[1] / "docs" / "red" / "battle.english"), "settle a duel")
        section = page.split("<h2>Where else these limits are written</h2>")[1].split("<h2>")[0]
        self.assertEqual(["battle.english:43", "battle.english:480"], re.findall(r'href="#source-([^"]*)"', section))
        self.assertIn('id="source-battle.english:43"', page)

    def test_a_repeated_limit_beside_a_private_value_is_counted_but_not_shown(self):
        page = render_decision(compile_source("""A box has a load (number) and a private weight (number).
A box is heavy when its load is more than 9.
A box is risky when its load is more than 9 and its weight is more than 4.
To check a box:
  If the box's load is more than 9:
    Say "Too much.".
"""), "check a box")
        self.assertIn("A box is heavy when its load is more than 9.", page)
        self.assertIn("1 more in sentences that this entry can't see.", page)
        self.assertNotIn("risky", page)

    def test_changed_compiled_source_is_reported_stale(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "pricing.english"
            path.write_text(
                'To assess:\n  If 201 is more than 200:\n    Stop.\n  Say "Continue.".\n',
                encoding="utf-8",
            )
            program = compile_file(path)
            page = render_decision(program, "assess")
            self.assertIn("Displayed lines match the current source files", page)
            path.write_text(path.read_text(encoding="utf-8").replace("more than 200", "more than 250"), encoding="utf-8")
            stale_page = render_decision(program, "assess")
            self.assertIn("Stale source detected", stale_page)

    def test_unknown_verb_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "pricing.english"
            path.write_text('To assess the price:\n  Say "Continue.".\n', encoding="utf-8")
            program = compile_file(path)
            with self.assertRaises(ValueError):
                render_decision(program, "missing verb")

    def test_private_chapter_verb_is_not_visible_or_rendered(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "tax.english").write_text(
                'This chapter shares only public.\n\nTo secret:\n  Say "private".\n\nTo public:\n  Say "public".\n',
                encoding="utf-8",
            )
            entry = root / "app.english"
            entry.write_text("Use the tax chapter.\n", encoding="utf-8")
            program = compile_file(entry)
            with self.assertRaises(ValueError):
                render_decision(program, "secret")
            self.assertNotIn("private", render_decision(program, "public"))

    def test_real_maintenance_operations_and_red_double_knockout_are_visible(self):
        root = Path(__file__).parents[1]
        maintenance = compile_file(root / "apps" / "maintenance" / "desk.english")
        maintenance_page = render_decision(maintenance, "assess a ticket")
        self.assertIn("judge · <a href=\"#source-desk.english:52\">desk.english:52</a>", maintenance_page)
        self.assertIn("model · <a href=\"#source-desk.english:61\">desk.english:61</a>", maintenance_page)
        self.assertIn("more than $200", maintenance_page)
        self.assertIn("assessment unavailable", maintenance_page.lower())

        battle = compile_file(root / "docs" / "red" / "battle.english")
        battle_page = render_decision(battle, "settle a duel")
        self.assertIn("If the duel&#x27;s foe&#x27;s health is less than 1:", battle_page)
        self.assertIn("If the duel&#x27;s ally&#x27;s health is less than 1 and the duel&#x27;s active is 1:", battle_page)
        self.assertIn("Defeat the duel&#x27;s foe.", battle_page)
        self.assertIn("Faint the duel&#x27;s ally.", battle_page)
        self.assertIn("When true, the branch runs <a href=\"#source-battle.english:623\">Defeat the duel&#x27;s foe</a>", battle_page)
        self.assertIn("the duel&#x27;s active is 1", battle_page)
        self.assertIn("the next member is not nothing", battle_page)
        self.assertIn("No test, proof, or human review result is attached", battle_page)

    def test_threshold_edit_updates_derived_boundary_and_source_citations(self):
        repository = Path(__file__).parents[1]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            shutil.copy2(repository / "apps" / "maintenance" / "desk.english", root / "desk.english")
            shutil.copy2(repository / "apps" / "maintenance" / "intake.english", root / "intake.english")
            path = root / "desk.english"
            first = render_decision(compile_file(path), "assess a ticket")
            self.assertIn("At exactly $200</strong>, this condition is false", first)
            self.assertIn("Above $200</strong>, this condition is true", first)
            self.assertIn('<a href="#source-desk.english:48">desk.english:48</a>', first)
            self.assertIn('<a href="#source-desk.english:49">Set the ticket&#x27;s reason', first)
            self.assertIn('<a href="#source-desk.english:50">desk.english:50</a>', first)
            self.assertIn("judge at <a href=\"#source-desk.english:52\">desk.english:52</a>", first)
            self.assertIn("judge at <a href=\"#source-desk.english:53\">desk.english:53</a>", first)
            self.assertIn("No test, proof, or human review result is attached", first)

            source = path.read_text(encoding="utf-8")
            path.write_text(source.replace("quote is more than $200:", "quote is more than $250:", 1), encoding="utf-8")
            revised = render_decision(compile_file(path), "assess a ticket")
            self.assertIn("At exactly $250</strong>, this condition is false", revised)
            self.assertIn("Above $250</strong>, this condition is true", revised)
            self.assertIn('<a href="#source-desk.english:48">desk.english:48</a>', revised)
            self.assertIn('<a href="#source-desk.english:49">Set the ticket&#x27;s reason', revised)
            self.assertIn('<a href="#source-desk.english:50">desk.english:50</a>', revised)
            self.assertIn("Supervisor approval required for estimates over $200", revised)
            self.assertIn("No test, proof, or human review result is attached", revised)

    def test_edit_in_shared_cross_chapter_call_marks_view_stale(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            chapter = root / "policy.english"
            chapter.write_text(
                'This chapter shares only decide.\n\nTo decide:\n  Say "approved".\n', encoding="utf-8")
            entry = root / "app.english"
            entry.write_text("Use the policy chapter.\n\nTo review:\n  Decide.\n", encoding="utf-8")
            program = compile_file(entry)
            page = render_decision(program, "review")
            self.assertIn("policy.english:3", page)
            self.assertIn("shared definition at", page)
            self.assertNotIn("Stale source detected", page)
            chapter.write_text(chapter.read_text(encoding="utf-8").replace("approved", "declined"), encoding="utf-8")
            self.assertIn("Stale source detected", render_decision(program, "review"))

    def test_visible_purpose_and_same_compilation_proof_are_linked_to_source(self):
        source = (
            'To assess:\n'
            '  This verb never fails.\n'
            '  On success, 1 is 1.\n'
            '  Say "ok".\n'
            'The purpose of assess is "Accept the request.".\n'
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "assessment.english"
            path.write_text(source, encoding="utf-8")
            results, _, compiler = prove_source(source, folder=path.parent, name=str(path))
            self.assertTrue(results)
            program = Program([], compiler.notes, compiler)
            page = render_decision(program, "assess")
            self.assertIn("Accept the request.", page)
            self.assertIn("Declared purpose", page)
            self.assertIn("Compiler proof evidence", page)
            self.assertIn("holds · <a href=\"#source-assessment.english:2\">assessment.english:2</a>", page)
            self.assertIn("assessment.english:5", page)
            path.write_text(source + 'Say "extra step".\n', encoding="utf-8")
            stale = render_decision(program, "assess")
            self.assertIn("Stale source detected", stale)
            self.assertNotIn("holds ·", stale)
            self.assertNotIn("Accept the request.", stale)

    def test_stale_source_withholds_purpose_and_proof_evidence(self):
        source = (
            'To assess:\n'
            '  This verb never fails.\n'
            '  On success, 1 is 1.\n'
            '  Say "ok".\n'
            'The purpose of assess is "Do not show stale intent.".\n'
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "assessment.english"
            path.write_text(source, encoding="utf-8")
            _, _, compiler = prove_source(source, folder=path.parent, name=str(path))
            program = Program([], compiler.notes, compiler)
            path.write_text(source.replace('Say "ok"', 'Say "changed"'), encoding="utf-8")
            page = render_decision(program, "assess")
            self.assertIn("Stale source detected", page)
            self.assertNotIn("Do not show stale intent", page)
            self.assertIn("Proof results are withheld", page)
            self.assertNotIn("holds ·", page)

    def test_private_compiled_purpose_is_not_rendered_for_public_verb(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            chapter = root / "policy.english"
            chapter.write_text(
                'This chapter shares only public.\n\n'
                'To secret:\n  Say "private".\n'
                'The purpose of secret is "secret purpose marker".\n\n'
                'To public:\n  Say "public".\n', encoding="utf-8")
            entry = root / "app.english"
            entry.write_text("Use the policy chapter.\n", encoding="utf-8")
            page = render_decision(compile_file(entry), "public")
            self.assertNotIn("secret purpose marker", page)
            self.assertIn("No visible compiled purpose is declared", page)

    def test_private_transitive_procedure_body_is_not_expanded(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            chapter = root / "policy.english"
            chapter.write_text(
                'This chapter shares only decide.\n\nTo decide:\n  Whisper.\n\nTo whisper:\n'
                '  Say "private-only-secret-marker".\n', encoding="utf-8")
            entry = root / "app.english"
            entry.write_text("Use the policy chapter.\n\nTo review:\n  Decide.\n", encoding="utf-8")
            page = render_decision(compile_file(entry), "review")
            self.assertIn("procedure whose source is not shared", page)
            self.assertNotIn("private-only-secret-marker", page)


if __name__ == "__main__":
    unittest.main()
