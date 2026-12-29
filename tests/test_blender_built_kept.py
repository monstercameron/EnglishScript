"""Built programs work kept values out again whenever a strand waits, as the interpreter does."""

import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from englishscript.compiler import compile_source
from englishscript.native.build import _find_compiler

ROOT = Path(__file__).resolve().parents[1]
PROGRAMS = {
    "a strand reads a kept value after a wait": ("""\
A kiln has a heat (number) and a twice (number).
Keep each kiln's twice as its heat * 2.
There is a kiln called Kew whose heat is 1 and whose twice is 0.
Meanwhile:
  Set Kew's heat to 5.
  Wait for 1 second.
  Say Kew's twice.
Wait for 3 seconds.
""", """\
10
"""),
    "waiting until a kept adjective changes": ("""\
A kiln has a heat (number) and a note (text).
A kiln can be ready.
Keep each kiln ready when its heat is at least 3 and at most 5.
There is a kiln called Kew whose heat is 0 and whose note is "".
Whenever a kiln becomes ready:
  Say "ready at {the kiln's heat}".
Let the settles be 0.
Whenever everything has settled:
  Add 1 to the settles.
Meanwhile:
  Every 1 second until Kew's heat is 9:
    Add 1 to Kew's heat.
Wait until Kew is ready.
Say Kew's heat.
Wait until Kew is not ready.
Say "{Kew's heat} {the settles}".
""", """\
ready at 3
3
6 6
"""),
    "a held Try sees kept values of its own": ("""\
A kiln has a heat (number) and a twice (number).
Keep each kiln's twice as its heat * 2.
There is a kiln called Kew whose heat is 1 and whose twice is 0.
Meanwhile:
  Wait for 1 second.
  Add 100 to Kew's heat.
  Wait for 2 seconds.
  Say "other {Kew's heat} {Kew's twice}".
Try:
  Add 10 to Kew's heat.
  Wait for 2 seconds.
  Say "held {Kew's heat} {Kew's twice}".
  Fail because "x".
If that fails:
  Say "back {Kew's heat}".
Say Kew's twice.
Try:
  Add 10 to Kew's heat.
  Wait until Kew's twice is 222.
  Say "until {Kew's twice}".
If that fails:
  Say "no".
Wait for 3 seconds.
Say Kew's twice.
""", """\
held 111 222
back 101
202
until 222
other 111 222
222
"""),
    "verbs, races and strands together": ("""\
A kiln has a heat (number) and a twice (number).
Keep each kiln's twice as its heat * 2.
There is a kiln called Kew whose heat is 1 and whose twice is 0.
To warm for a count (number):
  Repeat the count times:
    Add 1 to Kew's heat.
    Wait for 1 second.
    Say Kew's twice.
Warm for 2.
At the same time:
  Warm for 2.
  Wait until Kew's twice is 8.
Say Kew's twice.
Whichever succeeds first:
  Warm for 3.
  Wait until Kew's twice is 10.
Say Kew's twice.
""", """\
4
6
8
10
10
10
"""),
    "a held change that breaks a unique rule": ("""\
A cup has a tag (text) and a fill (number).
No two cups may have the same tag.
There is a cup called A1 whose tag is "a" and whose fill is 0.
There is a cup called B1 whose tag is "b" and whose fill is 0.
Meanwhile:
  Wait for 1 second.
  Set B1's tag to "z".
Try:
  Set A1's tag to "z".
  Wait for 2 seconds.
  Say "still".
If that fails:
  Say "{the problem} {A1's tag} {B1's tag}".
Say "{A1's tag} {B1's tag}".
""", """\
still
This breaks "No two cups may have the same tag": A1 and B1 both have tag z. a z
a z
"""),
    "numbers held around inner Trys that fail": ("""\
A shelf has a stock (number).
There is a shelf called Top whose stock is 0.
Let total be 0.
To bump a given (number):
  Try:
    Add the given to Top's stock.
    Try:
      Add 1,000 to Top's stock.
      Add 1,000 to total.
      Fail because "deep".
    If that fails:
      Add 5 to Top's stock.
      Add 5 to total.
    If the given is more than 50, fail because "big".
  If that fails:
    Add 1 to total.
Meanwhile:
  Repeat 4 times:
    Wait for 1 second.
    Add 100 to Top's stock.
    Add 100 to total.
Try:
  Bump 10.
  Bump 60.
  Wait for 2 seconds.
  Bump 20.
  Bump 70.
  Try:
    Bump 30.
    Wait for 1 second.
    Bump 80.
    Fail because "x".
  If that fails:
    Add 2 to Top's stock.
  Say "{Top's stock} {total}".
  Wait for 1 second.
If that fails:
  Say the problem.
Wait for 3 seconds.
Say "{Top's stock} {total}".
""", """\
242 212
442 412
"""),
}

