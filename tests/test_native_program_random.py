"""Seeded differential tests, sanitizer checks, memory bounds and bug regressions for the C program translation."""
from __future__ import annotations

import io
import os
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.lexer import EnglishError
from englishscript.native._c_runtime import PROGRAM_RUNTIME, build_source
from englishscript.native.c_program import build_c_program, emit_c_program
from englishscript.native.ir import UnsupportedSemanticsError

TEXT_SAMPLES = (
    "",
    "hello",
    "  spaced  out  ",
    "café",
    "e\u0301",
    "naïve résumé",
    "🚀",
    "👨‍👩‍👧‍👦",
    "a\u00a0b\u2003c\u3000d",
    "\t one   two   three ",
    "αβγ 日本語",
    "  café e\u0301 🚀  ",
)

SMALL_NUMS = (-100, -17, -7, -3, -2, -1, 0, 1, 2, 3, 5, 7, 10, 42, 100)

FRAC_EXPRS = (
    "0",
    "1",
    "-1",
    "1 / 2",
    "-1 / 2",
    "3 / 2",
    "-3 / 2",
    "5 / 2",
    "-5 / 2",
    "1 / 3",
    "-1 / 3",
    "2 / 3",
    "-7 / 4",
    "1 / 10000",
    "-1 / 10000",
    "1 / 20000",
    "-1 / 20000",
    "1234567 / 89",
    "-99999999 / 7",
)

HUGE_EXPRS = (
    "1000000000000 * 1000000000000",
    "-1000000000000 * 1000000000000",
    "4611686018427387904 * 2",
    "-4611686018427387904 * 2",
    "(-4611686018427387904 * 2) - 1",
    "(4611686018427387904 * 2) + 1",
    "1 / (1000000000 * 1000000000)",
    "-1 / (1000000000 * 1000000000)",
    "(1000000000000 * 1000000000000) / 3",
    "-(1000000000000 * 1000000000000) / 3",
    "(1000000000000 * 1000000000000 + 1) / (1000000000 * 5 + 3)",
)


def _quoted(text: str) -> str:
    return '"' + text.replace("\\", "").replace('"', "") + '"'


def _gen_numbers(rng: random.Random) -> str:
    pool = list(FRAC_EXPRS) + list(HUGE_EXPRS)
    a, b, c = rng.choice(pool), rng.choice(pool), rng.choice(pool)
    step = rng.choice(("1", "2", "0.5", "0.25", "1 / 3", "10", "1000000000000 * 1000000000000", "0", "-1"))
    lines = [
        f"Let x1 be {a}.",
        f"Let x2 be {b}.",
        f"Let x3 be {c}.",
        'Say "{x1} | {x2} | {x3}".',
        'Say "{x1 + x2} | {x1 - x2} | {x1 * x2}".',
        'Say "{-x1} | {the absolute value of x1} | {the absolute value of x2}".',
        'Say "{x1 rounded} | {x1 rounded up} | {x1 rounded down}".',
        "Try:",
        f'    Say "{{x1 rounded to the nearest {step}}}".',
        "If that fails:",
        '    Say "round-err: {the problem}".',
    ]
    for target in ("x2", "0", "3", "-3", "1 / 3", "-1 / 3"):
        lines += [
            "Try:",
            f'    Say "{{x1 / ({target})}}".',
            "If that fails:",
            '    Say "div-err: {the problem}".',
            "Try:",
            f'    Say "{{the remainder of x1 divided by ({target})}}".',
            "If that fails:",
            '    Say "rem-err: {the problem}".',
        ]
    lines += [
        "Try:",
        "    If x1 is divisible by x2:",
        '        Say "divisible".',
        "    Otherwise:",
        '        Say "not-divisible".',
        "If that fails:",
        '    Say "divis-err: {the problem}".',
        'Say "{whether x1 is a whole number} | {whether x1 is x2} | {whether x3 is between x1 and x2}".',
        'Say "{whether x1 is (x1 + x2 - x2)}".',
    ]
    return "\n".join(lines) + "\n"


def _gen_money_percent(rng: random.Random) -> str:
    m_vals = (
        "$0", "$1", "-$1", "$0.005", "-$0.005", "$0.004", "-$0.004",
        "$0.015", "-$0.015", "$1234567.89", "-$9999999.995",
        "$1 / 3", "-$1 / 3", "$1000000000000 * 1000000000000",
    )
    p_vals = (
        "0%", "1%", "-1%", "50%", "100%", "-12.5%", "33.33335%", "-33.33335%",
        "100% / 3", "-100% / 3", "100% / 300000",
    )
    a, b = rng.choice(m_vals), rng.choice(m_vals)
    p, r = rng.choice(p_vals), rng.choice(p_vals)
    return "\n".join([
        f"Let m1 be {a}.",
        f"Let m2 be {b}.",
        f"Let p1 be {p}.",
        f"Let p2 be {r}.",
        'Say "{m1} | {m2} | {m1 + m2} | {m1 - m2} | {-m1}".',
        'Say "{p1} | {p2} | {p1 + p2} | {p1 - p2} | {-p1}".',
        'Say "{p1 of m1} | {p2 of m2}".',
        'Say "{m1 rounded to the nearest $0.05} | {m1 rounded up to the nearest $1} | {m1 rounded down to the nearest $1}".',
        "Try:",
        '    Say "{m1 / m2}".',
        "If that fails:",
        '    Say "mdiv: {the problem}".',
        "Let ms be a list of m1 and m2.",
        'Say ms joined with ", ".',
        "Let ps be a list of p1 and p2.",
        'Say ps joined with " / ".',
    ]) + "\n"


