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
import stat
import sys
import tempfile
import time
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass, field, fields
from pathlib import Path

from ._loaded import LOADED_AT
from ._proof_key import ProofKeys, Unrepeatable, Watched, settled_order

FOLDER = "ENGLISHSCRIPT_PROOFS"
SECRET = "ENGLISHSCRIPT_PROOF_SECRET"
MAX_ENTRIES = 20_000
MAX_ENTRY = 64_000
MAX_RECORD = 1_000_000
_FORMAT = "2"
_HELD = (
    ("holds", None),
    ("holds (never reached)", "Earlier conditions rule out every path to this sentence."),
    ("holds (never fails)", None),
)
_PARTS = frozenset(("top level", "verb", "value", "reaction", "reactions"))
_KEPT = {"status", "line", "message", "hint", "is_top_level", "uses_real", "proof_condition"}
_SHARED = {
    "assumptions": "an assumption", "contracts": "a contract", "lifecycles": "a lifecycle",
    "kind_lifecycles": "a lifecycle", "currencies": "a currency", "undo_compensators": "a way to undo",
    "undo_written": "a way to undo", "reactions_sym": "a reaction", "reaction_effects": "a reaction",
    "nonlocal_reactions": "a reaction", "keepers_sym": "a Keep sentence", "settled_sym": "a settled rule",
    "authority_rules": "a rule about who may act", "unique_rules": "a rule", "call_edges": "who calls what",
    "marks_made": "which marks are made",
}
_kept = ContextVar("kept_proofs", default=None)
_is_chosen = ContextVar("proof_folder_is_chosen", default=False)
_loaded_at = LOADED_AT


@dataclass
class Reuse:
    """What a proof took from earlier runs, and what it worked out now, with the reason.

    The cautious ones are proved again only because something changed that any part may depend on."""

    reused: list = field(default_factory=list)
    proved: list = field(default_factory=list)
    cautious: list = field(default_factory=list)
    reasons: dict = field(default_factory=dict)
    off: str = None


@dataclass
class Kept:
    """Where proofs are kept for now, and what each proof made meanwhile took from there."""

    open_store: object
    reports: list = field(default_factory=list)


def reuse_of(compiler):
    """Which parts of the last proof of this program were reused and which were proved again: (what, name, line)."""
    return getattr(compiler, "proof_reuse", None) or Reuse(off="Proofs are not being kept.")


def _own_folder():
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA")
    else:
        base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(base) / "englishscript" if base else None


def usual_folder():
    """Where this user's proofs are kept, or None when they are turned off."""
    chosen = os.environ.get(FOLDER)
    if chosen is not None:
        return None if chosen.strip().casefold() in ("", "off", "0", "no") else Path(chosen)
    own = _own_folder()
    return own / "proofs" if own else None


@contextmanager
def _keeping(open_store):
    kept = Kept(open_store) if open_store else None
    token = _kept.set(kept)
    try:
        yield kept
    finally:
        _kept.reset(token)


def kept_proofs(folder=None):
    """Keep and reuse proofs in this folder, or in the user's own, for as long as this lasts."""
    folder = folder or usual_folder()
    return _keeping(folder and (lambda: Store(folder)))


def remembered_proofs(memory):
    """Keep and reuse proofs in this `Memory` alone, for as long as this lasts."""
    return _keeping(lambda: memory)


def no_kept_proofs():
    """Prove everything from the start for as long as this lasts."""
    return _keeping(None)


def is_chosen():
    """Has the command line already chosen where proofs are kept?"""
    return _is_chosen.get()


@contextmanager
def chosen(folder, off=False):
    """Keep proofs where the command line says, or nowhere."""
    token = _is_chosen.set(True)
    try:
        with no_kept_proofs() if off else kept_proofs(folder) as kept:
            yield kept
    finally:
        _is_chosen.reset(token)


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


def _secret():
    """The secret that signs entries. It is never kept beside them, because a shared folder can be written by others."""
    given = os.environ.get(SECRET)
    if given is not None:
        if len(given) < 32:
            raise OSError(f"{SECRET} is shorter than 32 characters")
        return hashlib.sha256(given.encode("utf-8", "surrogatepass")).digest()
    folder = _own_folder()
    if folder is None:
        raise OSError("there is no folder for the secret that signs them")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = folder / "proof-secret"
    if not path.exists():
        _make_secret(folder, path)
    if not _is_private(folder) or not _is_private(path) or os.name != "nt" and path.stat().st_mode & 0o077:
        raise OSError("someone else can read or change the secret that signs them")
    secret = path.read_bytes()
    if len(secret) != 32:
        raise OSError("the secret that signs them is damaged")
    return secret


