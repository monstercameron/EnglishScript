import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_file


class DynamicsLibraryTests(unittest.TestCase):
    def compile_and_run(self, source, simulated=False):
        with tempfile.TemporaryDirectory() as directory:
            entry = Path(directory) / "main.english"
            entry.write_text(source, encoding="utf-8")
            program = compile_file(entry)
            output = []
            program.run(out=output.append, simulated=simulated)
            return output

    def test_public_values_keep_exact_measure_dimensions(self):
        output = self.compile_and_run('''Use the dynamics library.
Let the point be the resulting position from 2 metres with 3 metres per second under 4 metres per second per second for 1 second.
Let the pace be the resulting velocity from 3 metres per second under 4 metres per second per second for 1 second.
Say "{the point} metres and {the pace} metres per second".
''')
        self.assertEqual(output, ["7 metres and 7 metres per second"])

    def test_explicit_loop_snapshots_assignments_and_waits(self):
        output = self.compile_and_run('''Use the dynamics library.
Let the acceleration (acceleration) be 0 metres per second per second.
Let the position (length) be 0 metres.
Let the velocity (speed) be 1 metre per second.
Let the elapsed time (time) be 0 seconds.
Repeat 2 times:
  Let the next position be the resulting position from the position with the velocity under the acceleration for 1 second.
  Let the next velocity be the resulting velocity from the velocity under the acceleration for 1 second.
  Together as one change:
    Set the position to the next position.
    Set the velocity to the next velocity.
  Add 1 second to the elapsed time.
  Say "{the elapsed time}: {the position} metres".
  Wait for 1 second.
''', simulated=True)
        self.assertEqual(output, ["1 second: 1 metres", "2 seconds: 2 metres"])

    def test_wrong_measure_is_rejected_at_compile_time(self):
        with self.assertRaisesRegex(EnglishError, "length of time"):
            self.compile_and_run('''Use the dynamics library.
Let the bad position be the resulting position from 2 seconds with 3 metres per second under 4 metres per second per second for 1 second.
''')

    def test_crossing_detects_two_roots_inside_a_step(self):
        output = self.compile_and_run('''Use the dynamics library.
Let the deceleration (acceleration) be 0 metres per second per second - 2 metres per second per second.
If the boundary crossing of 0.5 metres from 0 metres with 2 metres per second under the deceleration for 2 seconds is yes:
  Say "crossed".
Otherwise:
  Say "missed".
''')
        self.assertEqual(output, ["crossed"])

    def test_crossing_detects_a_tangent_at_the_turning_point(self):
        output = self.compile_and_run('''Use the dynamics library.
Let the deceleration (acceleration) be 0 metres per second per second - 2 metres per second per second.
If the boundary crossing of 1 metre from 0 metres with 2 metres per second under the deceleration for 2 seconds is yes:
  Say "reached".
Otherwise:
  Say "missed".
''')
        self.assertEqual(output, ["reached"])

    def test_crossing_rejects_a_boundary_beyond_the_interior_extremum(self):
        output = self.compile_and_run('''Use the dynamics library.
Let the deceleration (acceleration) be 0 metres per second per second - 2 metres per second per second.
If the boundary crossing of 2 metres from 0 metres with 2 metres per second under the deceleration for 2 seconds is yes:
  Say "crossed".
Otherwise:
  Say "missed".
''')
        self.assertEqual(output, ["missed"])

    def test_duration_is_bounded_at_run_time(self):
        with self.assertRaisesRegex(EnglishError, "cannot exceed 24 hours"):
            self.compile_and_run('''Use the dynamics library.
Let the result be the resulting velocity from 0 metres per second under 0 metres per second per second for 25 hours.
''')


if __name__ == "__main__":
    unittest.main()
