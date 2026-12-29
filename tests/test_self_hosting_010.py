import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import englishscript
from englishscript import EnglishError, build_app_html, compile_source, lint, prove_source, run_source
from englishscript.__main__ import main as cli_main


def run(source, **kwargs):
    out = []
    run_source(source, out=out.append, **kwargs)
    return out


class VersionAndHeader(unittest.TestCase):
    def test_semver_010_and_cli_version(self):
        self.assertEqual(englishscript.__version__, englishscript.SYNTAX_VERSION)
        self.assertTrue(englishscript.__version__.startswith("1."))
        proc = subprocess.run(
            [sys.executable, "-m", "englishscript", "--version"],
            capture_output=True, text=True, check=True,
        )
        self.assertEqual(proc.stdout.strip(), f"EnglishScript {englishscript.__version__}")

    def test_version_header_exact_and_01_vs_010(self):
        self.assertEqual(run('EnglishScript 0.1.\nSay "ok".'), ["ok"])
        self.assertEqual(run('EnglishScript 1.0.\nSay "ok".'), ["ok"])
        self.assertEqual(run('EnglishScript 1.1.\nSay "ok".'), ["ok"])
        with self.assertRaises(EnglishError):
            compile_source('EnglishScript 0.10.\nSay "no".')
        with self.assertRaises(EnglishError):
            compile_source('EnglishScript 2.0.\nSay "no".')
        with self.assertRaises(EnglishError):
            compile_source('Say "first".\nEnglishScript 0.1.')

    def test_version_header_before_chapter_shares(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / "helper.english").write_text(
                'EnglishScript 0.1.\nThis chapter shares only double.\n'
                'To work out the double (number) of a n (number):\n  The answer is the n * 2.\n',
                encoding="utf-8",
            )
            out = []
            compile_source('EnglishScript 0.1.\nUse the helper chapter.\nSay the double of 6.', folder=p).run(out.append)
            self.assertEqual(out, ["12"])


class RecursiveTypesAndValueRecords(unittest.TestCase):
    def test_mutually_recursive_adts_and_json_roundtrip(self):
        src = """
EnglishScript 0.1.

An expression is one of:
    literal with a amount (number).
    addition with a left (expression) and a right (expression).
    block with some steps (list of statements).

A statement is one of:
    emit with a expr (expression).
    nop.

To work out the eval (number) of an item (expression):
    Depending on the item:
        For literal:
            The answer is the item's amount.
        For addition:
            The answer is (the eval of the item's left) + (the eval of the item's right).
        For block:
            Let total be 0.
            For each st in the item's steps:
                Depending on st:
                    For emit:
                        Add the eval of st's expr to total.
                    For nop:
                        Add 0 to total.
            The answer is total.

Let s1 (statement) be emit whose expr is (literal whose amount is 4).
Let s2 (statement) be nop.
Let body be a list of s1, s2.
Let tree (expression) be addition whose left is (literal whose amount is 6) and whose right is (block whose steps are body).
Say the eval of tree.

Let encoded be the json of tree.
Let restored be encoded from json as expression.
If restored is not nothing:
    Say the eval of restored.
"""
        self.assertEqual(run(src), ["10", "10"])

    def test_self_referential_kind_with_list_of_self(self):
        src = """
A node has a label (text) and some children (list of nodes).
There is a node called Leaf whose label is "leaf" and whose children are an empty list of nodes.
Let kids be a list of Leaf.
There is a node called Root whose label is "root" and whose children are kids.
Say "{Root's label}:{the number of items in Root's children}".
"""
        self.assertEqual(run(src), ["root:1"])

    def test_irregular_plural_choice_and_variant_field_refusal(self):
        src = """
A leaf (plural leaves) is one of:
    empty.
    val with a amount (number).
Let leaves be an empty list of leaves.
Add (val whose amount is 3) to leaves.
Say the number of items in leaves.
"""
        self.assertEqual(run(src), ["1"])
        with self.assertRaises(EnglishError):
            compile_source('A bad is one of:\n  empty.\n  box with a variant (text).')

    def test_unbracketed_nested_whose_refused(self):
        with self.assertRaises(EnglishError):
            compile_source("""
An expr is one of:
    lit with a amount (number).
    pair with a left (expr) and a right (expr).
Let x (expr) be pair whose left is lit whose amount is 1 and whose right is lit whose amount is 2.
""")

    def test_value_records_block_copy_ordering_projection_and_immutability(self):
        src = """
EnglishScript 0.1.

A token is a record with:
    a kind (text).
    a spelling (text).
    a line (number).
    a valid (yes or no).

A token is late when its line is more than 10.
The tag of a token is "{its kind}:{its spelling}".

Let t1 be a token whose kind is "word" and whose spelling is "let" and whose line is 12 and whose valid is yes.
Let t2 be a copy of t1 whose line is 2 and whose spelling is "say".
Let toks be a list of t1, t2.
Let sorted be toks in order of line.
Let words be the spelling of each token in sorted.
Say (words joined with ",").
Say t1's tag.
If t1 is late:
    Say "late".
Let seen be a set of t1, t2, t1.
Say the number of items in seen.
"""
        self.assertEqual(run(src), ["say,let", "word:let", "late", "2"])

        with self.assertRaises(EnglishError):
            compile_source("""
A token is a record with a line (number).
Let t be a token whose line is 1.
Set t's line to 2.
""")
        with self.assertRaises(EnglishError):
            compile_source("""
A token is a record with a line (number).
There is a token called T whose line is 1.
""")
        with self.assertRaises(EnglishError):
            compile_source("""
A token is a record with a line (number).
A token can be valid.
""")


