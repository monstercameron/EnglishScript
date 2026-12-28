"""Proving a project again and again while it is edited, with what still fits kept in memory.

Each check reads and compiles the whole project, so nothing about the old text is trusted. Only the proofs of parts
whose every input is the same are taken from memory (`_proof_cache`), and only from this session."""
from __future__ import annotations

import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .lexer import EnglishError
from ._proof_cache import Memory, Reuse, explained, remembered_proofs


@dataclass
class Checked:
    """What one version of the project proves, or why it can't be read."""

    version: int
    proved: tuple = None
    error: EnglishError = None
    reuse: Reuse = None
    explained: tuple = ()
    files: tuple = ()

    @property
    def counts(self):
        reuse = self.reuse or Reuse()
        return {"checked": len(reuse.proved), "reused": len(reuse.reused), "checked to be safe": len(reuse.cautious)}


class Session:
    """The checks of one open project. Only the newest version that was asked for is ever shown."""

    def __init__(self, folder=None, name=None):
        self.folder = folder
        self.name = name
        self.memory = Memory()
        self.latest = None
        self._asked = 0
        self._lock = threading.Lock()
        self._proving = threading.Lock()

    def ask(self):
        """Take a number for a new version. Every check with a lower one is now out of date."""
        with self._lock:
            self._asked += 1
            self.latest = None
            return self._asked

    def is_current(self, version):
        with self._lock:
            return version == self._asked

    def check(self, source, read=None, version=None):
        """Prove this text of the project. Returns None when a newer version was asked for meanwhile."""
        version = self.ask() if version is None else version
        with self._proving:
            if not self.is_current(version):
                return None
            found = self._prove(source, read, version)
        with self._lock:
            if version != self._asked:
                return None
            self.latest = found
            return found

    def _prove(self, source, read, version):
        from .compiler import prove_source

        with remembered_proofs(self.memory) as kept:
            try:
                proved = prove_source(source, self.folder, self.name, read)
            except EnglishError as error:
                return Checked(version, error=error, explained=("The project can't be read, so nothing is proved.",))
        files = tuple(sorted({str(unit.path) for unit in _units(proved[2].main) if unit.path}))
        reuse = kept.reports[0] if kept.reports else None
        return Checked(version, proved, None, reuse, tuple(explained(kept)), files)


def _units(main):
    seen, waiting = {}, [main]
    while waiting:
        unit = waiting.pop()
        if id(unit) not in seen:
            seen[id(unit)] = unit
            waiting.extend(unit.uses)
    return seen.values()


def _stamps(files):
    found = {}
    for file in files:
        try:
            told = Path(file).stat()
            found[file] = told.st_mtime_ns, told.st_size
        except OSError:
            found[file] = None
    return found


def _wait_for_change(before, folder):
    while True:
        time.sleep(0.3)
        now = _stamps(_watched_files(before, folder))
        changed = sorted(file for file in now if now[file] != before.get(file))
        if changed:
            return changed


def _watched_files(known, folder):
    return {*known, *map(str, Path(folder).resolve().glob("*.english"))}


def watch(path, explain=False, wait=_wait_for_change, out=print):
    """Prove the project now and after every change to its files, until it is stopped."""
    from .__main__ import prove_file

    path = Path(path)
    session = Session(path.parent, str(path))
    files = {str(path.resolve())}
    status = 0
    while True:
        stamps = _stamps(_watched_files(files, path.parent))
        try:
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            out(f"I can't read {path}. I'll try again when it changes.")
            found, status = None, 1
        else:
            found = session.check(source)
        if found is not None and found.error is not None:
            print("\n" + found.error.render(str(path)), file=sys.stderr)
            status = 1
        elif found is not None:
            files |= set(found.files)
            status = prove_file(str(path), source, path.parent, proved=found.proved)
            counts = found.counts
            out(f"\n{counts['checked']} checked, {counts['reused']} reused, "
                f"{counts['checked to be safe']} of those checked only to be safe.")
        if explain and found is not None:
            for sentence in found.explained:
                out(f"  {sentence}")
        sys.stdout.flush()
        try:
            changed = wait(stamps, path.parent)
        except KeyboardInterrupt:
            return status
        if not changed:
            return status
        out("\nChanged: " + ", ".join(Path(file).name for file in changed) + ".")
