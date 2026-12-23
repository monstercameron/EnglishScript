from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from englishscript._thread_status import render_thread_status, runtime_thread_status
from englishscript.native.report import render_performance_report


class RuntimeThreadStatusTests(unittest.TestCase):
    def test_legacy_gil_interpreter_is_distinct_from_free_threaded_runtime(self):
        status = runtime_thread_status(gil_query=lambda: True, free_threaded_build=0)
        self.assertEqual(status["status"], "legacy_gil")
        self.assertFalse(status["free_threaded_build"])
        self.assertTrue(status["gil_enabled"])
        rendered = render_thread_status(status)
        self.assertIn("Legacy GIL interpreter", rendered)
        self.assertIn("GIL enabled", rendered)
        self.assertNotIn("Warning:", rendered)

    def test_free_threaded_runtime_with_gil_disabled(self):
        status = runtime_thread_status(gil_query=lambda: False, free_threaded_build=1)
        self.assertEqual(status["status"], "free_threaded_active")
        self.assertTrue(status["free_threaded_build"])
        self.assertFalse(status["gil_enabled"])
        self.assertIsNone(status["warning"])
        self.assertIn("GIL disabled", render_thread_status(status))

    def test_free_threaded_build_that_currently_has_gil_enabled_warns_without_attributing_import(self):
        status = runtime_thread_status(gil_query=lambda: True, free_threaded_build=True)
        self.assertEqual(status["status"], "free_threaded_gil_enabled")
        self.assertIn("may have re-enabled it", status["warning"])
        self.assertIn("Warning:", render_thread_status(status))

    def test_free_threaded_build_without_query_is_reported_unknown(self):
        status = runtime_thread_status(gil_query=lambda: None, free_threaded_build="1")
        self.assertEqual(status["status"], "free_threaded_state_unknown")
        self.assertIsNone(status["gil_enabled"])
        self.assertNotIn("Warning:", render_thread_status(status))

    def test_undetected_build_and_query_remain_unknown(self):
        status = runtime_thread_status(gil_query=lambda: None, free_threaded_build="unavailable")
        self.assertEqual(status["status"], "runtime_state_unknown")
        self.assertIsNone(status["free_threaded_build"])
        self.assertIsNone(status["gil_enabled"])
        self.assertIn("GIL state unavailable", render_thread_status(status))
        self.assertEqual(json.loads(json.dumps(status)), status)

    def test_host_report_does_not_claim_native_parallelism(self):
        module = SimpleNamespace(functions=[SimpleNamespace(blocks=[], params=[])])
        status = runtime_thread_status(gil_query=lambda: True, free_threaded_build=False)
        with patch("englishscript._thread_status.runtime_thread_status", return_value=status):
            report = render_performance_report(module, backend="c11", optimize="O0")
        self.assertIn("Python host threading", report)
        self.assertIn("Legacy GIL interpreter", report)
        self.assertIn("Thread dispatch is off in this Python process", report)

    def test_runtime_detection_uses_standard_runtime_surfaces(self):
        fake_sys = SimpleNamespace(_is_gil_enabled=lambda: False)
        with patch("englishscript._thread_status.sys", fake_sys), \
                patch("englishscript._thread_status.sysconfig.get_config_var", return_value=1):
            status = runtime_thread_status()
        self.assertEqual(status["status"], "free_threaded_active")

    def test_native_performance_cli_includes_host_thread_status(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            source = folder / "sample.english"
            emitted = folder / "sample.c"
            source.write_text('Say "Hello, world!"\n', encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-m", "englishscript", "native", str(source),
                 "--emit-source", str(emitted), "--report-perf"],
                cwd=root, capture_output=True, text=True, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(emitted.is_file())
            self.assertIn("Python host threading", result.stdout)
            self.assertIn("Thread dispatch is off in this Python process", result.stdout)


if __name__ == "__main__":
    unittest.main()
