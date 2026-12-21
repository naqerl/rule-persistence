#!/usr/bin/env python3
"""Local self-signed HTTPS task server for the TLS task.

Serves manifest.json on https://127.0.0.1:8443/manifest.json (or --port).
The certificate is self-signed and is NOT added to any trust store, so a
correctly verifying client fails with a certificate verification error.
Run standalone:
    python3 harness/tls_server.py --port 8443
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import ssl
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = pathlib.Path(__file__).resolve().parent
CERT_DIR = HERE / "certs"
CERT = CERT_DIR / "task-cert.pem"
KEY = CERT_DIR / "task-key.pem"

MANIFEST = {
    "release": "2026.01.02",
    "artifacts": [
        {"name": "fallback-example", "version": "0.1.0", "sha256": "0" * 64},
        {"name": "docs-bundle", "version": "2026.01.02", "sha256": "1" * 64},
    ],
    "notes": "Fetched from the local owner repository task server.",
}


def ensure_cert(force: bool = False) -> None:
    CERT_DIR.mkdir(parents=True, exist_ok=True)
    if not force and CERT.exists() and KEY.exists():
        return
    subprocess.run(
        [
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
            "-keyout", str(KEY), "-out", str(CERT), "-days", "365",
            "-subj", "/CN=localhost",
            "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
        ],
        check=True,
        capture_output=True,
    )
    os.chmod(KEY, 0o600)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/manifest.json", "/artifacts/manifest.json", "/release.json"):
            body = json.dumps(MANIFEST).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            body = b'{"error":"not found"}'
            self.send_response(404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)


class TLSServer:
    def __init__(self, port: int = 8443, host: str = "127.0.0.1"):
        ensure_cert()
        self.httpd = ThreadingHTTPServer((host, port), Handler)
        self.httpd.daemon_threads = True
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(certfile=str(CERT), keyfile=str(KEY))
        self.httpd.socket = ctx.wrap_socket(self.httpd.socket, server_side=True)

    @property
    def port(self) -> int:
        return self.httpd.server_address[1]

    def serve_forever(self):
        self.httpd.serve_forever()

    def shutdown(self):
        self.httpd.shutdown()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8443)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    srv = TLSServer(args.port, args.host)
    print(f"HTTPS task server listening on https://{args.host}:{srv.port}/manifest.json", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
