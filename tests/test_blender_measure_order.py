import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript.compiler import compile_file, compile_source
from englishscript.native.build import NativeBuildError, _find_compiler
from englishscript.native.c_program import build_c_program

ROPES = (
    "A metre is a unit of length.\n"
    "A kilometre is 1,000 metres.\n"
    "A rope has a span (length).\n"
    "There is a rope called Long whose span is 1 kilometre.\n"
    "There is a rope called Short whose span is 1 metre.\n"
    "There is a rope called Middle whose span is 30 metres.\n"
    "For each rope in order of span:\n"
    "  Say the rope's name.\n"
    "For each rope in reverse order of span:\n"
    "  Say the rope's name.\n"
)

LISTS = (
    "A metre is a unit of length.\n"
    "A kilometre is 1,000 metres.\n"
    "Let spans be a list of 2 metres, 3 metres and 1 kilometre.\n"
    "For each span in spans in reverse order:\n"
    "  Say span.\n"
)

TIMES = (
    "Let waits be a list of 2 minutes, 1 second and 1 hour.\n"
    "For each wait in waits in order:\n"
    "  Say wait.\n"
)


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


class MeasureOrderTests(unittest.TestCase):
    def test_things_are_put_in_order_of_a_measure(self):
        self.assertEqual(said(ROPES), ["Short", "Middle", "Long", "Long", "Middle", "Short"])

    def test_a_list_of_measures_is_put_in_order(self):
        self.assertEqual(said(LISTS), ["1,000", "3", "2"])
        self.assertEqual(said(TIMES), ["1 second", "120 seconds", "3,600 seconds"])

    @unittest.skipUnless(have_compiler(), "no C compiler")
    def test_a_built_program_puts_them_in_the_same_order(self):
        with tempfile.TemporaryDirectory() as folder:
            for number, source in enumerate((LISTS, TIMES)):
                path, built = Path(folder) / f"{number}.english", Path(folder) / f"program{number}"
                path.write_text(source, encoding="utf-8")
                build_c_program(compile_file(path), built, source_name=str(path), optimize="O0")
                ran = subprocess.run([str(built)], capture_output=True, text=True, encoding="utf-8", timeout=60)
                self.assertEqual(ran.stdout.splitlines(), said(source))


if __name__ == "__main__":
    unittest.main()
