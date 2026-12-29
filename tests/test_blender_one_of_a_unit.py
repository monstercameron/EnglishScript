import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript.compiler import compile_file, compile_source
from englishscript.native.build import NativeBuildError, _find_compiler
from englishscript.native.c_program import build_c_program

SOURCE = (
    "A metre is a unit of length.\n"
    "A kilometre is 1,000 metres.\n"
    "A foot (plural feet) is 0.3048 metres.\n"
    "Say 1 metre shown in metres.\n"
    "Say 1,000 metres shown in kilometres.\n"
    "Say 2 metres shown in metres.\n"
    "Say 0.3048 metres shown in feet.\n"
    "Say 1 square metre shown in square metres.\n"
    "Say (1 metre / 1 second) shown in metres per second.\n"
    "Say (3 metres - 4 metres) shown in metres.\n"
    "Say 1 hour shown in hours.\n"
)

TOLD = ["1 metre", "1 kilometre", "2 metres", "1 foot", "1 square metre", "1 metre per second", "-1 metre", "1 hour"]


def have_compiler():
    try:
        _find_compiler(None)
    except NativeBuildError:
        return False
    return True


def said(source):
    out = []
    compile_source(source).run(out=out.append)
    return out


class OneOfAUnitTests(unittest.TestCase):
    def test_one_of_a_unit_is_said_in_the_singular(self):
        self.assertEqual(said(SOURCE), TOLD)

    @unittest.skipUnless(have_compiler(), "no C compiler")
    def test_a_built_program_says_it_too(self):
        with tempfile.TemporaryDirectory() as folder:
            path, built = Path(folder) / "program.english", Path(folder) / "program"
            path.write_text(SOURCE, encoding="utf-8")
            build_c_program(compile_file(path), built, source_name=str(path), optimize="O0")
            ran = subprocess.run([str(built)], capture_output=True, text=True, encoding="utf-8", timeout=60)
            self.assertEqual(ran.stdout.splitlines(), TOLD)


if __name__ == "__main__":
    unittest.main()
