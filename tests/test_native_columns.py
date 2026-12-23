"""Tests for automatic columnar world storage (#122) and exact-cents column ops (#126)."""
from __future__ import annotations

import platform
import random
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.native import _columns as cols
from englishscript.native._c_runtime import COLUMN_RUNTIME, build_source
from englishscript.native.ir import UnsupportedSemanticsError


REPO_ROOT = Path(__file__).resolve().parent.parent


def _run_interpreter(source: str) -> tuple[int, str, str]:
    program = compile_source(source)
    out_lines: list[str] = []
    err_lines: list[str] = []
    try:
        world = program.run(out=lambda s: out_lines.append(str(s)), err=lambda s: err_lines.append(str(s)))
        return world.exit_status, "\n".join(out_lines) + ("\n" if out_lines else ""), "\n".join(err_lines)
    except Exception as exc:
        return 1, "\n".join(out_lines) + ("\n" if out_lines else ""), str(exc)


def _build_column_binary(
    source: str,
    workdir: Path,
    *,
    name: str = "prog",
    optimize: str = "O2",
    extra_flags: tuple[str, ...] = (),
) -> tuple[cols.ColumnProgram, Path]:
    program = compile_source(source)
    column_program = cols.lower_column_program(program, source_name=name)
    out_bin = workdir / f"{name}_{optimize}"
    flags = ("-Wall", "-Wextra", "-Werror", "-Wno-unused-function", *extra_flags)
    build_source(column_program.c11_source, COLUMN_RUNTIME, out_bin, optimize=optimize, flags=flags)
    return column_program, out_bin


