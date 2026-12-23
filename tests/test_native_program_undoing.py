from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.native.c_program import build_c_program, emit_c_program
from englishscript.native.ir import UnsupportedSemanticsError

ZIG_AVAILABLE = importlib.util.find_spec("ziglang") is not None


@unittest.skipUnless(ZIG_AVAILABLE, "The ziglang Python package is required for native undoing tests")
class NativeProgramUndoingTests(unittest.TestCase):
    def assert_matches_interpreter(self, source: str) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            script = root / "program.english"
            binary = root / "program"
            script.write_text(source, encoding="utf-8")
            program = compile_source(source, name=str(script))
            build_c_program(program, binary, source_name=str(script), optimize="O1")
            expected = subprocess.run(
                [sys.executable, "-m", "englishscript", str(script)],
                capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30, check=False,
            )
            actual = subprocess.run(
                [str(binary)],
                capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30, check=False,
            )
            self.assertEqual(actual.returncode, expected.returncode)
            self.assertEqual(actual.stdout, expected.stdout)
            self.assertEqual(actual.stderr, expected.stderr)

    def test_atomic_rolls_back_world_and_locals_on_recoverable_failure(self) -> None:
        self.assert_matches_interpreter(
            'A unit has a team (text).\n'
            'There is a unit called U1 whose team is "red".\n'
            'There is a unit called U2 whose team is "blue".\n'
            'Let note be "before".\n'
            'Try:\n'
            '  Together as one change:\n'
            '    Set U1\'s team to "blue".\n'
            '    Set U2\'s team to "red".\n'
            '    Set note to "during".\n'
            '    There is a new unit called "U3" whose team is "red".\n'
            '    If the number of units whose team is "red" is 2:\n'
            '      Fail because "rollback".\n'
            'If that fails:\n'
            '  Say "caught".\n'
            'Say "{U1\'s team}|{U2\'s team}|{note}|{the number of units}".\n'
        )

    def test_atomic_keeps_changes_on_success(self) -> None:
        self.assert_matches_interpreter(
            'A box has a count (number).\n'
            'There is a box called Crate whose count is 1.\n'
            'Together as one change:\n'
            '  Add 2 to Crate\'s count.\n'
            '  Add 3 to Crate\'s count.\n'
            'Say Crate\'s count.\n'
        )

    def test_try_up_to_retries_rolls_back_between_attempts(self) -> None:
        self.assert_matches_interpreter(
            'Let ledger be 10.\n'
            'Try up to 3 times:\n'
            '  Add 5 to ledger.\n'
            '  Say "attempt:{ledger}".\n'
            '  Fail because "nope".\n'
            'If that fails:\n'
            '  Say "gave-up:{ledger}".\n'
            'Either way:\n'
            '  Say "done".\n'
        )

    def test_try_up_to_does_not_retry_unmatched_problem(self) -> None:
        self.assert_matches_interpreter(
            'Let count be 0.\n'
            'Try:\n'
            '  Try up to 3 times:\n'
            '    Say "run".\n'
            '    Let x be 1 / count.\n'
            '    Say x.\n'
            '  If that fails because of a refused removal:\n'
            '    Say "wrong".\n'
            'If that fails because of a division by zero:\n'
            '  Say "div0".\n'
        )

    def test_try_up_to_validates_runtime_count(self) -> None:
        self.assert_matches_interpreter(
            'Let n be 0.\n'
            'Try up to n times:\n'
            '  Say "never".\n'
            'If that fails:\n'
            '  Say "bad-count".\n'
        )

    def test_remove_everything_inside_and_rollback_on_blocked_child(self) -> None:
        self.assert_matches_interpreter(
            'A shelf (plural shelves) has a label (text).\n'
            'A row has a shelf (shelf).\n'
            'There is a shelf called Roster whose label is "Roster".\n'
            'Inside Roster:\n'
            '  There is a row called First.\n'
            '  There is a row called Second.\n'
            'Remove Roster and everything inside it.\n'
            'Say "{the number of shelves}|{the number of rows}".\n'
        )
        self.assert_matches_interpreter(
            'A shelf (plural shelves) has a label (text).\n'
            'A row has a shelf (shelf).\n'
            'A pin has a primary (row) and a backup (row).\n'
            'There is a shelf called Roster whose label is "Roster".\n'
            'Inside Roster:\n'
            '  There is a row called First.\n'
            '  There is a row called Second.\n'
            'There is a pin called Marker whose primary is First and whose backup is Second.\n'
            'Try:\n'
            '  Remove Roster and everything inside it.\n'
            'If that fails because of a refused removal:\n'
            '  Say "blocked".\n'
            'Say "{the number of shelves}|{the number of rows}".\n'
        )

    def test_refinement_checks_on_assignment_and_failure(self) -> None:
        self.assert_matches_interpreter(
            'A span is a whole number between -5 and 5.\n'
            'Let x (span) be 4.\n'
            'Let y (span) be -2.\n'
            'Repeat 3 times:\n'
            '  Set y to y + 1.\n'
            'Say "{x}|{y}".\n'
            'Try:\n'
            '  Set x to x + 2.\n'
            'If that fails because of a broken rule:\n'
            '  Say "caught:{x}".\n'
            'Set y to y + 0.5.\n'
        )

    def test_simple_suppose_rolls_back_all_changes(self) -> None:
        self.assert_matches_interpreter(
            'A jar has a count (number).\n'
            'There is a jar called Cookie whose count is 5.\n'
            'Let label be "real".\n'
            'Suppose:\n'
            '  Set Cookie\'s count to 99.\n'
            '  Set label to "fake".\n'
            '  Say "inside:{Cookie\'s count}:{label}".\n'
            'Say "after:{Cookie\'s count}:{label}".\n'
        )

    def test_refuses_unsupported_undo_step_and_snapshot(self) -> None:
        undo_src = (
            'An order has an amount (number).\n'
            'There is an order called First whose amount is 10.\n'
            'Do as a step called "s":\n'
            '  Set First\'s amount to 20.\n'
            'Undo the step called "s".\n'
        )
        with self.assertRaises(UnsupportedSemanticsError):
            emit_c_program(compile_source(undo_src, name="u.english"), "u.english")

        snap_src = (
            'A dial has a reading (number).\n'
            'There is a dial called Gauge whose reading is 0.\n'
            'Let saved be a snapshot of the world.\n'
            'Set Gauge\'s reading to 1.\n'
        )
        with self.assertRaises(UnsupportedSemanticsError):
            emit_c_program(compile_source(snap_src, name="s.english"), "s.english")


if __name__ == "__main__":
    unittest.main()
