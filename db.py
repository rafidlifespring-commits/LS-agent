"""SQLite storage: conversations, messages, leads."""
import json
import os
import sqlite3
import threading
from datetime import datetime, timezone

DB_PATH = os.environ.get(
    "AGENT_DB_PATH",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent.db"),
)

_lock = threading.Lock()


def _conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init_db():
    with _lock, _conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            channel TEXT NOT NULL DEFAULT 'web',
            external_id TEXT NOT NULL,
            language TEXT,
            slots TEXT NOT NULL DEFAULT '{}',
            handover INTEGER NOT NULL DEFAULT 0,
            handover_reason TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(channel, external_id)
        );
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id INTEGER NOT NULL REFERENCES conversations(id),
            role TEXT NOT NULL,           -- customer | agent | system
            text TEXT NOT NULL,
            intent TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id INTEGER REFERENCES conversations(id),
            name TEXT,
            phone TEXT,
            branch TEXT,
            concern TEXT,
            suggested_professional TEXT,
            status TEXT NOT NULL DEFAULT 'new',
            channel TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """)


def get_or_create_conversation(channel, external_id):
    with _lock, _conn() as c:
        row = c.execute(
            "SELECT * FROM conversations WHERE channel=? AND external_id=?",
            (channel, external_id)).fetchone()
        if row:
            return dict(row)
        now = _now()
        cur = c.execute(
            "INSERT INTO conversations (channel, external_id, created_at, updated_at)"
            " VALUES (?,?,?,?)", (channel, external_id, now, now))
        row = c.execute("SELECT * FROM conversations WHERE id=?",
                        (cur.lastrowid,)).fetchone()
        return dict(row)


def update_conversation(conv_id, slots=None, language=None,
                        handover=None, handover_reason=None):
    with _lock, _conn() as c:
        sets, vals = ["updated_at=?"], [_now()]
        if slots is not None:
            sets.append("slots=?"); vals.append(json.dumps(slots, ensure_ascii=False))
        if language is not None:
            sets.append("language=?"); vals.append(language)
        if handover is not None:
            sets.append("handover=?"); vals.append(1 if handover else 0)
        if handover_reason is not None:
            sets.append("handover_reason=?"); vals.append(handover_reason)
        vals.append(conv_id)
        c.execute(f"UPDATE conversations SET {', '.join(sets)} WHERE id=?", vals)


def add_message(conv_id, role, text, intent=None):
    with _lock, _conn() as c:
        c.execute(
            "INSERT INTO messages (conversation_id, role, text, intent, created_at)"
            " VALUES (?,?,?,?,?)", (conv_id, role, text, intent, _now()))
        c.execute("UPDATE conversations SET updated_at=? WHERE id=?", (_now(), conv_id))


def history(conv_id, limit=20):
    with _lock, _conn() as c:
        rows = c.execute(
            "SELECT role, text, intent, created_at FROM messages"
            " WHERE conversation_id=? ORDER BY id DESC LIMIT ?",
            (conv_id, limit)).fetchall()
    return [dict(r) for r in reversed(rows)]


def upsert_lead(conv_id, channel, name=None, phone=None, branch=None,
                concern=None, suggested_professional=None, status=None):
    """Create or update the lead for a conversation. Returns lead id or None."""
    if not phone and not name:
        return None
    with _lock, _conn() as c:
        row = c.execute("SELECT * FROM leads WHERE conversation_id=? ORDER BY id DESC",
                        (conv_id,)).fetchone()
        now = _now()
        if row:
            lead = dict(row)
            for key, val in [("name", name), ("phone", phone), ("branch", branch),
                             ("concern", concern),
                             ("suggested_professional", suggested_professional),
                             ("status", status)]:
                if val:
                    lead[key] = val
            c.execute(
                "UPDATE leads SET name=?, phone=?, branch=?, concern=?,"
                " suggested_professional=?, status=?, updated_at=? WHERE id=?",
                (lead["name"], lead["phone"], lead["branch"], lead["concern"],
                 lead["suggested_professional"], lead["status"], now, lead["id"]))
            return lead["id"]
        cur = c.execute(
            "INSERT INTO leads (conversation_id, name, phone, branch, concern,"
            " suggested_professional, status, channel, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (conv_id, name, phone, branch, concern, suggested_professional,
             status or "new", channel, now, now))
        return cur.lastrowid


def list_conversations(limit=100):
    with _lock, _conn() as c:
        rows = c.execute("""
            SELECT cv.*, (SELECT text FROM messages m WHERE m.conversation_id=cv.id
                          ORDER BY m.id DESC LIMIT 1) AS last_message,
                   (SELECT COUNT(*) FROM messages m WHERE m.conversation_id=cv.id)
                          AS message_count
            FROM conversations cv ORDER BY cv.updated_at DESC LIMIT ?""",
            (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_conversation(conv_id):
    with _lock, _conn() as c:
        row = c.execute("SELECT * FROM conversations WHERE id=?", (conv_id,)).fetchone()
        if not row:
            return None
        msgs = c.execute(
            "SELECT role, text, intent, created_at FROM messages"
            " WHERE conversation_id=? ORDER BY id", (conv_id,)).fetchall()
    out = dict(row)
    out["messages"] = [dict(m) for m in msgs]
    return out


def list_leads(limit=500):
    with _lock, _conn() as c:
        rows = c.execute("SELECT * FROM leads ORDER BY id DESC LIMIT ?",
                         (limit,)).fetchall()
    return [dict(r) for r in rows]


def all_messages_for_export():
    with _lock, _conn() as c:
        rows = c.execute("""
            SELECT cv.id AS conversation_id, cv.channel, cv.external_id,
                   cv.handover, cv.handover_reason, m.role, m.text, m.intent,
                   m.created_at
            FROM messages m JOIN conversations cv ON cv.id=m.conversation_id
            ORDER BY cv.id, m.id""").fetchall()
    return [dict(r) for r in rows]


def stats():
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with _lock, _conn() as c:
        def one(sql, args=()):
            return c.execute(sql, args).fetchone()[0]
        return {
            "conversations_total": one("SELECT COUNT(*) FROM conversations"),
            "conversations_today": one(
                "SELECT COUNT(*) FROM conversations WHERE created_at LIKE ?",
                (today + "%",)),
            "leads_total": one("SELECT COUNT(*) FROM leads"),
            "leads_today": one(
                "SELECT COUNT(*) FROM leads WHERE created_at LIKE ?", (today + "%",)),
            "handovers_open": one(
                "SELECT COUNT(*) FROM conversations WHERE handover=1"),
            "messages_total": one("SELECT COUNT(*) FROM messages"),
        }
