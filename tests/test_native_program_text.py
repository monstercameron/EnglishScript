from __future__ import annotations

import subprocess
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.native._c_runtime import PROGRAM_RUNTIME, build_source
from englishscript.native.c_program import build_c_program, emit_c_program


def compare_program(source: str, tmp: Path) -> tuple[tuple[str, str, int], tuple[str, str, int]]:
    script = tmp / "program.english"
    script.write_text(source, encoding="utf-8")
    program = compile_source(source, name=str(script))
    binary = tmp / "program"
    build_c_program(program, binary, source_name=str(script), optimize="O1")
    py = subprocess.run(
        [sys.executable, "-m", "englishscript", str(script)],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=30,
    )
    nat = subprocess.run(
        [str(binary)],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=30,
    )
    return (py.stdout, py.stderr, py.returncode), (nat.stdout, nat.stderr, nat.returncode)


def with_tables(harness):
    """The harness after the tables of an empty program, which the runtime needs."""
    return emit_c_program(compile_source('Say "".')).split("int main(")[0] + harness


class NativeProgramTextTests(unittest.TestCase):
    def assert_matches(self, source: str) -> None:
        with tempfile.TemporaryDirectory() as folder:
            py_res, nat_res = compare_program(source, Path(folder))
            self.assertEqual(nat_res, py_res, f"Mismatch for:\n{source}\nPY: {py_res}\nC : {nat_res}")

    @unittest.skipUnless(unicodedata.unidata_version == "15.0.0", "The tables follow Unicode 15.0.0")
    def test_unicode_tables_match_python_for_every_scalar(self) -> None:
        harness = r"""
#include "es_program_text.h"
#include <stdio.h>
#include <stdlib.h>

static size_t encode(uint32_t cp, char out[4]) {
    if (cp < 0x80) { out[0] = (char)cp; return 1; }
    if (cp < 0x800) { out[0] = (char)(0xC0 | (cp >> 6)); out[1] = (char)(0x80 | (cp & 0x3F)); return 2; }
    if (cp < 0x10000) {
        out[0] = (char)(0xE0 | (cp >> 12));
        out[1] = (char)(0x80 | ((cp >> 6) & 0x3F));
        out[2] = (char)(0x80 | (cp & 0x3F));
        return 3;
    }
    out[0] = (char)(0xF0 | (cp >> 18));
    out[1] = (char)(0x80 | ((cp >> 12) & 0x3F));
    out[2] = (char)(0x80 | ((cp >> 6) & 0x3F));
    out[3] = (char)(0x80 | (cp & 0x3F));
    return 4;
}

static void emit_hex(esv text) {
    const unsigned char *b = (const unsigned char *)((es_text_object *)text.u.object)->bytes;
    size_t n = text.u.object->count;
    for (size_t i = 0; i < n; i++) printf("%02x", b[i]);
}

int main(void) {
    for (uint32_t cp = 0; cp < 0x110000; cp++) {
        if (cp >= 0xD800 && cp <= 0xDFFF) continue;
        size_t mark = es_pool_count;
        char buf[4];
        size_t len = encode(cp, buf);
        esv t = es_text(buf, len);
        esv lo = es_text_lower(t);
        esv up = es_text_upper(t);
        esv cf = es_text_casefold(t);
        printf("%X ", cp);
        emit_hex(lo); putchar(' ');
        emit_hex(up); putchar(' ');
        emit_hex(cf); putchar('\n');
        es_tidy(mark);
    }
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as folder:
            exe = Path(folder) / "check"
            build_source(with_tables(harness), PROGRAM_RUNTIME, exe)
            out = subprocess.run([str(exe)], check=True, capture_output=True, text=True)
            lines = out.stdout.splitlines()
            expected_count = 0x110000 - (0xDFFF - 0xD800 + 1)
            self.assertEqual(len(lines), expected_count)
            for line in lines:
                cp_hex, lo_hex, up_hex, cf_hex = line.split(" ")
                ch = chr(int(cp_hex, 16))
                if (
                    lo_hex != ch.lower().encode("utf-8").hex()
                    or up_hex != ch.upper().encode("utf-8").hex()
                    or cf_hex != ch.casefold().encode("utf-8").hex()
                ):
                    self.fail(
                        f"U+{cp_hex}: C=({lo_hex},{up_hex},{cf_hex}) "
                        f"PY=({ch.lower().encode('utf-8').hex()},{ch.upper().encode('utf-8').hex()},{ch.casefold().encode('utf-8').hex()})"
                    )

    def test_letters_words_and_lines(self) -> None:
        source = '''Let empty be "".
Say (the letters of empty) joined with "|".
Say (the words of empty) joined with "|".
Say the number of items in (the lines of empty).
Let sample be "  héllo\t🚀\u00a0world  ".
Say (the letters of sample) joined with "|".
Say (the words of sample) joined with "|".
For each letter in the letters of "aé🚀":
  Say letter.
For each word in the words of "one  two{new line}three":
  Say word.
Let multi be "a{new line}b{new line}{new line}".
Say the number of items in (the lines of multi).
For each line in the lines of multi:
  Say "[{line}]".
Let single_nl be "{new line}".
Say the number of items in (the lines of single_nl).
'''
        self.assert_matches(source)

    def test_item_and_letter_at(self) -> None:
        source = '''Let nums be a list of 10, 20 and 30.
Say item 1 of nums or else -1.
Say item 3 of nums or else -1.
Say item 0 of nums or else -1.
Say item -1 of nums or else -1.
Say item -2 of nums or else -1.
Say item 4 of nums or else -1.
Say item 1.5 of nums or else -1.
Let word be "café🚀".
Say letter 1 of word or else "?".
Say letter 4 of word or else "?".
Say letter 5 of word or else "?".
Say letter 0 of word or else "?".
Say letter -1 of word or else "?".
Say letter 6 of word or else "?".
Say letter 2.5 of word or else "?".
'''
        self.assert_matches(source)

    def test_text_as_number(self) -> None:
        source = '''Let inputs be a list of "42", "-5", " 5", "007", "+5", "0,123", "1,000", "1,000.25", "  -1,234.5  ", "1,23", "1234,567", "5.", ".5", "-0.0", "x", "" and "123456789012345678901234567890.25".
For each s in inputs:
  Let n be s as a number.
  Say whether n is nothing.
  Say n or else -999.
'''
        self.assert_matches(source)

    def test_ordering_values_and_things(self) -> None:
        source = '''Let nums be a list of 3, 1, 2 and 1.
Say (nums in order) joined with ",".
Say (nums in reverse order) joined with ",".
Let words be a list of "Banana", "apple", "Straße", "STRASSE" and "cherry".
Say (words in order) joined with ",".
Say (words in reverse order) joined with ",".
A supplier has a cost (number), a rating (number, if any) and a label (text).
There is a supplier called Alpha whose cost is 2 and whose rating is 5 and whose label is "z".
There is a supplier called Beta whose cost is 1 and whose rating is 8 and whose label is "b".
There is a supplier called Gamma whose cost is 1 and whose rating is nothing and whose label is "a".
There is a supplier called Delta whose cost is 1 and whose rating is 2 and whose label is "a".
Let candidates be a list of Alpha, Delta, Beta and Gamma.
For each supplier in (candidates in order of cost ascending then rating descending then label ascending):
  Say the supplier's name.
For each supplier in (candidates in order of label ascending then name ascending):
  Say the supplier's name.
A point is a record with a weight (number) and a grade (number).
Let p1 be a point whose weight is 1 and whose grade is 2.
Let p2 be a point whose weight is 1 and whose grade is 5.
Let p3 be a point whose weight is 0 and whose grade is 9.
Let pts be a list of p1, p2 and p3.
For each pt in (pts in order of weight ascending then grade descending):
  Say "{pt's weight}:{pt's grade}".
'''
        self.assert_matches(source)

    def test_find_by_name(self) -> None:
        source = '''A dragon has an age (number).
There is a dragon called Smaug whose age is 100.
Let sigma be a new dragon called "ΑΒΣ" whose age is 7.
Let ist be a new dragon called "İstanbul" whose age is 3.
Let d1 be the dragon called "smaug".
Say whether d1 is Smaug.
Let d2 be the dragon called "αβς".
Say whether d2 is sigma.
Let d3 be the dragon called "i\u0307stanbul".
Say whether d3 is ist.
Let missing be the dragon called "nobody".
Say whether missing is nothing.
'''
        self.assert_matches(source)

    def test_find_by_name_when_two_have_it(self) -> None:
        source = '''A dragon has an age (number).
There is a dragon called Smaug whose age is 100.
Let the second be a new dragon called "SMAUG" whose age is 7.
Try:
  Say the dragon called "smaug".
If that fails:
  Say "{the problem}".
Say the dragon called "Smaug".
'''
        self.assert_matches(source)

    def test_lines_and_words_unicode_edge_cases(self) -> None:
        harness = r"""
