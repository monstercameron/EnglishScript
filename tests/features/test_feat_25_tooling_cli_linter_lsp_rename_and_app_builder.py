import ast
import base64
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import englishscript
from englishscript import (
    EnglishError,
    build_app_html,
    compile_source,
    lint,
    names,
    prove_source,
)
from englishscript.__main__ import main as cli_main
from englishscript.rename import RenameRefused, rename
from englishscript.server import Server, Text
from tests.features._helpers import (
    BANNED_PATTERN,
    ROOT,
    assert_clean_lint,
    assert_no_banned_words,
    assert_refused,
    strip_quoted_spans,
)


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cli_main(argv)
    return code, out.getvalue(), err.getvalue()


class MiniEditor:
    def __init__(self):
        self.server = Server(log=lambda _msg: None)
        self.ident = 0
        self.published = {}
        self.texts = {}
        self.init_result = self.request(
            "initialize",
            {"processId": None, "rootUri": None, "capabilities": {}},
        )
        self.notify("initialized", {})

    def _keep(self, messages):
        for msg in messages:
            if msg.get("method") == "textDocument/publishDiagnostics":
                self.published[msg["params"]["uri"]] = msg["params"]["diagnostics"]
        return messages

    def request(self, method, params):
        self.ident += 1
        out = self._keep(
            self.server.handle({"jsonrpc": "2.0", "id": self.ident, "method": method, "params": params})
        )
        answers = [m for m in out if m.get("id") == self.ident and "method" not in m]
        assert len(answers) == 1, out
        assert "error" not in answers[0], answers[0]
        return answers[0]["result"]

    def notify(self, method, params):
        return self._keep(self.server.handle({"jsonrpc": "2.0", "method": method, "params": params}))

    def open(self, text, uri="file:///tmp/demo.english", version=1):
        self.texts[uri] = text
        self.notify(
            "textDocument/didOpen",
            {"textDocument": {"uri": uri, "languageId": "englishscript", "version": version, "text": text}},
        )
        return uri

    def change(self, uri, text, version=2):
        self.texts[uri] = text
        self.notify(
            "textDocument/didChange",
            {"textDocument": {"uri": uri, "version": version}, "contentChanges": [{"text": text}]},
        )

    def place(self, uri, needle, inside=0, nth=0):
        text = self.texts[uri]
        at = -1
        for _ in range(nth + 1):
            at = text.index(needle, at + 1)
        return {"textDocument": {"uri": uri}, "position": Text(text).position(at + inside)}