def _gen_text(rng: random.Random) -> str:
    s1, s2 = rng.choice(TEXT_SAMPLES), rng.choice(TEXT_SAMPLES)
    pat = rng.choice(("e", "é", "\u0301", "🚀", " ", "", "a", "two", "👨‍👩‍👧‍👦"))
    n1 = rng.choice((-2, -1, 0, 1, 2, 3, 5, 10, 50))
    n2 = rng.choice((-1, 0, 1, 2, 4, 8, 50))
    lines = [
        f"Let t1 be {_quoted(s1)}.",
        f"Let t2 be {_quoted(s2)}.",
        f"Let pat be {_quoted(pat)}.",
        'Say "{the length of t1} | {the number of letters in t1} | {the number of words in t1}".',
        'Say "[{t1 trimmed}] | [{t2 trimmed}]".',
        'Say "{whether t1 contains pat} | {whether t1 starts with pat} | {whether t1 ends with pat} | {whether t1 is t2}".',
    ]
    for expr in (
        f"the first {n1} letters of t1",
        f"the last {n1} letters of t1",
        f"letters ({n1}) to {n2} of t1",
        "the first (1 / 2) letters of t1",
        "the first (1000000000000 * 1000000000000) letters of t1",
    ):
        lines += [
            "Try:",
            f'    Say "[{{{expr}}}]".',
            "If that fails:",
            '    Say "terr: {the problem}".',
        ]
    lines += [
        "Let ws be a list of t1, t2 and pat.",
        'Say ws joined with " | ".',
    ]
    return "\n".join(lines) + "\n"


def _gen_collections(rng: random.Random) -> str:
    use_math = rng.random() < 0.5
    lines = ["EnglishScript 1.41."] if use_math else []
    nums = [rng.choice(SMALL_NUMS) for _ in range(rng.randint(0, 5))]
    if not nums:
        lines.append("Let xs be an empty list of numbers.")
    elif len(nums) == 1:
        lines.append(f"Let xs be a list of {nums[0]}.")
    else:
        lines.append("Let xs be a list of " + ", ".join(map(str, nums[:-1])) + f" and {nums[-1]}.")
    idx = rng.choice((-1, 0, 1, 2, 5, "1 / 2", "1000000000000 * 1000000000000"))
    lines += [
        'Say "{the number of items in xs} | {the total of xs} | {the first of xs or else -999} | {the last of xs or else -999}".',
        'Say "{the smallest of xs or else -999} | {the largest of xs or else -999} | {the average of xs or else -999}".',
        f"Add {rng.choice(SMALL_NUMS)} to xs.",
        f"Remove {rng.choice(nums or SMALL_NUMS)} from xs.",
        f"Let idx be {idx}.",
        "Try:",
        "    Set item idx of xs to 77.",
        "If that fails:",
        '    Say "seterr: {the problem}".',
        "Try:",
        "    Remove item idx from xs.",
        "If that fails:",
        '    Say "remerr: {the problem}".',
        "Try:",
        "    Remove the first item from xs.",
        "If that fails:",
        '    Say "firsterr: {the problem}".',
        "Try:",
        "    Remove the last item from xs.",
        "If that fails:",
        '    Say "lasterr: {the problem}".',
        'Say xs joined with ",".',
    ]
    if use_math:
        midx = rng.choice((-1, 0, 1, 10, "1 / 2", "(1000000000000 * 1000000000000) / 3"))
        lines += [
            f"Let midx be {midx}.",
            "Try:",
            "    Say xs[midx].",
            "If that fails:",
            '    Say "aterr: {the problem}".',
            "If ∀ i ∈ [1, |xs|], xs[i] ≥ -100:",
            '    Say "all-ge".',
        ]
    lines += [
        "Let doubled be the list of n * 2 for each n in xs where n is at least 0.",
        "Let uniq be the set of n * 2 for each n in xs.",
        "Let prod be the product of n + 1 for each n in xs where n is more than -1.",
        'Say "{the number of items in doubled} | {the number of items in uniq} | {prod}".',
        "Let s1 be a set of 3, 1, 2 and 1.",
        "Let s2 be a set of 2, 3 and 1.",
        'Say "{whether s1 is s2} | {whether 2 is in s1} | {whether 9 is in s1}".',
        "For each v at spos in s1:",
        '    Say "s{spos}:{v}".',
        "Let m1 be an empty map from text to number.",
        'Set the entry for "b" in m1 to 2.',
        'Set the entry for "a" in m1 to 1.',
        'Set the entry for "b" in m1 to 20.',
        "Let m2 be an empty map from text to number.",
        'Set the entry for "a" in m2 to 1.',
        'Set the entry for "b" in m2 to 20.',
        'Let vb be the entry for "b" in m1 or else -1.',
        'Say "{whether m1 is m2} | {the number of entries in m1} | {vb}".',
        'Remove the entry for "a" from m1.',
        'Say "{whether m1 is m2}".',
        "Let nested be an empty list of lists of numbers.",
        "Add xs to nested.",
        "Let mm be an empty map from text to list of numbers.",
        'Set the entry for "k" in mm to xs.',
        'Let got be the entry for "k" in mm.',
        "If got is not nothing:",
        '    Say "{the number of items in got} | {the number of items in nested}".',
    ]
    return "\n".join(lines) + "\n"


