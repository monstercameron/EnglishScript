from __future__ import annotations

import hashlib
import hmac
import json
import os
import tempfile
import threading
import uuid
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


class DecisionError(ValueError):
    pass


@dataclass(frozen=True)
class Identity:
    issuer: str
    subject: str

    def __post_init__(self):
        if type(self.issuer) is not str or type(self.subject) is not str:
            raise ValueError("an authenticated identity needs text issuer and subject")
        if not self.issuer.strip() or not self.subject.strip():
            raise ValueError("an authenticated identity needs an issuer and subject")


@dataclass(frozen=True)
class DecisionRequest:
    workflow_id: str
    request_id: str
    subject: str
    actor: Identity
    choices: tuple[str, ...]
    prompt: str
    deadline: str
    token: str
    status: str = "pending"
    choice: str | None = None
    answered_by: Identity | None = None
    answered_at: str | None = None


class DecisionStore:
    def __init__(self, directory, secret, authenticate, *, actors=None, clock=None):
        self.directory = Path(directory).resolve()
        if not isinstance(secret, bytes) or len(secret) < 32:
            raise ValueError("the decision key must contain at least 32 bytes")
        if not callable(authenticate):
            raise TypeError("authenticate must be callable")
        self.secret = secret
        self.authenticate = authenticate
        self.actors = dict(actors or {})
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.directory.mkdir(parents=True, exist_ok=True)

    @classmethod
    def for_project(cls, project, secret, authenticate, *, actors=None, clock=None):
        configured = project.settings.get("decision store", ".englishscript/decisions")
        path = Path(configured)
        if path.is_absolute() or ".." in path.parts:
            raise DecisionError("the decision store must stay inside the project")
        root = Path(project.root).resolve()
        destination = (root / path).resolve()
        if not destination.is_relative_to(root):
            raise DecisionError("the decision store must stay inside the project")
        return cls(destination, secret, authenticate, actors=actors, clock=clock)

    @staticmethod
    def _canonical(value):
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    @staticmethod
    def _time(value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("decision times must include a timezone")
        return value.astimezone(timezone.utc)

    def _workflow_path(self, workflow_id):
        try:
            parsed = uuid.UUID(workflow_id)
        except (ValueError, TypeError, AttributeError):
            raise DecisionError("unknown decision workflow") from None
        if str(parsed) != workflow_id:
            raise DecisionError("unknown decision workflow")
        return self.directory / (workflow_id + ".json")

    def _event_signature(self, payload):
        return hmac.new(self.secret, self._canonical(payload).encode("utf-8"), hashlib.sha256).hexdigest()

    def _read(self, path):
        def object_without_duplicates(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate object key")
                result[key] = value
            return result
        try:
            document = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=object_without_duplicates)
        except FileNotFoundError:
            raise DecisionError("unknown decision workflow") from None
        except (OSError, ValueError, RecursionError):
            raise DecisionError("decision history cannot be read") from None
        try:
            if type(document) is not dict or set(document) != {"workflow_id", "events"}:
                raise DecisionError("decision history is not valid")
            workflow_id = document["workflow_id"]
            events = document["events"]
            if type(workflow_id) is not str or workflow_id != path.stem or type(events) is not list or not events:
                raise DecisionError("decision history is not valid")
            previous = "0" * 64
            for sequence, event in enumerate(events, 1):
                if type(event) is not dict or set(event) != {"sequence", "previous", "payload", "signature"}:
                    raise DecisionError("decision history is not valid")
                if (type(event["sequence"]) is not int or event["sequence"] != sequence
                        or type(event["previous"]) is not str or type(event["signature"]) is not str
                        or type(event["payload"]) is not dict):
                    raise DecisionError("decision history is not valid")
                if not self._is_digest(event["signature"]):
                    raise DecisionError("decision history is not valid")
                payload = {"sequence": event["sequence"], "previous": event["previous"], "payload": event["payload"]}
                if (event["previous"] != previous
                        or not hmac.compare_digest(event["signature"], self._event_signature(payload))):
                    raise DecisionError("decision history failed its integrity check")
                self._validate_history_payload(event["payload"], workflow_id, sequence == 1)
                previous = event["signature"]
            self._state(document)
            return document
        except DecisionError:
            raise
        except (TypeError, ValueError, KeyError, AttributeError, OverflowError):
            raise DecisionError("decision history is not valid") from None

    @staticmethod
    def _is_digest(value):
        return (type(value) is str and len(value) == 64
                and all(character in "0123456789abcdef" for character in value))

    @staticmethod
    def _valid_identity_record(value):
        return (type(value) is dict and set(value) == {"issuer", "subject"}
                and type(value["issuer"]) is str and bool(value["issuer"].strip())
                and type(value["subject"]) is str and bool(value["subject"].strip()))

    @classmethod
    def _validate_history_payload(cls, payload, workflow_id, is_first):
        if type(payload) is not dict or type(payload.get("type")) is not str:
            raise DecisionError("decision history is not valid")
        kind = payload["type"]
        if is_first:
            if (kind != "workflow" or set(payload) != {"type", "ast_sha256", "created_at"}
                    or not cls._is_digest(payload["ast_sha256"])):
                raise DecisionError("decision history is not valid")
            cls._valid_history_time(payload["created_at"])
            return
        if kind == "request":
            required = {"type", "workflow_id", "request_id", "request_key", "actor", "subject", "choices",
                        "prompt", "deadline", "nonce", "token_hash"}
            if (set(payload) != required or payload["workflow_id"] != workflow_id
                    or not cls._canonical_uuid(payload["request_id"])
                    or (payload["request_key"] is not None and type(payload["request_key"]) is not str)
                    or not cls._valid_identity_record(payload["actor"])
                    or type(payload["subject"]) is not str or not payload["subject"].strip()
                    or type(payload["choices"]) is not list or not payload["choices"]
                    or any(type(choice) is not str or not choice for choice in payload["choices"])
                    or len(set(payload["choices"])) != len(payload["choices"])
                    or type(payload["prompt"]) is not str or type(payload["nonce"]) is not str
                    or not payload["nonce"] or not cls._is_digest(payload["token_hash"])):
                raise DecisionError("decision history is not valid")
            cls._valid_history_time(payload["deadline"])
            return
        if kind == "response":
            required = {"type", "request_id", "choice", "answered_by", "answered_at", "user_confirmed"}
            if (set(payload) != required or not cls._canonical_uuid(payload["request_id"])
                    or type(payload["choice"]) is not str or not payload["choice"]
                    or not cls._valid_identity_record(payload["answered_by"])
                    or payload["user_confirmed"] is not True):
                raise DecisionError("decision history is not valid")
            cls._valid_history_time(payload["answered_at"])
            return
        if kind == "checkpoint":
            required = {"type", "checkpoint_id", "state", "recorded_at"}
            if (set(payload) != required or type(payload["checkpoint_id"]) is not str
                    or not payload["checkpoint_id"].strip() or type(payload["state"]) is not dict):
                raise DecisionError("decision history is not valid")
            try:
                json.dumps(payload["state"], sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False, allow_nan=False)
            except (TypeError, ValueError, OverflowError):
                raise DecisionError("decision history is not valid") from None
            cls._valid_history_time(payload["recorded_at"])
            return
        if kind in {"timeout", "consumed"}:
            time_key = "expired_at" if kind == "timeout" else "consumed_at"
            if (set(payload) != {"type", "request_id", time_key}
                    or not cls._canonical_uuid(payload["request_id"])):
                raise DecisionError("decision history is not valid")
            cls._valid_history_time(payload[time_key])
            return
        raise DecisionError("decision history contains an unknown event")

    @staticmethod
    def _canonical_uuid(value):
        if type(value) is not str:
            return False
        try:
            return str(uuid.UUID(value)) == value
        except (ValueError, TypeError, AttributeError):
            return False

    @staticmethod
    def _valid_history_time(value):
        if type(value) is not str:
            raise DecisionError("decision history is not valid")
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            raise DecisionError("decision history is not valid") from None
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise DecisionError("decision history is not valid")

    def _write(self, path, document):
        parent = path.parent
        parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(self._canonical(document))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, path)
            if hasattr(os, "O_DIRECTORY"):
                directory_fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)

    def _locked(self, path):
        return _FileLock(path.with_suffix(".lock"))

    def acquire_run_lease(self, workflow_id):
        self._workflow_path(workflow_id)
        lease = _FileLock(self.directory / (workflow_id + ".run.lock"))
        if not lease.acquire(blocking=False):
            raise DecisionError("this workflow is already running")
        return lease

    @staticmethod
    def release_run_lease(lease):
        if lease is not None:
            lease.__exit__(None, None, None)

    def _append(self, document, payload):
        events = document["events"]
        self._validate_history_payload(payload, document["workflow_id"], not events)
        previous = events[-1]["signature"] if events else "0" * 64
        body = {"sequence": len(events) + 1, "previous": previous, "payload": payload}
        events.append({**body, "signature": self._event_signature(body)})

    def _actor(self, value):
        if isinstance(value, str):
            try:
                value = self.actors[value]
            except KeyError:
                raise DecisionError("the named decision maker is not configured by the host") from None
        return self._identity(value)

    @staticmethod
    def _identity(value):
        if isinstance(value, Identity):
            return value
        if type(value) is dict and set(value) == {"issuer", "subject"}:
            issuer, subject = value["issuer"], value["subject"]
            if type(issuer) is str and type(subject) is str:
                try:
                    return Identity(issuer, subject)
                except ValueError:
                    pass
        if type(value) is tuple and len(value) == 2:
            if type(value[0]) is str and type(value[1]) is str:
                try:
                    return Identity(value[0], value[1])
                except ValueError:
                    pass
        raise DecisionError("the response could not be authenticated")

    @staticmethod
    def _state(document):
        requests = {}
        for event in document["events"][1:]:
            payload = event["payload"]
            kind = payload.get("type")
            if kind == "request":
                if payload.get("workflow_id") != document["workflow_id"]:
                    raise DecisionError("decision request does not belong to this workflow")
                if payload["request_id"] in requests:
                    raise DecisionError("decision history contains a repeated request")
                requests[payload["request_id"]] = dict(payload)
            elif kind in ("response", "timeout", "consumed"):
                request_id = payload.get("request_id")
                request = requests.get(request_id)
                expected = (("timed_out" if request.get("status") == "timed_out" else "decided")
                            if kind == "consumed" else "pending")
                if request is None or request.get("status", "pending") != expected:
                    raise DecisionError("decision history contains an invalid response")
                if kind == "response" and (payload["choice"] not in request["choices"]
                                             or payload["answered_by"] != request["actor"]):
                    raise DecisionError("decision history contains an invalid response")
                request["status"] = "consumed" if kind == "consumed" else "decided" if kind == "response" else "timed_out"
                request.update(payload)
            elif kind == "checkpoint":
                continue
            else:
                raise DecisionError("decision history contains an unknown event")
        return requests

    @staticmethod
    def _pin(program):
        compiler = getattr(program, "compiler", None)
        if compiler is None or not isinstance(getattr(compiler.main, "source", None), str):
            raise DecisionError("a compiled EnglishScript program is required")
        sources = [("<main>", compiler.main.source)]
        for unit in compiler.chapters.values():
            if unit is compiler.main:
                continue
            if not isinstance(getattr(unit, "source", None), str):
                raise DecisionError("the compiled chapter source is missing")
            sources.append((unit.file, unit.source))
        return hashlib.sha256(DecisionStore._canonical(sources).encode("utf-8")).hexdigest()

    def session(self, workflow_id=None, request_id=None):
        return _DecisionSession(self, workflow_id, request_id)

    def resumable_session(self, workflow_id=None, request_id=None):
        from ._decision_resume import DecisionResumeSession
        return DecisionResumeSession(self, workflow_id, request_id)

    def bind(self, world, program, workflow_id, request_id=None):
        if workflow_id is None:
            raise DecisionError("the host must create the decision workflow before the program runs")
        requests = self.resume(workflow_id, program)
        if request_id is not None and not any(item.request_id == request_id for item in requests):
            raise DecisionError("the request does not belong to this workflow")
        world.decision_store = _BoundDecisionStore(self, world)
        world.decision_workflow_id = workflow_id
        world.decision_request_id = request_id
        world.decision_values = {}
        world.decision_claims = {}
        world.decision_lock = None
        world.program = program
        return world

    def create_workflow(self, program):
        workflow_id = str(uuid.uuid4())
        path = self._workflow_path(workflow_id)
        with self._locked(path):
            document = {"workflow_id": workflow_id, "events": []}
            self._append(document, {"type": "workflow", "ast_sha256": self._pin(program),
                                    "created_at": self._time(self.clock()).isoformat()})
            self._write(path, document)
        return workflow_id

    def request(self, workflow_id, program, *, subject, actor, choices, deadline, prompt="", request_key=None,
                lock=None):
        if request_key is not None and (type(request_key) is not str or not request_key.strip()):
            raise DecisionError("the approval request key must be text and nonempty")
        actor = self._actor(actor)
        choices = tuple(choices)
        deadline = self._time(deadline)
        now = self._time(self.clock())
        if not subject.strip() or not prompt.strip() and prompt != "":
            raise ValueError("subject and prompt must be text")
        if not choices or len(set(choices)) != len(choices) or any(not isinstance(choice, str) or not choice for choice in choices):
            raise ValueError("choices must be distinct nonempty text")
        if deadline <= now:
            raise ValueError("the decision deadline must be in the future")
        path = self._workflow_path(workflow_id)
        with (nullcontext(lock) if lock is not None else self._locked(path)):
            document = self._read(path)
            if not hmac.compare_digest(document["events"][0]["payload"]["ast_sha256"], self._pin(program)):
                raise DecisionError("this workflow belongs to another program version")
            state = self._state(document)
            if request_key is not None:
                prior = next((item for item in state.values() if item.get("request_key") == request_key), None)
                if prior is not None:
                    expected = (prior["subject"], prior["actor"], prior["choices"], prior["prompt"])
                    actual = (subject, {"issuer": actor.issuer, "subject": actor.subject}, list(choices), prompt)
                    if expected != actual:
                        raise DecisionError("this approval step changed while its workflow was waiting")
                    return self._request_view(workflow_id, prior)
            request_id = str(uuid.uuid4())
            data = {"workflow_id": workflow_id, "request_id": request_id,
                    "request_key": request_key,
                    "actor": {"issuer": actor.issuer, "subject": actor.subject},
                    "subject": subject, "choices": list(choices), "prompt": prompt,
                    "deadline": deadline.isoformat(), "nonce": uuid.uuid4().hex}
            token = self._event_signature({"action": data})
            data["token_hash"] = hashlib.sha256(token.encode("ascii")).hexdigest()
            data["type"] = "request"
            self._append(document, data)
            self._write(path, document)
        return DecisionRequest(workflow_id, request_id, subject, actor, choices, prompt,
                               deadline.isoformat(), token)

    def resume(self, workflow_id, program, *, lock=None):
        path = self._workflow_path(workflow_id)
        with (nullcontext(lock) if lock is not None else self._locked(path)):
            document = self._read(path)
            if not hmac.compare_digest(document["events"][0]["payload"]["ast_sha256"], self._pin(program)):
                raise DecisionError("this workflow belongs to another program version")
            state = self._state(document)
            now = self._time(self.clock())
            changed = False
            for request_id, request in state.items():
                if request.get("status", "pending") == "pending" and now >= datetime.fromisoformat(request["deadline"]):
                    event = {"type": "timeout", "request_id": request_id, "expired_at": now.isoformat()}
                    self._append(document, event)
                    request.update(event)
                    request["status"] = "timed_out"
                    changed = True
            if changed:
                self._write(path, document)
            return tuple(self._request_view(workflow_id, value) for value in state.values())

    def checkpoint(self, workflow_id, program, checkpoint_id, state, *, lock=None):
        if type(checkpoint_id) is not str or not checkpoint_id.strip():
            raise DecisionError("a checkpoint needs a nonempty identifier")
        if type(state) is not dict:
            raise DecisionError("checkpoint state must be a JSON object")
        try:
            state = json.loads(json.dumps(state, sort_keys=True, separators=(",", ":"),
                                         ensure_ascii=False, allow_nan=False))
        except (TypeError, ValueError, OverflowError, RecursionError):
            raise DecisionError("checkpoint state must contain only finite JSON values") from None
        path = self._workflow_path(workflow_id)
        with (nullcontext(lock) if lock is not None else self._locked(path)):
            document = self._read(path)
            if not hmac.compare_digest(document["events"][0]["payload"]["ast_sha256"], self._pin(program)):
                raise DecisionError("this workflow belongs to another program version")
            existing = self._checkpoints(document).get(checkpoint_id)
            if existing is not None:
                if existing["state"] != state:
                    raise DecisionError("this checkpoint identifier already records different state")
                return {"checkpoint_id": checkpoint_id, "state": existing["state"],
                        "recorded_at": existing["recorded_at"]}
            payload = {"type": "checkpoint", "checkpoint_id": checkpoint_id, "state": state,
                       "recorded_at": self._time(self.clock()).isoformat()}
            self._append(document, payload)
            self._write(path, document)
            return {"checkpoint_id": checkpoint_id, "state": state, "recorded_at": payload["recorded_at"]}

    def resume_checkpoint(self, workflow_id, program, checkpoint_id=None, *, lock=None):
        if checkpoint_id is not None and (type(checkpoint_id) is not str or not checkpoint_id.strip()):
            raise DecisionError("a checkpoint needs a nonempty identifier")
        path = self._workflow_path(workflow_id)
        with (nullcontext(lock) if lock is not None else self._locked(path)):
            document = self._read(path)
            if not hmac.compare_digest(document["events"][0]["payload"]["ast_sha256"], self._pin(program)):
                raise DecisionError("this workflow belongs to another program version")
            checkpoints = self._checkpoints(document)
            selected = (next(reversed(checkpoints.values()), None) if checkpoint_id is None
                        else checkpoints.get(checkpoint_id))
            if selected is None:
                return None
            return {"checkpoint_id": selected["checkpoint_id"], "state": selected["state"],
                    "recorded_at": selected["recorded_at"]}

    @staticmethod
    def _checkpoints(document):
        checkpoints = {}
        for event in document["events"][1:]:
            payload = event["payload"]
            if payload["type"] != "checkpoint":
                continue
            checkpoint_id = payload["checkpoint_id"]
            previous = checkpoints.get(checkpoint_id)
            if previous is not None:
                if previous["state"] != payload["state"]:
                    raise DecisionError("decision history contains a conflicting checkpoint replay")
                raise DecisionError("decision history contains a repeated checkpoint event")
            checkpoints[checkpoint_id] = payload
        return checkpoints

    def _request_view(self, workflow_id, data):
        request = dict(data)
        if request.get("workflow_id") != workflow_id:
            raise DecisionError("decision request does not belong to this workflow")
        request_id = request["request_id"]
        token_hash = request.pop("token_hash")
        request.pop("type", None)
        action = {key: request[key] for key in ("workflow_id", "request_id", "request_key", "actor", "subject", "choices", "prompt", "deadline", "nonce")}
        token = self._event_signature({"action": action})
        if not hmac.compare_digest(hashlib.sha256(token.encode("ascii")).hexdigest(), token_hash):
            raise DecisionError("decision request failed its integrity check")
        actor = Identity(**request["actor"])
        responder = Identity(**request["answered_by"]) if "answered_by" in request else None
        return DecisionRequest(workflow_id, request_id, request["subject"], actor,
                               tuple(request["choices"]), request["prompt"], request["deadline"], token,
                               request.get("status", "pending"), request.get("choice"), responder,
                               request.get("answered_at"))

    def claim_decision(self, workflow_id, request_id, program, world, *, consume_timeout=False):
        if world.decision_workflow_id != workflow_id:
            raise DecisionError("the request does not belong to this workflow")
        if request_id in world.decision_claims:
            return world.decision_claims[request_id]
        path = self._workflow_path(workflow_id)
        lock = world.decision_lock
        acquired = lock is None
        if acquired:
            lock = self._locked(path)
            lock.__enter__()
        try:
            document = self._read(path)
            if not hmac.compare_digest(document["events"][0]["payload"]["ast_sha256"], self._pin(program)):
                raise DecisionError("this workflow belongs to another program version")
            request = self._state(document).get(request_id)
            if request is None:
                raise DecisionError("unknown decision request")
            status = request.get("status", "pending")
            if status == "consumed":
                raise DecisionError("this decision has already been consumed")
            if status != "decided" and not (consume_timeout and status == "timed_out"):
                if acquired:
                    lock.__exit__(None, None, None)
                return None
            choice = request["choice"] if status == "decided" else "timed out"
            world.decision_lock = lock
            world.decision_claims[request_id] = choice
            return choice
        except BaseException:
            if acquired:
                lock.__exit__(None, None, None)
            raise

    def finish_run(self, world, succeeded, *, finished_state=None):
        lock = world.decision_lock
        acquired = lock is None
        path = self._workflow_path(world.decision_workflow_id)
        if acquired and finished_state is not None:
            lock = self._locked(path)
            lock.__enter__()
            world.decision_lock = lock
        if lock is None:
            return
        try:
            if succeeded and (world.decision_claims or finished_state is not None):
                document = self._read(path)
                state = self._state(document)
                for request_id, choice in world.decision_claims.items():
                    request = state.get(request_id)
                    status = request.get("status") if request is not None else None
                    expected_choice = request.get("choice") if status == "decided" else "timed out"
                    if request is None or status not in {"decided", "timed_out"} or expected_choice != choice:
                        raise DecisionError("the decision changed before this program finished")
                    self._append(document, {"type": "consumed", "request_id": request_id,
                                            "consumed_at": self._time(self.clock()).isoformat()})
                if finished_state is not None:
                    existing = self._checkpoints(document).get("finished")
                    if existing is not None:
                        raise DecisionError("this workflow has already been completed")
                    self._append(document, {"type": "checkpoint", "checkpoint_id": "finished",
                                            "state": finished_state,
                                            "recorded_at": self._time(self.clock()).isoformat()})
                self._write(path, document)
        finally:
            world.decision_lock = None
            world.decision_claims.clear()
            lock.__exit__(None, None, None)

    def respond(self, workflow_id, request_id, program, *, token, credential, choice):
        path = self._workflow_path(workflow_id)
        with self._locked(path):
            document = self._read(path)
            if not hmac.compare_digest(document["events"][0]["payload"]["ast_sha256"], self._pin(program)):
                raise DecisionError("this workflow belongs to another program version")
            requests = self._state(document)
            request = requests.get(request_id)
            if request is None:
                raise DecisionError("unknown decision request")
            expected_hash = request["token_hash"]
            if type(token) is not str:
                raise DecisionError("decision response link is not valid")
            try:
                token_bytes = token.encode("ascii")
            except UnicodeEncodeError:
                raise DecisionError("decision response link is not valid") from None
            token_hash = hashlib.sha256(token_bytes).hexdigest()
            if not hmac.compare_digest(token_hash, expected_hash):
                raise DecisionError("decision response link is not valid")
            identity = self._identity(self.authenticate(credential))
            if identity.issuer != request["actor"]["issuer"] or identity.subject != request["actor"]["subject"]:
                raise DecisionError("only the named decision maker may answer this request")
            if choice not in request["choices"]:
                raise DecisionError("that choice is not available for this request")
            if request.get("status", "pending") != "pending":
                raise DecisionError("this decision request has already been answered or expired")
            now = self._time(self.clock())
            deadline = datetime.fromisoformat(request["deadline"])
            if now >= deadline:
                self._append(document, {"type": "timeout", "request_id": request_id,
                                        "expired_at": now.isoformat()})
                self._write(path, document)
                raise DecisionError("this decision request has expired")
            self._append(document, {"type": "response", "request_id": request_id, "choice": choice,
                                    "answered_by": {"issuer": identity.issuer, "subject": identity.subject},
                                    "answered_at": now.isoformat(), "user_confirmed": True})
            self._write(path, document)
            return choice


