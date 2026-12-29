import asyncio
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from englishscript import EnglishError, compile_source, prove_source
from englishscript.describe import build_certificate, render_certificate
from englishscript.native.ir import UnsupportedSemanticsError, lower_program


VEHICLE_PROGRAM = """Use the dynamics library.
A vehicle has a position (approximate length), a velocity (approximate speed) and an acceleration (acceleration).
Let brakes be 0.
Let crossing position (approximate length) be 0 metres.
Continuously for each vehicle:
  Its position changes at its velocity.
  Its velocity changes at its acceleration.
Whenever a vehicle's position becomes more than 20 metres:
  Set crossing position to the vehicle's position.
  Set the vehicle's acceleration to -6 metres per second per second.
  Add 1 to brakes.
There is a vehicle called Car whose position is 0 metres, whose velocity is 10 metres per second and whose acceleration is 0 metres per second per second.
Simulate every vehicle for 4 seconds with a step of 0.01 seconds.
Say brakes.
Say crossing position shown in metres.
Say Car's position shown in metres.
Say Car's velocity shown in metres per second.
Say Car's acceleration shown in metres per second per second.
"""


def run(source):
    output = []
    compile_source(source).run(output.append)
    return output


class ContinuousSyntaxGoalTests(unittest.TestCase):
    def test_a_rate_that_reads_another_thing_is_refused(self):
        source = """Use the dynamics library.
A pump has a push (speed).
There is a pump called Main whose push is 2 metres per second.
A vehicle has a position (approximate length).
Continuously for each vehicle:
  Its position changes at Main's push.
"""
        with self.assertRaisesRegex(EnglishError, "can read only that vehicle's own properties"):
            compile_source(source)

    def test_vehicle_braking_simulation_and_cli(self):
        output = run(VEHICLE_PROGRAM)
        self.assertEqual(output[0], "1")
        self.assertAlmostEqual(float(output[1].split()[0]), 20.0, places=6)
        self.assertAlmostEqual(float(output[2].split()[0]), 28.0, places=5)
        self.assertAlmostEqual(float(output[3].split()[0]), -2.0, places=5)
        self.assertEqual(output[4], "-6 metres per second per second")

        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "vehicle.english"
            script.write_text(VEHICLE_PROGRAM, encoding="utf-8")
            env = dict(os.environ)
            env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
            completed = subprocess.run(
                [sys.executable, "-m", "englishscript", str(script)],
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            lines = completed.stdout.strip().splitlines()
            self.assertEqual(lines, output)

    def test_shared_clock_cross_car_read_and_write_matches_closed_form(self):
        source = """Use the dynamics library.
A vehicle has a position (approximate length), a velocity (approximate speed) and an acceleration (acceleration).
Let seen (approximate length) be 0 metres.
Continuously for each vehicle:
  Its position changes at its velocity.
  Its velocity changes at its acceleration.
There is a vehicle called Alpha whose position is 0 metres, whose velocity is 10 metres per second and whose acceleration is 0 metres per second per second.
There is a vehicle called Beta whose position is 0 metres, whose velocity is 4 metres per second and whose acceleration is 2 metres per second per second.
Whenever Alpha's position becomes more than 20 metres:
  Set seen to Beta's position.
  Set Alpha's acceleration to -6 metres per second per second.
  Set Beta's acceleration to 0 metres per second per second.
Simulate every vehicle for 4 seconds with a step of 0.01 seconds.
Say seen shown in metres.
Say Alpha's position shown in metres.
Say Beta's position shown in metres.
"""
        output = run(source)
        self.assertAlmostEqual(float(output[0].split()[0]), 12.0, places=5)
        self.assertAlmostEqual(float(output[1].split()[0]), 28.0, places=5)
        self.assertAlmostEqual(float(output[2].split()[0]), 28.0, places=5)

    def test_simultaneous_crossings_run_in_creation_order(self):
        source = """Use the dynamics library.
A vehicle has a position (approximate length), a velocity (approximate speed) and an acceleration (acceleration).
Continuously for each vehicle:
  Its position changes at its velocity.
  Its velocity changes at its acceleration.
Whenever a vehicle's position becomes more than 20 metres:
  Say the vehicle.
  Set the vehicle's acceleration to -6 metres per second per second.
There is a vehicle called First whose position is 0 metres, whose velocity is 10 metres per second and whose acceleration is 0 metres per second per second.
There is a vehicle called Second whose position is 0 metres, whose velocity is 10 metres per second and whose acceleration is 0 metres per second per second.
Simulate every vehicle for 4 seconds with a step of 0.01 seconds.
"""
        self.assertEqual(run(source), ["First", "Second"])

    def test_removed_thing_leaves_and_new_thing_joins_shared_clock(self):
        removed = """Use the dynamics library.
A vehicle has a position (approximate length), a velocity (approximate speed) and an acceleration (acceleration).
Continuously for each vehicle:
  Its position changes at its velocity.
  Its velocity changes at its acceleration.
There is a vehicle called Alpha whose position is 0 metres, whose velocity is 10 metres per second and whose acceleration is 0 metres per second per second.
There is a vehicle called Beta whose position is 0 metres, whose velocity is 5 metres per second and whose acceleration is 0 metres per second per second.
Whenever Alpha's position becomes more than 20 metres:
  Remove Alpha.
Simulate every vehicle for 4 seconds with a step of 0.01 seconds.
Say Beta's position shown in metres.
"""
        self.assertAlmostEqual(float(run(removed)[0].split()[0]), 20.0, places=5)

        created = """Use the dynamics library.
A vehicle has a position (approximate length), a velocity (approximate speed) and an acceleration (acceleration).
Continuously for each vehicle:
  Its position changes at its velocity.
  Its velocity changes at its acceleration.
There is a vehicle called Alpha whose position is 0 metres, whose velocity is 10 metres per second and whose acceleration is 0 metres per second per second.
Whenever Alpha's position becomes more than 20 metres:
  Set Alpha's acceleration to -6 metres per second per second.
  There is a new vehicle called "Spawned" whose position is 0 metres, whose velocity is 5 metres per second and whose acceleration is 0 metres per second per second.
Simulate every vehicle for 4 seconds with a step of 0.01 seconds.
For each vehicle:
  Say the vehicle.
  Say the vehicle's position shown in metres.
"""
        output = run(created)
        self.assertEqual(output[0], "Alpha")
        self.assertAlmostEqual(float(output[1].split()[0]), 28.0, places=5)
        self.assertEqual(output[2], "Spawned")
        self.assertAlmostEqual(float(output[3].split()[0]), 10.0, places=5)

    def test_single_vehicle_simulation_leaves_other_vehicle_untouched(self):
        source = """Use the dynamics library.
A vehicle has a position (approximate length), a velocity (approximate speed) and an acceleration (acceleration).
Continuously for each vehicle:
  Its position changes at its velocity.
  Its velocity changes at its acceleration.
Whenever a vehicle's position becomes more than 20 metres:
  Set the vehicle's acceleration to -6 metres per second per second.
There is a vehicle called Fast whose position is 0 metres, whose velocity is 10 metres per second and whose acceleration is 0 metres per second per second.
There is a vehicle called Slow whose position is 0 metres, whose velocity is 2 metres per second and whose acceleration is 0 metres per second per second.
Simulate Fast for 4 seconds with step 0.01 seconds.
Say Slow's position shown in metres.
Simulate every vehicle for 1 second with a step of 0.01 seconds.
Say Slow's position shown in metres.
"""
        output = run(source)
        self.assertAlmostEqual(float(output[0].split()[0]), 0.0, places=6)
        self.assertAlmostEqual(float(output[1].split()[0]), 2.0, places=6)


class ContinuousDimensionTests(unittest.TestCase):
    def test_dimension_mismatch_in_rate_equation_is_refused_with_both_dimensions(self):
        source = """Use the dynamics library.
A vehicle has a position (approximate length), a velocity (approximate speed) and an acceleration (acceleration).
Continuously for each vehicle:
  Its position changes at its acceleration.
"""
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        message = caught.exception.message
        self.assertIn("speed", message)
        self.assertIn("acceleration", message)

    def test_threshold_dimension_mismatch_is_refused(self):
        source = """Use the dynamics library.
A vehicle has a position (approximate length).
Whenever a vehicle's position becomes more than 20 seconds:
  Say "bad".
"""
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_non_time_duration_or_step_is_refused(self):
        base = """Use the dynamics library.
A vehicle has a position (approximate length) and a velocity (approximate speed).
Continuously for each vehicle:
  Its position changes at its velocity.
"""
        with self.assertRaisesRegex(EnglishError, "length of time"):
            compile_source(base + "Simulate every vehicle for 4 metres with a step of 0.01 seconds.\n")
        with self.assertRaisesRegex(EnglishError, "length of time"):
            compile_source(base + "Simulate every vehicle for 4 seconds with a step of 0.01 metres.\n")


class ContinuousCrossingAndZenoTests(unittest.TestCase):
    def test_whenever_threshold_reuses_standard_reaction_outside_simulate(self):
        source = """Use the dynamics library.
A vehicle has a position (approximate length) and an acceleration (acceleration).
Whenever a vehicle's position becomes more than 20 metres:
  Set the vehicle's acceleration to -6 metres per second per second.
There is a vehicle called Car whose position is 0 metres and whose acceleration is 0 metres per second per second.
Set Car's position to 25 metres.
Say Car's acceleration shown in metres per second per second.
"""
        self.assertEqual(run(source), ["-6 metres per second per second"])

    def test_same_side_crossing_inside_one_step_is_detected_and_resets_once(self):
        source = """Use the dynamics library.
A ball has a height (approximate length), a velocity (approximate speed) and an acceleration (acceleration).
Let hits be 0.
Continuously for each ball:
  Its height changes at its velocity.
  Its velocity changes at its acceleration.
Whenever a ball's height becomes more than 0.1 metres:
  Add 1 to hits.
  Set the ball's acceleration to 0 metres per second per second.
There is a ball called B whose height is 0 metres, whose velocity is 1 metre per second and whose acceleration is -4 metres per second per second.
Simulate every ball for 0.5 seconds with a step of 0.5 seconds.
Say hits.
Say B's height shown in metres.
"""
        output = run(source)
        self.assertEqual(output[0], "1")
        self.assertGreater(float(output[1].split()[0]), 0.1)

    def test_endpoint_strict_vs_inclusive_boundary(self):
        strict = """Use the dynamics library.
A vehicle has a position (approximate length) and a velocity (approximate speed).
Let hits be 0.
Continuously for each vehicle:
  Its position changes at its velocity.
Whenever a vehicle's position becomes more than 20 metres:
  Add 1 to hits.
There is a vehicle called Car whose position is 0 metres and whose velocity is 10 metres per second.
Simulate Car for 2 seconds with a step of 0.25 seconds.
Say hits.
"""
        inclusive = strict.replace("more than 20 metres", "at least 20 metres")
        self.assertEqual(run(strict), ["0"])
        self.assertEqual(run(inclusive), ["1"])

    def test_zeno_chattering_ends_with_recoverable_error(self):
        source = """Use the dynamics library.
A particle has a position (approximate length) and a velocity (approximate speed).
Continuously for each particle:
  Its position changes at its velocity.
Whenever a particle's position becomes more than 1 metre:
  Set the particle's velocity to -1 metre per second.
Whenever a particle's position becomes less than 1 metre:
  Set the particle's velocity to 1 metre per second.
There is a particle called P whose position is 0 metres and whose velocity is 1 metre per second.
Try:
  Simulate every particle for 2 seconds with a step of 0.01 seconds.
If that fails:
  Say "zeno caught".
Say P's position shown in metres.
"""
        output = run(source)
        self.assertEqual(output[0], "zeno caught")
        self.assertAlmostEqual(float(output[1].split()[0]), 0.0, places=6)

    def test_unresolved_tangent_crossing_is_an_error(self):
        source = """Use the dynamics library.
A ball has a height (approximate length), a velocity (approximate speed) and an acceleration (acceleration).
Continuously for each ball:
  Its height changes at its velocity.
  Its velocity changes at its acceleration.
Whenever a ball's height becomes more than 0.125 metres:
  Set the ball's acceleration to 0 metres per second per second.
There is a ball called B whose height is 0 metres, whose velocity is 1 metre per second and whose acceleration is -4 metres per second per second.
Simulate every ball for 0.5 seconds with a step of 0.5 seconds.
"""
        with self.assertRaisesRegex(EnglishError, "could not be ruled out") as caught:
            run(source)
        self.assertTrue(caught.exception.recoverable)


class ContinuousWatcherAndOrderTests(unittest.TestCase):
    def test_adjective_and_changes_watchers_on_continuous_fields_are_refused(self):
        adj_watch = """Use the dynamics library.
A vehicle has a position (approximate length) and a velocity (approximate speed).
A vehicle is fast when its velocity is more than 20 metres per second.
Continuously for each vehicle:
  Its position changes at its velocity.
  Its velocity changes at 5 metres per second per second.
Whenever a vehicle becomes fast:
  Say "fast".
Simulate every vehicle for 5 seconds with a step of 0.01 seconds.
"""
        with self.assertRaisesRegex(EnglishError, "continuously changing"):
            compile_source(adj_watch)

        change_watch = """Use the dynamics library.
A vehicle has a position (approximate length) and a velocity (approximate speed).
Continuously for each vehicle:
  Its position changes at its velocity.
Whenever a vehicle's position changes:
  Say "moved".
Simulate every vehicle for 1 second with a step of 0.01 seconds.
"""
        with self.assertRaisesRegex(EnglishError, "continuously changing"):
            compile_source(change_watch)

    def test_keep_and_history_rules_on_continuous_fields_are_refused(self):
        keep_field = """Use the dynamics library.
A vehicle has a position (approximate length), a velocity (approximate speed) and a doubled (approximate length).
Continuously for each vehicle:
  Its position changes at its velocity.
Keep each vehicle's doubled as its position * 2.
Simulate every vehicle for 1 second with a step of 0.01 seconds.
"""
        with self.assertRaisesRegex(EnglishError, "Keep"):
            compile_source(keep_field)

        keep_adj = """Use the dynamics library.
A vehicle has a position (approximate length) and a velocity (approximate speed).
A vehicle can be far.
Continuously for each vehicle:
  Its position changes at its velocity.
Keep each vehicle far when its position is more than 10 metres.
Simulate every vehicle for 1 second with a step of 0.01 seconds.
"""
        with self.assertRaisesRegex(EnglishError, "Keep"):
            compile_source(keep_adj)

        history_prop = """EnglishScript 1.24.
Use the dynamics library.
A vehicle has a level (real).
A vehicle's level may never decrease.
Continuously for each vehicle:
  Its level changes at 1 / 1 second.
Simulate every vehicle for 1 second with a step of 0.01 seconds.
"""
        with self.assertRaisesRegex(EnglishError, "history rule"):
            compile_source(history_prop)

        history_adj = """Use the dynamics library.
A vehicle has a position (approximate length) and a velocity (approximate speed).
A vehicle is fast when its velocity is more than 5 metres per second.
A vehicle is slow when its velocity is less than 2 metres per second.
Once a vehicle is fast, it may never become slow.
Continuously for each vehicle:
  Its position changes at its velocity.
  Its velocity changes at -1 metre per second per second.
Simulate every vehicle for 1 second with a step of 0.01 seconds.
"""
        with self.assertRaisesRegex(EnglishError, "history rule"):
            compile_source(history_adj)

    def test_watchers_written_below_simulate_and_simulate_inside_verb_are_refused(self):
        below_waiting = """Use the dynamics library.
A vehicle has a position (approximate length) and a velocity (approximate speed).
Continuously for each vehicle:
  Its position changes at its velocity.
Simulate every vehicle for 4 seconds with a step of 0.01 seconds.
Whenever a vehicle's position becomes more than 20 metres, after 10 milliseconds of stillness:
  Say "late".
"""
        with self.assertRaisesRegex(EnglishError, "waiting or delayed"):
            compile_source(below_waiting)

        below_adj = """Use the dynamics library.
A vehicle has a position (approximate length) and a velocity (approximate speed).
A vehicle is far when its position is more than 20 metres.
Continuously for each vehicle:
  Its position changes at its velocity.
Simulate every vehicle for 4 seconds with a step of 0.01 seconds.
Whenever a vehicle becomes far:
  Say "far".
"""
        with self.assertRaisesRegex(EnglishError, "continuously changing"):
            compile_source(below_adj)

        inside_verb = """Use the dynamics library.
A vehicle has a position (approximate length) and a velocity (approximate speed).
Continuously for each vehicle:
  Its position changes at its velocity.
To advance vehicles:
  Simulate every vehicle for 4 seconds with a step of 0.01 seconds.
Whenever a vehicle's position becomes more than 20 metres, after 10 milliseconds of stillness:
  Say "late".
"""
        with self.assertRaisesRegex(EnglishError, "waiting or delayed"):
            compile_source(inside_verb)


class ContinuousExactnessAndProverTests(unittest.TestCase):
    def test_exact_field_in_continuously_is_refused_with_helpful_message(self):
        source = """Use the dynamics library.
A vehicle has a position (length) and a velocity (speed).
Continuously for each vehicle:
  Its position changes at its velocity.
"""
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("approximate", caught.exception.message.lower())
        self.assertIn("a position (approximate length)", caught.exception.hint)

    def test_approximate_measure_and_time_prover_rounding_soundness(self):
        cases = (
            (
                "add_length",
                """Use the dynamics library.
Let alpha (approximate length) be 0.1 metres.
Let beta (approximate length) be 0.2 metres.
In every case, alpha + beta is at most 0.3 metres.
If alpha + beta is at most 0.3 metres:
  Say "true".
Otherwise:
  Say "false".
""",
            ),
            (
                "add_time",
                """Use the dynamics library.
Let alpha (approximate time) be 0.1 seconds.
Let beta (approximate time) be 0.2 seconds.
In every case, alpha + beta is at most 0.3 seconds.
If alpha + beta is at most 0.3 seconds:
  Say "true".
Otherwise:
  Say "false".
""",
            ),
            (
                "in_unit",
                """Use the dynamics library.
Let alpha (approximate length) be 0.1 metres.
Let beta (approximate length) be 0.2 metres.
In every case, (alpha + beta) in metres is at most 0.3.
If (alpha + beta) in metres is at most 0.3:
  Say "true".
Otherwise:
  Say "false".
""",
            ),
            (
                "negation",
                """Use the dynamics library.
Let alpha (approximate length) be 0.1 metres.
Let beta (approximate length) be 0.2 metres.
In every case, -(alpha + beta) is at least -0.3 metres.
If -(alpha + beta) is at least -0.3 metres:
  Say "true".
Otherwise:
  Say "false".
""",
            ),
            (
                "exact_mul",
                """Use the dynamics library.
Let alpha (approximate length) be 0.1 metres.
In every case, 3 * alpha is at most 0.3 metres.
If 3 * alpha is at most 0.3 metres:
  Say "true".
Otherwise:
  Say "false".
""",
            ),
            (
                "shown_in",
                """Use the dynamics library.
Let alpha (approximate length) be 0.1 metres.
Let beta (approximate length) be 0.2 metres.
In every case, (alpha + beta) shown in metres is "0.3 metres".
If (alpha + beta) shown in metres is "0.3 metres":
  Say "true".
Otherwise:
  Say "false".
""",
            ),
        )
        for name, source in cases:
            with self.subTest(name):
                runtime_source = "\n".join(
                    line for line in source.splitlines() if not line.startswith("In every case,")
                ) + "\n"
                self.assertEqual(run(runtime_source), ["false"])
                results, _, _ = prove_source(source)
                self.assertGreaterEqual(len(results), 1)
                self.assertTrue(all(r.status != "holds" for r in results))
                if name != "shown_in":
                    self.assertTrue(results[0].uses_real)

        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "approx_round.english"
            script.write_text(cases[0][1], encoding="utf-8")
            env = dict(os.environ)
            env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
            completed = subprocess.run(
                [sys.executable, "-m", "englishscript", "--prove", str(script)],
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            self.assertNotEqual(completed.returncode, 0)
            self.assertNotIn(": holds:", completed.stdout)
            self.assertIn("0 held,", completed.stdout)
            self.assertIn("CAN'T TELL", completed.stdout)

    def test_approximate_values_cannot_reach_exact_sinks_without_rounding(self):
        header = """Use the dynamics library.
Let t (approximate time) be 1 second.
Let d (approximate length) be 10 metres.
Let n (approximate number) be 2.
"""
        refused = (
            ("wait", header + "Wait for t.\n"),
            ("every", header + "Every t until 1 is 1:\n  Say \"x\".\n"),
            ("try_within", header + "Try within t:\n  Say \"x\".\nIf that fails:\n  Say \"y\".\n"),
            ("stillness", header + "A box has a count (number).\nWhenever a box's count changes, after t of stillness:\n  Say \"x\".\n"),
            ("date_shift", header + "Let start be 2026-01-01.\nSay n days after start.\n"),
            ("date_plus_time", header + "Let start be 2026-01-01.\nSay start + t.\n"),
            ("fact_table", header + 'The tiers are rate in that order:\n  "a" from 0 has 10%.\nSay the tiers for "a" at n.\n'),
            ("file_write", header + 'Write t to the file "out.txt".\n'),
            ("from_json", header + 'Say "1" from json as (approximate length).\n'),
            ("to_json", header + "Say the json of d.\n"),
            ("set_of", header + "A bag has some items (set of approximate length).\n"),
            ("map_from", header + "A bag has an index (map from approximate length to text).\n"),
            ("exact_let", header + "Let exact (length) be d.\n"),
            ("exact_eq", header + 'If d = 10 metres:\n  Say "eq".\n'),
            ("in_metres_exact", header + "Let raw (number) be d in metres.\n"),
        )
        for name, source in refused:
            with self.subTest(name), self.assertRaises(EnglishError):
                compile_source(source)

        rounded_out = []
        compile_source(header + """Let exact (length) be d rounded to the nearest 0.01 metres.
Say exact shown in metres.
Wait for (t rounded to the nearest 1 second).
Say "waited".
""").run(rounded_out.append, simulated=True)
        self.assertEqual(rounded_out, ["10 metres", "waited"])

    def test_prover_forgets_simulated_and_reaction_fields_after_simulate(self):
        source = """Use the dynamics library.
A vehicle has a position (approximate length), a velocity (approximate speed) and an acceleration (acceleration).
A log has a count (number).
There is a log called Audit whose count is 0.
Let brakes be 0.
Let constant be 7.
Continuously for each vehicle:
  Its position changes at its velocity.
  Its velocity changes at its acceleration.
Whenever a vehicle's position becomes more than 20 metres:
  Set the vehicle's acceleration to -6 metres per second per second.
  Add 1 to brakes.
  Add 1 to Audit's count.
There is a vehicle called Car whose position is 0 metres, whose velocity is 10 metres per second and whose acceleration is 0 metres per second per second.
Set brakes to 0.
Set Audit's count to 0.
In every case, Car's position is at least 0 metres.
In every case, Car's velocity is at least 5 metres per second.
In every case, brakes is 0.
In every case, Audit's count is 0.
Simulate every vehicle for 4 seconds with a step of 0.01 seconds.
In every case, Car's position is at least 0 metres.
In every case, Car's velocity is at least 5 metres per second.
In every case, brakes is 0.
In every case, Audit's count is 0.
In every case, constant is 7.
"""
        results, _, _ = prove_source(source)
        statuses = [r.status for r in results]
        self.assertEqual(statuses[:4], ["holds", "holds", "holds", "holds"])
        self.assertTrue(results[0].uses_real)
        self.assertEqual(statuses[4:8], ["unknown", "unknown", "unknown", "unknown"])
        self.assertEqual(statuses[8], "holds")

    def test_prover_does_not_claim_simulate_verb_never_fails(self):
        source = """Use the dynamics library.
A vehicle has a position (approximate length) and a velocity (approximate speed).
Continuously for each vehicle:
  Its position changes at its velocity.
To advance vehicles:
  This verb never fails.
  Simulate every vehicle for 1 second with a step of 0.01 seconds.
"""
        results, _, _ = prove_source(source)
        self.assertNotIn("holds", [r.status for r in results])


class ContinuousRollbackAndModesTests(unittest.TestCase):
    def test_mid_simulation_failure_rolls_back_all_records_and_globals(self):
        source = """Use the dynamics library.
A vehicle has a position (approximate length), a velocity (approximate speed) and an acceleration (acceleration).
Let brakes be 0.
Continuously for each vehicle:
  Its position changes at its velocity.
  Its velocity changes at its acceleration.
Whenever a vehicle's position becomes more than 20 metres:
  Set the vehicle's acceleration to -6 metres per second per second.
  Add 1 to brakes.
  If brakes is 2:
    Fail because "second brake failed".
There is a vehicle called Lead whose position is 0 metres, whose velocity is 10 metres per second and whose acceleration is 0 metres per second per second.
There is a vehicle called Trail whose position is 0 metres, whose velocity is 10 metres per second and whose acceleration is 0 metres per second per second.
Try:
  Simulate every vehicle for 4 seconds with a step of 0.01 seconds.
If that fails:
  Say "rolled back".
Say brakes.
Say Lead's position shown in metres.
Say Lead's acceleration shown in metres per second per second.
Say Trail's position shown in metres.
Say Trail's acceleration shown in metres per second per second.
"""
        output = run(source)
        self.assertEqual(output[0], "rolled back")
        self.assertEqual(output[1], "0")
        self.assertAlmostEqual(float(output[2].split()[0]), 0.0, places=6)
        self.assertEqual(output[3], "0 metres per second per second")
        self.assertAlmostEqual(float(output[4].split()[0]), 0.0, places=6)
        self.assertEqual(output[5], "0 metres per second per second")

    def test_rule_violated_mid_simulation_fails_even_if_final_value_returns_within_limit(self):
        source = """Use the dynamics library.
A vehicle has a position (approximate length), a velocity (approximate speed) and an acceleration (acceleration).
A vehicle's position is never more than 25 metres.
Continuously for each vehicle:
  Its position changes at its velocity.
  Its velocity changes at its acceleration.
Whenever a vehicle's position becomes more than 20 metres:
  Set the vehicle's acceleration to -6 metres per second per second.
There is a vehicle called Car whose position is 0 metres, whose velocity is 10 metres per second and whose acceleration is 0 metres per second per second.
Simulate Car for 5 seconds with a step of 0.01 seconds.
"""
        with self.assertRaises(EnglishError) as caught:
            run(source)
        self.assertTrue(caught.exception.recoverable)
        self.assertIn("during simulation", caught.exception.message)
        self.assertIn("not continuously between steps", caught.exception.hint)

        caught_source = source.replace(
            "Simulate Car for 5 seconds with a step of 0.01 seconds.",
            'Try:\n  Simulate Car for 5 seconds with a step of 0.01 seconds.\nIf that fails:\n  Say "rule kept".\nSay Car\'s position shown in metres.\nSay Car\'s acceleration shown in metres per second per second.',
        )
        output = run(caught_source)
        self.assertEqual(output[0], "rule kept")
        self.assertAlmostEqual(float(output[1].split()[0]), 0.0, places=6)
        self.assertEqual(output[2], "0 metres per second per second")

    def test_async_replay_and_native_build_modes(self):
        program = compile_source(VEHICLE_PROGRAM)
        self.assertEqual(program.compiler.replay_barriers, {})
        out_sync = []
        program.run(out_sync.append)
        out_second = []
        program.run(out_second.append)
        self.assertEqual(out_second, out_sync)

        out_async = []
        asyncio.run(program.run_async(out_async.append))
        self.assertEqual(out_async, out_sync)

        timed_source = VEHICLE_PROGRAM + 'Wait for 1 millisecond.\nSay "done".\n'
        out_timed = []
        asyncio.run(compile_source(timed_source).run_async(out_timed.append, simulated=True))
        self.assertEqual(out_timed[:-1], out_sync)
        self.assertEqual(out_timed[-1], "done")

        with self.assertRaises(UnsupportedSemanticsError):
            lower_program(program)

    def car(self, speed="10", trigger="more than 20", reaction='Say "hit".', extra="", kind="", step="0.1"):
        return f"""Use structured English.
Use the dynamics library.
A vehicle has a position (approximate length) and a {kind}velocity (approximate speed).
{extra}Continuously for each vehicle:
  Its position changes at its velocity.
Whenever a vehicle's position becomes {trigger} metres:
  {reaction}
There is a vehicle called Car whose position is 0 metres and whose velocity is {speed} metres per second.
Simulate every vehicle for 5 seconds with a step of {step} seconds.
"""

    def assertRefused(self, source, message):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn(message, caught.exception.message)

    def test_a_private_rate_cannot_reach_a_public_property(self):
        self.assertRefused(self.car(kind="private "), "private data")

    def test_only_the_allowed_verb_may_simulate_a_guarded_property(self):
        self.assertRefused(self.car(extra="Only drive may change a vehicle's position after creation.\n"), 'Only "drive"')

    def test_a_historical_property_cannot_change_continuously(self):
        self.assertRefused("""Use structured English.
Use the dynamics library.
A pot has a historical heat (approximate number).
Continuously for each pot:
  Its heat changes at 1 / 1 second.
""", "historical")

    def test_something_that_stops_exactly_on_a_limit_stays_there(self):
        stop = "Set the vehicle's velocity to 0 metres per second."
        for speed in ("5", "8", "10", "16"):
            for step in ("0.1", "0.05", "0.3"):
                with self.subTest(speed=speed, step=step):
                    output = run(self.car(speed, reaction=stop, step=step) + "Say Car's position shown in metres.\n")
                    self.assertEqual(output, ["20.0 metres"])

    def test_a_certificate_calls_a_simulation_a_calculation(self):
        text = render_certificate(build_certificate(self.car()))
        self.assertIn("[simulation]", text)
        self.assertIn("Physical safety needs tests with the real equipment", text)

    def test_an_optional_measured_property_can_be_declared(self):
        self.assertEqual(run("Use the dynamics library.\nA car has a position (length, if any).\n"
                             "There is a car called Red whose position is nothing.\nSay \"ready\".\n"), ["ready"])

    def test_requires_dynamics_library(self):
        with self.assertRaisesRegex(EnglishError, "Use the dynamics library"):
            compile_source("""A vehicle has a position (number).
Continuously for each vehicle:
  Its position changes at 1.
""")

    def test_a_thing_at_rest_on_its_limit_can_leave_it_and_come_back(self):
        self.assertEqual(run("""Use the dynamics library.
A rocket has a height (approximate length), a climb (approximate speed) and a thrust (acceleration).
Continuously for each rocket:
  Its height changes at its climb.
  Its climb changes at its thrust.
There is a rocket called Sky whose height is 0 metres, whose climb is 0 metres per second and whose thrust is 20 metres per second per second.
Whenever a rocket's height becomes more than 0 metres:
  Say "up".
Whenever a rocket's height becomes at most 0 metres:
  Say "down".
  Set the rocket's climb to 0 metres per second.
  Set the rocket's thrust to 0 metres per second per second.
Simulate every rocket for 1 second with a step of 0.05 seconds.
Say Sky's height rounded to the nearest 0.1 metres.
Set Sky's thrust to -20 metres per second per second.
Simulate every rocket for 5 seconds with a step of 0.05 seconds.
"""), ["up", "10", "down"])

    def test_an_approximate_ratio_rounds_like_any_other_number(self):
        output = run("""Use the dynamics library.
A rocket has a height (approximate length).
There is a rocket called Sky whose height is 7 metres.
Say (Sky's height / (4 metres)) rounded.
Say (Sky's height / (4 metres)) rounded down.
Say (Sky's height / (4 metres)) rounded to 1 decimal place.
""")
        self.assertEqual(output, ["2", "1", "1.8"])

    def test_rounding_an_approximate_length_asks_for_a_step(self):
        with self.assertRaisesRegex(EnglishError, "approximate length") as caught:
            compile_source("""Use the dynamics library.
A rocket has a height (approximate length).
There is a rocket called Sky whose height is 7 metres.
Say Sky's height rounded.
""")
        self.assertIn("rounded to the nearest 0.1 metres", caught.exception.hint)


if __name__ == "__main__":
    unittest.main()