def _make_secret(folder, path):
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


def _signature(secret, *parts):
    signature = hmac.new(secret, digestmod=hashlib.sha256)
    for part in parts:
        part = part if isinstance(part, bytes) else part.encode("utf-8", "surrogatepass")
        signature.update(b"%d:" % len(part) + part)
    return signature.digest()


@contextmanager
def _sqlite():
    """The database library, which some systems lack. Its faults count as faults of the file."""
    try:
        import sqlite3
    except ImportError:
        raise OSError("this Python has no SQLite") from None
    try:
        yield sqlite3
    except sqlite3.OperationalError as problem:
        raise OSError(str(problem)) from None
    except sqlite3.DatabaseError as problem:
        raise DamagedStore(str(problem)) from None


class DamagedStore(OSError):
    """The file of proofs can't be read as one."""


class Memory:
    """Entries for as long as one process lives."""

    def __init__(self):
        self.secret = secrets.token_bytes(32)
        self.entries = {}

    def sign(self, *parts):
        return _signature(self.secret, *parts)

    def find(self, key):
        return self.entries.get(key)

    def keep(self, entries):
        for key, entry in entries:
            self.entries.pop(key, None)
            self.entries[key] = entry
        for key in list(self.entries)[:max(0, len(self.entries) - MAX_ENTRIES)]:
            del self.entries[key]

    def close(self):
        """There is nothing to close."""


class Store:
    """Signed entries in one bounded file that several runs may use at once."""

    def __init__(self, folder):
        folder = Path(folder)
        self.secret = _secret()
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not _is_private(folder):
            raise OSError("someone else can change the folder")
        path = folder / "proofs.sqlite"
        try:
            self._open(path)
        except DamagedStore:
            self._set_aside(path)
            self._open(path)

    def _open(self, path):
        with _sqlite() as sqlite3:
            self.db = sqlite3.connect(path, timeout=0.5, isolation_level=None)
            try:
                os.chmod(path, 0o600)
                if not _is_private(path):
                    raise OSError("someone else can change the file")
                self.db.execute("CREATE TABLE IF NOT EXISTS proofs "
                                "(name BLOB PRIMARY KEY, body BLOB, mark BLOB, used INTEGER) WITHOUT ROWID")
                self.db.execute("SELECT name, body, mark, used FROM proofs LIMIT 1").fetchone()
            except BaseException:
                self.db.close()
                raise

    @staticmethod
    def _set_aside(path):
        """Take a damaged file out of the way. Nothing in it can be trusted, and it is only a copy of work."""
        for end in ("", "-journal", "-wal", "-shm"):
            path.with_name(path.name + end).unlink(missing_ok=True)

    def sign(self, *parts):
        return _signature(self.secret, *parts)

    def find(self, key):
        name = self.sign("name", key)
        with _sqlite():
            row = self.db.execute("SELECT body, mark FROM proofs WHERE name = ?", (name,)).fetchone()
        if row is None or not all(isinstance(part, bytes) for part in row) or len(row[0]) > MAX_RECORD:
            return None
        return json.loads(row[0]) if hmac.compare_digest(self.sign("entry", name, row[0]), row[1]) else None

    def keep(self, entries):
        now = int(time.time())
        rows = []
        for key, entry in entries:
            name, body = self.sign("name", key), json.dumps(entry, separators=(",", ":")).encode()
            if len(body) <= (MAX_RECORD if key.startswith("last ") else MAX_ENTRY):
                rows.append((name, body, self.sign("entry", name, body), now))
        with _sqlite():
            self._write(rows)

    def _write(self, rows):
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


