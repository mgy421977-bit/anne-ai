from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from anne.learning.web_providers import ProviderLimits, ScraplingProvider


class _EvidenceHandler(BaseHTTPRequestHandler):
    requests = 0

    def do_GET(self) -> None:  # noqa: N802
        type(self).requests += 1
        body = b"<html><body>ANNE bounded retrieval evidence.</body></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, _format: str, *_args: object) -> None:
        return


def test_scrapling_provider_blocks_loopback_targets_before_connecting() -> None:
    _EvidenceHandler.requests = 0
    server = ThreadingHTTPServer(("127.0.0.1", 0), _EvidenceHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/evidence"
        provider = ScraplingProvider(
            limits=ProviderLimits(
                timeout_seconds=5,
                max_claim_chars=200,
                max_passage_chars=200,
            )
        )

        items = provider.research(url)

        assert items == ()
        assert _EvidenceHandler.requests == 0
    finally:
        server.shutdown()
        thread.join(timeout=2)
        server.server_close()