def _gen_records(rng: random.Random) -> str:
    x1, y1 = rng.choice(SMALL_NUMS), rng.choice(SMALL_NUMS)
    x2, y2 = rng.choice(SMALL_NUMS), rng.choice(SMALL_NUMS)
    txt = rng.choice(("alpha", "café", "🚀", ""))
    return "\n".join([
        "A point is a record with:",
        "    a px (number).",
        "    a py (number).",
        "    a tag (text).",
        "    a bonus (number, if any).",
        "The mag of a point is the absolute value of its px + the absolute value of its py.",
        "A point is big when its mag is more than 5.",
        f"Let p1 be a point whose px is {x1} and whose py is {y1} and whose tag is {_quoted(txt)} and whose bonus is nothing.",
        f"Let p2 be a copy of p1 whose px is {x2} and whose bonus is {y2}.",
        f"Let p3 be a point whose px is {x1} and whose py is {y1} and whose tag is {_quoted(txt)} and whose bonus is nothing.",
        'Say "{p1}".',
        'Say "{p2}".',
        'Say "{whether p1 is p3} | {whether p1 is p2} | {p1\'s mag} | {p2\'s mag} | {whether p1 is big}".',
        "Let pts be a set of p1, p2 and p3.",
        "Let pm be an empty map from point to text.",
        'Set the entry for p1 in pm to "first".',
        'Set the entry for p2 in pm to "second".',
        'Let foundp be the entry for p3 in pm or else "none".',
        'Say "{the number of items in pts} | {foundp} | {the number of entries in pm}".',
        "A box is a record with a center (point) and a note (text).",
        'Let b1 be a box whose center is p1 and whose note is "hi".',
        'Let b2 be a copy of b1 whose center is p2.',
        'Say "{whether b1 is b2} | {b1\'s center\'s mag} | {b2\'s center\'s px}".',
    ]) + "\n"


def _gen_things_rules_removal(rng: random.Random) -> str:
    limit = rng.choice((0, 1, 5))
    w0, w1 = rng.randint(limit, limit + 10), rng.randint(limit, limit + 10)
    lines = [
        "An itemkind has a worth (number) and a note (text, if any).",
        "A gem is a kind of itemkind.",
        "A gem also has a weight (number).",
        "A gem starts with a weight of 1.",
        "A gem can be shiny.",
        "A gem is pricey when its worth is more than 5.",
        "The score of a gem is its worth * its weight.",
        "A chest has a main (gem, if any), a guard (gem, if any) and some stash (list of gems).",
        "A vault has a keygem (gem).",
        "A locker has a keygem (gem).",
        f"An itemkind's worth is never less than {limit}.",
        f"There is a shiny gem called Gem0 whose worth is {w0} and whose weight is 2.",
        f"There is a gem called Gem1 whose worth is {w1} and whose weight is 3.",
        "There is a chest called Box1 whose main is Gem0 and whose guard is Gem1 and whose stash is a list of Gem0 and Gem1.",
    ]
    if rng.random() < 0.5:
        lines += [
            "There is a locker called Lock1 whose keygem is Gem0.",
            "There is a vault called Vault1 whose keygem is Gem0.",
        ]
    else:
        lines += [
            "There is a vault called Vault1 whose keygem is Gem0.",
            "There is a locker called Lock1 whose keygem is Gem0.",
        ]
    lines += [
        'Say "count={the number of gems} | total={the total worth of gems}".',
        "For each g at pos in shiny gems:",
        '    Say "shiny {pos}: {g} score={g\'s score}".',
        "For each g in gems:",
        "    If g is pricey:",
        "        Now g is not shiny.",
        "    Otherwise:",
        "        Now g is shiny.",
        "Try:",
        f"    Set Gem0's worth to {limit - 1}.",
        "If that fails:",
        '    Say "rule-err: {the problem}".',
        "Try:",
        f"    There is a new gem whose worth is {limit - 1}.",
        "If that fails:",
        '    Say "create-err: {the problem}".',
        "Try:",
        "    Remove Gem0.",
        "If that fails:",
        '    Say "rem-blocked: {the problem}".',
        "Try:",
        "    Remove Gem1.",
        "    If Box1 has no guard:",
        '        Say "guard-cleared".',
        '    Say "stash-len={the number of items in Box1\'s stash}".',
    ]
    if rng.random() < 0.5:
        lines.append('    Fail because "rollback-rem".')
    lines += [
        "If that fails:",
        '    Say "after-rem-try: {the problem}".',
        "Try:",
        '    Say "worth1={Gem1\'s worth}".',
        "If that fails:",
        '    Say "removed-err: {the problem}".',
        "Let fresh be a new gem whose worth is 10.",
        'Say "fresh={fresh}".',
    ]
    return "\n".join(lines) + "\n"