class LastRun:
    """What the last proof of a program depended on, to say why a part is proved again. It decides no verdict."""

    def __init__(self, store, keys, program, settings):
        self.store = store
        self.name = f"last {program}"
        self.shared, alike = [], {}
        for label, reading in keys.world:
            told = tuple(settled_order(str(part))[0] for part in label)
            alike[told] = alike.get(told, 0) + 1
            self.shared.append((self._words(label), self._mark((*told, alike[told])), self._mark((reading.digest.hexdigest(),))))
        self.shared += [(words, self._mark((words,)), value) for words, value in settings]
        self.verbs = {}
        self.parts = {}
        self.is_cautious = False
        try:
            before = store.find(self.name)
            self.before = before if isinstance(before, dict) and all(
                isinstance(before.get(name), dict) for name in ("shared", "verbs", "parts")) else None
        except (OSError, ValueError):
            self.before = None

    def _mark(self, label):
        return self.store.sign("label", *map(str, label)).hex()[:24]

    @staticmethod
    def _words(label):
        what, name = label[0], label[1].strip("'\"") if len(label) > 1 else ""
        if "\0" in name:
            name = ""
        if what == "compiler":
            return _SHARED.get(name, "something that the whole program shares")
        if what == "file":
            return "a chapter that is used"
        noun = {"kind": "the kind", "choices": "the choices of", "refinement": "the kind of value",
                "variable": "the variable"}[what]
        return f"{noun} {name}" if name else "a kind that the compiler makes"

    def why_again(self, about, part, key):
        """Why is there nothing to reuse for this part?"""
        self.is_cautious = False
        mark = self._mark(about[:2])
        if part is None:
            return "it uses something that can't be compared with an earlier run"
        digests = {self._mark(label): (label, self._mark((reading.digest.hexdigest(),))) for label, reading in part.verbs}
        own = self._mark((part.own,)) if about[0] != "verb" and about[0] != "value" and part.own else ""
        self.verbs.update((verb, digest) for verb, (_, digest) in digests.items())
        self.parts[mark] = [self.store.sign("name", key).hex()[:24], own, 0]
        if self.before is None:
            return "no earlier proof of this program is kept here"
        changed = self._changed(digests, about)
        earlier = self.before["parts"].get(mark)
        if earlier is None:
            return "it is new"
        if own and earlier[1] != own:
            changed.insert(0, "it changed")
        if changed:
            self.is_cautious = not any(words == "it changed" or words.startswith('"') for words in changed)
            more = len(changed) - 3
            return "; ".join(changed[:3]) + (f"; and {more} more" if more > 0 else "")
        if not earlier[2]:
            return "it was not fully proved last time, or its evidence is of a kind that is not kept"
        if earlier[0] != self.parts[mark][0]:
            return "an earlier part of this proof turned out differently"
        return "its evidence was removed or damaged"

    def _changed(self, digests, about):
        shared, verbs = self.before["shared"], self.before["verbs"]
        changed = [f"{words} changed" if mark in shared else f"{words} is new"
                   for words, mark, digest in self.shared if shared.get(mark) != digest]
        if len(shared) > len(self.shared):
            changed.append("something that the whole program shares was removed")
        for mark, (label, digest) in digests.items():
            if verbs.get(mark) != digest:
                name = label[1].split("'")[3] if label[1].count("'") > 3 else "a verb"
                itself = about[0] in ("verb", "value") and name == about[1]
                changed.append("it changed" if itself else f'"{name}" {"changed" if mark in verbs else "is new"}')
        return list(dict.fromkeys(sorted(changed, key=lambda words: words != "it changed")))

    def held(self, about):
        self.parts[self._mark(about[:2])][2] = 1

    def entry(self):
        return self.name, {"shared": {mark: digest for _, mark, digest in self.shared},
                           "verbs": self.verbs, "parts": self.parts}


