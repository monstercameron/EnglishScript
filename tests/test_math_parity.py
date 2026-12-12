import unittest
from dataclasses import replace

from englishscript import EnglishError, compile_source, prove_source
from englishscript.__main__ import _style_report_items
from englishscript._math_notation import style_findings
from englishscript.lexer import Line, tokenize
from englishscript.server import Server


class MathParityTests(unittest.TestCase):
    def source_with(self, condition):
        return (
            "EnglishScript 1.25.\n"
            "Let x be 10.\n"
            "Let y be 11.\n"
            "Let catalog be a set of 1.\n"
            "Let item be 1.\n"
            f"If {condition}:\n"
            "  Say \"ok\".\n"
        )

    def condition_ir(self, condition):
        program = compile_source(self.source_with(condition))
        return program.steps[-1].sym.branches[0][0]

    def test_english_ascii_and_unicode_conditions_share_ir_and_proof(self):
        conditions = (
            "x is at least 10 and x is not y and item is in catalog",
            "x >= 10 and x != y and item in catalog",
            "x ≥ 10 ∧ x ≠ y ∧ item ∈ catalog",
        )
        ir = [self.condition_ir(condition) for condition in conditions]
        self.assertEqual(ir[0], ir[1])
        self.assertEqual(ir[0], ir[2])

        for condition in conditions:
            source = (
                "EnglishScript 1.25.\n"
                "Let x be 10.\n"
                "Let y be 11.\n"
                "Let catalog be a set of 1.\n"
                "Let item be 1.\n"
                f"In every case, {condition}.\n"
            )
            results, _, _ = prove_source(source)
            self.assertEqual([result.status for result in results], ["holds"], results)

    def test_ascii_and_unicode_implication_and_equivalence_share_ir(self):
        for ascii_op, unicode_op in (("=>", "⇒"), ("<=>", "⇔")):
            with self.subTest(operator=ascii_op):
                ascii_ir = self.condition_ir(f"(x is at least 10) {ascii_op} (x is not y)")
                unicode_ir = self.condition_ir(f"(x is at least 10) {unicode_op} (x is not y)")
                self.assertEqual(ascii_ir, unicode_ir)

    def test_less_equal_and_or_spellings_share_ir(self):
        pairs = (
            ("x is at most 10", "x <= 10", "x ≤ 10"),
            ("x is at least 10", "x >= 10", "x ≥ 10"),
            ("x is 10 or y is 11", "x is 10 or y is 11", "x is 10 ∨ y is 11"),
        )
        for forms in pairs:
            with self.subTest(forms=forms):
                ir = [self.condition_ir(form) for form in forms]
                self.assertEqual(ir[0], ir[1])
                self.assertEqual(ir[0], ir[2])

    def test_negative_membership_logic_and_subset_have_english_duals(self):
        negative_forms = (
            "item is not in catalog",
            "item not in catalog",
            "item ∉ catalog",
        )
        negative_ir = [self.condition_ir(condition) for condition in negative_forms]
        self.assertEqual(negative_ir[0], negative_ir[1])
        self.assertEqual(negative_ir[0], negative_ir[2])

        logic_forms = (
            "not (x is at least 10 and x is not y)",
            "¬ (x ≥ 10 ∧ x ≠ y)",
        )
        self.assertEqual(self.condition_ir(logic_forms[0]), self.condition_ir(logic_forms[1]))

        prefix = "EnglishScript 1.25.\nLet small be a set of 1.\nLet large be a set of 1 and 2.\n"
        subset_english = compile_source(prefix + "If small is a subset of large:\n  Say \"ok\".\n")
        subset_math = compile_source(prefix + "If small ⊆ large:\n  Say \"ok\".\n")
        english_ir = subset_english.steps[-1].sym.branches[0][0]
        math_ir = subset_math.steps[-1].sym.branches[0][0]
        self.assertEqual(replace(english_ir, line=None), replace(math_ir, line=None))

    def test_bare_subset_of_is_math_gated_and_proves_like_other_forms(self):
        prefix = "EnglishScript 1.25.\nLet small be a set of 1.\nLet large be a set of 1 and 2.\n"
        forms = (
            "small is a subset of large",
            "small subset of large",
            "small ⊆ large",
        )
        symbols = []
        for form in forms:
            program = compile_source(prefix + f"If {form}:\n  Say \"ok\".\n")
            symbols.append(program.steps[-1].sym.branches[0][0])
            result, _, _ = prove_source(prefix + f"In every case, {form}.\n")
            self.assertEqual([item.status for item in result], ["holds"], result)
        self.assertEqual(replace(symbols[0], line=None), replace(symbols[1], line=None))
        self.assertEqual(replace(symbols[0], line=None), replace(symbols[2], line=None))

        with self.assertRaises(EnglishError):
            compile_source(
                "EnglishScript 1.24.\n"
                "Let small be a set of 1.\n"
                "Let large be a set of 1 and 2.\n"
                "If small subset of large:\n"
                "  Say \"no\".\n"
            )

    def test_additional_listed_symbols_are_math_tokens_only_in_math_mode(self):
        source = "Σ (x for x in values) ∏ →"
        line = Line(1, source, 0)
        tokens = tokenize(source, line, 0, len(source), math_symbols=True)
        kinds = {token.text: token.kind for token in tokens}
        self.assertEqual({symbol: kinds[symbol] for symbol in ("Σ", "∏", "→")},
                         {symbol: "MATH" for symbol in ("Σ", "∏", "→")})

        legacy_name = "Σ"
        line = Line(1, legacy_name, 0)
        self.assertEqual(tokenize(legacy_name, line, 0, len(legacy_name), math_symbols=False)[0].kind, "WORD")
        for version in ("1.24", "1.25"):
            with self.subTest(version=version):
                out = []
                compile_source(f"EnglishScript {version}.\nLet Σ be 1.\nSay Σ.\n").run(out.append)
                self.assertEqual(out, ["1"])
                greek = "Συνολο"
                tokens = tokenize(greek, Line(1, greek, 0), 0, len(greek), math_symbols=version == "1.25")
                self.assertEqual(tokens[0].text, greek)
        for symbol in ("∏", "→"):
            line = Line(1, symbol, 0)
            with self.subTest(symbol=symbol), self.assertRaises(EnglishError):
                tokenize(symbol, line, 0, len(symbol), math_symbols=False)
        quoted = '"Σ ∏ →"'
        line = Line(1, quoted, 0)
        self.assertEqual(tokenize(quoted, line, 0, len(quoted), math_symbols=False)[0].kind, "STRING")

    def test_quantifier_spellings_have_the_same_proof_outcomes(self):
        universal_forms = (
            "for every value in values, value is at least 1",
            "forall value in values, value >= 1",
            "∀ value ∈ values, value ≥ 1",
        )
        existential_forms = (
            "for at least one value in values, value is 2",
            "exists value in values, value is 2",
            "∃ value ∈ values, value is 2",
        )
        for forms, values, expected in (
            (universal_forms, "1 and 2", "holds"),
            (universal_forms, "-1 and 2", "fails"),
            (existential_forms, "1 and 2", "holds"),
            (existential_forms, "1 and 3", "fails"),
        ):
            with self.subTest(forms=forms, values=values):
                outcomes = []
                for statement in forms:
                    source = (
                        "EnglishScript 1.25.\n"
                        f"Let values be a list of {values}.\n"
                        f"In every case, {statement}.\n"
                    )
                    results, _, _ = prove_source(source)
                    outcomes.append(results[0].status)
                self.assertEqual(outcomes, [expected] * len(forms))

    def test_math_membership_does_not_change_for_each_in_and_old_headers(self):
        source = (
            "EnglishScript 1.25.\n"
            "Let values be a list of 1 and 2.\n"
            "For each value in values:\n"
            "  Say value.\n"
        )
        out = []
        compile_source(source).run(out.append)
        self.assertEqual(out, ["1", "2"])

        with self.assertRaises(EnglishError):
            compile_source(
                "EnglishScript 1.24.\n"
                "Let values be a list of 1 and 2.\n"
                "If 1 in values:\n"
                "  Say \"no\".\n"
            )
        with self.assertRaisesRegex(EnglishError, 'doesn\'t use "=="'):
            compile_source("EnglishScript 1.25.\nIf 1 == 1:\n  Say \"no\".\n")

    def test_lsp_completes_and_explains_the_documented_math_notation(self):
        server = Server(log=lambda _message: None)
        server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        uri = "file:///tmp/math.english"
        server.handle({
            "jsonrpc": "2.0", "method": "textDocument/didOpen",
            "params": {"textDocument": {"uri": uri, "text": "EnglishScript 1.25.\nIf \\fo"}},
        })
        completion = server.handle({
            "jsonrpc": "2.0", "id": 2, "method": "textDocument/completion",
            "params": {"textDocument": {"uri": uri}, "position": {"line": 1, "character": 6}},
        })
        items = completion[0]["result"]
        forall = next(item for item in items if item["label"] == "\\forall")
        self.assertEqual(forall["insertText"], "∀")
        self.assertEqual(forall["detail"], "for every (∀)")
        self.assertEqual(forall["textEdit"]["newText"], "∀")
        self.assertEqual(forall["textEdit"]["range"]["start"]["character"], 3)

        server.handle({
            "jsonrpc": "2.0", "method": "textDocument/didChange",
            "params": {"textDocument": {"uri": uri, "version": 2},
                       "contentChanges": [{"text": "EnglishScript 1.25.\nIf \\"}]},
        })
        all_items = server.handle({
            "jsonrpc": "2.0", "id": 6, "method": "textDocument/completion",
            "params": {"textDocument": {"uri": uri}, "position": {"line": 1, "character": 4}},
        })[0]["result"]
        expected_commands = {
            "\\forall": "∀", "\\exists": "∃", "\\in": "∈", "\\notin": "∉",
            "\\le": "≤", "\\ge": "≥", "\\ne": "≠", "\\implies": "⇒",
            "\\iff": "⇔", "\\and": "∧", "\\or": "∨", "\\not": "¬",
            "\\subseteq": "⊆",
        }
        self.assertEqual({item["label"]: item["insertText"] for item in all_items}, expected_commands)

        text = "EnglishScript 1.25.\nIf ∀ x ∈ values, x ≥ 1:\n  Say x.\n"
        server.handle({
            "jsonrpc": "2.0", "method": "textDocument/didChange",
            "params": {"textDocument": {"uri": uri, "version": 3}, "contentChanges": [{"text": text}]},
        })
        hover = server.handle({
            "jsonrpc": "2.0", "id": 3, "method": "textDocument/hover",
            "params": {"textDocument": {"uri": uri}, "position": {"line": 1, "character": 3}},
        })
        self.assertIn("for every", hover[0]["result"]["contents"]["value"])
        self.assertIn("∀", hover[0]["result"]["contents"]["value"])
        forall_range = hover[0]["result"]["range"]
        self.assertEqual(forall_range["start"], {"line": 1, "character": 3})
        self.assertEqual(forall_range["end"], {"line": 1, "character": 4})
        ge_hover = server.handle({
            "jsonrpc": "2.0", "id": 4, "method": "textDocument/hover",
            "params": {"textDocument": {"uri": uri},
                        "position": {"line": 1, "character": text.splitlines()[1].index("≥")}},
        })
        self.assertIn("is at least", ge_hover[0]["result"]["contents"]["value"])

        ascii_text = "EnglishScript 1.25.\nIf x >= 1:\n  Say x.\n"
        server.handle({
            "jsonrpc": "2.0", "method": "textDocument/didChange",
            "params": {"textDocument": {"uri": uri, "version": 4},
                       "contentChanges": [{"text": ascii_text}]},
        })
        ascii_hover = server.handle({
            "jsonrpc": "2.0", "id": 7, "method": "textDocument/hover",
            "params": {"textDocument": {"uri": uri},
                       "position": {"line": 1, "character": ascii_text.splitlines()[1].index(">=") + 1}},
        })
        self.assertIn("is at least", ascii_hover[0]["result"]["contents"]["value"])
        ascii_range = ascii_hover[0]["result"]["range"]
        start = ascii_text.splitlines()[1].index(">=")
        self.assertEqual(ascii_range["start"], {"line": 1, "character": start})
        self.assertEqual(ascii_range["end"], {"line": 1, "character": start + 2})

        command_text = "EnglishScript 1.25.\nIf \\forall x in values, x is at least 1:\n"
        server.handle({
            "jsonrpc": "2.0", "method": "textDocument/didChange",
            "params": {"textDocument": {"uri": uri, "version": 5},
                       "contentChanges": [{"text": command_text}]},
        })
        command_hover = server.handle({
            "jsonrpc": "2.0", "id": 13, "method": "textDocument/hover",
            "params": {"textDocument": {"uri": uri},
                       "position": {"line": 1, "character": command_text.splitlines()[1].index("\\forall") + 3}},
        })
        command_range = command_hover[0]["result"]["range"]
        command_start = command_text.splitlines()[1].index("\\forall")
        self.assertEqual(command_range["start"], {"line": 1, "character": command_start})
        self.assertEqual(command_range["end"], {"line": 1, "character": command_start + len("\\forall")})

        in_text_or_comment = 'EnglishScript 1.25.\nSay "≥".\n# ∀\n'
        server.handle({
            "jsonrpc": "2.0", "method": "textDocument/didChange",
            "params": {"textDocument": {"uri": uri, "version": 6},
                       "contentChanges": [{"text": in_text_or_comment}]},
        })
        for line, character in ((1, 5), (2, 2)):
            ignored_hover = server.handle({
                "jsonrpc": "2.0", "id": 8 + line, "method": "textDocument/hover",
                "params": {"textDocument": {"uri": uri}, "position": {"line": line, "character": character}},
            })
            self.assertIsNone(ignored_hover[0]["result"])

        old = "EnglishScript 1.24.\nIf \\ne"
        server.handle({
            "jsonrpc": "2.0", "method": "textDocument/didChange",
            "params": {"textDocument": {"uri": uri, "version": 7}, "contentChanges": [{"text": old}]},
        })
        old_completion = server.handle({
            "jsonrpc": "2.0", "id": 11, "method": "textDocument/completion",
            "params": {"textDocument": {"uri": uri}, "position": {"line": 1, "character": 6}},
        })
        self.assertEqual(old_completion[0]["result"], [])
        unsupported_hover = server.handle({
            "jsonrpc": "2.0", "id": 12, "method": "textDocument/hover",
            "params": {"textDocument": {"uri": uri}, "position": {"line": 1, "character": 4}},
        })
        self.assertNotIn("means is not", unsupported_hover[0]["result"]["contents"]["value"])

        old_operator = "EnglishScript 1.24.\nIf 1 != 1:\n  Say \"no\".\n"
        server.handle({
            "jsonrpc": "2.0", "method": "textDocument/didChange",
            "params": {"textDocument": {"uri": uri, "version": 8},
                       "contentChanges": [{"text": old_operator}]},
        })
        old_operator_hover = server.handle({
            "jsonrpc": "2.0", "id": 14, "method": "textDocument/hover",
            "params": {"textDocument": {"uri": uri}, "position": {"line": 1, "character": 5}},
        })
        self.assertNotIn("means is not", old_operator_hover[0]["result"]["contents"]["value"])

        quoted = 'EnglishScript 1.25.\nSay "\\fo".\n'
        server.handle({
            "jsonrpc": "2.0", "method": "textDocument/didChange",
            "params": {"textDocument": {"uri": uri, "version": 9}, "contentChanges": [{"text": quoted}]},
        })
        ignored = server.handle({
            "jsonrpc": "2.0", "id": 5, "method": "textDocument/completion",
            "params": {"textDocument": {"uri": uri}, "position": {"line": 1, "character": 9}},
        })
        self.assertEqual(ignored[0]["result"], [])

    def test_linter_styles_cover_unicode_and_ascii_math_without_touching_text(self):
        source = 'If 3 <= 4 and 4 >= 3 and 3 != 2 and (1 is 1) => (2 is 2) and forall x in xs, x >= 0: Say "≤".'
        line = Line(1, source, 0)
        tokens = tokenize(source, line, 0, len(source), math_symbols=True)
        english = style_findings(tokens, "english-only")
        self.assertEqual({finding.spelling for finding in english}, {"<=", ">=", "!=", "=>", "forall"})
        unicode_source = 'If 3 ≤ 4 ∧ 4 ≥ 3 ∧ 3 ≠ 2 and ∀ x ∈ xs, x ≥ 0: Say "≤".'
        line = Line(1, unicode_source, 0)
        tokens = tokenize(unicode_source, line, 0, len(unicode_source), math_symbols=True)
        ascii_findings = style_findings(tokens, "ascii-only")
        self.assertEqual({finding.spelling for finding in ascii_findings}, {"≤", "∧", "≥", "≠", "∀", "∈"})
        self.assertEqual(style_findings(tokens, "mixed"), [])
        report = _style_report_items("EnglishScript 1.25.\n" + source, "english-only")
        self.assertEqual({item["spelling"] for item in report}, {"<=", ">=", "!=", "=>", "forall"})


if __name__ == "__main__":
    unittest.main()
