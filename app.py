"""LifeSpring AI agent — web server.

Run:  python3 app.py            (http://localhost:8765)
Pages:
  /            test chat (talk to the agent as a customer)
  /admin       admin backend panel (login: ADMIN_PASSWORD from .env)
API:
  POST /api/chat                  {session_id, message} -> {reply, ...}
  GET  /api/mode                  active mode (demo / model:...)
Admin API (login cookie required):
  GET  /admin/api/stats|conversations|conversation/<id>|leads
  GET  /admin/export/leads.csv|conversations.csv
Meta webhooks: see meta.py / SETUP.md
"""
import csv
import hashlib
import io
import json
import os
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import agent
import db
import meta

agent.load_env()
PORT = int(os.environ.get("PORT", "8765"))
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "lifespring-admin")
_sessions = set()
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


def _csv_response(rows, fields):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for r in rows:
        writer.writerow(r)
    return buf.getvalue().encode("utf-8-sig")  # BOM so Excel reads Bangla


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    # ------------------------------------------------------------ helpers
    def _send(self, code, body, content_type="application/json; charset=utf-8",
              extra_headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            return json.loads(raw or b"{}"), raw
        except json.JSONDecodeError:
            return {}, raw

    def _admin_ok(self):
        cookie = self.headers.get("Cookie") or ""
        for part in cookie.split(";"):
            part = part.strip()
            if part.startswith("admin_session="):
                return part.split("=", 1)[1] in _sessions
        return False

    def _static(self, name):
        path = os.path.join(STATIC_DIR, name)
        if not os.path.exists(path):
            return self._send(404, {"error": "not found"})
        with open(path, "rb") as f:
            self._send(200, f.read(), "text/html; charset=utf-8")

    def log_message(self, fmt, *args):
        print(f"[http] {self.command} {self.path}")

    # ------------------------------------------------------------ GET
    def do_GET(self):
        url = urlparse(self.path)
        path, params = url.path, parse_qs(url.query)

        if path in ("/", "/chat"):
            return self._static("chat.html")
        if path == "/admin":
            return self._static("admin.html")
        if path == "/api/mode":
            return self._send(200, {"mode": agent.active_mode(),
                                    "professionals": len(agent.KB.professionals)})
        if path in ("/webhook/meta", "/webhook/whatsapp"):
            challenge = meta.verify_handshake(params)
            if challenge:
                return self._send(200, challenge, "text/plain")
            return self._send(403, {"error": "verification failed"})

        if path.startswith("/admin/"):
            if not self._admin_ok():
                return self._send(401, {"error": "login required"})
            if path == "/admin/api/stats":
                return self._send(200, db.stats())
            if path == "/admin/api/conversations":
                return self._send(200, db.list_conversations())
            if path.startswith("/admin/api/conversation/"):
                conv = db.get_conversation(int(path.rsplit("/", 1)[1]))
                return self._send(200 if conv else 404, conv or {"error": "not found"})
            if path == "/admin/api/leads":
                return self._send(200, db.list_leads())
            if path == "/admin/export/leads.csv":
                body = _csv_response(db.list_leads(limit=10000),
                    ["id", "created_at", "name", "phone", "branch", "concern",
                     "suggested_professional", "status", "channel",
                     "conversation_id", "updated_at"])
                return self._send(200, body, "text/csv; charset=utf-8",
                    {"Content-Disposition": "attachment; filename=leads.csv"})
            if path == "/admin/export/conversations.csv":
                body = _csv_response(db.all_messages_for_export(),
                    ["conversation_id", "channel", "external_id", "handover",
                     "handover_reason", "role", "text", "intent", "created_at"])
                return self._send(200, body, "text/csv; charset=utf-8",
                    {"Content-Disposition": "attachment; filename=conversations.csv"})
        return self._send(404, {"error": "not found"})

    # ------------------------------------------------------------ POST
    def do_POST(self):
        url = urlparse(self.path)
        path = url.path

        if path == "/api/chat":
            data, _ = self._read_json()
            session_id = str(data.get("session_id") or "web-anonymous")
            message = str(data.get("message") or "")
            if not message.strip():
                return self._send(400, {"error": "message required"})
            return self._send(200, agent.handle_message("web", session_id, message))

        if path == "/admin/login":
            data, _ = self._read_json()
            if secrets.compare_digest(str(data.get("password") or ""), ADMIN_PASSWORD):
                token = hashlib.sha256(secrets.token_bytes(32)).hexdigest()
                _sessions.add(token)
                return self._send(200, {"ok": True},
                    extra_headers={"Set-Cookie":
                        f"admin_session={token}; Path=/; HttpOnly; SameSite=Lax"})
            return self._send(401, {"error": "wrong password"})

        if path in ("/webhook/meta", "/webhook/whatsapp"):
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            if not meta.verify_signature(raw, self.headers.get("X-Hub-Signature-256")):
                return self._send(403, {"error": "bad signature"})
            try:
                payload = json.loads(raw or b"{}")
            except json.JSONDecodeError:
                return self._send(400, {"error": "bad json"})
            if path == "/webhook/meta":
                handled = meta.handle_meta_event(payload)
            else:
                handled = meta.handle_whatsapp_event(payload)
            return self._send(200, {"handled": handled})

        return self._send(404, {"error": "not found"})


def main():
    db.init_db()
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"LifeSpring AI agent running: http://localhost:{PORT}")
    print(f"  test chat : http://localhost:{PORT}/")
    print(f"  admin     : http://localhost:{PORT}/admin")
    print(f"  mode      : {agent.active_mode()}"
          + ("  (no model API key — built-in demo engine)"
             if agent.active_mode() == "demo" else ""))
    print(f"  knowledge : {len(agent.KB.professionals)} available professionals, "
          f"{len(agent.KB.chunks)} KB chunks")
    server.serve_forever()


if __name__ == "__main__":
    main()
