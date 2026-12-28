"""What a program run by the sandbox library may do, and how long it may go on."""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
import os
import sys
import time

from .lexer import EnglishError


MOST_STEPS = 1_000_000
MOST_OUTPUT = 200_000
MOST_NESTING = 3
MOST_SECONDS = 20
MOST_WAITING = 60
MOST_BITS = 100_000
MOST_LENGTH = 5_000_000

ALLOWED = {name: frozenset(operations.split()) for name, operations in {
    "calculus": "value_and_derivative value_symbolic_derivative value_approximate_slope "
                "value_symbolic_antiderivative value_approximate_definite_integral "
                "value_approximate_partial_derivative value_simulated_value",
    "decisions": "verb_request_approval verb_resolve_the_decision verb_take_the_decision",
    "dynamics": "value_resulting_position value_resulting_velocity value_boundary_crossing "
                "value_simulated_boundary_crossing",
    "page": "value_current_route value_current_theme value_memory value_pixel verb_clear_the_mount verb_close "
            "verb_describe_the_page verb_download verb_draw_the_row verb_fill verb_forget verb_go verb_go_back "
            "verb_load_fonts verb_mount verb_move_the_pen verb_open verb_paint verb_remember verb_shade "
            "verb_title_the_page verb_trace",
    "sandbox": "value_drafted_change value_explanation value_lengthened_program value_lint_report "
               "value_proof_report value_run_output value_run_status value_section_outline value_trial_inputs "
               "value_trial_result value_trial_terms value_triable_verbs value_unproved_output",
    "system": "value_base64 value_decoded_base64 value_file_extension value_file_stem value_filename "
              "value_parent_folder value_path value_sha256 verb_make_the_folder",
    "vulkan": "verb_save",
}.items()}

_REFUSED_EVENTS = frozenset((
    "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.startfile", "subprocess.Popen", "socket.connect",
    "socket.getaddrinfo", "socket.bind", "socket.sendto", "os.mkdir", "os.remove", "os.rename", "os.rmdir",
    "os.truncate", "shutil.rmtree", "webbrowser.open",
))


class Stopped(BaseException):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


class _Budget:
    def __init__(self):
        self.steps = MOST_STEPS
        self.output = MOST_OUTPUT
        self.deadline = time.thread_time() + MOST_SECONDS
        self.latest = time.monotonic() + MOST_WAITING
        self.depth = 0
        self.calls = 0
        self.shelf = None


CURRENT = ContextVar("englishscript_sandbox", default=None)
_hooked = []


def _live():
    budget = CURRENT.get()
    return budget if budget is not None and budget.depth else None


def active():
    return _live() is not None


def shelf():
    budget = _live()
    return None if budget is None else budget.shelf


def _on_the_shelf(path):
    lent = shelf()
    if lent is None:
        return False
    home, real = os.path.realpath(lent), os.path.realpath(path)
    return real == home or real.startswith(home + os.sep)


def may_read_chapter(path):
    return str(path).endswith(".english") and _on_the_shelf(path)


def require(library, operation):
    if operation not in ALLOWED.get(library, ()):
        words = operation.split("_", 1)[1].replace("_", " ")
        raise EnglishError(f'A program run by the sandbox cannot use "{words}" from the {library} library.',
                           stage="run", recoverable=True)


def _late(budget):
    if time.thread_time() > budget.deadline:
        raise Stopped(f"The sandbox stopped this program after {MOST_SECONDS} seconds of work.")
    if time.monotonic() > budget.latest:
        raise Stopped(f"The sandbox stopped this program {MOST_WAITING} seconds after it began.")


def step():
    budget = _live()
    if budget is None:
        return
    budget.steps -= 1
    if budget.steps < 0:
        raise Stopped(f"The sandbox stopped this program after {MOST_STEPS:,} steps.")
    if not budget.steps & 1023:
        _late(budget)


def wrote(text):
    budget = _live()
    if budget is None:
        return
    budget.output -= len(text) + 1
    if budget.output < 0:
        raise Stopped(f"The sandbox stopped this program after {MOST_OUTPUT:,} characters of output.")


def _watch_time(frame, event, arg):
    budget = _live()
    if budget is not None:
        budget.calls += 1
        if not budget.calls & 1023:
            _late(budget)
    return None


def _installed(path):
    real = os.path.realpath(path)
    homes = (sys.prefix, sys.base_prefix, sys.exec_prefix, os.path.dirname(__file__))
    return any(real.startswith(os.path.realpath(home) + os.sep) or real == os.path.realpath(home) for home in homes)


def _guard(event, args):
    if _live() is None:
        return
    if event == "open":
        path, mode = args[0], args[1] or ""
        if not isinstance(path, (str, bytes)):
            return
        path = os.fsdecode(path)
        if "__pycache__" in path:
            return
        flags = args[2] if isinstance(args[2], int) else 0
        writing = any(letter in mode for letter in "wax+") or flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)
        if not writing and (_installed(path) or may_read_chapter(path)):
            return
    elif event in ("os.listdir", "os.scandir"):
        path = os.fsdecode(args[0]) if isinstance(args[0], (str, bytes)) else "."
        if path in sys.path or _installed(path) or _on_the_shelf(path):
            return
    elif event not in _REFUSED_EVENTS or (args and "__pycache__" in str(args[0])):
        return
    raise EnglishError("A program run by the sandbox cannot reach files, the network or other programs.",
                       stage="run", recoverable=False)


@contextmanager
def sealed(lent=None):
    budget = _live()
    token = None
    if budget is None:
        if not _hooked:
            sys.addaudithook(_guard)
            _hooked.append(True)
        budget = _Budget()
        budget.shelf = lent
        token = CURRENT.set(budget)
    if budget.depth >= MOST_NESTING:
        raise Stopped(f"The sandbox runs a program inside a program only {MOST_NESTING} deep.")
    budget.depth += 1
    tracing = sys.gettrace()
    sys.settrace(_watch_time)
    try:
        yield
    finally:
        sys.settrace(tracing)
        budget.depth -= 1
        if token is not None:
            CURRENT.reset(token)


_UNWATCHED = nullcontext()


def turn(world):
    return _watched_turn(world) if world.sandboxed else _UNWATCHED


@contextmanager
def _watched_turn(world):
    outermost = not active()
    try:
        with sealed(world.sandbox_shelf):
            yield
    except Stopped as stop:
        if not outermost:
            raise
        raise EnglishError(stop.message, stage="run", recoverable=True) from None
