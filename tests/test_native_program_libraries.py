import os
import pathlib
import subprocess
import sys
import tempfile
import types
import unittest

from englishscript import compile_file, compile_source
from englishscript.native.c_program import build_c_program, emit_c_program
from englishscript.native.ir import UnsupportedSemanticsError


def run_both(source, *, args=(), env_extra=None, folder=None):
    with tempfile.TemporaryDirectory() as td:
        tmp = pathlib.Path(td)
        prog_path = tmp / "program.english"
        prog_path.write_text(source, encoding="utf-8")
        env = os.environ.copy()
        repo_root = str(pathlib.Path(__file__).resolve().parent.parent)
        env["PYTHONPATH"] = repo_root + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        if env_extra:
            env.update(env_extra)
        cwd = str(folder) if folder is not None else str(tmp)
        py_cmd = [sys.executable, "-m", "englishscript", str(prog_path)]
        if args:
            py_cmd += ["--", *args]
        py_res = subprocess.run(py_cmd, capture_output=True, text=True, cwd=cwd, env=env, timeout=60)
        compiled = compile_source(source, folder=folder or tmp, name=str(prog_path))
        exe = tmp / "out"
        build_c_program(compiled, exe, source_name=str(prog_path), optimize="O1")
        c_res = subprocess.run([str(exe), *args], capture_output=True, text=True, cwd=cwd, env=env, timeout=60)
        return (py_res.stdout, py_res.stderr, py_res.returncode), (c_res.stdout, c_res.stderr, c_res.returncode)


