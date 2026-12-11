#!/usr/bin/env python3
"""
Registration app server.

Serves the registration page and stores everything in one SQLite database file
(registration.db): participant entries, all settings, uploaded images and fonts.
Uses only the Python 3 standard library, so there is nothing to install.

Run:
    python3 server.py
Then open http://localhost:8000 (or the computer's address on the local network).

Optional environment variables:
    PORT     port to listen on          (default 8000)
    REG_DB   path of the database file  (default ./registration.db)
    REG_PAGE HTML page to serve         (default registration-app-db.html)
"""
import json
import os
import sqlite3
import threading
from contextlib import closing
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get('REG_DB', os.path.join(HERE, 'registration.db'))
PAGE = os.environ.get('REG_PAGE', 'registration-app-db.html')
PORT = int(os.environ.get('PORT', '8000'))
LOCK = threading.Lock()


def connect():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = connect()
    with conn:
        conn.execute(
            'CREATE TABLE IF NOT EXISTS settings ('
            ' key TEXT PRIMARY KEY,'
            ' value TEXT NOT NULL)'
        )
        conn.execute(
            'CREATE TABLE IF NOT EXISTS registrations ('
            ' id TEXT PRIMARY KEY,'
            ' first_name TEXT NOT NULL,'
            ' last_name TEXT NOT NULL,'
            ' section TEXT,'
            ' bus TEXT,'
            ' reg_date TEXT)'
        )
    conn.close()


def read_state():
    with LOCK, closing(connect()) as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = 'config'").fetchone()
        settings = json.loads(row['value']) if row else {}
        regs = [
            {
                'id': r['id'],
                'first': r['first_name'],
                'last': r['last_name'],
                'section': r['section'] or '',
                'bus': r['bus'] or '',
                'date': r['reg_date'] or '',
            }
            for r in conn.execute('SELECT * FROM registrations ORDER BY rowid')
        ]
    return {'settings': settings, 'registrations': regs}


def save_settings(data):
    with LOCK, closing(connect()) as conn, conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES ('config', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (json.dumps(data, ensure_ascii=False),),
        )


def save_registrations(items):
    rows = [
        (
            str(r['id']),
            str(r.get('first', '')),
            str(r.get('last', '')),
            str(r.get('section', '')),
            str(r.get('bus', '')),
            str(r.get('date', '')),
        )
        for r in items
    ]
    with LOCK, closing(connect()) as conn, conn:
        conn.execute('DELETE FROM registrations')
        conn.executemany(
            'INSERT INTO registrations (id, first_name, last_name, section, bus, reg_date) '
            'VALUES (?, ?, ?, ?, ?, ?)',
            rows,
        )


class Handler(BaseHTTPRequestHandler):
    def send_bytes(self, code, data, ctype, extra_headers=None):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, code, payload):
        self.send_bytes(code, json.dumps(payload, ensure_ascii=False).encode('utf-8'),
                        'application/json; charset=utf-8')

    def read_json(self):
        length = int(self.headers.get('Content-Length') or 0)
        return json.loads(self.rfile.read(length).decode('utf-8') or 'null')

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ('/', '/index.html'):
            try:
                with open(os.path.join(HERE, PAGE), 'rb') as f:
                    return self.send_bytes(200, f.read(), 'text/html; charset=utf-8')
            except OSError:
                return self.send_json(404, {'error': f'{PAGE} not found next to server.py'})
        if path == '/api/state':
            return self.send_json(200, read_state())
        if path == '/api/backup':
            data = json.dumps(read_state(), ensure_ascii=False, indent=2).encode('utf-8')
            return self.send_bytes(200, data, 'application/json; charset=utf-8', {
                'Content-Disposition': 'attachment; filename="registration-backup.json"'
            })
        self.send_json(404, {'error': 'not found'})

    def do_PUT(self):
        path = urlparse(self.path).path
        try:
            body = self.read_json()
            if path == '/api/config':
                if not isinstance(body, dict):
                    return self.send_json(400, {'error': 'settings must be a JSON object'})
                save_settings(body)
                return self.send_json(200, {'ok': True})
            if path == '/api/registrations':
                if not isinstance(body, list):
                    return self.send_json(400, {'error': 'registrations must be a JSON list'})
                save_registrations(body)
                return self.send_json(200, {'ok': True, 'count': len(body)})
            self.send_json(404, {'error': 'not found'})
        except (ValueError, KeyError, TypeError, sqlite3.Error) as err:
            self.send_json(400, {'error': str(err)})

    def log_message(self, fmt, *args):
        pass  # keep the console quiet


if __name__ == '__main__':
    init_db()
    print(f'Registration server running at http://localhost:{PORT}')
    print(f'Database file: {DB_PATH}')
    print('Press Ctrl+C to stop.')
    ThreadingHTTPServer(('0.0.0.0', PORT), Handler).serve_forever()