STOPS = """\
A kiln has a heat (number).
A kiln can be hot.
Keep each kiln hot when its heat is more than 5.
A kiln's heat is never more than 9.
There is a kiln called Kew whose heat is 1.
Let the hots be 0.
Whenever a kiln becomes hot:
  Add 1 to the hots.
  Set the kiln's heat to 20.
Meanwhile:
  Wait for 1 second.
  Set Kew's heat to 6.
  Wait for 1 second.
  Say "never".
Wait for 3 seconds.
Say "never either".
"""
QUESTION = """\
A kiln has a heat (number).
There is a kiln called Kew whose heat is 0.
It is undecided whether:
  Heat counts.
Until decided:
  Say "ask".
To test a kiln:
  If heat counts:
    Say "hot".
Test Kew.
"""

BOTH_CHANGE_A_LIST = """\
A shelf has some books (list of text) and a stock (number).
There is a shelf called Top whose stock is 0.
Let dash be "-".
Meanwhile:
  Wait for 1 second.
  Add "o" to Top's books.
  Add 1 to Top's stock.
Try:
  Add "a" to Top's books.
  Add 10 to Top's stock.
  Try:
    Add "bad" to Top's books.
    Add 100 to Top's stock.
    Fail because "in".
  If that fails:
    Add "b" to Top's books.
    Add 20 to Top's stock.
  Wait for 2 seconds.
If that fails:
  Say the problem.
Say "{Top's books joined with dash} {Top's stock}".
"""


def built(folder, name, source):
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1", ES_SIMULATED_TIME="1")
    program = folder / f"{name}.english"
    program.write_text(source, encoding="utf-8")
    made = subprocess.run([sys.executable, "-m", "englishscript", "native", str(program), "-o", str(folder / name)],
                          cwd=folder, env=env, capture_output=True, text=True, timeout=180)
    if made.returncode:
        return made
    return subprocess.run([str(folder / name)], env=env, capture_output=True, text=True, timeout=60)


@unittest.skipUnless(_find_compiler(None), "A local C compiler is required for native programs")
class BuiltKeptValues(unittest.TestCase):
    def test_built_and_interpreted_programs_agree(self):
        with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(2) as pool:
            ran = pool.map(lambda item: built(Path(folder), f"p{item[0]}", item[1][0]), enumerate(PROGRAMS.values()))
            for (name, (source, expected)), native in zip(PROGRAMS.items(), ran):
                with self.subTest(program=name):
                    said = []
                    compile_source(source).run(out=lambda text: said.append(str(text)), simulated=True, seed=1)
                    self.assertEqual(said, expected.splitlines())
                    self.assertEqual(native.stdout + native.stderr, expected)

    def test_a_reaction_to_a_kept_value_that_breaks_a_rule_stops_the_program(self):
        with tempfile.TemporaryDirectory() as folder:
            ran = built(Path(folder), "stops", STOPS)
        self.assertEqual((ran.returncode, ran.stdout), (1, ""))
        self.assertIn("line 9", ran.stderr)
        self.assertEqual(ran.stderr.count("while doing"), 1)

    def test_a_list_two_strands_change_stops_a_built_program_instead_of_losing_a_change(self):
        with tempfile.TemporaryDirectory() as folder:
            ran = built(Path(folder), "list", BOTH_CHANGE_A_LIST)
        self.assertEqual((ran.returncode, ran.stdout), (1, ""))
        self.assertIn('A "Try" that waited changed "books" while something else changed it too', ran.stderr)

    def test_an_undecided_question_is_refused_by_name(self):
        with tempfile.TemporaryDirectory() as folder:
            made = built(Path(folder), "question", QUESTION)
        self.assertIn("doesn't support undecided questions on line 4", made.stdout + made.stderr)


if __name__ == "__main__":
    unittest.main()
