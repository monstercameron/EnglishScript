from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import socket
import threading
import unittest

from englishscript import compile_source
from englishscript.libraries._web_core import WebPolicy
from englishscript.libraries.web import make_handler


class InterruptingLocalServiceTests(unittest.TestCase):
    def run_against_service(self, interrupted_requests, restart_allowance):
        requests = []
        requests_lock = threading.Lock()

        class Service(BaseHTTPRequestHandler):
            def do_GET(self):
                with requests_lock:
                    requests.append(self.path)
                    request_number = len(requests)
                if request_number <= interrupted_requests:
                    self.connection.shutdown(socket.SHUT_RDWR)
                    self.connection.close()
                    self.close_connection = True
                    return
                body = b'healthy'
                self.send_response(200)
                self.send_header('Content-Type', 'text/plain; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):
                pass

        service = ThreadingHTTPServer(('127.0.0.1', 0), Service)
        service.daemon_threads = True
        service_thread = threading.Thread(target=service.serve_forever, daemon=True)
        service_thread.start()
        output = []
        try:
            address = f'http://127.0.0.1:{service.server_port}/health'
            source = f'''Use the web library.
Supervise worker "feed" with up to {restart_allowance} restart in 10 seconds, waiting 1 second between attempts:
  Ask the web for "{address}" and let response (text) be the reply.
  Say "request completed".
Wait for 5 seconds.
'''
            compile_source(source).run(
                out=output.append,
                simulated=True,
                web=make_handler(WebPolicy(allowed_hosts=('127.0.0.1',))),
            )
            return requests, output
        finally:
            service.shutdown()
            service.server_close()
            service_thread.join(timeout=2)
            self.assertFalse(service_thread.is_alive())

    def test_supervised_worker_recovers_after_real_local_service_interruption(self):
        requests, output = self.run_against_service(interrupted_requests=1, restart_allowance=1)
        self.assertEqual(requests, ['/health', '/health'])
        self.assertEqual(output, ['request completed'])

    def test_supervised_worker_stops_after_restart_budget_is_exhausted(self):
        requests, output = self.run_against_service(interrupted_requests=99, restart_allowance=1)
        self.assertEqual(requests, ['/health', '/health'])
        self.assertEqual(output.count('request completed'), 0)
        self.assertEqual(sum('That could not be done:' in line for line in output), 1)


if __name__ == '__main__':
    unittest.main()