class _DecisionSession:
    def __init__(self, store, workflow_id, request_id):
        self.store = store
        self.workflow_id = workflow_id
        self.request_id = request_id

    def bind(self, world, program):
        return self.store.bind(world, program, self.workflow_id, self.request_id)

    def finish_run(self, world, succeeded):
        return self.store.finish_run(world, succeeded)


class _BoundDecisionStore:
    def __init__(self, store, world):
        self.store = store
        self.world = world

    def __getattr__(self, name):
        return getattr(self.store, name)

    def claim_decision(self, workflow_id, request_id, program, *, consume_timeout=False):
        return self.store.claim_decision(workflow_id, request_id, program, self.world,
                                         consume_timeout=consume_timeout)

    def resume(self, workflow_id, program):
        return self.store.resume(workflow_id, program, lock=self.world.decision_lock)

    def release_decisions(self):
        return self.store.finish_run(self.world, True)

    def request(self, workflow_id, program, **fields):
        session = getattr(self.world, "decision_session", None)
        resumable = getattr(session, "allows_request_after_take", False)
        if self.world.decision_lock is not None and not resumable:
            raise DecisionError("an approval cannot be requested after taking a decision in this run")
        lock = self.world.decision_lock
        result = self.store.request(workflow_id, program, lock=lock, **fields)
        if lock is not None and resumable:
            self.store.finish_run(self.world, True)
        return result


