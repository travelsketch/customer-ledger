"""YW프롬프트생성기 테스트용 정적 서버 — 저장소 루트를 / 로 열어 ../shared/ 까지 그대로 제공합니다.
실행: python3 yongwoo-promptgen/test/serve.py [port]
"""
import http.server
import os
import socketserver
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      '.webmanifest': 'application/manifest+json', '.js': 'application/javascript',
                      '.css': 'text/css', '.svg': 'image/svg+xml', '.html': 'text/html; charset=utf-8'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    def log_message(self, *args):
        pass


if __name__ == '__main__':
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(('127.0.0.1', PORT), Handler) as httpd:
        print('serving', ROOT, 'on', PORT, flush=True)
        httpd.serve_forever()