class MutualRecursionAndReturningVerbs(unittest.TestCase):
    def test_mutual_recursion_verbs_and_workouts(self):
        src = """
To ping a n (number):
    If the n is more than 0:
        Say "P{the n}".
        Pong the n - 1.

To pong a n (number):
    If the n is more than 0:
        Say "Q{the n}".
        Ping the n - 1.

Ping 3.

To work out the evenness (yes or no) of a n (number):
    If the n is 0:
        The answer is yes.
    The answer is the oddness of (the n - 1).

To work out the oddness (yes or no) of a n (number):
    If the n is 0:
        The answer is no.
    The answer is the evenness of (the n - 1).

Say the evenness of 6.
Say the oddness of 6.
"""
        self.assertEqual(run(src), ["P3", "Q2", "P1", "yes", "no"])

    def test_forward_call_from_top_level_refused(self):
        with self.assertRaises(EnglishError):
            compile_source('Later.\nTo later:\n  Say "nope".')

    def test_returning_verbs_all_call_forms_and_refusals(self):
        src = """
A scanner has an offset (number).
There is a scanner called Reader whose offset is 0.

To take the next token from a scanner, giving (number):
    Add 1 to the scanner's offset.
    The answer is the scanner's offset * 10.

Take the next token from Reader and let first be the result.
Take the next token from Reader and set first to the result.
Take the next token from Reader and ignore the result.
Say "{first}/{Reader's offset}".
"""
        self.assertEqual(run(src), ["20/3"])

        with self.assertRaises(EnglishError):
            compile_source('To roll, giving (number):\n  The answer is 4.\nRoll.')
        with self.assertRaises(EnglishError):
            compile_source('To roll, giving (number):\n  Stop.')
        with self.assertRaises(EnglishError):
            compile_source('To roll a n (number), giving (number):\n  If the n is 1:\n    The answer is 1.')


class LexingContainersMathAndCli(unittest.TestCase):
    def test_text_lexing_and_character_predicates(self):
        src = """
Let raw be "  Alpha,Beta,Gamma  ".
Let clean be raw trimmed.
Let parts be clean split by ",".
Say (parts joined with "|").
Say (the first 5 letters of clean).
Say (letters 4 to 2 of clean).
Say (the position of "Beta" in clean or else 0).
Say (the position of "Beta" in parts or else 0).
Say (the character code of "Z").
Say (the character for 65).
If "9" is a digit and "A" is a capital letter and "z" is a small letter and " " is a space and " " is whitespace:
    Say "preds-ok".
"""
        self.assertEqual(run(src), ["Alpha|Beta|Gamma", "Alpha", "", "7", "2", "90", "A", "preds-ok"])

        with self.assertRaises(EnglishError):
            compile_source('Let whitespace be " ".\nIf " " is whitespace:\n  Say "ambig".')

    def test_nested_containers_slicing_removal_map_entry_and_indexed_loop(self):
        src = """
Let matrix be an empty list of lists of numbers.
Let r1 be a list of 1, 2.
Let r2 be a list of 3, 4.
Add r1 to matrix.
Add r2 to matrix.
Say the number of items in matrix.

Let xs be a list of "a", "b", "c", "d", "e".
Say ((items 2 to 4 of xs) joined with "-").
Remove item 2 from xs.
Remove the first item from xs.
Remove the last item from xs.
Say (xs joined with ",").

Let grid be an empty map from text to list of text.
Let seed be a list of "one".
Set the entry for "k" in grid to seed.
Add "two" to the entry for "k" in grid.
Remove "one" from the entry for "k" in grid.
Let empty be an empty list of text.
Say ((the entry for "k" in grid or else empty) joined with ",").

Try:
    Add "x" to the entry for "absent" in grid.
If that fails because of a missing entry:
    Say "missing-entry".

For each item at pos in xs:
    Say "{pos}={item}".

Let frac be 10 / 15.
Say "{the numerator of frac}/{the denominator of frac} gcd={the greatest common divisor of 24 and 36}".
"""
        self.assertEqual(run(src), ["2", "b-c-d", "c,d", "two", "missing-entry", "1=c", "2=d", "2/3 gcd=12"])

    def test_stderr_and_exit_status_via_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            prog = Path(tmp) / "exit_demo.english"
            prog.write_text(
                'EnglishScript 0.1.\nUse the system library.\n'
                'Say ((the command line arguments) joined with ",").\n'
                'Say "bad news" to the error stream.\n'
                'End the program with status 3.\n',
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, "-m", "englishscript", str(prog), "--", "--out", "stage1.py"],
                capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 3)
            self.assertEqual(proc.stdout.strip(), "--out,stage1.py")
            self.assertIn("bad news", proc.stderr)


