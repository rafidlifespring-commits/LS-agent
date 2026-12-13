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

# Embedded copies so the pages work even if the static/ folder
# was not uploaded (e.g. flat GitHub upload). Files on disk win.
_EMBEDDED = {"chat.html": '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>LifeSpring AI Agent — Test Chat</title>\n<style>\n  * { box-sizing: border-box; }\n  body { font-family: system-ui, sans-serif; margin: 0; background: #f4f6f5;\n         display: flex; flex-direction: column; height: 100vh; }\n  header { background: #14532d; color: #fff; padding: 12px 16px; }\n  header h1 { font-size: 17px; margin: 0; }\n  #mode { font-size: 12px; opacity: .9; margin-top: 2px; }\n  #mode.demo { color: #fde68a; }\n  #chat { flex: 1; overflow-y: auto; padding: 16px; max-width: 760px;\n          width: 100%; margin: 0 auto; }\n  .msg { max-width: 82%; padding: 10px 14px; border-radius: 16px;\n         margin: 6px 0; white-space: pre-wrap; line-height: 1.45; font-size: 15px; }\n  .customer { background: #14532d; color: #fff; margin-left: auto;\n              border-bottom-right-radius: 4px; }\n  .agent { background: #fff; border: 1px solid #dde3e0;\n           border-bottom-left-radius: 4px; }\n  .sys { text-align: center; color: #b45309; font-size: 12px; margin: 8px 0; }\n  form { display: flex; gap: 8px; padding: 12px; max-width: 760px;\n         width: 100%; margin: 0 auto; }\n  input { flex: 1; padding: 12px; border: 1px solid #cbd5d1;\n          border-radius: 24px; font-size: 15px; }\n  button { background: #14532d; color: #fff; border: 0; border-radius: 24px;\n           padding: 0 22px; font-size: 15px; cursor: pointer; }\n  .hint { font-size: 12px; color: #666; text-align: center; padding-bottom: 10px; }\n</style>\n</head>\n<body>\n<header>\n  <h1>LifeSpring AI Agent — test chat</h1>\n  <div id="mode">checking mode…</div>\n</header>\n<div id="chat"></div>\n<form id="f">\n  <input id="in" placeholder="Message… (Bangla / English)" autocomplete="off">\n  <button type="submit">Send</button>\n</form>\n<div class="hint">Try: “আসসালামু আলাইকুম” · “fees koto?” ·\n  “Panthapath branch e psychiatrist ke ke ache?” · “human er sathe kotha bolbo”</div>\n<script>\nconst chat = document.getElementById(\'chat\');\nlet sessionId = localStorage.getItem(\'ls_session\');\nif (!sessionId) {\n  sessionId = \'web-\' + Math.random().toString(36).slice(2, 10);\n  localStorage.setItem(\'ls_session\', sessionId);\n}\nfunction add(text, cls) {\n  const d = document.createElement(\'div\');\n  d.className = \'msg \' + cls; d.textContent = text;\n  chat.appendChild(d); chat.scrollTop = chat.scrollHeight;\n  return d;\n}\nfetch(\'/api/mode\').then(r => r.json()).then(d => {\n  const el = document.getElementById(\'mode\');\n  if (d.mode === \'demo\') {\n    el.textContent = \'DEMO MODE — built-in rule engine from the knowledge base \' +\n      \'(no AI model key configured). Add a model API key in .env for full AI replies.\';\n    el.className = \'demo\';\n  } else {\n    el.textContent = \'AI MODEL MODE (\' + d.mode + \') — replies composed by the model \' +\n      \'from the LifeSpring knowledge base + SOP.\';\n  }\n});\nadd(\'Assalamu alaikum! LifeSpring-e jogajog korar jonno dhonnobad. \' +\n    \'Apnake kivabe sohojogita korte pari?\', \'agent\');\ndocument.getElementById(\'f\').addEventListener(\'submit\', async e => {\n  e.preventDefault();\n  const input = document.getElementById(\'in\');\n  const text = input.value.trim();\n  if (!text) return;\n  input.value = \'\';\n  add(text, \'customer\');\n  const wait = add(\'…\', \'agent\');\n  try {\n    const r = await fetch(\'/api/chat\', {\n      method: \'POST\', headers: {\'Content-Type\': \'application/json\'},\n      body: JSON.stringify({session_id: sessionId, message: text})\n    });\n    const d = await r.json();\n    wait.textContent = d.reply || d.error || \'(no reply)\';\n    if (d.handover) {\n      const s = document.createElement(\'div\');\n      s.className = \'sys\';\n      s.textContent = \'⚠ handed over to a human executive — auto-reply paused\';\n      chat.appendChild(s);\n    }\n  } catch (err) {\n    wait.textContent = \'Connection error: \' + err;\n  }\n  chat.scrollTop = chat.scrollHeight;\n});\n</script>\n</body>\n</html>\n', "admin.html": '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>LifeSpring AI Agent — Admin</title>\n<style>\n  * { box-sizing: border-box; }\n  body { font-family: system-ui, sans-serif; margin: 0; background: #f4f6f5;\n         color: #1f2937; }\n  header { background: #14532d; color: #fff; padding: 12px 20px;\n           display: flex; justify-content: space-between; align-items: center; }\n  header h1 { font-size: 17px; margin: 0; }\n  main { max-width: 980px; margin: 0 auto; padding: 18px; }\n  .cards { display: grid; grid-template-columns: repeat(auto-fit,minmax(150px,1fr));\n           gap: 12px; margin-bottom: 20px; }\n  .card { background: #fff; border: 1px solid #dde3e0; border-radius: 12px;\n          padding: 14px; }\n  .card b { font-size: 26px; display: block; }\n  .card span { font-size: 12px; color: #666; }\n  h2 { font-size: 16px; margin: 22px 0 8px; }\n  table { width: 100%; border-collapse: collapse; background: #fff;\n          border: 1px solid #dde3e0; border-radius: 12px; overflow: hidden;\n          font-size: 13px; }\n  th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid #eef1f0;\n           vertical-align: top; }\n  tr:hover td { background: #f8faf9; }\n  .badge { background: #fef3c7; color: #92400e; border-radius: 8px;\n           padding: 1px 7px; font-size: 11px; }\n  button, .btn { background: #14532d; color: #fff; border: 0; border-radius: 8px;\n          padding: 8px 14px; font-size: 13px; cursor: pointer;\n          text-decoration: none; display: inline-block; }\n  input { padding: 10px; border: 1px solid #cbd5d1; border-radius: 8px;\n          font-size: 14px; }\n  #login { max-width: 340px; margin: 80px auto; background: #fff; padding: 24px;\n           border-radius: 12px; border: 1px solid #dde3e0; }\n  #detail { background: #fff; border: 1px solid #dde3e0; border-radius: 12px;\n            padding: 14px; margin-top: 10px; display: none; }\n  .m { margin: 6px 0; white-space: pre-wrap; font-size: 14px; }\n  .m b { color: #14532d; }\n  .row { display: flex; gap: 8px; flex-wrap: wrap; margin: 8px 0; }\n</style>\n</head>\n<body>\n<header><h1>LifeSpring AI Agent — Admin Backend</h1><span id="mode"></span></header>\n\n<div id="login">\n  <h2 style="margin-top:0">Admin login</h2>\n  <input id="pw" type="password" placeholder="Admin password" style="width:100%">\n  <div class="row"><button onclick="login()">Login</button></div>\n  <div id="loginerr" style="color:#b91c1c;font-size:13px"></div>\n</div>\n\n<main id="panel" style="display:none">\n  <div class="cards" id="cards"></div>\n  <div class="row">\n    <a class="btn" href="/admin/export/leads.csv">⬇ Export leads CSV</a>\n    <a class="btn" href="/admin/export/conversations.csv">⬇ Export conversations CSV</a>\n    <button onclick="loadAll()">Refresh</button>\n  </div>\n\n  <h2>Leads</h2>\n  <table><thead><tr><th>#</th><th>When</th><th>Name</th><th>Phone</th><th>Branch</th>\n    <th>Concern</th><th>Suggested professional</th><th>Status</th><th>Channel</th></tr></thead>\n    <tbody id="leads"></tbody></table>\n\n  <h2>Conversations</h2>\n  <table><thead><tr><th>#</th><th>Channel</th><th>Customer</th><th>Msgs</th>\n    <th>Last message</th><th>Updated</th><th></th></tr></thead>\n    <tbody id="convs"></tbody></table>\n  <div id="detail"></div>\n</main>\n\n<script>\nconst esc = s => (s ?? \'\').toString().replace(/[&<>"]/g,\n  c => ({\'&\':\'&amp;\',\'<\':\'&lt;\',\'>\':\'&gt;\',\'"\':\'&quot;\'}[c]));\nasync function login() {\n  const r = await fetch(\'/admin/login\', {method:\'POST\',\n    headers:{\'Content-Type\':\'application/json\'},\n    body: JSON.stringify({password: document.getElementById(\'pw\').value})});\n  if (r.ok) { show(); } else {\n    document.getElementById(\'loginerr\').textContent = \'Wrong password\';\n  }\n}\nfunction show() {\n  document.getElementById(\'login\').style.display = \'none\';\n  document.getElementById(\'panel\').style.display = \'block\';\n  loadAll();\n}\nasync function loadAll() {\n  const s = await (await fetch(\'/admin/api/stats\')).json();\n  if (s.error) return;\n  const cards = [\n    [s.conversations_today, \'Chats today\'], [s.conversations_total, \'Chats total\'],\n    [s.leads_today, \'Leads today\'], [s.leads_total, \'Leads total\'],\n    [s.handovers_open, \'Open handovers\'], [s.messages_total, \'Messages\']];\n  document.getElementById(\'cards\').innerHTML = cards.map(\n    c => `<div class="card"><b>${c[0]}</b><span>${c[1]}</span></div>`).join(\'\');\n  const leads = await (await fetch(\'/admin/api/leads\')).json();\n  document.getElementById(\'leads\').innerHTML = leads.map(l => `<tr>\n    <td>${l.id}</td><td>${esc(l.created_at)}</td><td>${esc(l.name)}</td>\n    <td>${esc(l.phone)}</td><td>${esc(l.branch)}</td><td>${esc(l.concern)}</td>\n    <td>${esc(l.suggested_professional)}</td><td>${esc(l.status)}</td>\n    <td>${esc(l.channel)}</td></tr>`).join(\'\') ||\n    \'<tr><td colspan="9">No leads yet</td></tr>\';\n  const convs = await (await fetch(\'/admin/api/conversations\')).json();\n  document.getElementById(\'convs\').innerHTML = convs.map(c => `<tr>\n    <td>${c.id}</td><td>${esc(c.channel)}</td><td>${esc(c.external_id)}</td>\n    <td>${c.message_count}</td>\n    <td>${esc((c.last_message||\'\').slice(0,90))} ${c.handover ?\n      \'<span class="badge">HANDOVER: \'+esc(c.handover_reason||\'\')+\'</span>\' : \'\'}</td>\n    <td>${esc(c.updated_at)}</td>\n    <td><button onclick="openConv(${c.id})">Read</button></td></tr>`).join(\'\') ||\n    \'<tr><td colspan="7">No conversations yet</td></tr>\';\n}\nasync function openConv(id) {\n  const c = await (await fetch(\'/admin/api/conversation/\' + id)).json();\n  const d = document.getElementById(\'detail\');\n  d.style.display = \'block\';\n  d.innerHTML = `<h2 style="margin-top:0">Conversation #${c.id} (${esc(c.channel)})\n    ${c.handover ? \'<span class="badge">HANDOVER: \'+esc(c.handover_reason||\'\')+\'</span>\' : \'\'}</h2>` +\n    c.messages.map(m => `<div class="m"><b>${esc(m.role)}:</b> ${esc(m.text)}\n      <span style="color:#999;font-size:11px">${esc(m.created_at)}</span></div>`).join(\'\');\n  d.scrollIntoView({behavior:\'smooth\'});\n}\nfetch(\'/api/mode\').then(r=>r.json()).then(d =>\n  document.getElementById(\'mode\').textContent = \'mode: \' + d.mode);\n// If a session cookie already exists, skip the login box.\nfetch(\'/admin/api/stats\').then(r => { if (r.ok) show(); });\n</script>\n</body>\n</html>\n'}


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
            if name in _EMBEDDED:
                return self._send(200, _EMBEDDED[name].encode("utf-8"),
                                  "text/html; charset=utf-8")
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
