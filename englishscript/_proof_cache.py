"""Verdicts kept between runs, so that an edit proves again only the parts that it can change.

Only a part whose every promise holds is kept. A refusal, a doubt or a limit that was reached is always worked out
again. An entry is found by its key (`_proof_key`) and signed with a secret of this computer's user, so one that was
changed, copied from elsewhere or made by another version of the prover counts as missing."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import stat
import sys
import tempfile
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path

from ._proof_key import ProofKeys, Unrepeatable, Watched

SETTING = "ENGLISHSCRIPT_PROOFS"
MAX_ENTRIES = 20_000
MAX_ENTRY = 64_000
_FORMAT = "1"
_HELD = (
    ("holds", None),
    ("holds (never reached)", "Earlier conditions rule out every path to this sentence."),
    ("holds (never fails)", None),
)
_folder = ContextVar("proof_folder", default=None)
_loaded_at = time.time_ns()


@dataclass
class Reuse:
    """What a proof took from earlier runs, and what it worked out now."""

    reused: list = field(default_factory=list)
    proved: list = field(default_factory=list)
    off: str = None


def reuse_of(compiler):
    """Which parts of the last proof of this program were reused and which were proved again: (what, name, line)."""
    return getattr(compiler, "proof_reuse", None) or Reuse(off="Proofs are not being kept.")


def usual_folder():
    """Where this user's proofs are kept, or None when they are turned off."""
    chosen = os.environ.get(SETTING)
    if chosen is not None:
        return None if chosen.strip().casefold() in ("", "off", "0", "no") else Path(chosen)
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA")
    else:
        base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(base) / "englishscript" / "proofs" if base else None


@contextmanager
def kept_proofs(folder=None):
    """Keep and reuse proofs in this folder, or in the user's own, for as long as this lasts."""
    token = _folder.set(folder or usual_folder())
    try:
        yield
    finally:
        _folder.reset(token)


def _compiler_digest():
    """A digest of the compiler's own source, or None when a file has changed since it was loaded."""
    digest = hashlib.sha256()
    home = Path(__file__).resolve().parent
    for path in sorted(home.rglob("*.py")):
        if path.stat().st_mtime_ns >= _loaded_at:
            return None
        data = path.read_bytes()
        digest.update(f"{path.relative_to(home).as_posix()}\0{len(data)}\0".encode())
        digest.update(data)
    return digest.hexdigest()


def _limits(verifier):
    from . import _quantified, _satisfiable, prover

    return (f"{prover.MAX_PATHS} {verifier.path_budget} {prover.MAX_UNKNOWNS} {prover.MOST_ROWS} "
            f"{_quantified.MAX_FINITE_QUANTIFIER_ITEMS} {_satisfiable.MAX_SPLITS} {verifier.check_rules} "
            f"{sorted(verifier.promise_assumptions)}")


def _is_private(path):
    """Is this a real folder or file that only this user can change?"""
    if os.name == "nt":
        return not path.is_symlink()
    found = path.lstat()
    return not stat.S_ISLNK(found.st_mode) and found.st_uid == os.getuid() and not found.st_mode & 0o022


