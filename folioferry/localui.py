"""Loopback-only, one-folder desktop surface; never accepts a root path from HTTP."""
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
import json
import secrets
import sqlite3
import threading
import webbrowser
from urllib.parse import urlsplit
from .core import Problem

def server(desk, port=0):
    token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):

        def log_message(self, fmt, *args):
            pass

        def reply(self, status, payload, mime='application/json; charset=utf-8'):
            if not isinstance(payload, bytes):
                payload = json.dumps(payload, ensure_ascii=True).encode()
            self.send_response(status)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(payload)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(payload)

        def safe(self):
            return self.headers.get('Host') == f'127.0.0.1:{self.server.server_port}'

        def authorized(self):
            return hmac.compare_digest(token, self.headers.get('X-Folio-Session', ''))

        def do_GET(self):
            if not self.safe():
                return self.reply(403, {'error': 'Wrong host.'})
            if self.path in ('/', '/desk.js', '/desk.css'):
                name, mime = {'/': ('index.html', 'text/html'), '/desk.js': ('desk.js', 'text/javascript'), '/desk.css': ('desk.css', 'text/css')}[self.path]
                return self.reply(200, files('folioferry').joinpath('static', name).read_bytes(), mime + '; charset=utf-8')
            if not self.authorized():
                return self.reply(403, {'error': 'Open the URL printed by FolioFerry in this session.'})
            try:
                if self.path == '/api/desk':
                    return self.reply(200, dict(plan=desk.preview(), rules=desk.rules(), history=desk.history()))
                if self.path.startswith('/api/batch/'):
                    return self.reply(200, desk.batch(self.path.split('/')[-1]))
                self.reply(404, {'error': 'Not found.'})
            except (ValueError, OSError, sqlite3.Error) as e:
                self.reply(409, {'error': str(e)})

        def do_POST(self):
            if not self.safe() or not self.authorized() or self.headers.get('Origin') != f'http://127.0.0.1:{self.server.server_port}':
                return self.reply(403, {'error': 'Wrong session or origin.'})
            try:
                if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
                    raise Problem('Expected JSON.')
                length = int(self.headers.get('Content-Length', '0'))
                if not 1 <= length <= 1048576:
                    raise Problem('Request is empty or too large.')
                q = json.loads(self.rfile.read(length))
                if not isinstance(q, dict):
                    raise Problem('Expected a JSON object.')
                if self.path == '/api/rules':
                    ans = desk.save_rules(q['rules'])
                elif self.path == '/api/apply':
                    ans = desk.apply(q['plan'], q['names'])
                elif self.path == '/api/undo':
                    ans = desk.undo(q['batch'])
                elif self.path == '/api/reconcile':
                    ans = desk.reconcile()
                else:
                    return self.reply(404, {'error': 'Not found.'})
                self.reply(200, ans)
            except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as e:
                self.reply(409, {'error': str(e)})
    http = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    return (http, f'http://127.0.0.1:{http.server_port}/#{token}')

def launch(desk, no_browser=False, port=0):
    http, url = server(desk, port)
    print(f'FolioFerry · {desk.root}\nOpen {url}\nStop with Ctrl+C.', flush=True)
    if not no_browser:
        threading.Timer(0.15, webbrowser.open, args=(url,)).start()
    try:
        http.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        http.server_close()
