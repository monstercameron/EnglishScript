import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).parent
PROGRAMS = sorted((HERE / "fixtures" / "hash_seed").glob("*.english"))
SEEDS = ("0", "1")
WAYS = (("--check",), ("--lint",), ("--outline",), ("--prove", "--no-proof-cache"), ("--certificate", "--no-proof-cache"),
        ("--describe",))
CHILD = """
import contextlib, io, json, sys
from pathlib import Path
from englishscript.__main__ import main
from englishscript.native import cli

ways, folder, programs = json.loads(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]
found = {}

def record(name, run, *arguments):
    said = io.StringIO()
    with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
        status = run(list(arguments))
    found[name] = [status, said.getvalue()]

for program in programs:
    for way in ways:
        record(f"{Path(program).stem} {way[0]}", main, program, *way)
    for backend in ("c11", "llvm"):
        made = folder / f"{Path(program).stem}.{backend}"
        record(f"{Path(program).stem} {backend}", cli.main, program, "--backend", backend, "--emit-source", str(made))
        found[f"{Path(program).stem} {backend} source"] = made.read_text() if made.exists() else None
print(json.dumps(found))
"""


class HashSeed(unittest.TestCase):
    maxDiff = None

    def test_what_the_tools_say_does_not_depend_on_the_hash_seed(self):
        with tempfile.TemporaryDirectory() as folder:
            running = [subprocess.Popen(
                [sys.executable, "-c", CHILD, json.dumps(WAYS), folder, *map(str, PROGRAMS)], cwd=HERE.parent,
                env={**os.environ, "PYTHONHASHSEED": seed}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                for seed in SEEDS]
            outputs = [process.communicate() for process in running]
        for process, (_, errors) in zip(running, outputs):
            self.assertEqual(process.returncode, 0, errors)
        first, second = (json.loads(said) for said, _ in outputs)
        self.assertEqual(first.keys(), second.keys())
        for name in first:
            with self.subTest(name):
                self.assertEqual(first[name], second[name])
        self.assertIn("RULE MAY BREAK", first["broken_rule --prove"][1])
        self.assertIn("private", first["private_waits --check"][1])
        self.assertIsNotNone(first["numbers c11 source"])
        self.assertIsNotNone(first["numbers llvm source"])


if __name__ == "__main__":
    unittest.main()
