"""A friend's invite link is reached over HTTPS with its one certificate (HttpClient.pin): never anything else."""
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from craft_conductor import tlscert
from craft_conductor.http import HttpClient, HttpError


def _serve(handler, tls=None):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    if tls:
        httpd.socket = tls.wrap_socket(httpd.socket, server_side=True)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def test_a_pinned_server_cant_send_it_on_to_plain_http(tmp_path):
    """Its answer "go to http://..." was followed, with no certificate, so not to that server at all."""
    plain_hits = []

    class Plain(BaseHTTPRequestHandler):
        def do_GET(self):
            plain_hits.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"mods": []}')

        def log_message(self, *a):
            pass

    plain = _serve(Plain)
    target = f"http://127.0.0.1:{plain.server_address[1]}/pack.json"

    class Pinned(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", target)
            self.end_headers()

        def log_message(self, *a):
            pass

    cert, key, fp = tlscert.ensure(tmp_path)
    pinned = _serve(Pinned, tlscert.server_context(cert, key))
    netloc = f"127.0.0.1:{pinned.server_address[1]}"
    try:
        client = HttpClient(cache_ttl=0, retries=1)
        client.pin(netloc, fp)
        with pytest.raises(HttpError):
            client.get_json(f"https://{netloc}/join/x/pack.json")
        assert plain_hits == []
    finally:
        pinned.shutdown()
        plain.shutdown()
