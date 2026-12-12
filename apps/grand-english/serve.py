import argparse
import json
import os
import re
import sys
import time
from decimal import Decimal
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit
from uuid import uuid4

from engine import ROOT, Rejected, program
from hotel import Hotel, Problem, require
from store import encode


def unique(entries):
    result = {}
    for key, value in entries:
        require(key not in result, 422, "Supply each field once.")
        result[key] = value
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def handle_request(self):
        request = uuid4().hex
        started = time.monotonic()
        status, cookie, operation = 200, "", "unmapped"
        try:
            app = self.server.hotel
            port = self.server.server_port
            require(self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}"), 403, "Invalid origin.")
            origin = self.headers.get("Origin")
            require(origin is None or origin == "http://" + self.headers["Host"], 403, "Invalid origin.")
            path = urlsplit(self.path)
            require(not path.netloc and not path.scheme, 400, "Use a local path.")
            if path.path == "/" and self.command == "GET":
                body = dict(name="The Grand English", version=1, prefix="/api/v1", routes=app.routes,
                            start="POST /api/v1/session/challenge with an actor, then verify the private demo code.")
            else:
                require(path.path.startswith("/api/v1/"), 404, "Unknown path.")
                route = path.path[7:]
                if self.command == "GET":
                    fields = unique(parse_qsl(path.query, keep_blank_values=True, max_num_fields=32))
                else:
                    require(not path.query and not self.headers.get("Transfer-Encoding"), 400, "Use a JSON body.")
                    require(self.headers.get_content_type() == "application/json", 415, "Expected JSON.")
                    length = int(self.headers.get("Content-Length", 0))
                    require(0 < length <= 16384, 413, "Supply a small JSON object.")
                    fields = json.loads(self.rfile.read(length), object_pairs_hook=unique, parse_float=Decimal)
                    require(type(fields) is dict and len(fields) <= 32, 422, "Expected one object.")
                for field, value in fields.items():
                    if isinstance(value, Decimal):
                        require(value.is_finite() and -2 <= value.as_tuple().exponent <= 0, 422, "Use at most two decimal places.")
                        fields[field] = value = str(value)
                    require(re.fullmatch("[a-z_]+",field) and type(value) in (str,int,bool)
                            and len(str(value)) <= 1000, 422, "Invalid field.")
                    if field in MONEY_FIELDS or (field == "budget" and route.endswith("finance.record")):
                        require(re.fullmatch(r"\$?[0-9]{1,9}(?:\.[0-9]{1,2})?", str(value)), 422, "Use a dollar amount with at most two decimal places.")
                    if field in INTEGER_FIELDS:
                        require(re.fullmatch(r"-?\d{1,10}", str(value), re.ASCII), 422, "Use whole numbers for "+field)
                        fields[field] = int(value)
                if route == "/session/challenge" and self.command == "POST":
                    operation = "challenge"
                    body = app.challenge(fields.get("actor"))
                elif route == "/session/verify" and self.command == "POST":
                    operation = "verify"
                    sid, csrf = app.login(fields.get("actor"), fields.get("code"))
                    cookie = f"grand={sid}; Path=/; HttpOnly; SameSite=Strict"
                    body = {"csrf":csrf}
                else:
                    cookies = SimpleCookie(self.headers.get("Cookie", ""))
                    session = cookies["grand"].value if "grand" in cookies else ""
                    operation = "command" if self.command == "POST" else "query"
                    body = app.request(self.command, route, fields, session,
                                       self.headers.get("X-CSRF-Token",""), self.headers.get("Idempotency-Key",""),
                                       self.headers.get("X-Run","main"),request)
                    if body.get("signedOut"):
                        cookie = "grand=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"
        except Problem as error:
            status, body = error.status, dict(error=str(error), request=request)
        except Rejected as error:
            status, body = 409, dict(error=str(error), request=request)
        except (ValueError, UnicodeError):
            status, body = 422, dict(error="Check the request format.", request=request)
        except Exception as error:
            status, body = 500, dict(error="Request could not be completed.", request=request)
            operation = type(error).__name__
        payload = encode(body).encode("utf8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(payload)
        if not self.server.quiet:
            print(encode(dict(request=request, operation=operation, status=status,
                              milliseconds=round((time.monotonic()-started)*1000))), file=sys.stderr, flush=True)

    do_GET = do_POST = handle_request


MONEY_FIELDS = set("amount actual bank held reserve minimum target total rate".split())
INTEGER_FIELDS = set(("day arrival departure party checkout minute expires version deadline contact "
                      "due quotes hours leave week quantity direct partner baskets replacements promised").split())


def build(db, inbox, port=0, quiet=True):
    for source in sorted((ROOT/"rules").glob("*.english")):
        program(source.stem)
    hotel = Hotel(db, inbox)
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.hotel = hotel
    server.quiet = quiet
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run The Grand English on loopback with fictional identities.")
    parser.add_argument("--port", type=int, default=8771)
    parser.add_argument("--db", default=os.getenv("GRAND_DATABASE", str(ROOT/".local"/"hotel.sqlite")))
    options = parser.parse_args()
    with build(options.db, ROOT/".local"/"inbox", options.port, quiet=False) as server:
        print(f"The Grand English is ready at http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()
