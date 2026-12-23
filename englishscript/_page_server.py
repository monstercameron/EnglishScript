"""Shows a page on this computer and answers its questions, so that the page never holds a key."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import EnglishError
from ._page_listener import answer_question

QUESTIONS = "/api/ai"
MOST_BYTES = 1_000_000


def page_server(html, connect, port):
    """A server for this computer only. A page of another site can't use it to ask questions.

    It connects again whenever the page is opened, so a recording starts from its beginning.
    """
    page = html.encode("utf-8")
    listeners = connect()

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, kind, body):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def is_local(self):
            return self.headers.get("Host") in (f"127.0.0.1:{server.server_port}", f"localhost:{server.server_port}")

        def do_GET(self):
            nonlocal listeners
            if self.is_local() and self.path.split("?")[0] == "/":
                listeners = connect()
                self.reply(200, "text/html; charset=utf-8", page)
            else:
                self.reply(404, "text/plain", b"Not found.")

        def do_POST(self):
            size = self.headers.get("Content-Length", "")
            if not self.is_local() or self.path != QUESTIONS or self.headers.get("Content-Type") != "application/json" \
                    or not size.isdigit() or int(size) > MOST_BYTES:
                self.reply(400, "text/plain", b"Not a question from this page.")
                return
            try:
                said = {"answer": answer_question(listeners, json.loads(self.rfile.read(int(size))))}
            except EnglishError as error:
                said = {"error": error.message}
            except (KeyError, TypeError, ValueError):
                said = {"error": "The question could not be read."}
            self.reply(200, "application/json", json.dumps(said).encode("utf-8"))

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    return server
