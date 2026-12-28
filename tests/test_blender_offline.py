import contextlib
import importlib
import io
import os
import pkgutil
import sys
import tempfile
import unittest
from fractions import Fraction

from englishscript import libraries
from englishscript.__main__ import main
from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError
from englishscript.libraries import decisions, page, system, vulkan
from englishscript.runtime import Thing, World


INSIDE = {
    "calculus": "value_and_derivative value_approximate_definite_integral value_approximate_partial_derivative "
                "value_approximate_slope value_simulated_value value_symbolic_antiderivative value_symbolic_derivative",
    "decisions": "value_current_approval_request_id value_recorded_decision",
    "dynamics": "value_boundary_crossing value_resulting_position value_resulting_velocity "
                "value_simulated_boundary_crossing",
    "page": "value_current_route value_current_theme value_memory value_pixel verb_clear_the_mount verb_close "
            "verb_describe_the_page verb_download verb_draw_the_row verb_fill verb_go verb_go_back verb_load_fonts "
            "verb_move_the_pen verb_open verb_paint verb_shade verb_title_the_page verb_trace",
    "sandbox": "value_bundled_wording value_drafted_change value_explanation value_lengthened_program value_lint_report "
               "value_proof_report value_section_outline value_trial_inputs value_trial_result value_trial_terms "
               "value_triable_verbs verb_lend_the_shelf",
    "system": "value_base64 value_command_line_arguments value_current_folder value_decoded_base64 "
              "value_environment_value value_file_extension value_file_stem value_filename value_files "
              "value_folders value_parent_folder value_path value_sha256",
    "vulkan": "value_pixel verb_close verb_draw verb_prepare verb_start",
}

OUTSIDE = {
    ("decisions", "verb_request_approval"), ("decisions", "verb_resolve_the_decision"),
    ("decisions", "verb_take_the_decision"), ("page", "verb_forget"), ("page", "verb_mount"),
    ("page", "verb_remember"), ("sandbox", "value_run_output"), ("sandbox", "value_run_status"),
    ("sandbox", "value_unproved_output"), ("system", "verb_make_the_folder"), ("vulkan", "verb_save"),
}

_watching = []


def _touches_outside(event, args):
    if event == "open":
        path, mode = args[0], args[1] or ""
        return isinstance(path, str) and "__pycache__" not in path and any(letter in mode for letter in "wax+")
    return event in ("os.mkdir", "os.remove", "os.rename", "os.rmdir", "subprocess.Popen", "socket.connect",
                     "os.system", "shutil.rmtree")


def _watch(event, args):
    if _watching and _touches_outside(event, args):
        _watching[-1].append((event, str(args[0])))


sys.addaudithook(_watch)


@contextlib.contextmanager
def outside_watched():
    seen = []
    here = os.getcwd()
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        _watching.append(seen)
        try:
            yield seen
        finally:
            _watching.pop()
            os.chdir(here)


class Spy:
    def __init__(self):
        self.called = []

    def __getattr__(self, name):
        def record(*args, **kwargs):
            self.called.append(name)
        return record


class _Target:
    width = height = 2
    drawn = True

    def draw(self, *args, **kwargs):
        pass

    def read(self):
        return bytes(16)


class _Card:
    name = "stand-in"

    def __init__(self, *args):
        pass

    def target(self, *args):
        return _Target()

    def close(self):
        pass


class _Graphics:
    Card = _Card
    VulkanError = RuntimeError

    @staticmethod
    def png(*args):
        return b"PNG"


@contextlib.contextmanager
def stand_in_graphics():
    real, vulkan._vk = vulkan._vk, _Graphics
    try:
        yield
    finally:
        vulkan._vk = real


PICTURE = '''Use the vulkan library.
There is a picture called Scene whose width is 2, whose height is 2 and whose background is Black.
Start Vulkan.
Prepare Scene.
Save Scene as "scene.png".
'''

WRITES = 'Write ""x"" to the file ""inner.txt""{new line}'


def tested(source):
    said = []
    compile_source(source).run(out=said.append, testing=True)
    return said


class LibraryWalkTests(unittest.TestCase):
    def test_every_library_operation_says_whether_it_reaches_outside(self):
        found = set()
        for info in pkgutil.iter_modules(libraries.__path__):
            if info.name.startswith("_"):
                continue
            module = importlib.import_module(f"englishscript.libraries.{info.name}")
            found |= {(info.name, name) for name, value in vars(module).items()
                      if name.startswith(("verb_", "value_")) and callable(value)}
        inside = {(library, name) for library, names in INSIDE.items() for name in names.split()}
        self.assertFalse(inside & OUTSIDE)
        self.assertEqual(found - inside - OUTSIDE, set(),
                         "Say whether each new operation writes, sends or spends outside the program. If it does, "
                         "stop it when world.offline and add it to OUTSIDE with a case in OutsideTests.")
        self.assertEqual((inside | OUTSIDE) - found, set())

    def test_every_outside_operation_has_a_case(self):
        covered = {name for case in dir(OutsideTests) if case.startswith("test_")
                   for name in getattr(getattr(OutsideTests, case), "covers", ())}
        self.assertEqual(covered, OUTSIDE)


