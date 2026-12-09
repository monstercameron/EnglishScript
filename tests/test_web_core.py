import json
import threading
import unittest
from fractions import Fraction
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from englishscript.lexer import EnglishError
from englishscript.libraries._web_core import (WebPolicy, WebTranscript, build_address, check_kind_keys,
    decode_reply, http_request, normalize_key, resolve_and_check, serialize_value, validate_address)
from englishscript.runtime import Thing


KINDS = {"forecast": {"fields": {"feels like": "number", "price": "money", "chance": "percent", "note": {"type": "text", "optional": True}}, "starts": {"price": Fraction(2)}}}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/ok")
            self.end_headers()
            return
        if self.path == "/missing":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"ok":true}')

    def do_POST(self):
        data = self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class WebCoreTests(unittest.TestCase):
    def assert_problem(self, kind, fn, *args, **kwargs):
        with self.assertRaises(EnglishError) as caught:
            fn(*args, **kwargs)
        self.assertEqual(caught.exception.problem, kind)
        self.assertTrue(caught.exception.recoverable)

    def test_keys(self):
        for key in ("feels_like", "feelsLike", "FEELSLIKE", "feels-like", "Feels Like"):
            self.assertEqual(normalize_key(key), "feelslike")
        self.assertEqual(normalize_key("@id"), "id")
        with self.assertRaises(EnglishError):
            check_kind_keys("weather", ["feels like", "feelslike"])
        check_kind_keys("weather", ["feels like", "feelslike"], {"weather": {"feels like": "temperature"}})

    def test_serialization(self):
        thing = Thing("forecast", None, {"feels like": Fraction(1, 10), "price": Fraction(25, 4), "chance": Fraction(1, 4), "note": None})
        data, media = serialize_value(thing, "forecast", KINDS)
        self.assertEqual(data, b'{"feels_like":0.1,"price":6.25,"chance":"25%","note":null}')
        self.assertEqual(media, "application/json; charset=utf-8")
        self.assertEqual(serialize_value("hi", "text", KINDS)[0], b"hi")
        cyclic = Thing("node", None, {})
        cyclic.fields["next"] = cyclic
        self.assert_problem("bad reply", serialize_value, cyclic, "node", {"node": {"fields": {"next": "node"}}})

    def test_decoding_and_atomic_validation(self):
        calls = []
        builder = lambda kind, fields: calls.append((kind, fields)) or fields
        data = b'[{"feelsLike":0.1,"chance":"25%"},{"feels_like":1,"chance":"50%","note":"ok"}]'
        result = decode_reply(data, "application/json; charset=utf-8", "list of forecast", KINDS, build_thing=builder)
        self.assertEqual(result[0]["feels like"], Fraction(1, 10))
        self.assertEqual(result[0]["price"], 2)
        self.assertEqual(result[0]["chance"], Fraction(1, 4))
        self.assertEqual(len(calls), 2)
        calls.clear()
        self.assert_problem("bad reply", decode_reply, b'[{"feelsLike":1,"chance":"1%"},{}]', "application/json", "list of forecast", KINDS, build_thing=builder)
        self.assertEqual(calls, [])
        for data in (b'{"feelsLike":1,"feels_like":2,"chance":"1%"}', b'{"x":1,"x":2}', b'{"feelsLike":1,"chance":2}'):
            self.assert_problem("bad reply", decode_reply, data, "application/json", "forecast", KINDS)
        self.assert_problem("bad reply", decode_reply, b'{}', "text/plain", "forecast", KINDS)

    def test_primitives_and_limits(self):
        self.assertEqual(decode_reply(b'1\n2', 'text/plain', 'list of number', {}), (1, 2))
        self.assertEqual(decode_reply(b'[0.1,2e-1]', 'application/json', 'list of number', {}), (Fraction(1, 10), Fraction(1, 5)))
        self.assertEqual(decode_reply(b'YES', '', 'yes or no', {}), True)
        self.assertEqual(decode_reply(b'BLUE', '', {'type': 'choice', 'choices': ['blue', 'red']}, {}), 'blue')
        for data in (b'[NaN]', b'[1e31]', b'[1234567890123456789012345678901]', b'[Infinity]'):
            self.assert_problem('bad reply', decode_reply, data, 'application/json', 'list of number', {})
        self.assert_problem('bad reply', decode_reply, b'x' * (1024 * 1024 + 1), '', 'text', {})

    def test_addresses_and_policy(self):
        self.assertEqual(build_address([(True, 'https://example.com'), (False, '/?q='), (True, 'Rock & Roll')]), 'https://example.com/?q=Rock%20%26%20Roll')
        policy = WebPolicy(allowed_hosts=('127.0.0.1',))
        validate_address('http://127.0.0.1:123/', policy)
        self.assert_problem('failed request', validate_address, 'https://a@b/', policy)
        self.assert_problem('no web', validate_address, 'http://example.com/', policy)
        self.assert_problem('no web', resolve_and_check, '127.0.0.1', 80, WebPolicy())
        self.assertEqual(resolve_and_check('2130706433', 80, policy)[0], '127.0.0.1')

    def test_http_and_transcript(self):
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f'http://127.0.0.1:{server.server_port}'
        policy = WebPolicy(allowed_hosts=('127.0.0.1',))
        self.assertEqual(http_request('GET', base + '/redirect', policy=policy)[2], b'{"ok":true}')
        self.assertEqual(http_request('POST', base + '/ok', b'hello', policy=policy)[2], b'hello')
        self.assert_problem('missing page', http_request, 'GET', base + '/missing', policy=policy)
        transcript = WebTranscript()
        transcript.record('GET', base, status=200, body='ok')
        self.assertEqual(transcript.replay('GET', base)['body'], 'ok')
        self.assert_problem('no web', transcript.replay, 'GET', base + '/other')


if __name__ == '__main__':
    unittest.main()