class Repeats:
    """The proof of one program, taking what it can from earlier runs."""

    def __init__(self, verifier, store, digest):
        compiler = verifier.compiler
        self.store = store
        self.digest = digest
        self.reuse = Reuse()
        limits = _limits(verifier)
        self.keys = ProofKeys(compiler, (_FORMAT, digest, sys.version, limits))
        self.last = LastRun(store, self.keys, str(compiler.main.path or compiler.main.file), (
            ("the compiler", f"{_FORMAT} {digest}"), ("the version of Python", sys.version),
            ("a limit of the prover", limits)))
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

    @staticmethod
    def _is_troubled(verifier):
        return bool(verifier.rule_broken or verifier._lifecycle_failed_lines or verifier._authority_failed_lines)

    def prove(self, verifier, what, name, line, roots, work):
        about = what, name, getattr(line, "number", None)
        try:
            part = self.keys.part(what, roots) if what in _PARTS else None
        except Exception:
            part = None
        key, places, troubled = None, {}, self._is_troubled(verifier)
        if part is not None:
            places = {id(value): place for place, value in enumerate(part.met)}
            said = [places[id(result.line)] for result in verifier.results if id(result.line) in places]
            key = f"{part.key} {said} {troubled}"
        why = self.last.why_again(about, part, key)
        entry = self._found(key, part.met) if part is not None else None
        if entry is not None:
            results, rules = entry
            verifier.results.extend(results)
            for text in rules:
                verifier.rule_checked.setdefault(text, True)
            self.reuse.reused.append(about)
            self.last.held(about)
            return
        self.reuse.proved.append(about)
        self.reuse.reasons[about] = why
        if self.last.is_cautious:
            self.reuse.cautious.append(about)
        before = len(verifier.results)
        verifier.rule_checked.touched = {}
        with self.view.at_work() if part is not None else nullcontext():
            work()
        if part is not None and not self.view._beyond:
            entry = self._entry(verifier, verifier.results[before:], places, troubled)
            if entry is not None:
                self.fresh.append((key, entry))
                self.last.held(about)

    def _entry(self, verifier, results, places, troubled):
        """What to keep of a part, or None unless all of it holds."""
        rules = verifier.rule_checked.touched
        if self._is_troubled(verifier) != troubled or not all(rules.values()):
            return None
        marks = [self._rule_mark(text) for text in rules]
        if not all(mark in self.rules for mark in marks):
            return None
        kept = []
        for result in results:
            said = result.message, result.hint
            plain = all(getattr(result, spec.name) == spec.default for spec in fields(result) if spec.name not in _KEPT)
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
        except (OSError, ValueError, LookupError, TypeError):
            return None

    def finish(self):
        """Keep what was proved now, unless the compiler itself was edited meanwhile."""
        if _compiler_digest() == self.digest:
            self.store.keep([*self.fresh, self.last.entry()])


def _repeats(verifier, kept):
    """The store and the earlier proofs that this proof may use, or the reason that it can use none."""
    compiler = verifier.compiler
    if getattr(compiler, "ui_promises", ()) or getattr(compiler, "group_loop_specs", ()):
        return None, None, "Promises about pages and about groups are always proved again."
    store = None
    try:
        digest = _compiler_digest()
        if digest is None:
            return None, None, "The compiler was edited while it was running."
        store = kept.open_store()
        return store, Repeats(verifier, store, digest), None
    except Exception as problem:
        verifier.compiler = compiler
        if store is not None:
            store.close()
        why = problem if isinstance(problem, (OSError, Unrepeatable)) else f"a fault in the compiler ({problem!r})"
        return None, None, f"Proofs can't be kept here: {why}."


@contextmanager
def repeating(verifier):
    """Let this proof take what it can from earlier runs. Whatever goes wrong with the store, the proof goes on."""
    kept, compiler = _kept.get(), verifier.compiler
    if kept is None:
        yield
        return
    store, repeats, off = _repeats(verifier, kept)
    verifier.repeats = repeats
    compiler.proof_reuse = repeats.reuse if repeats is not None else Reuse(off=off)
    kept.reports.append(compiler.proof_reuse)
    try:
        yield
        if repeats is not None:
            try:
                repeats.finish()
            except OSError:
                pass
    finally:
        verifier.compiler = compiler
        if store is not None:
            store.close()


def explained(kept):
    """What was reused and what was proved again, as sentences."""
    if kept is None:
        return ["Every proof was made from the start."]
    said, lines = set(), []
    for report in kept.reports:
        if report.off:
            lines.append(report.off)
            continue
        for about in (*report.reused, *report.proved):
            if about[:2] in said:
                continue
            said.add(about[:2])
            what, name, line = about
            title = f'{name}, line {line}' if name and line else name or what
            if about in report.reasons:
                lines.append(f"{title}: proved again, because {report.reasons[about]}.")
            else:
                lines.append(f"{title}: reused. Its evidence was made for exactly the sentences that it depends on now.")
    return list(dict.fromkeys(lines)) or ["Nothing was proved."]
