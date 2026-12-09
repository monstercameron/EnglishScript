from ..runtime import Arrival
from ._web_core import (
    LIMIT,
    WebPolicy,
    WebTranscript,
    build_address,
    check_kind_keys,
    decode_reply,
    http_request,
    normalize_key,
    problem,
    resolve_and_check,
    serialize_value,
    validate_address,
)

SOURCE = ""


def make_handler(policy):
    def handle(method, url, body=None, content_type=None, timeout=30.0):
        return http_request(method, url, body=body, content_type=content_type, policy=policy, timeout=timeout)
    handle.blocking = True
    return handle


def transcript_handler(transcript):
    def handle(method, url, body=None, content_type=None, timeout=30.0, clock=None):
        sent = body.decode("utf-8", errors="replace") if isinstance(body, (bytes, bytearray)) else body
        entry = transcript.replay(method, url, sent)
        at = entry.get("at")
        if entry.get("problem"):
            error = problem(entry["problem"], entry.get("body") or entry["problem"])
            if at and clock is not None:
                return Arrival(error, at)
            raise error
        data = entry.get("body", "")
        raw = data.encode("utf-8") if isinstance(data, str) else data
        reply = (entry.get("status", 200), "application/json" if entry.get("json") else "text/plain", raw)
        if at and clock is not None:
            return Arrival(reply, at)
        return reply
    handle.timed = True
    return handle