class TestFeat25ToolingCliLinterLspRenameAndAppBuilder(unittest.TestCase):
    def test_cli_version_check_explain_and_missing_file(self):
        proc = subprocess.run(
            [sys.executable, "-m", "englishscript", "--version"],
            capture_output=True,
            text=True,
            check=True,
        )
        import englishscript as _es
        self.assertEqual(proc.stdout.strip(), f"EnglishScript {_es.__version__}")

        with tempfile.TemporaryDirectory() as tmp:
            prog = Path(tmp) / "hello.english"
            prog.write_text('Let x be 2 + 3.\nSay "val={x}".\n', encoding="utf-8")

            code, out, err = run_cli([str(prog), "--check"])
            self.assertEqual(code, 0, err)
            self.assertIn("Nothing was run", out)

            code, out, err = run_cli([str(prog), "--explain"])
            self.assertEqual(code, 0, err)
            self.assertIn("↳", out)

            missing = str(Path(tmp) / "missing.english")
            code, out, err = run_cli([missing])
            self.assertEqual(code, 1)
            self.assertIn("couldn't open", err.lower())
            assert_no_banned_words(self, err, "missing file cli")

    def test_cli_lint_and_lint_json_and_flag_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.english"
            bad.write_text("x = 5\n", encoding="utf-8")
            code, out, _ = run_cli([str(bad), "--lint"])
            self.assertEqual(code, 1)
            assert_no_banned_words(self, out, "cli lint")

            code, out, _ = run_cli([str(bad), "--lint", "--json"])
            self.assertEqual(code, 1)
            data = json.loads(out)
            self.assertTrue(isinstance(data, list) and len(data) >= 1)
            for item in data:
                assert_no_banned_words(self, item.get("message", ""), "cli lint json")

            good = Path(tmp) / "good.english"
            good.write_text('Say "clean".\n', encoding="utf-8")
            code, out, _ = run_cli([str(good), "--lint"])
            self.assertEqual(code, 0)

            code, out, _ = run_cli([str(good), "--json"])
            self.assertEqual((code, out), (0, "clean\n"))
            code, out, _ = run_cli([str(bad), "--json"])
            self.assertEqual(code, 1)
            self.assertEqual(json.loads(out)[0]["line"], 1)

            with self.assertRaises(SystemExit) as caught2:
                run_cli([str(good), "--write-case", str(Path(tmp) / "c.txt")])
            self.assertNotEqual(caught2.exception.code, 0)

            code, _, err = run_cli([str(good), "--web-key", "malformed_no_equals"])
            self.assertEqual(code, 1)
            self.assertIn("HOST=ENVVAR", err)
            assert_no_banned_words(self, err, "malformed web-key")

    def test_cli_prove_and_write_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            ok_file = Path(tmp) / "ok.english"
            ok_file.write_text(
                'Judge "Risk?" about "m" and let r (percent) be the chance.\n'
                "In every case, r is at least 0% and r is at most 100%.\n",
                encoding="utf-8",
            )
            code, out, err = run_cli([str(ok_file), "--prove"])
            self.assertEqual(code, 0, out + err)
            self.assertIn("1 held, 0 did not hold", out)

            bad_file = Path(tmp) / "bad.english"
            case_file = Path(tmp) / "case.jsonl"
            bad_file.write_text(
                'Judge "Risk?" about "m" and let r (percent) be the chance.\n'
                "In every case, r is less than 50%.\n",
                encoding="utf-8",
            )
            code, out, _ = run_cli([str(bad_file), "--prove", "--write-case", str(case_file)])
            self.assertEqual(code, 1)
            self.assertIn("DOES NOT HOLD", out)
            self.assertTrue(case_file.exists())
            self.assertTrue(case_file.read_text(encoding="utf-8").strip())

    def test_cli_test_passing_failing_and_no_side_effects(self):
        with tempfile.TemporaryDirectory() as tmp:
            side_file = Path(tmp) / "should_not_exist.txt"
            pass_file = Path(tmp) / "pass.english"
            pass_file.write_text(
                "To work out the double (number) of a n (number):\n"
                "    The answer is the n * 2.\n"
                f'Write "side" to the file "{side_file.as_posix()}".\n'
                'Say "noisy stdout".\n'
                "For example, the double of 4 is 8.\n",
                encoding="utf-8",
            )
            code, out, err = run_cli([str(pass_file), "--test"])
            self.assertEqual(code, 0, out + err)
            self.assertIn("1 held, 0 did not", out)
            self.assertNotIn("noisy stdout", out)
            self.assertFalse(side_file.exists())

            fail_file = Path(tmp) / "fail.english"
            fail_file.write_text(
                "To work out the double (number) of a n (number):\n"
                "    The answer is the n * 2.\n"
                "For example, the double of 4 is 9.\n",
                encoding="utf-8",
            )
            code, out, _ = run_cli([str(fail_file), "--test"])
            self.assertEqual(code, 1)
            self.assertIn("DOES NOT HOLD", out)

    def test_cli_trace_seed_and_double_dash_args(self):
        with tempfile.TemporaryDirectory() as tmp:
            prog = Path(tmp) / "args.english"
            prog.write_text(
                "Use the system and random libraries.\n"
                "Draw a whole number from 1 to 10000 and let roll be the result.\n"
                'Let joined args be (the command line arguments) joined with ",".\n'
                'Say "{roll}|{joined args}".\n',
                encoding="utf-8",
            )
            c1, out1, err1 = run_cli([str(prog), "--trace", "--seed", "42", "--", "--alpha", "beta"])
            c2, out2, _ = run_cli([str(prog), "--seed", "42", "--", "--alpha", "beta"])
            self.assertEqual(c1, 0, err1)
            self.assertEqual(c2, 0)
            self.assertEqual(out1.strip(), out2.strip())
            self.assertTrue(out1.strip().endswith("|--alpha,beta"))
            self.assertIn("[", err1)

    def test_cli_build_app_default_and_custom_pyodide(self):
        with tempfile.TemporaryDirectory() as tmp:
            app_src = Path(tmp) / "app.english"
            app_src.write_text(
                "Use the page library.\n"
                'Title the page "Built Demo".\n'
                'Describe the page as "CLI build test".\n'
                'There is a note called N whose wording is "ready".\n',
                encoding="utf-8",
            )
            out1 = Path(tmp) / "default.html"
            code1, stdout1, err1 = run_cli([str(app_src), "--build-app", str(out1)])
            self.assertEqual(code1, 0, err1)
            self.assertIn("Built", stdout1)
            html1 = out1.read_text(encoding="utf-8")
            self.assertIn('<style id="es-app-style">', html1)
            self.assertIn("<title>Built Demo</title>", html1)
            self.assertIn('name="description" content="CLI build test"', html1)

            out2 = Path(tmp) / "local.html"
            code2, _, err2 = run_cli([str(app_src), "--build-app", str(out2), "--pyodide", "./pyodide/"])
            self.assertEqual(code2, 0, err2)
            self.assertIn('const PYODIDE_BASE = "./pyodide/";', out2.read_text(encoding="utf-8"))

    def test_linter_multi_error_collection_and_warnings(self):
        multi = (
            "Let a be 1.\n"
            "Say missing_one.\n"
            "Say missing_two.\n"
        )
        probs = lint(multi)
        errs = [p for p in probs if p.kind == "error"]
        self.assertGreaterEqual(len(errs), 2)
        for p in probs:
            assert_no_banned_words(self, p.message, "multi-error")

        warnings_src = (
            "A box has a marbles (list of numbers).\n"
            "An cat has a weight (number).\n"
            "A dog has a age (number).\n"
            "A dog is big when its age is at least 5.\n"
            "To unused verb with a param (number):\n"
            '    Say "hi".\n'
            "    Stop.\n"
            '    Say "unreachable".\n'
            "To work out the unused val (number) of a n (number):\n"
            "    The answer is the n.\n"
            "Let unused var be 1.\n"
            "Let rounded val be 3.5 rounded to the nearest 1.\n"
            "Say rounded val.\n"
            "say 1.\n"
            "There is a dog called Rex whose age is 3.\n"
            "If Rex's age are 3:\n"
            '    Say "three".\n'
            'Judge "Ok?" about "x" and let p (percent) be the chance.\n'
            "Depending on p:\n"
            "    For less than 30%:\n"
            '        Say "lo".\n'
            "    For 30% to 70%:\n"
            '        Say "mid".\n'
            "    For at least 71%:\n"
            '        Say "hi".\n'
        )
        warns = lint(warnings_src)
        self.assertEqual([p for p in warns if p.kind == "error"], [], warns)
        msgs = " | ".join(p.message.lower() for p in warns)
        self.assertIn("unused", msgs)
        self.assertIn("never reached", msgs)
        self.assertIn("some", msgs)
        self.assertIn("nearest", msgs)
        self.assertIn("70%", msgs)
        for p in warns:
            assert_no_banned_words(self, p.message, "warning")

    def test_linter_borrowed_syntax_advice_notes_and_autofix(self):
        borrowed_cases = [
            'print("hi")\n',
            "x = 5\n",
            "Let x be 5.\nIf x == 5:\n    Say x.\n",
            "Let x be 5.\nIf x is 5:\n    Say x.\nelse:\n    Say 0.\n",
            "To work out the f (number) of a x (number):\n    return the x.\n",
            "for i in range(3):\n    Say i.\n",
            "Let flag be true.\n",
            "Let flag be false.\n",
            "Let empty (text, if any) be null.\n",
        ]
        for snippet in borrowed_cases:
            with self.subTest(snippet=snippet.strip()):
                probs = lint(snippet)
                self.assertTrue(probs, f"Expected diagnostics for {snippet!r}")
                for p in probs:
                    self.assertFalse(p.message.startswith("The linter could not"))
                    assert_no_banned_words(self, p.message, "borrowed syntax")
                    assert_no_banned_words(self, p.hint or "", "borrowed hint")

        notes_src = 'Let x be 5.\nSay x.\nSay unknown_name.\n'
        probs, notes = lint(notes_src, notes=True)
        self.assertTrue(any(p.kind == "error" for p in probs))
        self.assertTrue(len(notes) >= 1)

        fix_src = "x = 5\n"
        fix_probs = lint(fix_src)
        self.assertIsNotNone(fix_probs[0].fix)
        fixed_text = fix_probs[0].fix["text"] + "\n"
        after = lint(fixed_text)
        self.assertEqual([p for p in after if p.kind == "error"], [])

    def test_linter_adversarial_garbage_never_crashes(self):
        garbage_inputs = [
            "",
            "\n\n\n",
            "   \t  \n",
            ":::;;;((())){{{}}}",
            '"unclosed quote\n',
            'Say "{unclosed brace".\n',
            "If :\n  Otherwise:\n    For each :\n",
            "A has ().\n",
            "To :\n  The answer is .\n",
            "Let be .\n",
            "123 456 789.\n",
            "Where when while repeat try if otherwise.\n",
            "\x00\x01\x02\n",
            "Say " + "(" * 80 + "1" + ")" * 80 + ".\n",
        ]
        for raw in garbage_inputs:
            with self.subTest(raw=repr(raw[:30])):
                probs = lint(raw)
                for p in probs:
                    self.assertFalse(
                        p.message.startswith("The linter could not"),
                        f"Linter crashed on {raw!r}: {p.message}",
                    )
                    assert_no_banned_words(self, p.message, "fuzz lint")

    def test_names_symbol_table_and_safe_rename(self):
        src = (
            "A dragon has an age (number).\n"
            "A dragon is ancient when its age is at least 500.\n"
            "There is a dragon called Smaug whose age is 771.\n"
            "To greet a dragon:\n"
            '    Say "Hello, {the dragon}."\n'
            "Let total be Smaug's age.\n"
            "Greet Smaug.\n"
            "Say total.\n"
        )
        sym = names(src)
        entries = {(item["what"], item["name"].lower()) for item in sym["names"]}
        self.assertIn(("kind", "dragon"), entries)
        self.assertIn(("thing", "smaug"), entries)
        self.assertIn(("verb", "greet"), entries)
        self.assertIn(("variable", "total"), entries)
        self.assertIn(("adjective", "ancient"), entries)

        renamed = rename(src, "total", "grand sum")
        self.assertIn("Let grand sum be Smaug's age.", renamed)
        self.assertIn("Say grand sum.", renamed)
        assert_clean_lint(self, renamed, allow_warnings=True)

        renamed_kind = rename(src, "dragon", "wyrm")
        self.assertIn("A wyrm has an age (number).", renamed_kind)
        self.assertIn("To greet a wyrm:", renamed_kind)
        assert_clean_lint(self, renamed_kind, allow_warnings=True)

        with self.assertRaises(RenameRefused):
            rename(src, "total", "smaug")

    def test_lsp_server_lifecycle_diagnostics_hover_completion_definition_rename_and_broken_docs(self):
        editor = MiniEditor()
        self.assertTrue(editor.init_result["capabilities"]["hoverProvider"])
        self.assertTrue(editor.init_result["capabilities"]["definitionProvider"])
        self.assertEqual(editor.init_result["capabilities"]["renameProvider"], {"prepareProvider": True})

        doc = (
            "A dragon has an age (number).\n"
            "There is a dragon called Smaug whose age is 771.\n"
            "To greet a dragon:\n"
            '    Say "Hi {the dragon}".\n'
            "Greet Smaug.\n"
            "Say Smaug's age.\n"
        )
        uri = editor.open(doc)
        self.assertEqual(editor.published[uri], [])

        hover = editor.request("textDocument/hover", editor.place(uri, "Smaug", inside=2, nth=1))
        self.assertIsNotNone(hover)
        self.assertIn("dragon", hover["contents"]["value"].lower())

        defn = editor.request("textDocument/definition", editor.place(uri, "Smaug", inside=2, nth=1))
        self.assertIsNotNone(defn)
        self.assertEqual(defn["range"]["start"]["line"], 1)

        comp = editor.request("textDocument/completion", editor.place(uri, "age", inside=1, nth=1))
        self.assertTrue(comp)

        prep = editor.request("textDocument/prepareRename", editor.place(uri, "Smaug", inside=1, nth=1))
        self.assertIsNotNone(prep)
        edit = editor.request(
            "textDocument/rename",
            {**editor.place(uri, "Smaug", inside=1, nth=1), "newName": "Fafnir"},
        )
        self.assertIn(uri, edit["changes"])
        self.assertGreaterEqual(len(edit["changes"][uri]), 3)

        editor.change(uri, "Say unknown_var.\n")
        self.assertTrue(len(editor.published[uri]) >= 1)
        for diag in editor.published[uri]:
            assert_no_banned_words(self, diag["message"], "lsp diagnostic")

        editor.change(uri, 'Say "unterminated\nIf :\n')
        self.assertTrue(len(editor.published[uri]) >= 1)
        broken_hover = editor.request("textDocument/hover", {"textDocument": {"uri": uri}, "position": {"line": 0, "character": 0}})
        if broken_hover is not None:
            self.assertIn("contents", broken_hover)
            assert_no_banned_words(self, broken_hover["contents"]["value"], "broken hover")

    def test_app_builder_bundles_chapters_and_refuses_system_and_failing_proofs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "helper.english").write_text(
                "To work out the bracketed (text) of a s (text):\n"
                '    The answer is "[{the s}]".\n',
                encoding="utf-8",
            )
            main_src = (
                "Use the page library.\n"
                "Use the helper chapter.\n"
                'Title the page "Chapter App".\n'
                'Describe the page as "With bundled chapter".\n'
                'There is a note called Out whose wording is the bracketed of "ok".\n'
            )
            html = build_app_html(main_src, folder=root)
            self.assertIn('<style id="es-app-style">', html)
            self.assertIn("<title>Chapter App</title>", html)
            self.assertIn('name="description" content="With bundled chapter"', html)
            match = re.search(r'<script id="es-payload" type="application/octet-stream">([^<]+)</script>', html)
            self.assertIsNotNone(match)
            payload = json.loads(base64.b64decode(match.group(1)).decode("utf-8"))
            self.assertIn("helper.english", payload["chapters"])

        with self.assertRaises(EnglishError) as sys_err:
            build_app_html('Use the system library.\nSay "hi".\n')
        self.assertIn("system", sys_err.exception.message.lower())
        assert_no_banned_words(self, sys_err.exception.message, "app_builder system refusal")

        with self.assertRaises(EnglishError) as proof_err:
            build_app_html(
                "Use the page library.\n"
                'Judge "Risk?" about "m" and let r (percent) be the chance.\n'
                "In every case, r is less than 10%.\n"
            )
        assert_no_banned_words(self, proof_err.exception.message, "app_builder proof refusal")

    def test_global_audit_no_banned_words_in_user_facing_diagnostics(self):
        diag_callees = {
            "EnglishError",
            "Problem",
            "RenameRefused",
            "ProofResult",
            "fail",
            "fail_span",
            "problem",
            "_read_multi_word_name",
        }
        allowed_exact = {
            'EnglishScript has no "{tok.text}".',
            'EnglishScript has no "null".',
        }
        leaks = []
        package_dir = ROOT / "englishscript"
        for py_path in sorted(package_dir.rglob("*.py")):
            rel = py_path.relative_to(ROOT).as_posix()
            tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=rel)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                callee = None
                if isinstance(node.func, ast.Name):
                    callee = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    callee = node.func.attr
                if callee not in diag_callees:
                    continue
                candidates = []
                for idx, arg in enumerate(node.args):
                    if callee == "problem" and idx == 0:
                        continue
                    candidates.append(arg)
                for kw in node.keywords:
                    if kw.arg in ("message", "hint", "msg", "reason", "text"):
                        candidates.append(kw.value)
                for expr in candidates:
                    for sub in ast.walk(expr):
                        if isinstance(sub, ast.Constant) and isinstance(sub.value, str) and " " in sub.value:
                            if sub.value in allowed_exact:
                                continue
                            cleaned = strip_quoted_spans(sub.value)
                            match = BANNED_PATTERN.search(cleaned)
                            if match is not None:
                                leaks.append((rel, getattr(sub, "lineno", node.lineno), match.group(0), sub.value))
        self.assertEqual(
            leaks,
            [],
            "Found user-facing diagnostic strings with banned compiler words:\n"
            + "\n".join(f"  {f}:{ln} ({word}): {txt!r}" for f, ln, word, txt in leaks),
        )

    def test_cli_web_key_missing_env_var_and_bad_model_spec_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            prog = Path(tmp) / "ok.english"
            prog.write_text('Say "ok".\n', encoding="utf-8")
            os.environ.pop("ES_MISSING_KEY_FOR_TEST", None)
            code1, _, err1 = run_cli([str(prog), "--web-key", "api.example=ES_MISSING_KEY_FOR_TEST"])
            self.assertEqual(code1, 1)
            self.assertIn("ES_MISSING_KEY_FOR_TEST", err1)
            assert_no_banned_words(self, err1, "missing web-key env")

            code2, _, err2 = run_cli([str(prog), "--model", "nonexistent_provider_xyz"])
            self.assertEqual(code2, 1)
            assert_no_banned_words(self, err2, "bad model spec")

    def test_lsp_server_malformed_requests_before_init_and_shutdown_exit(self):
        uninit = Server(log=lambda _msg: None)
        res = uninit.handle({"jsonrpc": "2.0", "id": 1, "method": "textDocument/hover", "params": {}})
        self.assertIn("error", res[0])

        editor = MiniEditor()
        self.assertIsNone(editor.request("shutdown", None))
        after = editor.server.handle({"jsonrpc": "2.0", "id": 99, "method": "textDocument/hover", "params": {}})
        self.assertIn("error", after[0])
        editor.notify("exit", None)
        self.assertEqual(editor.server.exit_code, 0)

    def test_rename_stated_plural_and_multiword_verb(self):
        src = (
            "A child (plural children) has an age (number).\n"
            "There is a child called Ann whose age is 4.\n"
            "To cheer up a child:\n"
            '    Say "Smile, {the child}."\n'
            "Cheer up Ann.\n"
            "Say the number of children.\n"
        )
        renamed_plural = rename(src, "children", "kids")
        self.assertIn("A child (plural kids)", renamed_plural)
        self.assertIn("Say the number of kids.", renamed_plural)
        assert_clean_lint(self, renamed_plural, allow_warnings=True)

        renamed_verb = rename(src, "cheer up", "brighten")
        self.assertIn("To brighten a child:", renamed_verb)
        self.assertIn("Brighten Ann.", renamed_verb)
        assert_clean_lint(self, renamed_verb, allow_warnings=True)

    def test_app_builder_escapes_script_breakout_in_title_body_and_pyodide_url(self):
        src = (
            "Use the page library.\n"
            'Title the page "Safe </script><script>alert(1)</script>".\n'
            'There is a note called Msg whose wording is "</script><script>evil()</script>".\n'
        )
        html = build_app_html(src, pyodide_url='https://example.com/</script><script>x()</script>/')
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertNotIn("<script>evil()</script>", html)
        self.assertNotIn("<script>x()</script>", html)


if __name__ == "__main__":
    unittest.main()
