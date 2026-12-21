"""Password-free, read-only viewer for published replay files and notes."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from catalog import Library, WEB, BASE, LEGACY, ROOT, path_in

PAGES = {"index.html", "review.html", "players.html", "tags.html", "dictionary.json"}
JSON = "application/json; charset=utf-8"
HTML = "text/html; charset=utf-8"
def byte_range(header, size):
    if header is None:
        return (0, size - 1)
    match = re.fullmatch(r"bytes=(\d{0,16})-(\d{0,16})", header.strip(), re.ASCII)
    if match and (match[1] or match[2]):
        if match[1]:
            start = int(match[1])
            end = min(size - 1, int(match[2])) if match[2] else size - 1
        else:
            start, end = max(0, size - int(match[2])), size - 1
        if start <= end:
            return start, end
    raise ValueError("Invalid byte range")


class ReadOnly(BaseHTTPRequestHandler):
    server_version = "Replay"
    sys_version = ""
    timeout = 20

    def log_message(self, *args):
        pass

    def reply(self, status, length=0, mime=None, **headers):
        self.send_response(status)
        self.send_header("Content-Length", str(length))
        if mime:
            self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                         "style-src 'self' 'unsafe-inline'; object-src 'none'; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()

    def deny_write(self):
        self.reply(405, Allow="GET, HEAD")

    do_POST = do_PUT = do_PATCH = do_DELETE = deny_write

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            self.serve()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
            self.close_connection = True

    def serve(self):
        host, port = self.server.server_address
        if self.headers.get("Host") not in (host, f"{host}:{port}"):
            return self.reply(404)
        try:
            url = urlsplit(self.path)
            path = unquote(url.path, errors="strict")
        except ValueError:
            return self.reply(400)
        if url.scheme or url.netloc or not path.startswith("/") or "//" in path:
            return self.reply(400)
        rel = path[1:]
        old = self.server.alias
        if old and (rel == old or rel.startswith(old + "/")):
            rel = rel[len(old):].lstrip("/")
            if rel in PAGES or not rel:
                target = "/" + rel + ("?" + url.query if url.query else "")
                if not re.fullmatch(r"[\x21-\x7e]+", target):
                    return self.reply(400)
                return self.reply(302, Location=target)
            # Existing tabs can still fetch their images and media under the old prefix.
        body = self.command == "GET"
        if rel == "library.json":
            data = json.dumps(self.server.library.list(), ensure_ascii=False).encode()
            self.reply(200, len(data), JSON)
            if body:
                self.wfile.write(data)
            return
        rel = rel or "index.html"
        try:
            if rel in PAGES:
                p = path_in(WEB, WEB / rel)
                mime = JSON if rel.endswith(".json") else HTML
            else:
                match = self.server.library.resolve(rel)
                if match is None:
                    return self.reply(404)
                p, mime = match
            src = os.fdopen(os.open(p, os.O_RDONLY | getattr(os,"O_NOFOLLOW",0) | getattr(os,"O_BINARY",0)), "rb")
        except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
            return self.reply(404)
        with src:
            size = os.fstat(src.fileno()).st_size
            header = self.headers.get("Range")
            try:
                start, end = byte_range(header, size)
            except ValueError:
                return self.reply(416, Content_Range=f"bytes */{size}")
            left = end - start + 1
            extra = {"Content_Range": f"bytes {start}-{end}/{size}"} if header else {}
            self.reply(206 if header else 200, left, mime, Accept_Ranges="bytes", **extra)
            if body:
                src.seek(start)
                while left > 0:
                    buf = src.read(min(left, 128 * 1024))
                    if not buf:
                        break
                    self.wfile.write(buf)
                    left -= len(buf)


class Viewer(ThreadingHTTPServer):
    request_queue_size = 32

    def __init__(self, ip, port, alias=""):
        address = ipaddress.IPv4Address(ip)
        if not address.is_loopback:
            raise ValueError("请使用本机回环地址 127.0.0.1")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{0,80}", alias):
            raise ValueError("旧网址前缀格式错误")
        self.alias = alias
        self.library = Library()
        if not self.library.list():
            raise ValueError("没有通过校验的已发布球局")
        self.old_media = {}
        super().__init__((str(address), port), ReadOnly)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="已发布球局的免密码只读预览")
    parser.add_argument("--ip", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8876)
    parser.add_argument("--old-prefix", default="", help="可选，仅重定向旧页面链接")
    args = parser.parse_args()
    with Viewer(args.ip, args.port, args.old_prefix) as server:
        print("只读 · 无访问码　http://%s:%s/" % server.server_address, flush=True)
        server.serve_forever()