#include "es_program_text.h"
#include <stdio.h>
#include <string.h>

static void show_list(esv list) {
    printf("%zu:", es_size(list));
    for (size_t i = 0; i < es_size(list); i++) {
        esv item = es_item(list, i);
        const char *b = ((es_text_object *)item.u.object)->bytes;
        printf("[%.*s]", (int)item.u.object->count, b);
    }
    putchar('\n');
}

int main(void) {
    const char *cases[] = {"", "a", "a\n", "\n", "\r\n", "a\r\nb\rc\n\n", "a\nb", "x\r\ry"};
    for (size_t i = 0; i < sizeof cases / sizeof *cases; i++)
        show_list(es_text_lines(es_text(cases[i], strlen(cases[i]))));
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as folder:
            exe = Path(folder) / "lines"
            build_source(with_tables(harness), PROGRAM_RUNTIME, exe)
            out = subprocess.run([str(exe)], check=True, capture_output=True, text=True)
            from englishscript.runtime import split_lines
            cases = ["", "a", "a\n", "\n", "\r\n", "a\r\nb\rc\n\n", "a\nb", "x\r\ry"]
            expected = [f"{len(r)}:" + "".join(f"[{x}]" for x in r) for r in map(split_lines, cases)]
            self.assertEqual(out.stdout.splitlines(), expected)

    def test_case_order_and_median(self) -> None:
        source = '''Let samples be a list of "Hello", "Straße", "ﬁ", "İ", "ΑΒΣ", "ΑΒΣ ", "ΑΒΣΑ", "Σ'Σ" and "ΆΣ".
For each s in samples:
  Say s in upper case.
  Say s in lower case.
Say whether "apple" comes before "Banana".
Say whether "Cherry" comes after "banana".
Say whether "Straße" comes before "STRASSE".
Say whether "STRASSE" comes after "Straße".
Let empty be an empty list of numbers.
Say the median of empty or else -1.
Let one be a list of 7.
Say the median of one or else -1.
Let odd be a list of 9, 1 and 5.
Say the median of odd or else -1.
Let even be a list of 10, 1, 2 and 7.
Say the median of even or else -1.
'''
        self.assert_matches(source)

    def test_power_and_square_root(self) -> None:
        source = '''Say 2 raised to the power of 10.
Say 2 raised to the power of 0.
Say 0 raised to the power of 0.
Say 2 raised to the power of -2.
Say (-2) raised to the power of 3.
Say (-2) raised to the power of 4.
Say 9 raised to the power of (1 / 2).
Say 8 raised to the power of (2 / 3).
Say 2 raised to the power of (1 / 2).
Say 2 raised to the power of 0.5.
Say the square root of 0.
Say the square root of 81.
Say the square root of (9 / 4).
Say the square root of 0.25.
Say the square root of 2.
Say the square root of 2 * 1000000000000.
Say 10 raised to the power of 20.
'''
        self.assert_matches(source)

    def test_power_and_square_root_errors(self) -> None:
        for source in (
            "Say 0 raised to the power of -1.\n",
            "Say (-4) raised to the power of (1 / 2).\n",
            "Say the square root of -1.\n",
            "Say the square root of -2.5.\n",
        ):
            with self.subTest(source=source.strip()):
                self.assert_matches(source)


if __name__ == "__main__":
    unittest.main()