def covers(*operations):
    def mark(case):
        case.covers = operations
        return case
    return mark


class OutsideTests(unittest.TestCase):
    @covers(("vulkan", "verb_save"))
    def test_saving_a_picture_writes_nothing(self):
        with stand_in_graphics(), outside_watched() as seen:
            tested(PICTURE)
        self.assertEqual(seen, [])

    def test_saving_a_picture_still_writes_in_a_real_run(self):
        with stand_in_graphics(), outside_watched() as seen:
            compile_source(PICTURE).run(out=lambda text: None)
        self.assertEqual(seen, [("open", "scene.png")])

    @covers(("sandbox", "value_run_output"), ("sandbox", "value_unproved_output"), ("sandbox", "value_run_status"))
    def test_what_the_sandbox_runs_writes_nothing(self):
        for value in ("run output", "unproved output", "run status"):
            with self.subTest(value), outside_watched() as seen:
                tested(f'Use the sandbox library.\nLet inner be "{WRITES}".\n'
                       f'Let got be the {value} of inner.\nSay got.\n')
            self.assertEqual(seen, [])

    def test_the_sandbox_refuses_writes_outside_a_test_run_too(self):
        for inner in (WRITES, 'Use the system library.{new line}Make the folder ""made"".{new line}'):
            with self.subTest(inner), outside_watched() as seen:
                said = []
                compile_source(f'Use the sandbox library.\nLet inner be "{inner}".\n'
                               'Let got be the run output of inner.\nSay got.\n').run(out=said.append)
                self.assertEqual(seen, [])
                self.assertIn("A program run by the sandbox cannot", said[0])

    @covers(("page", "verb_mount"))
    def test_a_mounted_program_writes_nothing(self):
        with outside_watched() as seen, self.assertRaisesRegex(EnglishError, "sandbox cannot write files"):
            tested(f'Use the page library.\nThere is a panel called Stage.\nMount "{WRITES}" into Stage.\n')
        self.assertEqual(seen, [])

    @covers(("system", "verb_make_the_folder"))
    def test_no_folder_is_made(self):
        with outside_watched() as seen:
            tested('Use the system library.\nMake the folder "made".\n')
        self.assertEqual(seen, [])

    @covers(("page", "verb_remember"), ("page", "verb_forget"))
    def test_what_is_remembered_or_forgotten_stays_in_the_run(self):
        saved = dict(page.STORE)
        page.STORE.clear()
        page.STORE.update({"old": "kept before", "gone": "still there"})
        try:
            said = tested('Use the page library.\nRemember "new" under "k".\nForget "gone".\n'
                          'Say the memory of "k" or else "none".\nSay the memory of "gone" or else "none".\n'
                          'Say the memory of "old" or else "none".\n')
            self.assertEqual(said[:3], ["new", "none", "kept before"])
            self.assertEqual(page.STORE, {"old": "kept before", "gone": "still there"})
        finally:
            page.STORE.clear()
            page.STORE.update(saved)

    @covers(("decisions", "verb_request_approval"), ("decisions", "verb_resolve_the_decision"),
            ("decisions", "verb_take_the_decision"))
    def test_nobody_is_asked_for_a_decision(self):
        world = World(testing=True)
        world.decision_store = store = Spy()
        world.decision_values = {}
        world.decision_workflow_id = "w"
        world.program = None
        calls = (lambda: decisions.verb_request_approval(world, "s", "a", "p", Fraction(60), "k"),
                 lambda: decisions.verb_resolve_the_decision(world, "r"),
                 lambda: decisions.verb_take_the_decision(world, "r"))
        for call in calls:
            with self.assertRaisesRegex(EnglishError, "test run"):
                call()
        self.assertEqual(store.called, [])


class ReportRunTests(unittest.TestCase):
    def test_replay_and_comparison_runs_write_nothing_through_a_library(self):
        source = f'Use the sandbox library.\nLet inner be "{WRITES}".\nLet got be the run status of inner.\n'
        for flag in ("--check-revisions", "--compare-revisions"):
            with outside_watched() as seen:
                with open("outer.english", "w", encoding="utf-8") as handle:
                    handle.write(source)
                seen.clear()
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    main(["outer.english", flag])
                self.assertEqual(os.listdir("."), ["outer.english"])
            self.assertEqual(seen, [])


if __name__ == "__main__":
    unittest.main()
