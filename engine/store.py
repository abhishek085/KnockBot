"""Everything KnockBot remembers, in one SQLite file.

A bot's state is its message log plus its open knocks, so a run can wait
overnight for an answer and carry on after a restart.
"""
import json
import sqlite3
import threading
import time
import uuid

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, bot TEXT, data TEXT, at REAL);
CREATE TABLE IF NOT EXISTS knocks(id TEXT PRIMARY KEY, bot TEXT, call TEXT UNIQUE, kind TEXT,
  status TEXT, data TEXT, answer TEXT, at REAL);
CREATE TABLE IF NOT EXISTS started(call TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS grants(site TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
"""


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        self.db.executescript(SCHEMA)

    def _q(self, sql, *args):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    # messages: {"role": user|assistant|tool|notice, "text": ..., "calls": [...], "call": id}
    def add(self, bot, **message):
        self._q("INSERT INTO messages(bot,data,at) VALUES(?,?,?)", bot, json.dumps(message), time.time())

    def messages(self, bot):
        rows = self._q("SELECT * FROM messages WHERE bot=? ORDER BY id", bot)
        return [{**json.loads(r["data"]), "id": r["id"], "at": r["at"]} for r in rows]

    def clear(self, bot):
        self._q("DELETE FROM messages WHERE bot=?", bot)
        self._q("DELETE FROM knocks WHERE bot=?", bot)

    # knocks: approve (may I?), ask (a question), tell (just so you know)
    def knock(self, bot, call, kind, **data):
        kid = uuid.uuid4().hex[:12]
        self._q("INSERT OR IGNORE INTO knocks VALUES(?,?,?,?,?,?,?,?)",
                kid, bot, call, kind, "open", json.dumps(data), None, time.time())
        return self.knock_for(call)

    @staticmethod
    def _knock(r):
        return {**json.loads(r["data"]), "id": r["id"], "bot": r["bot"], "call": r["call"], "kind": r["kind"],
                "status": r["status"], "answer": json.loads(r["answer"]) if r["answer"] else None, "at": r["at"]}

    def knock_for(self, call):
        rows = self._q("SELECT * FROM knocks WHERE call=?", call)
        return self._knock(rows[0]) if rows else None

    def get_knock(self, kid):
        rows = self._q("SELECT * FROM knocks WHERE id=?", kid)
        return self._knock(rows[0]) if rows else None

    def knocks(self, bot=None, status=None):
        rows = [self._knock(r) for r in self._q("SELECT * FROM knocks ORDER BY at")]
        return [k for k in rows if (not bot or k["bot"] == bot) and (not status or k["status"] == status)]

    def waiting(self, bot):
        return next((k for k in self.knocks(bot, "open") if k["kind"] != "tell"), None)

    def answer(self, kid, answer):
        """Close a knock once. A second answer to the same knock changes nothing."""
        with self.lock:
            cur = self.db.execute("UPDATE knocks SET status='closed', answer=? WHERE id=? AND status='open'",
                                  (json.dumps(answer), kid))
            return cur.rowcount == 1

    # actions that may have changed something outside KnockBot
    def start(self, call):
        self._q("INSERT OR IGNORE INTO started VALUES(?)", call)

    def was_started(self, call):
        return bool(self._q("SELECT 1 FROM started WHERE call=?", call))

    def grants(self):
        return [r["site"] for r in self._q("SELECT site FROM grants ORDER BY site")]

    def grant(self, site):
        self._q("INSERT OR IGNORE INTO grants VALUES(?)", site)

    def revoke(self, site):
        self._q("DELETE FROM grants WHERE site=?", site)

    def get(self, key, default=None):
        rows = self._q("SELECT value FROM settings WHERE key=?", key)
        return json.loads(rows[0]["value"]) if rows else default

    def set(self, key, value):
        self._q("INSERT OR REPLACE INTO settings VALUES(?,?)", key, json.dumps(value))
