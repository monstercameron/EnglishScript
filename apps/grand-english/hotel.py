import copy
import json
import re
import secrets
import time
from uuid import uuid4

from engine import ROOT, Rejected, evaluate, initial
from store import Store, digest, encode, token


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def require(check, status, message):
    if not check:
        raise Problem(status, message)


def allow(actor, role, operation):
    try:
        evaluate("access", re.sub(r"[._-]", " ", operation), {}, actor=actor, role=role)
    except Rejected:
        raise Problem(403, "This action is outside your duties.") from None


def identifier(value):
    return isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,96}", value)


class Hotel:
    def __init__(self, db, inbox):
        self.store = Store(db)
        self.inbox = inbox
        self.inbox.mkdir(parents=True, exist_ok=True)
        self.people = json.loads((ROOT / "principals.json").read_text())
        self.routes = json.loads((ROOT / "routes.json").read_text())
        self.templates = [(route.split()[0], route.split()[1].split("/"), command)
                          for route, command in self.routes.items()]

    def challenge(self, actor):
        now = int(time.time())
        if isinstance(actor, str) and actor in self.people:
            with self.store.transaction() as query:
                count, = query("SELECT count(*) FROM security_events WHERE actor=? AND operation=? AND recorded>?",
                               (actor, "challenge", now-60)).fetchone()
                if count < 6 and not self.suspended(query, actor):
                    code = secrets.token_hex(8)
                    query("INSERT INTO logins VALUES (?, ?, ?, 0) ON CONFLICT(actor) DO UPDATE SET "
                          "challenge=excluded.challenge,expires=excluded.expires,attempts=0",
                          (actor, digest(code), now+600))
                    (self.inbox / actor).write_text(code, encoding="ascii")
                    self.security(query, actor, "challenge", "issued", uuid4().hex)
        return {"message": "If registered, check the private simulation inbox."}

    @staticmethod
    def suspended(query, actor):
        return query("SELECT actor FROM suspended WHERE actor=?", (actor,)).fetchone() is not None

    @staticmethod
    def security(query, actor, operation, outcome, request):
        query("INSERT INTO security_events VALUES (?,?,?,?,?)",
              (int(time.time()), actor, operation, outcome, request))

    def account(self, query, actor):
        return dict(id=actor, role=self.people[actor]["role"],
                    status="suspended" if self.suspended(query,actor) else "active")

    def login(self, actor, code):
        now = int(time.time())
        require(identifier(actor) and isinstance(code, str), 401, "Verification failed.")
        with self.store.transaction() as query:
            record = query("SELECT challenge,expires,attempts FROM logins WHERE actor=?", (actor,)).fetchone()
            ok = (record and actor in self.people and not self.suspended(query, actor) and now < record[1]
                  and record[2] < 5 and secrets.compare_digest(record[0], digest(code)))
            if ok:
                session, csrf = token(), token()
                query("DELETE FROM logins WHERE actor=?", (actor,))
                query("INSERT INTO sessions VALUES (?,?,?,?,?)", (digest(session), actor, csrf, now, now))
                (self.inbox / actor).unlink(missing_ok=True)
            elif record:
                query("UPDATE logins SET attempts=attempts+1 WHERE actor=?", (actor,))
            self.security(query, actor if record else "-", "login", "allowed" if ok else "refused", uuid4().hex)
        require(ok, 401, "Verification failed.")
        return session, csrf

    def identity(self, query, session, csrf, write):
        now = int(time.time())
        fingerprint = digest(session)
        row = query("SELECT actor,csrf,issued,touched FROM sessions WHERE fingerprint=?", (fingerprint,)).fetchone()
        require(row and row[0] in self.people and not self.suspended(query, row[0]), 401, "Sign in again.")
        actor, expected, issued, touched = row
        profile = self.people[actor]
        role, idle, maximum = profile["role"], profile["idle"], profile["maximum"]
        require(now < touched + idle and now < issued + maximum, 401, "Session expired.")
        if write:
            require(secrets.compare_digest(expected.encode(), csrf.encode()), 403, "Reload the signed-in page.")
        query("UPDATE sessions SET touched=? WHERE fingerprint=?", (now, fingerprint))
        return actor, role, expected, issued

    def resolve(self, method, path, fields):
        if method == "POST" and path.startswith("/actions/"):
            operation = path[9:]
            if re.fullmatch(r"[a-z_]+\.[a-z_-]+", operation):
                return operation
        parts = path.split("/")
        for verb, template, operation in self.templates:
            if verb != method or len(parts) != len(template):
                continue
            if any(a != b and not a.startswith("{") for a, b in zip(template, parts)):
                continue
            for a, value in zip(template, parts):
                if a.startswith("{"):
                    name = a[1:-1]
                    require(identifier(value) and name not in fields, 422, "Invalid path parameter.")
                    fields[name] = value
            return operation
        raise Problem(404, "No such operation.")

    def request(self, method, path, fields, session="", csrf="", key="", run="main", request=None):
        request = request or uuid4().hex
        actor, operation = "-", "request"
        fields = dict(fields)
        try:
            with self.store.transaction() as query:
                if not session and method == "GET" and path == "/availability":
                    actor, role, issued = "visitor", "visitor", 0
                    run = "main"
                else:
                    actor, role, secret, issued = self.identity(query, session, csrf, method == "POST")
                    if (method, path) == ("GET", "/session"):
                        return dict(actor=actor, role=role, csrf=secret)
                    if (method, path) == ("POST", "/session/logout"):
                        query("DELETE FROM sessions WHERE fingerprint=?", (digest(session),))
                        return dict(signedOut=True)
                operation = self.resolve(method, path, fields)
                allow(actor, role, operation)
                require(identifier(run), 404, "Unknown run.")
                head = query("SELECT minute,version FROM runs WHERE name=?", (run,)).fetchone()
                require(head, 404, "Unknown run.")
                now, version = head
                if method == "POST":
                    require(identifier(key), 422, "Supply an Idempotency-Key.")
                    fingerprint = digest(encode([role, operation, fields]))
                    existing = query("SELECT fingerprint,response FROM attempts WHERE run=? AND actor=? AND nonce=?",
                                     (run, actor, key)).fetchone()
                    if existing:
                        require(existing[0] == fingerprint, 409, "Request key already used for different inputs.")
                        return json.loads(existing[1])
                data = self.store.read(query, run)
                before = copy.deepcopy(data)
                new_id = uuid4().hex
                if operation.startswith("control."):
                    results, now = self.control(query, operation, fields, data, actor, role, run, now, version, issued)
                else:
                    lane, name = operation.split(".")
                    results = evaluate(lane, name, data, actor=actor, role=role, now=now, fresh=new_id, fields=fields)
                if data != before:
                    evaluate("integrity", "check", data, actor=actor, role=role, now=now)
                changes = self.store.persist(query, run, before, data)
                require(method == "POST" or not changes, 500, "Read operation attempted a change.")
                if changes or operation in ("control.clone", "control.advance", "control.revoke", "control.restore"):
                    version = self.store.event(query, run, now, actor, operation, request, changes)
                reply = dict(request=request, minute=now, version=version, run=run, results=results)
                if method == "POST":
                    query("INSERT INTO attempts VALUES (?,?,?,?,?)", (run, actor, key, fingerprint, encode(reply)))
                return reply
        except (Problem, Rejected) as exc:
            with self.store.transaction() as query:
                self.security(query, actor, operation, "refused", request)
            raise

    def control(self, query, operation, fields, data, actor, role, run, now, version, issued):
        if operation == "control.advance":
            target = fields.get("minute")
            require(type(target) is int and now <= target <= now+525600, 422, "Advance by at most a year.")
            now = target
            due = evaluate("night", "due", data, actor="clock", role="scheduled worker", now=now)
            for job in due:
                allow("clock", "scheduled worker", job["lane"]+"."+job["action"])
                evaluate(job["lane"], job["action"], data, actor="clock", role="scheduled worker", now=now,
                         fields={"stay": job["target"], "day": job["day"]})
            evaluate("activity", "dispatch", data, actor="clock", role="scheduled worker", now=now)
            return due, now
        if operation == "control.clone":
            copy_id = token()
            self.store.create(query, copy_id, now, data)
            return [dict(run=copy_id, copiedVersion=version)], now
        if operation == "control.audit":
            rows = query("SELECT version,minute,actor,operation,changes FROM events WHERE run=? AND request=?",
                         (run, fields.get("decision", ""))).fetchall()
            require(rows, 404, "Decision unavailable.")
            return [dict(version=v, minute=t, actor=a, operation=op,
                         effects=[c["collection"] for c in json.loads(ch)]) for v,t,a,op,ch in rows], now
        if operation == "control.changes":
            return [dict(version=version)], now
        if operation in ("control.revoke", "control.restore"):
            target = fields.get("actor")
            require(run == "main" and target in self.people and time.time()-issued < 300,
                    403, "Fresh manager verification required in the main hotel.")
            change = "suspend" if operation == "control.revoke" else "restore"
            results = evaluate("membership", change, {}, actor=actor, role=role,
                               fields={"subject":self.account(query, target)})
            query("DELETE FROM sessions WHERE actor=?", (target,))
            query("DELETE FROM logins WHERE actor=?", (target,))
            if results[0]["status"] == "suspended":
                query("INSERT INTO suspended VALUES (?)", (target,))
            else:
                query("DELETE FROM suspended WHERE actor=?", (target,))
            self.security(query, actor, change, target, uuid4().hex)
            return results, now
        if operation == "control.grants":
            return [self.account(query, name) for name in self.people], now
        raise Problem(404, "Unknown control.")