class SystemLibraryAndFourSystemInterop(unittest.TestCase):
    def test_system_library_filesystem_env_and_browser_refusal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).as_posix()
            src = f"""
Use the system library.
Let secret be the environment value of "TOP_SECRET" or else "hidden".
Say secret.
Let dir be the path of "build" under "{root}".
If the folder dir does not exist:
    Make the folder dir.
Let outf be the path of "bin.dat" under dir.
Let enc be the base64 of "hello 0.1.0".
Write base64 enc to the file outf.
If the file outf exists:
    Say (the decoded base64 of (the base64 of the file outf) or else "bad").
Say "{ "{the filename of outf}|{the file stem of outf}|{the file extension of outf}" }".
"""
            src = src.replace('Say "{ "{the filename of outf}|{the file stem of outf}|{the file extension of outf}" }".',
                              'Say "{the filename of outf}|{the file stem of outf}|{the file extension of outf}".')
            os.environ["TOP_SECRET"] = "nope"
            try:
                out = []
                compile_source(src).run(out.append, blocked_env=("TOP_SECRET",))
            finally:
                os.environ.pop("TOP_SECRET", None)
            self.assertEqual(out, ["hidden", "hello 0.1.0", "bin.dat|bin|.dat"])

        with self.assertRaises(EnglishError):
            build_app_html('Use the system library.\nSay "hi".')

    def test_all_four_systems_passing_and_failing_proofs(self):
        good_src = """
EnglishScript 0.1.

A claim is a record with a customer (text) and a requested (money).

An expression is one of:
    literal with a amount (number).
    addition with a left (expression) and a right (expression).

To decide the payout for a request (claim), giving (money):
    This verb changes nothing.
    By the end, the answer is at least $0 and the answer is at most $500.
    Try:
        Judge "Is this claim valid?" about the request and let the sureness (percent) be the chance.
        Ask the model "Suggest a payout." about the request and let the suggested (money) be the reply.
        If the sureness is at least 80%:
            If the suggested is less than $0:
                The answer is $0.
            If the suggested is more than $500:
                The answer is $500.
            The answer is the suggested.
        The answer is $0.
    If that fails:
        The answer is $0.

Let req be a claim whose customer is "Ada" and whose requested is $300.
Let bumped be a copy of req whose requested is $450.
In every case, req's requested is $300.
In every case, bumped's requested is $450.
Decide the payout for req and let payout be the result.
In every case, payout is at least $0 and payout is at most $500.
Say "Payout: {payout}".
Ask the model "Parse 2 + 3." about req and let tree (expression) be the reply.
Depending on tree:
    For literal:
        Say "lit:{tree's amount}".
    For addition:
        Say "add:{tree's left} + {tree's right}".
"""
        self.assertEqual([p.render() for p in lint(good_src)], [])
        results, _, _ = prove_source(good_src)
        self.assertEqual(len(results), 4)
        self.assertTrue(all(r.status == "holds" for r in results), [(r.status, r.message) for r in results])

        def fake_model(question, state, shape, complaint=None):
            if shape["type"] == "money":
                return "$900"
            return '{"variant": "addition", "left": {"variant": "literal", "amount": 2}, "right": {"variant": "literal", "amount": 3}}'

        out = []
        compile_source(good_src).run(out.append, model=fake_model, judge=lambda *_: 0.92)
        self.assertEqual(out, ["Payout: $500", "add:literal (amount is 2) + literal (amount is 3)"])

        bad_src = """
A claim is a record with a customer (text) and a requested (money).

To decide the payout for a request (claim), giving (money):
    By the end, the answer is at most $500.
    Ask the model "Suggest a payout." about the request and let the suggested (money) be the reply.
    The answer is the suggested.
"""
        bad_results, _, _ = prove_source(bad_src)
        self.assertTrue(any(r.status == "fails" for r in bad_results), [(r.status, r.message) for r in bad_results])


