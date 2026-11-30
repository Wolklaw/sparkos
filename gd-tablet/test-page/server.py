#!/usr/bin/env python3
"""A tiny stand-in for a venue web app, for testing GD Tablet on an emulator. Not GestionDirecte.

    python3 gd-tablet/test-page/server.py [port]        (default 8099; the emulator reaches the PC at http://10.0.2.2:PORT/)

Accounts (invented): department / dept-pass  is the generic account; head / head-pass  is a department head.
The page shows who is signed in, so a screenshot proves the switch. It sets a session cookie and keeps the name in
localStorage too, so the test shows that the tablet wipes both.
"""
import http.server
import secrets
import sys
from urllib.parse import parse_qs

ACCOUNTS = {"department": "dept-pass", "head": "head-pass"}
SESSIONS = {}

PAGE = """<!doctype html><meta name=viewport content="width=device-width,initial-scale=1"><title>Test venue</title>
<style>body{font:20px monospace;background:#0a1517;color:#d4f1ec;margin:0;padding:24px}
input,button{font:inherit;padding:10px;margin:6px 0;display:block;width:100%;box-sizing:border-box;border-radius:3px;border:1px solid #143a3d;background:#04090b;color:#d4f1ec}
button{background:#3de8c8;color:#02130f;font-weight:bold}.who{font-size:32px;color:#3de8c8}.err{color:#ff2e88}</style>
@@BODY@@"""

LOGIN = PAGE.replace("@@BODY@@", """<h1>Test venue: sign in</h1><p class=err>@1@</p>
<form method=post action=/login><input name=username placeholder=username autocomplete=off>
<input name=password type=password placeholder=password><button type=submit>Sign in</button></form>""")

HOME = PAGE.replace("@@BODY@@", """<h1>Test venue</h1><p>Signed in as</p><p class=who id=who>@1@</p>
<p id=ls></p><p>Page loaded at @2@</p>
<script>var w=document.getElementById('who').textContent;var old=localStorage.getItem('last');
document.getElementById('ls').textContent='localStorage from before: '+(old||'(empty)');localStorage.setItem('last',w);</script>""")


class H(http.server.BaseHTTPRequestHandler):
    def user(self):
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "sid":
                return SESSIONS.get(v)
        return None

    def send(self, body, status=200, headers=()):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        import time
        u = self.user()
        if u:
            self.send(HOME.replace("@1@", u).replace("@2@", time.strftime("%H:%M:%S")))
        else:
            self.send(LOGIN.replace("@1@", ""))

    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0"))
        f = parse_qs(self.rfile.read(n).decode())
        name, pw = f.get("username", [""])[0], f.get("password", [""])[0]
        if ACCOUNTS.get(name) == pw and pw:
            sid = secrets.token_hex(8)
            SESSIONS[sid] = name
            self.send("", 302, [("Location", "/"), ("Set-Cookie", "sid=%s; Path=/; HttpOnly" % sid)])
        else:
            self.send(LOGIN.replace("@1@", "Wrong user name or password."), 401)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8099
    http.server.ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
