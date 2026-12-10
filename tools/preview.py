#!/usr/bin/env python3
"""Loopback-only static preview, with real 404s and no external form submissions."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]


class Preview(SimpleHTTPRequestHandler):
    javascript = True

    def do_GET(self):
        relative = unquote(urlsplit(self.path).path).replace("\\", "/").lstrip("/")
        parts = Path(relative).parts
        candidate = (ROOT / relative).resolve()
        if (not candidate.is_relative_to(ROOT) or any(p.startswith(".") for p in parts)
                or (parts and parts[0] in ("tools", "docs", "seo-pages.json"))):
            return self.send_error(404)
        if candidate.is_dir() and not (candidate / "index.html").is_file():
            return self.send_error(404)
        return super().do_GET()

    def do_HEAD(self):
        self.do_GET()

    def copyfile(self, source, outputfile):
        if self.command != "HEAD":
            super().copyfile(source, outputfile)

    def end_headers(self):
        script_policy = "'self' 'unsafe-inline' https://cdn.jsdelivr.net" if self.javascript else "'none'"
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src " + script_policy + "; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; frame-src 'self'; object-src 'none'; base-uri 'self'; form-action 'none'")
        super().end_headers()

    def send_error(self, code, message=None, explain=None):
        if code != 404:
            return super().send_error(code, message, explain)
        body = (ROOT / "404.html").read_bytes()
        self.send_response(404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=4178)
    parser.add_argument("--no-javascript", action="store_true", help="disable scripts for progressive-enhancement checks")
    args = parser.parse_args()
    Preview.javascript = not args.no_javascript
    server = ThreadingHTTPServer(("127.0.0.1", args.port), partial(Preview, directory=str(ROOT)))
    print(f"Local: http://127.0.0.1:{args.port}/blog/", flush=True)
    # Unreviewed previews from tools/render_article.py --draft (git-ignored, never packaged).
    for draft in sorted((ROOT / "_drafts" / "blog").glob("*.html")):
        print(f"Draft: http://127.0.0.1:{args.port}/_drafts/blog/{draft.name}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
