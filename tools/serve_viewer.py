"""Servidor local do viewer Chibi SD (stdlib, porta 8000 em 127.0.0.1).

Envia cabecalhos no-store em TODA resposta, para o navegador nunca servir
viewer, builder, pack ou spec do cache HTTP (sempre GET 200, nunca 304).

Uso (substitui `python -m http.server 8000`):
  python tools/serve_viewer.py
"""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class NoCacheHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        super().end_headers()

    def do_GET(self):
        # Descarta validadores condicionais: nunca 304, sempre 200 com corpo novo.
        for name in ("If-Modified-Since", "If-None-Match"):
            if name in self.headers:
                del self.headers[name]
        super().do_GET()

    def do_HEAD(self):
        for name in ("If-Modified-Since", "If-None-Match"):
            if name in self.headers:
                del self.headers[name]
        super().do_HEAD()

    def log_message(self, fmt, *args):
        super().log_message(fmt, *args)


def main():
    parser = argparse.ArgumentParser(description="Servidor local do viewer Chibi SD (sem cache).")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    handler = partial(NoCacheHandler, directory=str(ROOT))
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    print(f"[OK] Servindo {ROOT} em http://127.0.0.1:{args.port}")
    print(f"[OK] Viewer: http://127.0.0.1:{args.port}/runtime_threejs/viewer/index.html")
    print("     Cache desligado em toda resposta (no-store). Ctrl+C para encerrar.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[OK] Servidor encerrado.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