class NativeProgramLibrariesTests(unittest.TestCase):
    def assertMatchesPython(self, source, *, args=(), env_extra=None, folder=None):
        py_out, c_out = run_both(source, args=args, env_extra=env_extra, folder=folder)
        self.assertEqual(c_out, py_out)
        return c_out

    def assertRefused(self, source, pattern):
        compiled = compile_source(source, name="test.english")
        with self.assertRaisesRegex(UnsupportedSemanticsError, pattern):
            emit_c_program(compiled, "test.english")

    def test_system_cli_args_and_exit_status(self):
        src = (
            "Use the system library.\n"
            'Say ((the command line arguments) joined with "|").\n'
            'Say "err" to the error stream.\n'
            "End the program with status 3.\n"
        )
        out = self.assertMatchesPython(src, args=("alpha", "two words", ""))
        self.assertEqual(out, ("alpha|two words|\n", "err\n", 3))
        empty = self.assertMatchesPython(src)
        self.assertEqual(empty, ("\n", "err\n", 3))

    def test_system_environment_value_and_reserved_keys(self):
        src = (
            "Use the system library.\n"
            'Say (the environment value of "ES_TEST_VALUE" or else "missing").\n'
            'Say (the environment value of "ES_TEST_UNSET_999" or else "missing").\n'
            'Say (the environment value of "ENGLISHSCRIPT_REVISION_LEDGER_KEY" or else "blocked").\n'
            'Say (the environment value of "ENGLISHSCRIPT_REVISION_LEDGER_MINIMUM_EPOCH" or else "blocked").\n'
        )
        out = self.assertMatchesPython(src, env_extra={
            "ES_TEST_VALUE": "hello-env",
            "ENGLISHSCRIPT_REVISION_LEDGER_KEY": "secret-key",
            "ENGLISHSCRIPT_REVISION_LEDGER_MINIMUM_EPOCH": "99",
        })
        self.assertEqual(out, ("hello-env\nmissing\nblocked\nblocked\n", "", 0))

    def test_system_current_folder(self):
        src = (
            "Use the system library.\n"
            "Say the current folder.\n"
        )
        out = self.assertMatchesPython(src)
        self.assertEqual(out[2], 0)
        self.assertTrue(len(out[0].strip()) > 0)

    def test_system_path_operations_match_pathlib(self):
        cases = [
            "", ".", "..", "/", "//", "///", "a", "a/", "/a", "/a/",
            "a/b", "a/b/", "a//b", "a/./b", "a/../b", ".hidden", "..hidden",
            "...", "a/.bashrc", "a/b.tar.gz", "a/b.", "a/..", "//a/b", "///a/b",
        ]
        lines = ["Use the system library."]
        for idx, case in enumerate(cases):
            lit = case.replace('"', '""')
            lines.append(f'Let p{idx} be "{lit}".')
            lines.append(
                f'Say "{{the parent folder of p{idx}}}|{{the filename of p{idx}}}|'
                f'{{the file stem of p{idx}}}|{{the file extension of p{idx}}}".'
            )
        joins = [
            ("a/b", "c.txt"), ("/a/b", "c/d"), ("a/b", "/abs"),
            ("", "leaf"), ("folder", ""), (".", "x.y"), ("//srv", "share/f"),
        ]
        for idx, (folder, leaf) in enumerate(joins):
            lines.append(f'Say (the path of "{leaf}" under "{folder}").')
        self.assertMatchesPython("\n".join(lines) + "\n")

    def test_system_base64_and_sha256(self):
        src = (
            "Use the system library.\n"
            'Let inputs be a list of "", "f", "fo", "foo", "hello world", "café ☕", '
            '"The quick brown fox jumps over the lazy dog and keeps going past sixty-four bytes of input data!".\n'
            "For each s in inputs:\n"
            "  Let b be the base64 of s.\n"
            '  Let d be (the decoded base64 of b) or else "BAD".\n'
            "  Let h be the sha256 of s.\n"
            '  Say "{b}|{d}|{h}".\n'
            'Let bads be a list of "A===", "AA=", "AA", "AA==!", "////", "/+90", "Zm9v ", "AB==".\n'
            "For each bad in bads:\n"
            '  Let r be (the decoded base64 of bad) or else "NONE".\n'
            '  Say "{bad}->{r}".\n'
        )
        self.assertMatchesPython(src)

    def test_random_seeded_draws_pick_shuffle_and_rollback(self):
        src = (
            "Use the random library.\n"
            "A deck has some cards (list of text) and a last roll (number).\n"
            'There is a deck called Table whose cards are a list of "a", "b", "c", "d" and whose last roll is 0.\n'
            "Seed randomness with 12345.\n"
            "Draw a whole number from 1 to 100 and let r1 be the result.\n"
            "Draw a whole number from -50 to 50 and set Table's last roll to the result.\n"
            "Draw a whole number from 0 to 7 and let pow2 be the result.\n"
            "Draw a whole number from 9 to 9 and let exact be the result.\n"
            "Draw a chance and let ch be the result.\n"
            "Shuffle Table's cards.\n"
            "Pick from Table's cards and let picked be the result.\n"
            "Let empty be an empty list of text.\n"
            "Pick from empty and let none picked be the result.\n"
            'Seed randomness from "named-seed-café".\n'
            "Draw a whole number from 1 to 1000 and let s1 be the result.\n"
            "Seed randomness with -42.\n"
            "Draw a whole number from 1 to 1000 and let neg1 be the result.\n"
            "Seed randomness with 99999999999999999999999999.\n"
            "Draw a whole number from 1 to 1000 and let big1 be the result.\n"
            'Let cards joined be (Table\'s cards) joined with ",".\n'
            'Let picked label be picked or else "x".\n'
            'Let none label be none picked or else "empty".\n'
            'Say "{r1}|{Table\'s last roll}|{pow2}|{exact}|{ch}|{cards joined}|{picked label}|{none label}|{s1}|{neg1}|{big1}".\n'
        )
        self.assertMatchesPython(src)

    def test_random_errors_and_try_atomic_reaction_rollback(self):
        src = (
            "Use the random library.\n"
            "A vault has a balance (money) and a flag count (number).\n"
            "A vault can be locked.\n"
            "There is a vault called North whose balance is $100 and whose flag count is 0.\n"
            "Whenever a vault becomes locked:\n"
            "  Add 1 to the vault's flag count.\n"
            "Seed randomness with 55.\n"
            "Try:\n"
            "  Seed randomness with 2.5.\n"
            "If that fails because of a bad number:\n"
            '  Say "bad-seed".\n'
            "Try:\n"
            "  Draw a whole number from 10 to 5 and let x be the result.\n"
            "If that fails because of a bad number:\n"
            '  Say "bad-range".\n'
            "Try:\n"
            "  Draw a whole number from 1.5 to 5 and let y be the result.\n"
            "If that fails because of a bad number:\n"
            '  Say "bad-frac".\n'
            "Try:\n"
            "  Together as one change:\n"
            "    Subtract $40 from North's balance.\n"
            "    Now North is locked.\n"
            "    Draw a whole number from 1 to 100000 and let inside be the result.\n"
            '    Fail because "abort".\n'
            "If that fails:\n"
            '  Say "caught:{the problem}".\n'
            "Draw a whole number from 1 to 100000 and let after be the result.\n"
            "Seed randomness with 55.\n"
            "Draw a whole number from 1 to 100000 and let expected be the result.\n"
            'Say "{North\'s balance}|{North\'s flag count}|{whether North is locked}|{whether after is expected}".\n'
        )
        self.assertMatchesPython(src)

    def test_dynamics_pure_kinematics_and_duration_errors(self):
        src = (
            "Use the dynamics library.\n"
            "Let pos be the resulting position from 2 metres with 3 metres per second under 4 metres per second per second for 1 second.\n"
            "Let vel be the resulting velocity from 3 metres per second under 4 metres per second per second for 1 second.\n"
            "Let decel (acceleration) be 0 metres per second per second - 2 metres per second per second.\n"
            "Let c1 be the boundary crossing of 2 metres from 0 metres with 2 metres per second under decel for 2 seconds.\n"
            "Let c2 be the boundary crossing of 1 metre from 0 metres with 2 metres per second under decel for 2 seconds.\n"
            "Let c3 be the boundary crossing of 0.5 metres from 0 metres with 2 metres per second under decel for 2 seconds.\n"
            'Say "{pos}|{vel}|{c1}|{c2}|{c3}".\n'
        )
        self.assertMatchesPython(src)
        too_long = (
            "Use the dynamics library.\n"
            "Let v be the resulting velocity from 0 metres per second under 0 metres per second per second for 25 hours.\n"
        )
        out = self.assertMatchesPython(too_long)
        self.assertEqual(out[2], 1)
        self.assertIn("24 hours", out[1])

    def test_vulkan_pure_kinds_and_things(self):
        src = (
            "Use the vulkan library.\n"
            "There is a vertex called Apex whose x is 0, whose y is -0.5, and whose colour is Red.\n"
            'Say "{Apex\'s x}|{Apex\'s colour\'s red}|{Vulkan\'s card}".\n'
        )
        out = self.assertMatchesPython(src)
        self.assertEqual(out, ("0|1|not started\n", "", 0))

    def test_english_written_verbs_and_workouts_in_library(self):
        mod_name = "englishscript.libraries.testpurelib"
        mod = types.ModuleType(mod_name)
        mod.SOURCE = (
            "A counter has a value (number).\n"
            "There is a counter called Main whose value is 10.\n"
            "To boost a counter by an amount (number):\n"
            "  Add the amount to the counter's value.\n"
            "To work out the doubled (number) of a value (number):\n"
            "  The answer is the value * 2.\n"
        )
        sys.modules[mod_name] = mod
        try:
            src = (
                "Use the testpurelib library.\n"
                "Boost Main by 5.\n"
                "Let d be the doubled of Main's value.\n"
                'Say "{Main\'s value}|{d}".\n'
            )
            compiled = compile_source(src, name="pure_lib.english")
            with tempfile.TemporaryDirectory() as td:
                exe = pathlib.Path(td) / "out"
                build_c_program(compiled, exe, source_name="pure_lib.english", optimize="O1")
                res = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
                self.assertEqual((res.stdout, res.stderr, res.returncode), ("15|30\n", "", 0))
        finally:
            sys.modules.pop(mod_name, None)

    def test_chapters_book_and_almanac_example(self):
        repo_root = pathlib.Path(__file__).resolve().parent.parent
        almanac = repo_root / "examples" / "almanac.english"
        py_res = subprocess.run([sys.executable, "-m", "englishscript", str(almanac)],
                                capture_output=True, text=True, cwd=str(repo_root), timeout=60)
        compiled = compile_file(almanac)
        with tempfile.TemporaryDirectory() as td:
            exe = pathlib.Path(td) / "almanac"
            build_c_program(compiled, exe, source_name=str(almanac), optimize="O1")
            c_res = subprocess.run([str(exe)], capture_output=True, text=True, cwd=str(repo_root), timeout=60)
        self.assertEqual((c_res.stdout, c_res.stderr, c_res.returncode),
                         (py_res.stdout, py_res.stderr, py_res.returncode))

    def test_precise_refusals_name_word_and_line(self):
        self.assertRefused(
            "Use the page library.\nThere is a note called N whose wording is \"hi\".\n",
            r"the page library on line 1",
        )
        self.assertRefused(
            "Use the system library.\nSay ((the files under \".\") joined with \",\").\n",
            r'"files" from the system library on line 2',
        )
        self.assertRefused(
            "Use the system library.\nMake the folder \"tmp_dir\".\n",
            r'"make the folder" from the system library on line 2',
        )
        self.assertRefused(
            "Use the vulkan library.\nStart Vulkan.\n",
            r'"start" from the vulkan library on line 2',
        )
        self.assertRefused(
            'Use the decisions library.\nTake the decision for "req-1".\n',
            r'"take the decision" from the decisions library on line 2',
        )
        self.assertRefused(
            'Use the decisions library.\nSay the current approval request id.\n',
            r'"current approval request id" from the decisions library on line 2',
        )
        self.assertRefused(
            'EnglishScript 1.24.\nUse the calculus library.\nSay the symbolic derivative of "x^2" for "x".\n',
            r'"symbolic derivative" from the calculus library on line 3',
        )
        self.assertRefused(
            'Use the sandbox library.\nSay the run status of "Say 1.".\n',
            r'"run status" from the sandbox library on line 2',
        )
        self.assertRefused(
            'Use the web library.\nSend "hi" to "https://example.com".\n',
            r"asking or sending to the web on line 2",
        )
        self.assertRefused(
            "Use the tensors library.\nLet X be a vector of size 3 filled with 1.\n",
            r"tensors on line 2",
        )
        self.assertRefused(
            "Use the random library.\nDraw a whole number from 1 to 6 and let n be the result.\n",
            r'"Draw" without seeding randomness first on line 2',
        )
        self.assertRefused(
            "Use the random library.\nTry:\n  Seed randomness with 1.\nIf that fails:\n  Say \"no\".\n"
            "Draw a whole number from 1 to 6 and let n be the result.\n",
            r'"Draw" without seeding randomness first on line 6',
        )


if __name__ == "__main__":
    unittest.main()