def _gen_loops_verbs_recursion(rng: random.Random) -> str:
    n = rng.randint(1, 7)
    stop_at = rng.randint(2, 6)
    skip_at = rng.randint(1, 5)
    mode = rng.choice(("normal", "depth_verb", "depth_workout"))
    lines = [
        "Let acc be 0.",
        "To work out the fact (number) of a k (number):",
        "    If k is at most 1:",
        "        The answer is 1.",
        "    The answer is k * (the fact of k - 1).",
        "",
        "To bump by a step (number), giving (number):",
        "    If step is less than 0:",
        "        The answer is 0.",
        "    Add step to acc.",
        "    The answer is acc + step.",
        "",
        "To countdown from a k (number):",
        "    If k is at most 0:",
        "        Stop.",
        "    Add k to acc.",
        "    Countdown from k - 1.",
        "",
        f'Say "fact={{the fact of {n}}}".',
        "Bump by 3 and let r (number) be the result.",
        "Bump by 2 and set r to the result.",
        "Bump by 1 and ignore the result.",
        'Say "r={r} acc={acc}".',
        f"Countdown from {rng.randint(1, 5)}.",
        "Let idx be 0.",
        "While idx is less than 10:",
        "    Add 1 to idx.",
        f"    If idx is {skip_at}:",
        "        Skip this round.",
        f"    If idx is {stop_at}:",
        "        Stop repeating.",
        "    Add idx to acc.",
        'Say "while={idx} acc={acc}".',
        "Let nums be a list of 1, 2, 3, 4 and 5.",
        "For each v at p in nums:",
        f"    If p is {skip_at}:",
        "        Skip this v.",
        f"    If p is {stop_at}:",
        "        Stop repeating.",
        '    Say "for:{p}={v}".',
    ]
    if mode == "depth_verb":
        lines += ["To spin a k (number):", "    Spin k + 1.", "Spin 1."]
    elif mode == "depth_workout":
        lines += [
            "To work out the endless (number) of a k (number):",
            "    The answer is the endless of k + 1.",
            'Say "{the endless of 1}".',
        ]
    return "\n".join(lines) + "\n"


