from __future__ import annotations

import sys
import sysconfig


def runtime_thread_status(*, gil_query=None, free_threaded_build=None) -> dict:
    if gil_query is None:
        gil_query = getattr(sys, "_is_gil_enabled", None)
    if free_threaded_build is None:
        try:
            free_threaded_build = sysconfig.get_config_var("Py_GIL_DISABLED")
        except Exception:
            free_threaded_build = None
        if free_threaded_build is None and sys.implementation.name == "cpython" and sys.version_info[:2] < (3, 13):
            free_threaded_build = False

    enabled = None
    if callable(gil_query):
        try:
            value = gil_query()
            enabled = value if isinstance(value, bool) else None
        except Exception:
            enabled = None
    elif isinstance(gil_query, bool):
        enabled = gil_query

    if isinstance(free_threaded_build, str):
        normalized = free_threaded_build.strip().casefold()
        if normalized in {"1", "true", "yes"}:
            free_threaded_build = True
        elif normalized in {"0", "false", "no", ""}:
            free_threaded_build = False
        else:
            free_threaded_build = None
    elif isinstance(free_threaded_build, int) and not isinstance(free_threaded_build, bool):
        free_threaded_build = bool(free_threaded_build)
    elif not isinstance(free_threaded_build, bool):
        free_threaded_build = None

    warning = None
    if free_threaded_build is False:
        status = "legacy_gil" if enabled is not False else "inconsistent_runtime"
    elif free_threaded_build is True:
        if enabled is False:
            status = "free_threaded_active"
        elif enabled is True:
            status = "free_threaded_gil_enabled"
            warning = (
                "This free-threaded-capable build currently has the GIL enabled. "
                "An imported extension or runtime option may have re-enabled it."
            )
        else:
            status = "free_threaded_state_unknown"
    else:
        status = "runtime_state_unknown"

    return {
        "status": status,
        "free_threaded_build": free_threaded_build,
        "gil_enabled": enabled,
        "warning": warning,
        "thread_dispatch": False,
    }


def render_thread_status(status=None) -> str:
    result = runtime_thread_status() if status is None else status
    status_name = result["status"]
    if status_name == "legacy_gil":
        state = ("Legacy GIL interpreter. GIL enabled." if result["gil_enabled"] is not False else
                 "Legacy GIL interpreter. Runtime reports the GIL disabled.")
    elif status_name == "free_threaded_active":
        state = "Free-threaded-capable interpreter. GIL disabled."
    elif status_name == "free_threaded_gil_enabled":
        state = "Free-threaded-capable interpreter. GIL enabled."
    elif status_name == "free_threaded_state_unknown":
        state = "Free-threaded-capable interpreter. GIL state unavailable."
    elif status_name == "inconsistent_runtime":
        state = "Legacy interpreter metadata. Runtime reports the GIL disabled."
    else:
        gil = ("GIL enabled." if result["gil_enabled"] is True else
               "GIL disabled." if result["gil_enabled"] is False else
               "GIL state unavailable.")
        state = f"Free-threaded support unknown. {gil}"
    lines = ["Python host threading", f"- {state}"]
    if result.get("warning"):
        lines.append(f"- Warning: {result['warning']}")
    lines.append("- Thread dispatch is off in this Python process.")
    return "\n".join(lines)
