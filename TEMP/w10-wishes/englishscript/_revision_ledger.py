from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path
import tempfile
import textwrap
from contextlib import contextmanager

from ._revision import (
    _contract_is_intact,
    _runner_for,
    _valid_implementation,
)
from .pgre import verify_candidate_rewrite


_VERSION = 2
_MAX_REVISIONS = 10_000


class RevisionLedgerError(ValueError):
    pass


def _canonical(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _source_hash(source: str) -> str:
    return hashlib.sha256(textwrap.dedent(source).strip().encode("utf-8")).hexdigest()


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("The revision ledger contains a duplicate field.")
        result[key] = value
    return result


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


class RevisionLedger:
    def __init__(self, path, *, secret=None, minimum_epoch=0):
        self.path = Path(path)
        if secret is not None and not isinstance(secret, (str, bytes)):
            raise TypeError("The revision ledger secret must be text or bytes.")
        if not _is_int(minimum_epoch) or minimum_epoch < 0:
            raise ValueError("The minimum revision ledger epoch must be a nonnegative integer.")
        self.secret = secret.encode("utf-8") if isinstance(secret, str) else secret
        self.minimum_epoch = minimum_epoch
        self._loaded_epoch = None

    def load(self, world) -> None:
        try:
            self._load(world)
        except RevisionLedgerError:
            raise
        except Exception as error:
            raise RevisionLedgerError(f"The revision ledger could not be loaded: {error}") from None

    def _load(self, world) -> None:
        if not self.path.exists():
            if self.minimum_epoch > world.code_epoch:
                raise RevisionLedgerError("The revision ledger is missing and is older than the configured minimum epoch.")
            self._loaded_epoch = world.code_epoch
            return
        from ._revision import revision_slots_are_intact
        if not revision_slots_are_intact(world):
            raise RevisionLedgerError("The live revision slots are not intact before loading the ledger.")
        try:
            raw = self.path.read_text(encoding="utf-8")
            document = json.loads(raw, object_pairs_hook=_unique_object)
            payload = self._decode(document, world)
        except (OSError, UnicodeError, json.JSONDecodeError, TypeError, KeyError, ValueError) as error:
            raise RevisionLedgerError(f"The revision ledger could not be loaded: {error}") from None

        staged = {}
        from .pgre import VerbSlot
        for verb_id, slot in world.revisions.items():
            entry = payload["slots"][verb_id]
            original = slot.revisions.get(1, {}).get("implementation")
            if not _valid_implementation(slot, original):
                raise RevisionLedgerError(f'The compiled original for "{verb_id}" is not intact.')
            if entry["initial_sha256"] != original.candidate_sha256:
                raise RevisionLedgerError(f'The compiled original for "{verb_id}" does not match the revision ledger.')
            rebuilt = VerbSlot(verb_id, slot.sealed_contract, {}, entry["active"])
            for revision_id_text, body_record in entry["revisions"].items():
                revision_id = int(revision_id_text)
                source = body_record["source"]
                type_prelude = body_record["type_prelude"]
                if revision_id == 1 and body_record["sha256"] != entry["initial_sha256"]:
                    raise RevisionLedgerError(f'The original body for "{verb_id}" does not match its sealed identity.')
                checked, error = verify_candidate_rewrite(rebuilt, source, type_prelude=type_prelude)
                if error is not None or checked is None or not _valid_implementation(rebuilt, checked):
                    raise RevisionLedgerError(f'The revision ledger candidate for "{verb_id}" revision {revision_id} did not pass verification.')
                if checked.candidate_sha256 != body_record["sha256"]:
                    raise RevisionLedgerError(f'The revision ledger candidate for "{verb_id}" revision {revision_id} has a mismatched hash.')
                invoke = _runner_for(rebuilt.sealed_contract, checked, type_prelude)
                record = {"implementation": checked, "invoke": invoke, "type_prelude": type_prelude}
                rebuilt.revisions[revision_id] = record
                from ._revision import register_verified_revision
                if not register_verified_revision(rebuilt, revision_id, checked, invoke, type_prelude=type_prelude):
                    raise RevisionLedgerError(f'The revision ledger candidate for "{verb_id}" could not be registered.')
            staged[verb_id] = rebuilt

        previous_revisions = world.revisions
        world.revisions = staged
        from ._revision import bind_revision_slot
        for slot in staged.values():
            if not bind_revision_slot(world, slot):
                world.revisions = previous_revisions
                raise RevisionLedgerError(f'The revision ledger candidate for "{slot.verb_id}" could not be bound to this world.')
        world.pending_swaps.clear()
        world.code_epoch = payload["epoch"]
        self._loaded_epoch = payload["epoch"]

    def commit(self, world, swaps) -> None:
        try:
            with self._exclusive_lock():
                if self._loaded_epoch is None:
                    if self.path.exists():
                        raise RevisionLedgerError("Load the existing revision ledger before committing.")
                    self._loaded_epoch = world.code_epoch
                if self.path.exists():
                    document = json.loads(self.path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object)
                    disk_payload = self._decode(document, world)
                    if disk_payload["epoch"] != self._loaded_epoch:
                        raise RevisionLedgerError("The revision ledger changed in another session; reload it before committing.")
                elif self._loaded_epoch != world.code_epoch:
                    raise RevisionLedgerError("The revision ledger file disappeared; reload it before committing.")
                self._commit(world, swaps)
        except RevisionLedgerError:
            raise
        except Exception as error:
            raise RevisionLedgerError(f"The revision ledger could not be committed: {error}") from None

    def _commit(self, world, swaps) -> None:
        from ._revision import revision_record_is_intact

        swaps = tuple(swaps)
        if any(not isinstance(item, tuple) or len(item) != 2 for item in swaps):
            raise ValueError("Revision swaps must be (verb_id, revision_id) pairs.")
        if len({verb_id for verb_id, _ in swaps}) != len(swaps):
            raise ValueError("A revision commit may contain only one swap per verb.")
        if self._loaded_epoch is None:
            self._loaded_epoch = world.code_epoch
        if world.code_epoch != self._loaded_epoch:
            raise ValueError("The revision ledger is stale; reload it before committing.")

        slots = {}
        for verb_id, slot in world.revisions.items():
            if not _contract_is_intact(slot.sealed_contract):
                raise ValueError(f'The sealed contract for "{verb_id}" is damaged.')
            active = slot.active_rev
            for swap_verb, revision_id in swaps:
                if swap_verb == verb_id:
                    if not _is_int(revision_id) or revision_id not in slot.revisions:
                        raise ValueError(f'The requested revision for "{verb_id}" does not exist.')
                    active = revision_id
            revisions = {}
            for revision_id, record in sorted(slot.revisions.items()):
                if not _is_int(revision_id) or not isinstance(record, dict):
                    raise ValueError(f'The revision record for "{verb_id}" is malformed.')
                implementation = record.get("implementation")
                if not revision_record_is_intact(slot, revision_id, record):
                    raise ValueError(f'The revision record for "{verb_id}" revision {revision_id} is not verified.')
                type_prelude = record.get("type_prelude", "")
                if not isinstance(type_prelude, str):
                    raise ValueError(f'The type prelude for "{verb_id}" revision {revision_id} is malformed.')
                checked, error = verify_candidate_rewrite(slot, implementation.source, type_prelude=type_prelude)
                if error is not None or checked is None or not _valid_implementation(slot, checked):
                    raise ValueError(f'The revision record for "{verb_id}" revision {revision_id} could not be reproved.')
                revisions[str(revision_id)] = {
                    "sha256": checked.candidate_sha256,
                    "source": checked.source,
                    "type_prelude": type_prelude,
                }
            if active not in slot.revisions:
                raise ValueError(f'The active revision for "{verb_id}" does not exist.')
            slots[verb_id] = {
                "active": active,
                "initial_sha256": slot.revisions[1]["implementation"].candidate_sha256,
                "revisions": revisions,
            }

        for verb_id, _ in swaps:
            if verb_id not in world.revisions:
                raise ValueError(f'No revision slot is registered for "{verb_id}".')

        payload = {
            "contracts": {verb_id: slot.sealed_contract.contract_sha256 for verb_id, slot in sorted(world.revisions.items())},
            "epoch": world.code_epoch + len(swaps),
            "slots": slots,
            "version": _VERSION,
        }
        document = self._seal(payload)
        self._atomic_write(_canonical(document) + b"\n")
        self._loaded_epoch = payload["epoch"]

    def _decode(self, document, world):
        if not isinstance(document, dict) or set(document) != {"contracts", "epoch", "slots", "version", "authentication", "sha256"}:
            raise ValueError("The revision ledger has an unsupported shape.")
        payload = {key: document[key] for key in ("contracts", "epoch", "slots", "version")}
        if document["version"] != _VERSION or not _is_int(document["version"]):
            raise ValueError("The revision ledger version is unsupported.")
        if not _is_int(document["epoch"]) or document["epoch"] < 0:
            raise ValueError("The revision ledger epoch is malformed.")
        if not isinstance(document["sha256"], str) or not self._seal_matches(payload, document["authentication"], document["sha256"]):
            raise ValueError("The revision ledger seal does not match its contents.")
        if document["epoch"] < world.code_epoch:
            raise ValueError("The revision ledger is stale relative to the active world.")
        if document["epoch"] < self.minimum_epoch:
            raise ValueError("The revision ledger is older than the configured minimum epoch.")
        contracts = document["contracts"]
        slots = document["slots"]
        if not isinstance(contracts, dict) or not isinstance(slots, dict):
            raise ValueError("The revision ledger slots are malformed.")
        if set(contracts) != set(world.revisions) or set(slots) != set(world.revisions):
            raise ValueError("The revision ledger does not match the registered verbs.")
        for verb_id, slot in world.revisions.items():
            if not _contract_is_intact(slot.sealed_contract) or contracts[verb_id] != slot.sealed_contract.contract_sha256:
                raise ValueError(f'The sealed contract for "{verb_id}" does not match the revision ledger.')
            entry = slots[verb_id]
            if not isinstance(entry, dict) or set(entry) != {"active", "initial_sha256", "revisions"}:
                raise ValueError(f'The revision ledger entry for "{verb_id}" is malformed.')
            if not _is_int(entry["active"]) or not isinstance(entry["initial_sha256"], str) or not isinstance(entry["revisions"], dict):
                raise ValueError(f'The revision ledger entry for "{verb_id}" is malformed.')
            parsed_ids = []
            for revision_id, body in entry["revisions"].items():
                if not isinstance(revision_id, str) or not revision_id.isdecimal() or str(int(revision_id)) != revision_id or int(revision_id) < 1:
                    raise ValueError(f'The revision ledger has a malformed revision ID for "{verb_id}".')
                if not isinstance(body, dict) or set(body) != {"sha256", "source", "type_prelude"} or not isinstance(body["source"], str) or not isinstance(body["sha256"], str) or not isinstance(body["type_prelude"], str):
                    raise ValueError(f'The revision ledger body for "{verb_id}" is malformed.')
                if _source_hash(body["source"]) != body["sha256"]:
                    raise ValueError(f'The revision ledger body for "{verb_id}" has a mismatched hash.')
                parsed_ids.append(int(revision_id))
            if len(parsed_ids) > _MAX_REVISIONS:
                raise ValueError(f'The revision ledger history for "{verb_id}" exceeds the supported limit.')
            ordered_ids = sorted(parsed_ids)
            if not ordered_ids or ordered_ids[0] != 1 or any(right != left + 1 for left, right in zip(ordered_ids, ordered_ids[1:])) or entry["active"] not in parsed_ids:
                raise ValueError(f'The revision ledger history for "{verb_id}" is incomplete.')
        return payload

    def _seal(self, payload):
        document = dict(payload)
        if self.secret is None:
            document["authentication"] = "unkeyed-sha256"
            document["sha256"] = hashlib.sha256(_canonical(payload)).hexdigest()
        else:
            document["authentication"] = "hmac-sha256"
            document["sha256"] = hmac.new(self.secret, _canonical(payload), hashlib.sha256).hexdigest()
        return document

    def _seal_matches(self, payload, authentication, given):
        wanted_authentication = "hmac-sha256" if self.secret is not None else "unkeyed-sha256"
        expected = self._seal(payload)
        return (
            authentication == wanted_authentication
            and expected["authentication"] == wanted_authentication
            and given == expected["sha256"]
        )

    @contextmanager
    def _exclusive_lock(self):
        lock_path = self.path.with_name(self.path.name + ".lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with open(lock_path, "a+b") as stream:
            stream.seek(0, os.SEEK_END)
            if stream.tell() == 0:
                stream.write(b"0")
                stream.flush()
            stream.seek(0)
            if os.name == "nt":
                import msvcrt
                try:
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError:
                    raise RevisionLedgerError("Another session is committing this revision ledger.") from None
                try:
                    yield
                finally:
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                try:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    raise RevisionLedgerError("Another session is committing this revision ledger.") from None
                try:
                    yield
                finally:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

    def _atomic_write(self, contents: bytes) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.path.parent, prefix=f".{self.path.name}.", suffix=".tmp", delete=False) as stream:
                temp_path = Path(stream.name)
                stream.write(contents)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_path, self.path)
        finally:
            if temp_path is not None and temp_path.exists():
                temp_path.unlink()