class Store:
    """Signed entries in one bounded file that several runs may use at once."""

    def __init__(self, folder):
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not _is_private(folder):
            raise OSError("Someone else can change the folder of proofs.")
        self.secret = self._read_secret(folder)
        path = folder / "proofs.sqlite"
        self.db = sqlite3.connect(path, timeout=0.5, isolation_level=None)
        try:
            os.chmod(path, 0o600)
            if not _is_private(path):
                raise OSError("Someone else can change the file of proofs.")
            self.db.execute("CREATE TABLE IF NOT EXISTS proofs "
                            "(name BLOB PRIMARY KEY, body BLOB, mark BLOB, used INTEGER) WITHOUT ROWID")
        except BaseException:
            self.db.close()
            raise

    @staticmethod
    def _read_secret(folder):
        path = folder / "secret"
        if not path.exists():
            handle, made = tempfile.mkstemp(dir=folder)
            try:
                with os.fdopen(handle, "wb") as out:
                    out.write(secrets.token_bytes(32))
                try:
                    os.link(made, path)
                except FileExistsError:
                    pass
            finally:
                os.unlink(made)
        if not _is_private(path) or os.name != "nt" and path.stat().st_mode & 0o077:
            raise OSError("Someone else can read the secret that signs proofs.")
        secret = path.read_bytes()
        if len(secret) != 32:
            raise OSError("The secret that signs proofs is damaged.")
        return secret

    def sign(self, *parts):
        signature = hmac.new(self.secret, digestmod=hashlib.sha256)
        for part in parts:
            part = part if isinstance(part, bytes) else part.encode("utf-8", "surrogatepass")
            signature.update(b"%d:" % len(part) + part)
        return signature.digest()

    def find(self, key):
        name = self.sign("name", key)
        row = self.db.execute("SELECT body, mark FROM proofs WHERE name = ?", (name,)).fetchone()
        if row is None or not all(isinstance(part, bytes) for part in row) or len(row[0]) > MAX_ENTRY:
            return None
        return json.loads(row[0]) if hmac.compare_digest(self.sign("entry", name, row[0]), row[1]) else None

    def keep(self, entries):
        now = int(time.time())
        rows = []
        for key, entry in entries:
            name, body = self.sign("name", key), json.dumps(entry, separators=(",", ":")).encode()
            if len(body) <= MAX_ENTRY:
                rows.append((name, body, self.sign("entry", name, body), now))
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.executemany("INSERT OR REPLACE INTO proofs VALUES (?, ?, ?, ?)", rows)
            extra = self.db.execute("SELECT COUNT(*) FROM proofs").fetchone()[0] - MAX_ENTRIES
            if extra > 0:
                self.db.execute("DELETE FROM proofs WHERE name IN (SELECT name FROM proofs ORDER BY used LIMIT ?)",
                                (extra + MAX_ENTRIES // 10,))
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def close(self):
        self.db.close()


class Settled(dict):
    """Whether each rule has been kept so far. It remembers which rules were looked at."""

    def __init__(self, values):
        super().__init__(values)
        self.touched = {}

    def setdefault(self, text, value=None):
        self.touched[text] = self.touched.get(text, True) and value
        return super().setdefault(text, value)

    def __setitem__(self, text, value):
        self.touched[text] = self.touched.get(text, True) and value
        super().__setitem__(text, value)

    def update(self, values):
        for text, value in values.items():
            self[text] = value


class Repeats:
    """The proof of one program, taking what it can from earlier runs."""

    def __init__(self, verifier, store, digest):
        compiler = verifier.compiler
        self.store = store
        self.digest = digest
        self.reuse = compiler.proof_reuse = Reuse()
        self.keys = ProofKeys(compiler, (_FORMAT, digest, sys.version, _limits(verifier)))
        self.rules = {self._rule_mark(rule.text): rule.text for rule in self._rules(compiler)}
        self.fresh = []
        self.view = verifier.compiler = Watched(compiler, self.keys.allowed)
        verifier.rule_checked = Settled(verifier.rule_checked)

    @staticmethod
    def _rules(compiler):
        for kind in compiler.kinds.values():
            yield from (*kind.rules, *kind.history_rules)
        yield from compiler.unique_rules

    def _rule_mark(self, text):
        return self.store.sign("rule", text).hex()

    def prove(self, verifier, what, name, line, roots, work):
        about = what, name, getattr(line, "number", None)
        try:
            key, met = self.keys.part(what, roots)
        except Unrepeatable:
            key = None
        if key is not None:
            places = {id(value): place for place, value in enumerate(met)}
            said = [places[id(result.line)] for result in verifier.results if id(result.line) in places]
            troubled = bool(verifier.rule_broken or verifier._lifecycle_failed_lines
                            or verifier._authority_failed_lines)
            key = f"{key} {said} {troubled}"
            entry = self._found(key, met)
            if entry is not None:
                results, rules = entry
                verifier.results.extend(results)
                for text in rules:
                    verifier.rule_checked.setdefault(text, True)
                self.reuse.reused.append(about)
                return
        before = len(verifier.results)
        verifier.rule_checked.touched = {}
        with self.view.at_work():
            work()
        self.reuse.proved.append(about)
        if key is not None and not self.view._beyond:
            entry = self._entry(verifier, verifier.results[before:], places, troubled)
            if entry is not None:
                self.fresh.append((key, entry))

    def _entry(self, verifier, results, places, troubled):
        """What to keep of a part, or None unless all of it holds."""
        rules = verifier.rule_checked.touched
        now_troubled = bool(verifier.rule_broken or verifier._lifecycle_failed_lines
                            or verifier._authority_failed_lines)
        if now_troubled != troubled or not all(rules.values()):
            return None
        marks = [self._rule_mark(text) for text in rules]
        if not all(mark in self.rules for mark in marks):
            return None
        kept = []
        for result in results:
            said = result.message, result.hint
            plain = (result.counterexample, result.transcript, result.rule_text, result.teach, result.col,
                     result.width) == (None,) * 6 and not result.assumptions and not result.declassifications
            place, cond = places.get(id(result.line)), result.proof_condition
            if (result.status != "holds" or said not in _HELD or not plain or place is None
                    or cond is not None and id(cond) not in places):
                return None
            kept.append([place, _HELD.index(said), int(result.is_top_level), int(result.uses_real),
                         None if cond is None else places[id(cond)]])
        return {"results": kept, "rules": marks}

    def _found(self, key, met):
        from .prover import ProofResult

        try:
            entry = self.store.find(key)
            if entry is None:
                return None
            results = []
            for place, said, top, real, cond in entry["results"]:
                message, hint = _HELD[said]
                results.append(ProofResult("holds", met[place], message, hint=hint, is_top_level=bool(top),
                                           uses_real=bool(real), proof_condition=None if cond is None else met[cond]))
            return results, [self.rules[mark] for mark in entry["rules"]]
        except (sqlite3.Error, OSError, ValueError, LookupError, TypeError):
            return None

    def finish(self):
        """Keep what was proved now, unless the compiler itself was edited meanwhile."""
        if self.fresh and _compiler_digest() == self.digest:
            self.store.keep(self.fresh)


@contextmanager
def repeating(verifier):
    """Let this proof take what it can from earlier runs. Whatever goes wrong with the store, the proof goes on."""
    folder, compiler = _folder.get(), verifier.compiler
    verifier.repeats = store = None
    if folder is None:
        yield
        return
    if getattr(compiler, "ui_promises", ()) or getattr(compiler, "group_loop_specs", ()):
        compiler.proof_reuse = Reuse(off="Promises about pages and about groups are always proved again.")
        yield
        return
    try:
        digest = _compiler_digest()
        if digest is None:
            compiler.proof_reuse = Reuse(off="The compiler was edited while it was running.")
        else:
            store = Store(folder)
            verifier.repeats = Repeats(verifier, store, digest)
    except (sqlite3.Error, OSError, Unrepeatable) as problem:
        compiler.proof_reuse = Reuse(off=f"Proofs can't be kept here: {problem}.")
    try:
        yield
        if verifier.repeats is not None:
            try:
                verifier.repeats.finish()
            except (sqlite3.Error, OSError):
                pass
    finally:
        verifier.compiler = compiler
        if store is not None:
            store.close()
