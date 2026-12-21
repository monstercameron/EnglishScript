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


def make_browser_handler(allow_hosts=None):
    import asyncio
    from urllib.parse import urljoin, urlparse
    allowed = None if allow_hosts is None else frozenset(h.lower() for h in allow_hosts)

    async def handle(method, url, body=None, content_type=None, timeout=30.0):
        from pyodide.http import pyfetch
        target = str(url)
        parsed = urlparse(target)
        if not parsed.scheme:
            try:
                import js
                target = urljoin(str(js.window.location.href), target)
                parsed = urlparse(target)
            except Exception:
                pass
        if parsed.scheme not in ("http", "https"):
            raise problem("web problem", f'Browser requests only allow http or https addresses, not "{url}".')
        host = (parsed.hostname or "").lower()
        if allowed is not None and host not in allowed:
            raise problem("web problem", f'The address "{url}" is not in the allowed hosts list.')
        opts = {"method": method}
        headers = {}
        if content_type:
            headers["Content-Type"] = content_type
        if headers:
            opts["headers"] = headers
        if body is not None:
            opts["body"] = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)

        async def fetch_bytes():
            resp = await pyfetch(target, **opts)
            data = bytes(await resp.bytes())
            return resp, data

        try:
            limit = float(timeout) if timeout is not None else 30.0
            response, raw = await asyncio.wait_for(fetch_bytes(), timeout=limit)
        except asyncio.TimeoutError:
            raise problem("web problem", f'"{url}" timed out after {timeout} seconds.') from None
        except Exception as err:
            raise problem("web problem", f"The browser request failed: {err}") from None
        if len(raw) > LIMIT:
            raise problem("web problem", f'"{url}" answered with more than {LIMIT} bytes.')
        status = int(response.status)
        resp_ct = ""
        try:
            resp_ct = str(response.headers.get("content-type") or "")
        except Exception:
            pass
        if status == 404:
            raise problem("missing page", f'"{url}" answered 404 (not found).')
        if status >= 400:
            raise problem("web problem", f'"{url}" answered HTTP {status}.')
        return (status, resp_ct, raw)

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
