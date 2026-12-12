import json
import re
import sys
import threading
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[1]))

from englishscript import EnglishError, compile_file
from englishscript.libraries import service


class Rejected(ValueError):
    pass


def initial():
    tables = {}
    for path in sorted((ROOT / "seed").glob("*.json")):
        for name, records in json.loads(path.read_text(encoding="utf-8-sig")).items():
            rows = tables.setdefault(name, {})
            for record in records:
                key = record["id"]
                if key in rows:
                    raise ValueError(f"Duplicate {name} key {key}")
                rows[key] = record
    return tables


@lru_cache(maxsize=64)
def program(name):
    if not re.fullmatch("[a-z_]+", name):
        raise Rejected("Unknown chapter.")
    path = ROOT / "rules" / (name + ".english")
    if not path.is_file():
        raise Rejected("Unknown chapter.")
    return compile_file(path)


_lock = threading.RLock()


def evaluate(lane, action, data, *, actor, role, now=600, fresh=None, fields=None, status="active"):
    staged = {key: table.copy() for key, table in data.items()}
    principal = dict(id=actor, role=role, status=status)
    context = dict(principal=principal, actor=actor, now=now, fresh=fresh or uuid4().hex)
    with _lock:
        results = _execute(lane, action, staged, context, fields or {}, 0)
    data.update(staged)
    return results


def _execute(lane, action, data, context, fields, depth, caller=""):
    if depth > 4:
        raise Rejected("Too many nested actions.")
    class Records(dict):
        def __missing__(self, name):
            return list(data.get(name, {}).values())

    verb = action.replace("-", " ").replace("_", " ")
    metadata = dict(context, action=verb, operation=f"{lane} {verb}", caller=caller)
    with service.exchange(records=Records(), context=metadata, request=fields) as outputs:
        try:
            program(lane).run()
        except EnglishError as error:
            if error.stage != "run":
                raise
            raise Rejected(error.message) from None
    results = []
    for operation, destination, verb, record in outputs:
        if operation == "reply":
            results.append(record)
        elif operation == "save" and isinstance(record, dict) and record.get("id"):
            data.setdefault(destination, {})[record["id"]] = record
        elif operation == "submit":
            child = dict(context, fresh=record.get("nonce", context["fresh"]))
            arguments = {key.replace(" ", "_"):value for key,value in record.items()}
            _execute(destination, verb, data, child, arguments, depth + 1, lane)
        else:
            raise RuntimeError("Invalid service output")
    return results