def _gen_try_errors_traces(rng: random.Random) -> str:
    variant = rng.choice((
        "nested_rollback",
        "own_problem_kinds",
        "fail_again_trace",
        "either_way_loop_ctrl",
        "end_inside_try",
        "catchless_either",
        "nested_verb_trace",
    ))
    lines = [
        "A frost error is a kind of problem.",
        "A spark error is a kind of problem.",
        "Let gval be 10.",
    ]
    if variant == "nested_rollback":
        lines += [
            "A counter has a count (number).",
            "A counter can be active.",
            "There is a counter called C1 whose count is 1.",
            "Try:",
            "    Set gval to 20.",
            "    Set C1's count to 2.",
            "    Now C1 is active.",
            "    Try:",
            "        Set gval to 30.",
            "        There is a new counter whose count is 99.",
            '        Fail because of a frost error, saying "chilly".',
            "    If that fails because of a frost error:",
            '        Say "inner: {the problem} g={gval} n={the number of counters}".',
            "        Set gval to 40.",
            '        Fail because of a spark error, saying "zap".',
            "    Either way:",
            '        Say "inner-either g={gval}".',
            "If that fails because of a spark error:",
            '    Say "outer: {the problem} g={gval} c={C1\'s count} act={whether C1 is active} n={the number of counters}".',
            "Either way:",
            '    Say "outer-either g={gval}".',
        ]
    elif variant == "own_problem_kinds":
        lines += [
            "To trigger:",
            '    Fail because of a frost error, saying "ice".',
            "Try:",
            "    Trigger.",
            "If that fails:",
            '    Say "{the problem} | {whether the problem is a frost error} | {whether the problem is a failure}".',
        ]
    elif variant == "fail_again_trace":
        lines += [
            "To leaf:",
            '    Fail because of a frost error, saying "leaf-fail".',
            "To mid:",
            "    Try:",
            "        Leaf.",
            "    If that fails because of a frost error:",
            '        Say "mid-saw: {the problem}".',
            "        Fail again.",
            "To top:",
            "    Mid.",
            "Top.",
        ]
    elif variant == "either_way_loop_ctrl":
        lines += [
            "Let stepnum be 0.",
            "Repeat 6 times:",
            "    Add 1 to stepnum.",
            "    Try:",
            "        Add 10 to gval.",
            "        If stepnum is 2:",
            "            Skip this round.",
            "        If stepnum is 3:",
            '            Fail because "three".',
            "        If stepnum is 5:",
            "            Stop repeating.",
            "    If that fails:",
            '        Say "fail {stepnum}: {the problem} g={gval}".',
            "    Either way:",
            '        Say "either {stepnum} g={gval}".',
            'Say "final g={gval}".',
        ]
    elif variant == "end_inside_try":
        status = rng.choice((None, 0, 7))
        end_line = "End the program." if status is None else f"End the program with status {status}."
        lines += [
            "Try:",
            '    Say "before-end".',
            f"    {end_line}",
            "If that fails:",
            '    Say "caught".',
            "Either way:",
            '    Say "either".',
        ]
    elif variant == "catchless_either":
        lines += [
            "Try:",
            "    Try:",
            "        Set gval to 55.",
            '        Fail because "boom".',
            "    Either way:",
            '        Say "inner-either g={gval}".',
            "If that fails:",
            '    Say "outer-caught: {the problem} g={gval}".',
        ]
    else:
        depth = rng.randint(2, 6)
        for i in range(depth):
            lines.append(f"To step{i}:")
            if i == depth - 1:
                lines.append('    Fail because "deep-boom".')
            else:
                lines.append(f"    Step{i + 1}.")
        lines.append("Step0.")
    return "\n".join(lines) + "\n"


def _gen_random_ast(rng: random.Random) -> str:
    uid = [0]

    def fresh(prefix: str) -> str:
        uid[0] += 1
        return f"{prefix}{uid[0]}"

    def num_atom(reads: list[str]) -> str:
        return rng.choice([
            "0", "1", "-1", "2", "-3", "5",
            "(1 / 2)", "(-3 / 2)", "(1 / 3)",
            "(1000000000000 * 1000000000000)",
            "(-4611686018427387904 * 2)",
            "((1000000000000 * 1000000000000) / 3)",
        ] + reads * 2)

    def num_expr(reads: list[str], depth: int = 0) -> str:
        if depth >= 2 or rng.random() < 0.5:
            return num_atom(reads)
        kind = rng.choice(("bin", "neg", "abs", "round", "rem"))
        if kind == "bin":
            return f"({num_expr(reads, depth + 1)} {rng.choice(('+', '-', '*', '/'))} {num_expr(reads, depth + 1)})"
        if kind == "neg":
            return f"(-({num_expr(reads, depth + 1)}))"
        if kind == "abs":
            return f"(the absolute value of ({num_expr(reads, depth + 1)}))"
        if kind == "round":
            mode = rng.choice(("rounded", "rounded up", "rounded down", "rounded to the nearest 0.5"))
            return f"({num_expr(reads, depth + 1)} {mode})"
        return f"(the remainder of ({num_expr(reads, depth + 1)}) divided by ({num_expr(reads, depth + 1)}))"

    def cond_expr(reads: list[str], depth: int = 0) -> str:
        if depth >= 1 or rng.random() < 0.6:
            op = rng.choice(("is", "is not", "is less than", "is more than", "is at least", "is at most"))
            return f"({num_expr(reads, depth + 1)} {op} {num_expr(reads, depth + 1)})"
        return f"({cond_expr(reads, depth + 1)} {rng.choice(('and', 'or'))} {cond_expr(reads, depth + 1)})"

    lines = [
        "A quirk error is a kind of problem.",
        "A pair is a record with a rx (number) and a rtag (text).",
        "A node has a val (number) and a link (node, if any).",
        "A node can be lit.",
        "A node's val is never less than 0.",
        "There is a node called NodeA whose val is 5.",
        "Let g1 be 2.",
        "Let g2 be -3.",
        "Let gnums be a list of 1, 2 and 3.",
        "Let gset be a set of 1 and 2.",
        "Let gmap be an empty map from text to number.",
        'Let grec be a pair whose rx is 1 and whose rtag is "init".',
    ]

    def emit_block(indent: int, reads: list[str], muts: list[str], loop_stack: list[tuple[str, str]], depth: int):
        pad = "    " * indent
        for _ in range(rng.randint(1, 2)):
            choices = ["set_num", "say", "list_op", "set_op", "map_op", "rec_op", "thing_op"]
            if depth < 2:
                choices += ["if", "repeat", "while", "try"]
            if len(loop_stack) == 1:
                choices += ["skip", "stop"]
            pick = rng.choice(choices)
            if pick == "set_num":
                lines.append(f"{pad}Set {rng.choice(muts)} to {num_expr(reads)}.")
            elif pick == "say":
                lines.append(f'{pad}Say "n={{{num_expr(reads)}}}".')
            elif pick == "list_op":
                lines.append(f"{pad}Add {num_expr(reads)} to gnums.")
            elif pick == "set_op":
                lines.append(f"{pad}Add {num_atom(reads)} to gset.")
            elif pick == "map_op":
                lines.append(f'{pad}Set the entry for {_quoted(rng.choice(("a", "café", "🚀")))} in gmap to {num_expr(reads)}.')
            elif pick == "rec_op":
                lines.append(f'{pad}Set grec to a copy of grec whose rx is {num_expr(reads)} and whose rtag is {_quoted(rng.choice(TEXT_SAMPLES))}.')
            elif pick == "thing_op":
                lines.append(f"{pad}Set NodeA's val to {num_expr(reads)}.")
            elif pick == "if":
                lines.append(f"{pad}If {cond_expr(reads)}:")
                emit_block(indent + 1, reads, muts, loop_stack, depth + 1)
            elif pick == "repeat":
                lines.append(f"{pad}Repeat {rng.choice((0, 1, 2, -1))} times:")
                emit_block(indent + 1, reads, muts, loop_stack + [("round", "")], depth + 1)
            elif pick == "while":
                w = fresh("w")
                lines.append(f"{pad}Let {w} be 0.")
                lines.append(f"{pad}While {w} is less than {rng.randint(1, 3)}:")
                lines.append(f"{pad}    Add 1 to {w}.")
                emit_block(indent + 1, reads + [w], muts, loop_stack + [("round", "")], depth + 1)
            elif pick == "try":
                lines.append(f"{pad}Try:")
                emit_block(indent + 1, reads, muts, loop_stack, depth + 1)
                lines.append(f"{pad}If that fails:")
                lines.append(f'{pad}    Say "c: {{the problem}}".')
                lines.append(f"{pad}Either way:")
                lines.append(f'{pad}    Say "e: {{g1}}".')
            elif pick == "skip":
                lines.append(f"{pad}Skip this round.")
                break
            elif pick == "stop":
                lines.append(f"{pad}Stop repeating.")
                break

    for _ in range(3):
        lines.append("Try:")
        emit_block(1, ["g1", "g2"], ["g1", "g2"], [], 0)
        lines.append("If that fails:")
        lines.append('    Say "top: {the problem}".')
    lines.append('Say "END {g1} {g2} {the number of items in gnums} {the number of items in gset} {the number of entries in gmap} {grec}".')
    return "\n".join(lines) + "\n"


