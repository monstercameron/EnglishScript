import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import unquote, urlsplit

from engine import initial


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def token():
    return secrets.token_urlsafe(32)


class Store:
    def __init__(self, location):
        self.location = str(location)
        self.pg = self.location.startswith("postgresql://")
        if not self.pg:
            Path(self.location).parent.mkdir(parents=True, exist_ok=True)
        with self.transaction() as query:
            for statement in SCHEMA:
                query(statement)
            if not query("SELECT name FROM runs WHERE name=?", ("main",)).fetchone():
                self.create(query, "main", 600, initial())

    @contextmanager
    def transaction(self):
        if self.pg:
            from pg8000 import dbapi
            url = urlsplit(self.location)
            connection = dbapi.connect(host=url.hostname, port=url.port or 5432,
                                       database=url.path[1:], user=unquote(url.username),
                                       password=unquote(url.password or ""), timeout=15)
        else:
            connection = sqlite3.connect(self.location, timeout=15)
        def query(statement, args=()):
            cursor = connection.cursor()
            cursor.execute(statement.replace("?", "%s") if self.pg else statement, args)
            return cursor
        try:
            if self.pg:
                query("SELECT pg_advisory_xact_lock(64890231)")
            else:
                query("BEGIN IMMEDIATE")
            yield query
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def create(query, name, minute, data):
        query("INSERT INTO runs VALUES (?, ?, ?)", (name, minute, 0))
        Store.persist(query, name, {}, data)

    @staticmethod
    def read(query, name):
        data = {}
        for table, key, value in query(
            "SELECT collection, identifier, payload FROM facts WHERE run=? ORDER BY collection,identifier", (name,)
        ).fetchall():
            data.setdefault(table, {})[key] = json.loads(value)
        return data

    @staticmethod
    def persist(query, name, before, after):
        changes = []
        for collection, rows in after.items():
            for key, row in rows.items():
                old = before.get(collection, {}).get(key)
                if old == row:
                    continue
                query("INSERT INTO facts VALUES (?, ?, ?, ?) ON CONFLICT (run,collection,identifier) "
                      "DO UPDATE SET payload=excluded.payload", (name, collection, key, encode(row)))
                changes.append(dict(collection=collection, id=key, before=old, after=row))
        return changes

    @staticmethod
    def event(query, run, minute, actor, action, request, changes):
        query("UPDATE runs SET version=version+1,minute=? WHERE name=?", (minute, run))
        version, = query("SELECT version FROM runs WHERE name=?", (run,)).fetchone()
        query("INSERT INTO events VALUES (?,?,?,?,?,?,?,?)",
              (run, version, int(time.time()), minute, actor, action, request, encode(changes)))
        return version


SCHEMA = (
    "CREATE TABLE IF NOT EXISTS runs (name TEXT PRIMARY KEY, minute INTEGER NOT NULL, version INTEGER NOT NULL)",
    "CREATE TABLE IF NOT EXISTS facts (run TEXT, collection TEXT, identifier TEXT, payload TEXT NOT NULL, "
    "PRIMARY KEY (run,collection,identifier))",
    "CREATE TABLE IF NOT EXISTS events (run TEXT, version INTEGER, recorded INTEGER, minute INTEGER, actor TEXT, "
    "operation TEXT, request TEXT, changes TEXT, PRIMARY KEY (run,version))",
    "CREATE TABLE IF NOT EXISTS attempts (run TEXT, actor TEXT, nonce TEXT, fingerprint TEXT, response TEXT, "
    "PRIMARY KEY (run,actor,nonce))",
    "CREATE TABLE IF NOT EXISTS sessions (fingerprint TEXT PRIMARY KEY, actor TEXT, csrf TEXT, issued INTEGER, touched INTEGER)",
    "CREATE TABLE IF NOT EXISTS logins (actor TEXT PRIMARY KEY, challenge TEXT, expires INTEGER, attempts INTEGER)",
    "CREATE TABLE IF NOT EXISTS security_events (recorded INTEGER, actor TEXT, operation TEXT, outcome TEXT, request TEXT)",
    "CREATE TABLE IF NOT EXISTS suspended (actor TEXT PRIMARY KEY)",
)