class _FileLock:
    _threads = {}
    _guard = threading.Lock()

    def __init__(self, path):
        self.path = path
        self.handle = None
        with self._guard:
            self.thread_lock = self._threads.setdefault(str(path), threading.RLock())

    def acquire(self, blocking=True):
        import errno

        if not self.thread_lock.acquire(blocking=blocking):
            return False
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.handle = open(self.path, "a+b")
            if os.name == "nt":
                import msvcrt
                self.handle.seek(0)
                if self.handle.read(1) == b"":
                    self.handle.write(b"0")
                    self.handle.flush()
                self.handle.seek(0)
                msvcrt.locking(self.handle.fileno(),
                               msvcrt.LK_LOCK if blocking else msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                flags = fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB)
                fcntl.flock(self.handle.fileno(), flags)
            return True
        except OSError as error:
            contended = self.handle is not None and error.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK)
            if self.handle is not None:
                self.handle.close()
                self.handle = None
            self.thread_lock.release()
            if not blocking and contended:
                return False
            raise

    def __enter__(self):
        if not self.acquire():
            raise RuntimeError("the file lock could not be acquired")
        return self

    def __exit__(self, *_):
        if self.handle is None:
            return
        try:
            if os.name == "nt":
                import msvcrt
                self.handle.seek(0)
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
        finally:
            try:
                self.handle.close()
            finally:
                self.handle = None
                self.thread_lock.release()