class NativeColumnsTests(unittest.TestCase):
    def assert_matches_interpreter(
        self,
        source: str,
        *,
        optimize: str = "O2",
        extra_flags: tuple[str, ...] = (),
        name: str = "prog",
    ) -> tuple[cols.ColumnProgram, subprocess.CompletedProcess]:
        py_rc, py_out, py_err = _run_interpreter(source)
        with tempfile.TemporaryDirectory() as tmp:
            col_prog, binary = _build_column_binary(
                source,
                Path(tmp),
                name=name,
                optimize=optimize,
                extra_flags=extra_flags,
            )
            proc = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
        self.assertEqual(
            proc.returncode,
            py_rc,
            f"exit mismatch: py={py_rc} ({py_err!r}) vs native={proc.returncode} ({proc.stderr!r})",
        )
        self.assertEqual(proc.stdout, py_out)
        return col_prog, proc

    def test_kinds_properties_verbs_and_rules(self):
        source = """
A rank is one of squire, knight, or champion.
A fighter has a purse (money), a score (number), a bonus rate (percent), a rank (rank), and a mentor (fighter, if any).
A fighter can be active.
A fighter can be weary.
A fighter's purse is never less than $0.
A fighter's score is always at most 100.

To reward a fighter (fighter) with a prize (money) for a flag (yes or no), giving (money):
    If the flag is yes:
        Add the prize * 2 to the fighter's purse.
    Otherwise:
        Add the prize to the fighter's purse.
    The answer is the fighter's purse.

There is a fighter called Gawain whose purse is $10.50, whose score is 40, whose bonus rate is 25%, whose rank is champion, and whose mentor is nothing.
Now Gawain is active.
There is a fighter called Robin whose purse is $5, whose score is 20, whose bonus rate is 10%, whose rank is squire, and whose mentor is Gawain.
Now Robin is active.
Now Robin is weary.

Reward Gawain with $3 for yes and let updated be the result.
Say updated.
Say Gawain's rank.
Say Gawain's bonus rate.
If Robin has a mentor:
    Say Robin's mentor's purse.
Say the number of active fighters.
Say the total purse of active fighters whose score is at least 25.

Let high_active be $0.
For each active fighter whose purse is at least $10 and whose score is at least 20:
    Add the fighter's purse to high_active.
Say high_active.

Try:
    Subtract $50 from Robin's purse.
    Say "should not print".
If that fails:
    Say "purse rule enforced".

Try:
    Set Gawain's score to 101.
If that fails:
    Say "score rule enforced".

Say Robin's purse.
Say Gawain's score.
"""
        self.assert_matches_interpreter(source, optimize="O2")
        self.assert_matches_interpreter(source, optimize="O0")

    def test_exact_overflow_and_fractions(self):
        source = """
A vault has a balance (money), a count (number), and a share (percent).
There is a vault called High whose balance is $92233720368547758.07, whose count is 9223372036854775807, and whose share is 33.33%.
There is a vault called Low whose balance is -$92233720368547758.08, whose count is -9223372036854775808, and whose share is 66.67%.
There is a vault called Third whose balance is $10 divided by 3, whose count is 1 divided by 3, and whose share is 100%.

Say High's balance.
Say Low's balance.
Say Third's balance.
Add $1 to High's balance.
Subtract $1 from Low's balance.
Add 1 to High's count.
Subtract 1 from Low's count.
Say High's balance.
Say Low's balance.
Say High's count.
Say Low's count.
Say the total balance of all vaults.
Say the total count of all vaults.

Let first_part be 1 divided by 3.
Let second_part be 2 divided by 3.
Say first_part + second_part.
Let pct_money be 25% of Third's balance.
Say pct_money.
"""
        self.assert_matches_interpreter(source, optimize="O2")
        self.assert_matches_interpreter(
            source,
            optimize="O1",
            extra_flags=("-fsanitize=undefined,address", "-fno-omit-frame-pointer"),
        )

    def test_empty_groups_and_loop_controls(self):
        source = """
An order has an amount (money) and a qty (number).
An order can be shipped.
Say the number of all orders.
Say the number of shipped orders.
Say the total amount of all orders.
Say the total qty of shipped orders.
For each order:
    Say the order's amount.

Let n be 0.
While n is less than 5:
    Add 1 to n.
    If n is 2:
        Skip this round.
    If n is 4:
        Stop repeating.
    Say n.
"""
        self.assert_matches_interpreter(source, optimize="O2")

    def test_bitset_word_skipping_and_bulk_money_overflow(self):
        source = """
An account has a balance (money) and an idx (number).
An account can be active.
An account's balance is never less than $0.
Let i be 0.
Repeat 2500 times:
    Let acc be a new account whose balance is $10 and whose idx is i.
    If i is 10 or i is 1050 or i is 2499:
        Now acc is active.
    If i is 1050:
        Set acc's balance to $92233720368547758.00.
    Add 1 to i.

Say the number of all accounts.
Say the number of active accounts.
Say the total balance of active accounts.

For each active account:
    Add $1.25 to the account's balance.

Say the total balance of active accounts.
Say the number of active accounts whose balance is at least $100.

Try:
    For each active account:
        Subtract $20 from the account's balance.
    Say "unexpected".
If that fails:
    Say "bulk rule stopped".

Say the total balance of active accounts.
"""
        col_prog, _ = self.assert_matches_interpreter(source, optimize="O2")
        self.assertTrue(col_prog.has_bulk_money_ops)
        self.assertIn("es_world_add_column_checked", col_prog.c11_source)
        self.assertIn("es_world_sum_column", col_prog.c11_source)
        self.assertIn("es_world_count_matching", col_prog.c11_source)

    def test_libesrt_emits_hardware_simd_instructions(self):
        rt_dir = REPO_ROOT / "runtime"
        with tempfile.TemporaryDirectory() as tmp:
            asm_path = Path(tmp) / "libesrt.s"
            cmd = [
                "clang",
                "-std=c11",
                "-O2",
                "-S",
                f"-I{rt_dir}",
                str(rt_dir / "libesrt.c"),
                "-o",
                str(asm_path),
            ]
            res = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            asm = asm_path.read_text(encoding="utf-8")
        machine = platform.machine().lower()
        if machine in ("aarch64", "arm64"):
            self.assertRegex(asm, r"\bcnt\s+v\d+\.8b")
            self.assertRegex(asm, r"\b(cmgt|cmeq|cmge|cmlt)\s+v\d+\.2d")
            self.assertRegex(asm, r"\badd\s+v\d+\.2d")
        elif machine in ("x86_64", "amd64"):
            self.assertRegex(asm, r"\b(popcnt|vpcmpgtq|vpaddq|pcmpgtq|paddq)\b")

    def test_make_remove_slot_reuse_and_stale_handles(self):
        source = """
A token has a value (number).
A token can be live.
There is a token called First whose value is 10.
Now First is live.
There is a token called Second whose value is 20.
Now Second is live.
There is a token called Third whose value is 30.
Now Third is live.

Let visited be 0.
For each token:
    Add 1 to visited.
    If the token's value is 10:
        Remove Second.
Say visited.
Say the number of all tokens.

Let Fresh be a new token whose value is 99.
Now Fresh is live.
Say Fresh's value.
Say the number of live tokens.
Say the total value of all tokens.

Try:
    Say Second's value.
If that fails:
    Say "stale read caught".

Try:
    Set Second's value to 50.
If that fails:
    Say "stale write caught".

Try:
    Now Second is not live.
If that fails:
    Say "stale adj caught".

Try:
    Remove Second.
If that fails:
    Say "stale remove caught".
"""
        self.assert_matches_interpreter(
            source,
            optimize="O1",
            extra_flags=("-fsanitize=undefined,address", "-fno-omit-frame-pointer"),
        )

    def test_try_undo_log_rollback_fields_spills_adjs_create_remove_nested(self):
        source = """
A jar has a balance (money) and a count (number).
A jar can be sealed.
A jar's balance is never less than $0.
There is a jar called A1 whose balance is $10, whose count is 1.
Now A1 is sealed.
There is a jar called B1 whose balance is $20, whose count is 2.

Let outer_var be $100 divided by 3.
Try:
    Set outer_var to $500.
    Remove B1.
    Let C1 be a new jar whose balance is $77, whose count is 7.
    Now C1 is sealed.
    Now A1 is not sealed.
    Set A1's balance to $92233720368547758.07.
    Add $5 to A1's balance.
    Try:
        Add 10 to A1's count.
        Set C1's balance to -$1.
    If that fails:
        Say "inner rolled back".
    Say A1's count.
    Say A1's balance.
    Say the number of all jars.
    Let zero be 0.
    Let boom be 1 divided by zero.
    Say boom.
If that fails:
    Say "outer rolled back".
Either way:
    Say outer_var.

Say the number of all jars.
Say the number of sealed jars.
Say A1's balance.
Say B1's balance.
Say the total balance of all jars.
"""
        self.assert_matches_interpreter(
            source,
            optimize="O1",
            extra_flags=("-fsanitize=undefined,address", "-fno-omit-frame-pointer"),
        )

    def test_subkinds_prefix_layout_loops_sums_and_rules(self):
        source = """
A creature has a health (number) and a gold (money).
A creature can be awake.
A creature's health is never less than 0.

A knight is a kind of creature.
A knight has a shield (number).
A knight can be armored.
A knight's shield is never less than 0.

A dragon is a kind of creature.
A dragon has a hoard (money).
A dragon can be ancient.

To heal a creature (creature) by an amount (number):
    Add the amount to the creature's health.

There is a creature called Slime whose health is 5 and whose gold is $1.
Now Slime is awake.
There is a knight called Arthur whose health is 20, whose gold is $50, and whose shield is 10.
Now Arthur is awake.
Now Arthur is armored.
There is a dragon called Smaug whose health is 100, whose gold is $200, and whose hoard is $5000.
Now Smaug is awake.
Now Smaug is ancient.

Heal Arthur by 5.
Heal Smaug by 10.

Say the number of all creatures.
Say the number of awake creatures.
Say the total health of all creatures.
Say the total gold of awake creatures.
Say the number of armored knights.
Say the total hoard of ancient dragons.

Let knight_count be 0.
For each creature:
    If the creature is a knight:
        Add 1 to knight_count.
Say knight_count.

Try:
    Subtract 50 from Arthur's shield.
If that fails:
    Say "subkind rule enforced".

Try:
    For each creature:
        Subtract 10 from the creature's health.
If that fails:
    Say "parent rule enforced".

Say Slime's health.
Say Arthur's health.
"""
        col_prog, _ = self.assert_matches_interpreter(source, optimize="O2")
        self.assertEqual(col_prog.kind_columns["creature"]["health"], col_prog.kind_columns["knight"]["health"])
        self.assertEqual(col_prog.kind_columns["creature"]["gold"], col_prog.kind_columns["knight"]["gold"])
        self.assertEqual(col_prog.kind_columns["creature"]["health"], col_prog.kind_columns["dragon"]["health"])
        self.assertEqual(col_prog.kind_adjectives["creature"]["awake"], col_prog.kind_adjectives["knight"]["awake"])
        self.assertEqual(col_prog.kind_adjectives["creature"]["awake"], col_prog.kind_adjectives["dragon"]["awake"])

    def test_refuses_unsupported_features_by_name(self):
        cases = [
            (
                "text property",
                'A person has a title (text).\nThere is a person called Ann whose title is "Dr".\n',
                "text",
            ),
            (
                "approximate number property",
                "A reading has a value (approximate number).\nThere is a reading called R whose value is 1.5.\n",
                "approximate",
            ),
            (
                "list property",
                "A bag has a pocket (list of numbers).\nThere is a bag called B.\n",
                "list",
            ),
            (
                "Whenever reaction",
                (
                    "A lamp has a level (number).\n"
                    "A lamp can be bright.\n"
                    "Whenever a lamp becomes bright:\n"
                    "    Add 1 to the lamp's level.\n"
                    "There is a lamp called L whose level is 0.\n"
                ),
                "Whenever",
            ),
            (
                "Keep rule",
                (
                    "A pair has a left (number) and a right (number).\n"
                    "Keep each pair's right as its left.\n"
                    "There is a pair called P whose left is 1 and whose right is 1.\n"
                ),
                "Keep",
            ),
            (
                "uniqueness rule",
                (
                    "A badge has a code (number).\n"
                    "No two badges may have the same code.\n"
                    "There is a badge called B1 whose code is 1.\n"
                ),
                "uniqueness",
            ),
            (
                "computed adjective",
                (
                    "A knight has a purse (money).\n"
                    "A knight is rich when its purse is at least $100.\n"
                    "There is a knight called Gawain whose purse is $200.\n"
                    "Say the number of rich knights.\n"
                ),
                "adjective",
            ),
            (
                "whole-number check",
                (
                    "A box has a count (number).\n"
                    "There is a box called B whose count is 4.\n"
                    "If B's count is a whole number:\n"
                    '    Say "whole".\n'
                ),
                "whole-number",
            ),
            (
                "where list filter without group detail",
                (
                    "A fighter has a score (number).\n"
                    "A fighter can be active.\n"
                    "There is a fighter called F1 whose score is 10.\n"
                    "For each f in all fighters where it is active:\n"
                    "    Say f's score.\n"
                ),
                "no symbolic group detail",
            ),
            (
                "Seed randomness bare SNoop",
                (
                    "Use the random library.\n"
                    "A box has a count (number).\n"
                    'Seed randomness from "abc".\n'
                ),
                "does not support",
            ),
            (
                "For example SNoop",
                (
                    "A box has a count (number).\n"
                    "There is a box called B whose count is 4.\n"
                    "For example, B's count is 4.\n"
                ),
                "example",
            ),
            (
                "Remove everything inside",
                (
                    "A box has a count (number) and a parent (box, if any).\n"
                    "There is a box called Root whose count is 1 and whose parent is nothing.\n"
                    "Remove Root and everything inside it.\n"
                ),
                "everything inside",
            ),
            (
                "universal quantifier without group detail",
                (
                    "A box has a count (number).\n"
                    "There is a box called B whose count is 4.\n"
                    "If every box's count is at least 0:\n"
                    '    Say "ok".\n'
                ),
                "quantifier",
            ),
        ]
        for label, src, expected_substr in cases:
            with self.subTest(label=label):
                program = compile_source(src)
                with self.assertRaises(UnsupportedSemanticsError) as ctx:
                    cols.lower_column_program(program)
                self.assertIn(expected_substr.lower(), str(ctx.exception).lower())

        record_prog = compile_source(
            "A point is a record with an x (number) and a y (number).\n"
            "Let p be a point whose x is 1 and whose y is 2.\n"
            "Say p's x.\n"
        )
        self.assertIsNone(cols.column_program(record_prog))

        no_query_prog = compile_source(
            "A knight has a purse (money).\n"
            "There is a knight called Arthur whose purse is $10.\n"
            "Say Arthur's purse.\n"
        )
        self.assertIsNone(cols.column_program(no_query_prog))
        self.assertFalse(cols.is_column_program(no_query_prog))

    def test_exact_problem_formatting_and_loop_unwinding(self):
        cases = [
            (
                "rule_broken_subtract",
                (
                    "A creature has an age (number).\n"
                    "A creature's age is never less than 0.\n"
                    "There is a creature called Ember whose age is 5.\n"
                    "Say the number of all creatures.\n"
                    "Subtract 10 from Ember's age.\n"
                ),
            ),
            (
                "rule_stated_already_broken",
                (
                    "A dragon has an age (number).\n"
                    "There is a dragon called Norbert whose age is 1.\n"
                    "Say the number of all dragons.\n"
                    "A dragon's age is always at least 100.\n"
                ),
            ),
            (
                "rule_broken_inside_verb_trace",
                (
                    "A knight has a purse (money).\n"
                    "A knight's purse is never less than $0.\n"
                    "To charge a knight (knight) by a fee (money):\n"
                    "    Subtract the fee from the knight's purse.\n"
                    "There is a knight called Gawain whose purse is $5.\n"
                    "Say the total purse of all knights.\n"
                    "Charge Gawain by $10.\n"
                ),
            ),
            (
                "rule_broken_fused_bulk_update",
                (
                    "A knight has a purse (money).\n"
                    "A knight can be bold.\n"
                    "A knight's purse is never less than $0.\n"
                    "There is a knight called Gawain whose purse is $5.\n"
                    "Now Gawain is bold.\n"
                    "For each bold knight:\n"
                    "    Subtract $10 from the knight's purse.\n"
                ),
            ),
            (
                "rule_broken_on_create",
                (
                    "A box has a count (number).\n"
                    "A box's count is never less than 0.\n"
                    "Say the number of all boxes.\n"
                    "There is a box called Bad whose count is -3.\n"
                ),
            ),
            (
                "divide_by_zero_hint",
                (
                    "A box has a count (number).\n"
                    "There is a box called B whose count is 10.\n"
                    "Say the number of all boxes.\n"
                    "Let z be 0.\n"
                    "Say B's count divided by z.\n"
                ),
            ),
            (
                "stale_handle_after_slot_reuse",
                (
                    "A token has a value (number).\n"
                    "There is a token called First whose value is 1.\n"
                    "There is a token called Second whose value is 2.\n"
                    "Remove Second.\n"
                    "Let Fresh be a new token whose value is 9.\n"
                    "Say the number of all tokens.\n"
                    "Say Second's value.\n"
                ),
            ),
            (
                "refused_removal_live_pointer",
                (
                    "A knight has a rank (number) and a mentor (knight, if any).\n"
                    "A squire has a lord (knight).\n"
                    "There is a knight called Arthur whose rank is 1 and whose mentor is nothing.\n"
                    "There is a squire called Robin whose lord is Arthur.\n"
                    "Say the number of all knights.\n"
                    "Remove Arthur.\n"
                ),
            ),
            (
                "stop_inside_try_runs_either_way",
                (
                    "A knight has a rank (number).\n"
                    "There is a knight called First whose rank is 1.\n"
                    "There is a knight called Second whose rank is 2.\n"
                    "For each knight:\n"
                    "    Try:\n"
                    "        Stop at this knight.\n"
                    "    If that fails:\n"
                    '        Say "failed".\n'
                    "    Either way:\n"
                    '        Say "cleaned".\n'
                    'Say "done".\n'
                ),
            ),
            (
                "stop_outer_loop_from_nested_repeat",
                (
                    "A knight has a rank (number).\n"
                    "There is a knight called First whose rank is 1.\n"
                    "There is a knight called Second whose rank is 2.\n"
                    "For each knight:\n"
                    "    Repeat 2 times:\n"
                    "        Say the knight's rank.\n"
                    "        Stop at this knight.\n"
                    'Say "done".\n'
                ),
            ),
        ]
        for label, source in cases:
            with self.subTest(case=label):
                with tempfile.TemporaryDirectory() as tmp:
                    tmp_path = Path(tmp)
                    src_file = tmp_path / "program.english"
                    src_file.write_text(source, encoding="utf-8")
                    prog = compile_source(source, name=str(src_file))
                    col_prog = cols.column_program(prog, source_name=str(src_file))
                    self.assertIsNotNone(col_prog, f"{label} was unexpectedly refused")
                    c_file = tmp_path / "prog.c"
                    c_file.write_text(col_prog.c11_source, encoding="utf-8")
                    out_bin = tmp_path / "prog"
                    rt_dir = REPO_ROOT / "runtime"
                    res = subprocess.run(
                        [
                            "clang",
                            "-std=c11",
                            "-Wall",
                            "-Wextra",
                            "-Werror",
                            "-Wno-unused-function",
                            "-pedantic",
                            "-O1",
                            f"-I{rt_dir}",
                            str(c_file),
                            str(rt_dir / "libesrt.c"),
                            str(rt_dir / "es_rat.c"),
                            str(rt_dir / "es_money.c"),
                            "-o",
                            str(out_bin),
                        ],
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(res.returncode, 0, res.stderr)
                    py_proc = subprocess.run(
                        [sys.executable, "-m", "englishscript", str(src_file)],
                        capture_output=True,
                        text=True,
                        timeout=30,
                    )
                    c_proc = subprocess.run(
                        [str(out_bin)],
                        capture_output=True,
                        text=True,
                        timeout=30,
                    )
                    self.assertEqual(c_proc.returncode, py_proc.returncode, f"{label} rc mismatch")
                    self.assertEqual(c_proc.stdout, py_proc.stdout, f"{label} stdout mismatch")
                    self.assertEqual(c_proc.stderr, py_proc.stderr, f"{label} stderr mismatch")

    def test_detail_of_loops_links_positions_exists_and_end_status(self):
        source = """
A knight has a purse (money), a score (number), and a mentor (knight, if any).
A knight can be active.
There is a knight called Arthur whose purse is $50, whose score is 10, and whose mentor is nothing.
Now Arthur is active.
There is a knight called Gawain whose purse is $20, whose score is 8, and whose mentor is Arthur.
Now Gawain is active.
There is a knight called Robin whose purse is $5, whose score is 3, and whose mentor is Arthur.

Say a blank line.
For each knight of Arthur:
    Say the knight's purse.

If there is an active knight whose purse is at least $15 and whose score is at least 8:
    Say "match two whose".
If there is an active knight whose purse is at least $15 and whose score is at least 99:
    Say "should not match".
If there is no knight whose purse is more than $100:
    Say "none over 100".

For each k at pos in all knights:
    Say pos.
    If k's score is 10:
        Remove Gawain.

Try:
    End the program with status 3.
If that fails:
    Say "must not catch end".
Say "must not reach".
"""
        self.assert_matches_interpreter(source, optimize="O2")
        self.assert_matches_interpreter(
            source,
            optimize="O1",
            extra_flags=("-fsanitize=undefined,address", "-fno-omit-frame-pointer"),
        )

    def test_differential_suite_o0_o2_and_sanitizers(self):
        rng = random.Random(2026122)
        programs: list[str] = []
        for idx in range(25):
            kind = idx % 5
            if kind == 0:
                a_bal = rng.choice(["$92233720368547758.07", "$12.50", "$0", "$500"])
                b_bal = rng.choice(["$10", "$0.01", "$250"])
                sub = rng.choice(["$5", "$1000"])
                programs.append(
                    "An account has a balance (money) and a score (number).\n"
                    "An account can be active.\n"
                    "An account's balance is never less than $0.\n"
                    f"There is an account called A1 whose balance is {a_bal} and whose score is {rng.randint(-50, 50)}.\n"
                    "Now A1 is active.\n"
                    f"There is an account called B1 whose balance is {b_bal} and whose score is {rng.randint(-50, 50)}.\n"
                    "Say the total balance of all accounts.\n"
                    "Try:\n"
                    "    For each active account:\n"
                    f"        Subtract {sub} from the account's balance.\n"
                    '    Say "ok".\n'
                    "If that fails:\n"
                    '    Say "stopped".\n'
                    "Say the total balance of all accounts.\n"
                )
            elif kind == 1:
                d = rng.choice([3, 7, 9])
                programs.append(
                    "An item has a price (money) and a rate (percent).\n"
                    "An item can be marked.\n"
                    f"There is an item called I1 whose price is ${rng.randint(1, 90)} and whose rate is 25%.\n"
                    "Now I1 is marked.\n"
                    f"Let part be $10 divided by {d}.\n"
                    "Add part to I1's price.\n"
                    "Let extra be I1's rate of I1's price.\n"
                    "Add extra to I1's price.\n"
                    "Say I1's price.\n"
                    "Say the total price of marked items.\n"
                )
            elif kind == 2:
                fail_outer = (idx % 2 == 0)
                programs.append(
                    "A node has a val (number) and a link (node, if any).\n"
                    "A node can be kept.\n"
                    "A node's val is never less than 0.\n"
                    "There is a node called N1 whose val is 10 and whose link is nothing.\n"
                    "Now N1 is kept.\n"
                    "There is a node called N2 whose val is 20 and whose link is N1.\n"
                    "Try:\n"
                    "    Remove N2.\n"
                    "    Let N3 be a new node whose val is 30 and whose link is N1.\n"
                    "    Now N3 is kept.\n"
                    + ("    Set N1's val to -5.\n" if fail_outer else "    Add 5 to N1's val.\n")
                    + '    Say "done".\n'
                    "If that fails:\n"
                    '    Say "rolled".\n'
                    "Say the number of all nodes.\n"
                    "Say the total val of kept nodes.\n"
                )
            elif kind == 3:
                n = rng.choice([0, 64, 65])
                programs.append(
                    "A row has an amt (money) and a seq (number).\n"
                    "A row can be open.\n"
                    "Let k be 0.\n"
                    f"Repeat {n} times:\n"
                    "    Let r be a new row whose amt is $1.50 and whose seq is k.\n"
                    "    If k is less than 5:\n"
                    "        Now r is open.\n"
                    "    Add 1 to k.\n"
                    "Say the number of open rows.\n"
                    "Say the total amt of open rows.\n"
                    "Say the total amt of all rows.\n"
                )
            else:
                programs.append(
                    "A creature has a health (number).\n"
                    "A knight is a kind of creature.\n"
                    "A knight has a shield (number).\n"
                    "A creature's health is never less than 1.\n"
                    "There is a creature called C1 whose health is 3.\n"
                    "There is a knight called K1 whose health is 5 and whose shield is 2.\n"
                    "For each creature:\n"
                    "    Subtract 4 from the creature's health.\n"
                    "Say K1's health.\n"
                )

        for idx, src in enumerate(programs):
            with self.subTest(case=idx):
                self.assert_matches_interpreter(src, optimize="O0", name=f"diff_{idx}")
                self.assert_matches_interpreter(src, optimize="O2", name=f"diff_{idx}")
                self.assert_matches_interpreter(
                    src,
                    optimize="O1",
                    extra_flags=("-fsanitize=undefined,address", "-fno-omit-frame-pointer"),
                    name=f"diff_{idx}",
                )

    def test_cli_native_world_program(self):
        source = """
A knight has a purse (money) and a courage (number).
A knight can be bold.
A knight's purse is never less than $0.
There is a knight called Gawain whose purse is $10.50 and whose courage is 8.
Now Gawain is bold.
There is a knight called Robin whose purse is $20 and whose courage is 4.
For each bold knight:
    Add $5 to the knight's purse.
Say the total purse of all knights.
Say the number of bold knights whose purse is at least $15.
"""
        py_rc, py_out, _ = _run_interpreter(source)
        self.assertEqual(py_rc, 0)
        with tempfile.TemporaryDirectory() as tmp:
            src_path = Path(tmp) / "world.english"
            out_bin = Path(tmp) / "world"
            src_path.write_text(source, encoding="utf-8")
            build_proc = subprocess.run(
                [sys.executable, "-m", "englishscript", "native", str(src_path), "-o", str(out_bin), "--optimize", "O2"],
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(build_proc.returncode, 0, build_proc.stderr)
            run_proc = subprocess.run([str(out_bin)], capture_output=True, text=True, timeout=30)
            self.assertEqual(run_proc.returncode, 0, run_proc.stderr)
            self.assertEqual(run_proc.stdout, py_out)


if __name__ == "__main__":
    unittest.main()