class AdversarialRegressionFixes(unittest.TestCase):
    def test_prover_catches_rule_violation_and_reactions_on_and_set_result(self):
        rule_src = """
A hero has a gold (money).
A hero's gold is never less than $0.
There is a hero called Robin whose gold is $10.

To fetch debt, giving (money):
    By the end, the answer is -$50.
    The answer is -$50.

Fetch debt and set Robin's gold to the result.
"""
        results, _, _ = prove_source(rule_src)
        self.assertTrue(any(r.status == "fails" for r in results), [(r.status, r.message) for r in results])

        react_src = """
A hero has a health (number).
A hero is hurt when its health is less than 5.
There is a hero called Robin whose health is 10.
Let flag be 0.
Whenever Robin becomes hurt:
    Set flag to 99.

To drop health, giving (number):
    By the end, the answer is 1.
    The answer is 1.

Drop health and set Robin's health to the result.
In every case, flag is 0.
"""
        react_results, _, _ = prove_source(react_src)
        self.assertFalse(any(r.status == "holds" and "flag is 0" in r.message for r in react_results),
                         [(r.status, r.message) for r in react_results])

    def test_prover_record_structural_equality_copy_and_unknown_field(self):
        eq_src = """
A point is a record with an x (number) and a y (number).
Let p1 be a point whose x is 1 and whose y is 2.
Let p2 be a point whose x is 1 and whose y is 2.
In every case, p1 is p2.
In every case, p1 is not p2.
"""
        results, _, _ = prove_source(eq_src)
        self.assertEqual([r.status for r in results], ["holds", "fails"])

        copy_src = """
A claim is a record with a customer (text) and a requested (money).

To rebrand a req (claim), giving (claim):
    By the end, the answer's requested is the req's requested.
    Let updated be a copy of the req whose customer is "Bob".
    The answer is updated.
"""
        copy_results, _, _ = prove_source(copy_src)
        self.assertEqual(len(copy_results), 1)
        self.assertEqual(copy_results[0].status, "holds", copy_results[0].message)

    def test_record_value_equality_in_all_runtime_places_and_bare_verb_arg(self):
        src = """
A point is a record with an x (number) and a y (number).
To show a p (point):
    Say "{the p's x},{the p's y}".

Let p1 be a point whose x is 1 and whose y is 2.
Let p2 be a point whose x is 1 and whose y is 2.
If p1 is p2:
    Say "eq".
Let xs be a list of p1.
If p2 is in xs:
    Say "in-list".
Remove p2 from xs.
Say the number of items in xs.
Let out be p1.
Set out to p1, except:
    Use (a point whose x is 9 and whose y is 9) for p2.
Show out.
Show a point whose x is 3 and whose y is 4.
"""
        self.assertEqual(run(src), ["eq", "in-list", "0", "9,9", "3,4"])

    def test_and_set_clears_narrowing_and_supports_item_target(self):
        bad_narrow = """
To give maybe, giving (number, if any):
    The answer is nothing.

To run it:
    Let x (number, if any) be 5.
    If x is not nothing:
        Give maybe and set x to the result.
        Say x + 1.
"""
        with self.assertRaises(EnglishError):
            compile_source(bad_narrow)

        item_target_src = """
To compute, giving (number):
    The answer is 42.

Let xs be a list of 1, 2, 3.
Compute and set item 2 of xs to the result.
Say "{item 1 of xs},{item 2 of xs},{item 3 of xs}".
"""
        self.assertEqual(run(item_target_src), ["1,42,3"])

    def test_remove_variable_named_item_and_property_collision_and_space_and_version(self):
        src = """
Let item be "b".
Let xs be a list of "a", "b", "c".
Remove item from xs.
Say (xs joined with ",").

A sheet has a character code (text).
There is a sheet called S whose character code is "ABC".
Say the character code of S.
Say (the character code of "A").
If " " is a space and "\t" is not a space and "\t" is whitespace:
    Say "space-ok".
"""
        self.assertEqual(run(src), ["a,c", "ABC", "65", "space-ok"])

        with self.assertRaises(EnglishError):
            compile_source('EnglishScript 0.01.\nSay "hi".')
        with self.assertRaises(EnglishError):
            compile_source('A point is a record with an x (number).\nLet p be a point whose x is 1.\nA point also has a y (number).')
        with self.assertRaises(EnglishError):
            compile_source('A point is a record with an x (number).\nA point starts with an x of 1.')
        with self.assertRaises(EnglishError):
            compile_source('A point is a record with an x (number).\nKeep each point\'s x as 1.')
        with self.assertRaises(EnglishError):
            compile_source('A point is a record with an x (number).\nLet p be a point whose x is 1.\nLet q be an copy of p whose x is 2.')

    def test_deep_json_and_money_precision_and_system_folder_preposition(self):
        from englishscript.runtime import from_json_text
        self.assertIsNone(from_json_text("[" * 5000 + "]" * 5000, "number"))

        src = """
A price is a record with a cost (money).
Let p be a price whose cost is $1 / 3.
Say (the json of p).
"""
        self.assertEqual(run(src), ['{"cost": 0.33}'])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.txt").write_text("hi", encoding="utf-8")
            (root / "sub").mkdir()
            fs_src = f"""
Use the system library.
Say ((the files under "{root.as_posix()}") joined with ",").
Say ((the folders under "{root.as_posix()}") joined with ",").
"""
            self.assertEqual(run(fs_src), ["a.txt", "sub"])

        os.environ["CASE_SECRET_TEST"] = "leaked"
        try:
            out = []
            compile_source(
                'Use the system library.\nSay (the environment value of "case_secret_test" or else "blocked").'
            ).run(out.append, blocked_env=("CASE_SECRET_TEST",))
            if sys.platform == "win32":
                self.assertEqual(out, ["blocked"])
        finally:
            os.environ.pop("CASE_SECRET_TEST", None)

    def test_async_indexed_together_and_question_body_with_record(self):
        together_src = """
Let xs be a list of "a", "b".
For each item at pos in xs at the same time:
    Say "{pos}:{item}".
"""
        out = []
        compile_source(together_src).run(out.append)
        self.assertEqual(sorted(out), ["1:a", "2:b"])

        q_src = """
A claim is a record with a customer (text) and a cost (money).
To work out the summary (text) of a req (claim), ask the model "Summarize".
Let c be a claim whose customer is "Ada" and whose cost is $12.
Say (the summary of c).
"""
        seen = []
        def fake_model(q, about, shape, complaint=None):
            seen.append(about)
            return "ok"
        out = []
        compile_source(q_src).run(out.append, model=fake_model)
        self.assertEqual(out, ["ok"])
        self.assertIn("Ada", seen[0])

    def test_web_send_record_whenever_record_refusal_and_schema_defs_collision(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(
                'A point is a record with an x (number).\n'
                'A point is big when its x is more than 5.\n'
                'Whenever a point becomes big:\n'
                '    Say "big".\n'
            )
        self.assertIn("record", caught.exception.message)

        sent = []
        def fake_web(method, url, body, content_type, timeout):
            sent.append((method, url, body, content_type))
            return (200, "text/plain", b"ok")

        web_src = """
Use the web library.
A point is a record with an x (number) and a y (number).
Let p be a point whose x is 3 and whose y is 4.
Send p to "https://api.example.com/points".
"""
        compile_source(web_src).run(lambda _: None, web=fake_web)
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][2].decode("utf-8"), '{"x":3,"y":4}')

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "alpha.english").write_text(
                "This chapter shares only wrap.\n"
                "A node is a record with a val (number).\n"
                "A wrap is a record with an inner (node).\n",
                encoding="utf-8",
            )
            (root / "beta.english").write_text(
                "This chapter shares only holder.\n"
                "A node is a record with a label (text).\n"
                "A holder is a record with an inner (node).\n",
                encoding="utf-8",
            )
            main_src = (
                "Use the alpha chapter.\n"
                "Use the beta chapter.\n"
                "A both is a record with a first (wrap) and a second (holder).\n"
                'Ask the model "Make both." and let b (both) be the reply.\n'
                "Say (the json of b).\n"
            )
            seen_shapes = []
            def fake_model(q, about, shape, complaint=None):
                seen_shapes.append(shape)
                return '{"first": {"inner": {"val": 7}}, "second": {"inner": {"label": "ok"}}}'
            out = []
            compile_source(main_src, folder=root).run(out.append, model=fake_model)
            self.assertEqual(out, ['{"first": {"inner": {"val": 7}}, "second": {"inner": {"label": "ok"}}}'])
            defs = seen_shapes[0]["schema"]["$defs"]
            self.assertEqual(len([k for k in defs if "node" in k]), 2)




if __name__ == "__main__":
    unittest.main()