GENERATORS = (
    _gen_numbers,
    _gen_money_percent,
    _gen_text,
    _gen_collections,
    _gen_records,
    _gen_things_rules_removal,
    _gen_loops_verbs_recursion,
    _gen_try_errors_traces,
    _gen_random_ast,
)


def generate_program(seed: int) -> str:
    """Return a deterministic valid EnglishScript program for `seed`."""
    rng = random.Random(seed)
    return GENERATORS[seed % len(GENERATORS)](rng)


def _run_interpreter(source: str, filename: str) -> tuple[str, str, int]:
    out = io.StringIO()
    err = io.StringIO()
    old_err = sys.stderr
    try:
        program = compile_source(source, name=filename)
        sys.stderr = err
        world = program.run(out=lambda text: out.write(str(text) + "\n"))
        if world.examples:
            noun = "example" if world.examples == 1 else "examples"
            err.write(f"\n({world.examples} {noun} checked.)\n")
        return out.getvalue(), err.getvalue(), world.exit_status
    except EnglishError as error:
        err.write("\n" + error.render(filename) + "\n")
        return out.getvalue(), err.getvalue(), 1
    finally:
        sys.stderr = old_err


def _sanitizers_supported() -> bool:
    if os.name == "nt":
        return False
    try:
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "probe"
            program = compile_source('Say "ok".\n', name="probe.english")
            c_source = emit_c_program(program, "probe.english")
            build_source(
                c_source, PROGRAM_RUNTIME, exe, optimize="O1",
                flags=("-fsanitize=address,undefined", "-fno-omit-frame-pointer"),
            )
            res = subprocess.run([str(exe)], capture_output=True, text=True, timeout=15)
            return res.returncode == 0 and res.stdout == "ok\n"
    except Exception:
        return False


