"""테스트용 작은 정적 서버 — 저장소 루트를 http://127.0.0.1:PORT/ 로 엽니다.

ui-test.py 가 import 해서 쓰거나, 아래처럼 단독으로 띄울 수 있습니다.
    python3 yongwoo-omok/test/serve.py 8123
"""
import functools
import http.server
import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]   # 저장소 루트 (customer-ledger)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def start_server(port=8123, directory=None):
    directory = str(directory or ROOT)
    handler = functools.partial(QuietHandler, directory=directory)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8123
    server = start_server(port)
    print("serving", ROOT, "on", port, flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        server.shutdown()