class NativeProgramRandomTests(unittest.TestCase):
    def assert_same_as_interpreter(self, source: str, *, optimize: str = "O1", sanitize: bool = False) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            src_path = td / "program.english"
            src_path.write_text(source, encoding="utf-8")
            program = compile_source(source, name=str(src_path))
            exe = td / "program"
            if sanitize:
                c_source = emit_c_program(program, str(src_path))
                build_source(
                    c_source, PROGRAM_RUNTIME, exe, optimize=optimize,
                    flags=("-fsanitize=address,undefined", "-fno-omit-frame-pointer"),
                )
            else:
                build_c_program(program, exe, source_name=str(src_path), optimize=optimize)
            py_res = _run_interpreter(source, str(src_path))
            c_proc = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
            c_res = (c_proc.stdout, c_proc.stderr, c_proc.returncode)
            self.assertEqual(c_res, py_res)

    def test_seeded_random_programs_match_interpreter(self):
        for seed in range(27):
            with self.subTest(seed=seed):
                self.assert_same_as_interpreter(generate_program(seed), optimize="O1")

    def test_seeded_random_programs_under_sanitizers(self):
        if not _sanitizers_supported():
            self.skipTest("ASan/UBSan not supported in this environment")
        for seed in (0, 1, 2, 3, 4, 5, 6, 7, 8):
            with self.subTest(seed=seed):
                self.assert_same_as_interpreter(generate_program(seed), optimize="O1", sanitize=True)

    def test_division_by_zero_evaluates_before_dividend(self):
        source = (
            "To work out the boom (number) of a x (number):\n"
            '    Fail because "left failed".\n'
            'Say "{(the boom of 1) / 0}".\n'
        )
        self.assert_same_as_interpreter(source)

    def test_grown_list_equality_and_membership(self):
        source = (
            "Let xs be a list of 1 and 2.\n"
            "Add 3 to xs.\n"
            "Let ys be a list of 1, 2 and 3.\n"
            "Let nested be a list of ys.\n"
            "If xs is in nested:\n"
            '    Say "in".\n'
            "Otherwise:\n"
            '    Say "not in".\n'
        )
        self.assert_same_as_interpreter(source)

    def test_rule_failure_on_set_map_and_list_properties(self):
        set_source = (
            "A bag has a tag (number) and some marbles (set of numbers).\n"
            "There is a bag called Alpha whose tag is 1 and whose marbles is a set of 1.\n"
            "A bag's tag is always in the bag's marbles.\n"
            "Remove 1 from Alpha's marbles.\n"
        )
        self.assert_same_as_interpreter(set_source)

        map_source = (
            "A bag has a key (text) and a scores (map from text to number).\n"
            'There is a bag called Alpha whose key is "a" and whose scores is an empty map from text to number.\n'
            'Set the entry for "a" in Alpha\'s scores to 1.\n'
            "A bag's key is always in the bag's scores.\n"
            'Remove the entry for "a" from Alpha\'s scores.\n'
        )
        self.assert_same_as_interpreter(map_source)

        list_source = (
            "A bag has a tag (number) and some marbles (list of numbers).\n"
            "There is a bag called Alpha whose tag is 1 and whose marbles is a list of 1.\n"
            "A bag's tag is always in the bag's marbles.\n"
            "Remove 1 from Alpha's marbles.\n"
        )
        program = compile_source(list_source, name="list_rule.english")
        with self.assertRaises(UnsupportedSemanticsError):
            emit_c_program(program, "list_rule.english")

    def test_out_of_range_big_index_formats_exact_fraction(self):
        for expr in ("1000000000000 * 1000000000000", "(1000000000000 * 1000000000000) / 3"):
            with self.subTest(expr=expr):
                source = (
                    "EnglishScript 1.41.\n"
                    "Let xs be a list of 10 and 20.\n"
                    f"Let big be {expr}.\n"
                    "Say xs[big].\n"
                )
                self.assert_same_as_interpreter(source)

    def test_thing_creation_evaluates_whose_fields_in_written_order(self):
        named_source = (
            "A pair has a first (number) and a second (number).\n"
            "To work out the boom (number) of a x (number):\n"
            "    If x is 1:\n"
            '        Fail because "first boom".\n'
            '    Fail because "second boom".\n'
            "There is a pair called Alpha whose second is (the boom of 1) and whose first is (the boom of 2).\n"
        )
        self.assert_same_as_interpreter(named_source)

        unnamed_source = (
            "A pair has a first (number) and a second (number).\n"
            "To work out the boom (number) of a x (number):\n"
            "    If x is 1:\n"
            '        Fail because "first boom".\n'
            '    Fail because "second boom".\n'
            "There is a new pair whose second is (the boom of 1) and whose first is (the boom of 2).\n"
        )
        self.assert_same_as_interpreter(unnamed_source)

    def test_refused_removal_orders_blockers_like_interpreter(self):
        kind_order = (
            "A gem has a worth (number).\n"
            "A box has a gem (gem).\n"
            "A bag has a gem (gem).\n"
            "There is a gem called Ruby whose worth is 5.\n"
            "There is a bag called Pouch whose gem is Ruby.\n"
            "There is a box called Chest whose gem is Ruby.\n"
            "Remove Ruby.\n"
        )
        self.assert_same_as_interpreter(kind_order)

        field_order = (
            "A gem has a worth (number).\n"
            "A holder has a second (gem) and a first (gem).\n"
            "There is a gem called Ruby whose worth is 5.\n"
            "There is a holder called Alpha whose first is Ruby and whose second is Ruby.\n"
            "Remove Ruby.\n"
        )
        self.assert_same_as_interpreter(field_order)

        subkind_order = (
            "A gem has a worth (number).\n"
            "A holder has a keygem (gem).\n"
            "A specialholder is a kind of holder.\n"
            "There is a gem called Ruby whose worth is 5.\n"
            "There is a holder called First whose keygem is Ruby.\n"
            "There is a specialholder called Mid whose keygem is Ruby.\n"
            "There is a holder called Last whose keygem is Ruby.\n"
            "Remove Ruby.\n"
        )
        self.assert_same_as_interpreter(subkind_order)

    def test_removal_rule_failure_names_cleared_property_not_list(self):
        source = (
            "A gem has a worth (number).\n"
            "A box has some gems (list of gems) and a backup (gem, if any).\n"
            "There is a gem called Ruby whose worth is 5.\n"
            "There is a box called Chest whose gems is a list of Ruby and whose backup is Ruby.\n"
            "A box's backup is never nothing.\n"
            "Remove Ruby.\n"
        )
        self.assert_same_as_interpreter(source)

    def test_thing_lifecycle_has_no_memory_leaks(self):
        if not _sanitizers_supported():
            self.skipTest("ASan/UBSan not supported in this environment")
        cases = (
            (
                "A hero has a health (number).\n"
                "A hero's health is never less than 1.\n"
                "Try:\n"
                "    There is a new hero whose health is 0.\n"
                "If that fails:\n"
                '    Say "caught".\n'
            ),
            (
                "A hero has a health (number).\n"
                "Repeat 3 times:\n"
                "    Let h be a new hero whose health is 10.\n"
                "    Remove h.\n"
                'Say "ok".\n'
            ),
            (
                "A hero has a health (number).\n"
                "Repeat 3 times:\n"
                "    Try:\n"
                "        There is a new hero whose health is 10.\n"
                '        Fail because "nope".\n'
                "    If that fails:\n"
                '        Say "rb".\n'
            ),
            (
                "A node has a next (node, if any).\n"
                "Repeat 3 times:\n"
                "    Try:\n"
                "        Let n be a new node.\n"
                "        Set n's next to n.\n"
                "        Remove n.\n"
                "    If that fails:\n"
                '        Say "fail".\n'
                'Say "ok".\n'
            ),
        )
        for idx, source in enumerate(cases):
            with self.subTest(case=idx):
                self.assert_same_as_interpreter(source, sanitize=True)

    def test_million_round_loops_keep_memory_bounded(self):
        cases = (
            (
                "text_list_record",
                "A pair is a record with a label (text) and a score (number).\n"
                "Let n be 0.\n"
                "Let xs be a list of 1 and 2.\n"
                'Let p be a pair whose label is "start" and whose score is 0.\n'
                "Repeat 1000000 times:\n"
                "    Add 1 to n.\n"
                '    Let t be "item-{n}".\n'
                "    Set p to a copy of p whose label is t and whose score is n.\n"
                "    Set xs to a list of n and n + 1.\n"
                'Say "{p\'s label} {the number of items in xs}".\n',
                "item-1,000,000 2\n",
            ),
            (
                "skip_only",
                'Let pad be "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx".\n'
                "Repeat 1000000 times:\n"
                '    If "{pad}-a" is not "":\n'
                "        Skip this round.\n"
                'Say "done".\n',
                "done\n",
            ),
            (
                "create_remove",
                "A chip has a code (number).\n"
                "Let n be 0.\n"
                "Repeat 1000000 times:\n"
                "    Add 1 to n.\n"
                "    Let c be a new chip whose code is n.\n"
                "    Remove c.\n"
                'Say "{n} {the number of chips}".\n',
                "1,000,000 0\n",
            ),
        )
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            for name, source, expected in cases:
                with self.subTest(name=name):
                    src_path = td / f"{name}.english"
                    exe = td / name
                    program = compile_source(source, name=str(src_path))
                    build_c_program(program, exe, source_name=str(src_path), optimize="O2")
                    probe = (
                        "import resource, subprocess\n"
                        f"p = subprocess.run([{str(exe)!r}], capture_output=True, text=True, timeout=60)\n"
                        "rss = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss\n"
                        "print(p.returncode, rss)\n"
                        "print(p.stdout, end='')\n"
                    )
                    res = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, timeout=60)
                    self.assertEqual(res.returncode, 0, res.stderr)
                    first, _, rest = res.stdout.partition("\n")
                    rc_s, rss_s = first.split()
                    self.assertEqual(int(rc_s), 0)
                    self.assertEqual(rest, expected)
                    if sys.platform.startswith("linux"):
                        self.assertLess(int(rss_s), 64 * 1024)


if __name__ == "__main__":
    unittest.main()
