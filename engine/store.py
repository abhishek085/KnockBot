"""Everything KnockBot remembers, in one SQLite file.

A job's state is its message log plus its open knocks, so a run can wait
overnight for an answer and carry on after a restart.
"""
import json
import posixpath
import sqlite3
import threading
import time
import uuid

KEEP_DAYS = 30       # old versions of files. A bot's own files and the shared guidance keep theirs
MOST_KEPT = 20_000_000  # bytes; a bigger file has no old versions
SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, bot TEXT, title TEXT, line TEXT, at REAL, updated REAL, seen REAL,
  parent TEXT, call TEXT, plan TEXT);
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, job TEXT, data TEXT, at REAL);
CREATE TABLE IF NOT EXISTS knocks(id TEXT PRIMARY KEY, job TEXT, call TEXT UNIQUE, kind TEXT,
  status TEXT, data TEXT, answer TEXT, at REAL);
CREATE TABLE IF NOT EXISTS started(call TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS grants(site TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS allowed(site TEXT, job TEXT, PRIMARY KEY(site, job));
CREATE TABLE IF NOT EXISTS given(site TEXT, kind TEXT, PRIMARY KEY(site, kind));
CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, job TEXT, bot TEXT, at REAL);
CREATE TABLE IF NOT EXISTS usage(id INTEGER PRIMARY KEY, at REAL, job TEXT, model TEXT, ms INTEGER, tokens_in INTEGER, tokens_out INTEGER, ok INTEGER, cost REAL);
CREATE TABLE IF NOT EXISTS versions(id INTEGER PRIMARY KEY, path TEXT, at REAL, by TEXT, data BLOB);
CREATE TABLE IF NOT EXISTS access(path TEXT PRIMARY KEY, level TEXT);
CREATE TABLE IF NOT EXISTS recalled(bot TEXT, text TEXT, used INTEGER, at REAL, PRIMARY KEY(bot, text));
CREATE TABLE IF NOT EXISTS activity(id INTEGER PRIMARY KEY, at REAL, job TEXT, bot TEXT, title TEXT, how TEXT);
CREATE TABLE IF NOT EXISTS checks(id TEXT PRIMARY KEY, job TEXT, bot TEXT, title TEXT, want TEXT, data TEXT, at REAL, by TEXT);
CREATE TABLE IF NOT EXISTS ideas(id TEXT PRIMARY KEY, job TEXT, bot TEXT, at REAL, status TEXT, data TEXT, "check" TEXT);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE INDEX IF NOT EXISTS by_job ON messages(job);
CREATE INDEX IF NOT EXISTS by_time ON usage(at);
CREATE INDEX IF NOT EXISTS by_path ON versions(path);
"""


def short_title(text):
    """A job's name until the model gives it a better one."""
    line = " ".join(text.split())
    return line if len(line) <= 48 else line[:48].rsplit(" ", 1)[0] + "…"


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        self._upgrade()
        self.db.executescript(SCHEMA)
        for table, column in (("jobs", "parent TEXT"), ("jobs", "call TEXT"), ("jobs", "plan TEXT"), ("usage", "cost REAL")):
            if column.split()[0] not in self._columns(table):
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN {column}")
        self._q("DELETE FROM versions WHERE at<? AND substr(path, 1, 6)='files/'", time.time() - KEEP_DAYS * 86400)
        self._name_upgraded()
        self._find_makers()

    def _q(self, sql, *args):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def _columns(self, table):
        return [r["name"] for r in self.db.execute(f"PRAGMA table_info({table})")]

    def _upgrade(self):
        """Before jobs, each bot had one endless chat. That chat becomes the bot's first job."""
        if "bot" in self._columns("messages"):
            self.db.execute("BEGIN")
            for table in ("messages", "knocks"):
                self.db.execute(f"ALTER TABLE {table} RENAME COLUMN bot TO job")
            self.db.execute("COMMIT")
        if "always" in self._columns("sites"):
            self.db.execute("BEGIN")
            self.db.execute("CREATE TABLE IF NOT EXISTS allowed(site TEXT, job TEXT, PRIMARY KEY(site, job))")
            self.db.execute("INSERT OR IGNORE INTO allowed SELECT site, '' FROM sites WHERE always=1")
            self.db.execute("DROP TABLE sites")
            self.db.execute("COMMIT")

    def _name_upgraded(self):
        for r in self._q("SELECT job, min(at) a, max(at) b FROM messages WHERE job NOT IN (SELECT id FROM jobs) GROUP BY job"):
            said = [m["text"] for m in self.messages(r["job"]) if m["role"] == "user"]
            self._q("INSERT INTO jobs(id,bot,title,line,at,updated,seen) VALUES(?,?,?,?,?,?,?)", r["job"], r["job"], short_title(said[0]) if said else "Earlier chat",
                    said[-1][:160] if said else "", r["a"], r["b"], r["b"])

    def _find_makers(self):
        """Files saved before KnockBot kept track: the chats still say who made them."""
        if self.get("makers_found"):
            return
        for j in self.jobs():
            history = self.messages(j["id"])
            saved = {m["call"]: m["at"] for m in history if m["role"] == "tool" and m["text"].startswith("Saved ")}
            for c in (c for m in history for c in m.get("calls", [])):
                if c["id"] in saved and c["name"] == "write_file" and isinstance(c["args"], dict):
                    self.made(posixpath.normpath(str(c["args"].get("path", ""))), j["id"], j["bot"], saved[c["id"]])
        self.set("makers_found", True)

    # jobs: one piece of work for one bot, with its own chat and browser
    def new_job(self, bot, title, parent=None, call=None, plan=None):
        """A parent is the job that handed this one over, with the call that did. A plan is a workflow's steps."""
        job, now = uuid.uuid4().hex[:12], time.time()
        self._q("INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?)", job, bot, title, "", now, now, now, parent, call, json.dumps(plan) if plan else None)
        return job

    def children(self, job):
        return [dict(r) for r in self._q("SELECT * FROM jobs WHERE parent=? ORDER BY at, rowid", job)]

    def child_for(self, call):
        rows = self._q("SELECT id FROM jobs WHERE call=?", call)
        return rows[0]["id"] if rows else None

    def root(self, job):
        """The job you started, for one that was handed over."""
        while (above := self.job(job)) and above["parent"]:
            job = above["parent"]
        return job

    def family(self, job):
        """This job and everything handed over from it."""
        return [job] + [k for c in self.children(job) for k in self.family(c["id"])]

    def jobs(self):
        return [self._job(r) for r in self._q("SELECT * FROM jobs ORDER BY updated DESC")]

    def job(self, job):
        rows = self._q("SELECT * FROM jobs WHERE id=?", job)
        return self._job(rows[0]) if rows else None

    @staticmethod
    def _job(r):
        return {**dict(r), "plan": json.loads(r["plan"]) if r["plan"] else None}

    def rename(self, job, title):
        self._q("UPDATE jobs SET title=? WHERE id=?", title, job)

    def look(self, job):
        """You opened this job, so its news isn't new any more."""
        self._q("UPDATE jobs SET seen=? WHERE id=?", time.time(), job)
        for k in self.knocks(job, "open"):
            if k["kind"] == "tell":
                self.answer(k["id"], {"answer": "seen"})

    def forget(self, job):
        for table, column in (("messages", "job"), ("knocks", "job"), ("allowed", "job"), ("checks", "job"), ("ideas", "job"), ("jobs", "id")):
            self._q(f"DELETE FROM {table} WHERE {column}=?", job)

    # messages: {"role": user|assistant|tool|notice, "text": ..., "calls": [...], "call": id}
    def add(self, job, **message):
        now = time.time()
        self._q("INSERT INTO messages(job,data,at) VALUES(?,?,?)", job, json.dumps(message), now)
        if message["role"] != "tool" and message["text"].strip():
            self._q("UPDATE jobs SET line=?, updated=? WHERE id=?", " ".join(message["text"].split())[:160], now, job)

    def messages(self, job):
        rows = self._q("SELECT * FROM messages WHERE job=? ORDER BY id", job)
        return [{**json.loads(r["data"]), "id": r["id"], "at": r["at"]} for r in rows]

    def last(self, job):
        rows = self._q("SELECT data FROM messages WHERE job=? ORDER BY id DESC LIMIT 1", job)
        return json.loads(rows[0]["data"]) if rows else {}

    # knocks: approve (may I?), ask (a question), tell (just so you know)
    def knock(self, job, call, kind, **data):
        kid = uuid.uuid4().hex[:12]
        self._q("INSERT OR IGNORE INTO knocks VALUES(?,?,?,?,?,?,?,?)",
                kid, job, call, kind, "open", json.dumps(data), None, time.time())
        return self.knock_for(call)

    @staticmethod
    def _knock(r):
        return {**json.loads(r["data"]), "id": r["id"], "job": r["job"], "call": r["call"], "kind": r["kind"],
                "status": r["status"], "answer": json.loads(r["answer"]) if r["answer"] else None, "at": r["at"]}

    def knock_for(self, call):
        rows = self._q("SELECT * FROM knocks WHERE call=?", call)
        return self._knock(rows[0]) if rows else None

    def get_knock(self, kid):
        rows = self._q("SELECT * FROM knocks WHERE id=?", kid)
        return self._knock(rows[0]) if rows else None

    def knocks(self, job=None, status=None):
        rows = [self._knock(r) for r in self._q("SELECT * FROM knocks ORDER BY at")]
        return [k for k in rows if (not job or k["job"] == job) and (not status or k["status"] == status)]

    def waiting(self, job):
        return next((k for k in self.knocks(job, "open") if k["kind"] != "tell"), None)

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

    # sites bots may reach: always (job is empty), or for one job
    def allowed(self):
        return [(r["site"], r["job"]) for r in self._q("SELECT * FROM allowed ORDER BY site")]

    def allow(self, site, job=""):
        self._q("INSERT OR IGNORE INTO allowed VALUES(?,?)", site, job)

    def disallow(self, site):
        self._q("DELETE FROM allowed WHERE site=?", site)

    def end_allowed(self, job):
        self._q("DELETE FROM allowed WHERE job=? AND job<>''", job)

    # kinds of personal details a site may have without asking again
    def given(self):
        return [(r["site"], r["kind"]) for r in self._q("SELECT * FROM given ORDER BY site, kind")]

    def give(self, site, kind):
        self._q("INSERT OR IGNORE INTO given VALUES(?,?)", site, kind)

    def take_back(self, site):
        self._q("DELETE FROM given WHERE site=?", site)

    # what the dashboard adds up
    def made(self, path, job, bot, at=None):
        """A bot saved this file. If two did, the last one counts."""
        self._q("INSERT INTO files VALUES(?,?,?,?) ON CONFLICT(path) DO UPDATE SET job=excluded.job, bot=excluded.bot, at=excluded.at "
                "WHERE excluded.at >= files.at", path, job, bot, at or time.time())

    def makers(self):
        return {r["path"]: dict(r) for r in self._q("SELECT * FROM files")}

    def used(self, job, prices, model, ms, tokens_in, tokens_out, ok):
        """prices: what a million tokens read and written cost, as you entered them."""
        cost = ((tokens_in or 0) * prices[0] + (tokens_out or 0) * prices[1]) / 1e6
        self._q("INSERT INTO usage(at,job,model,ms,tokens_in,tokens_out,ok,cost) VALUES(?,?,?,?,?,?,?,?)",
                time.time(), job, model, int(ms), tokens_in, tokens_out, int(ok), cost)

    def spent(self, since):
        return self._q("SELECT coalesce(sum(cost), 0) s FROM usage WHERE at>=?", since)[0]["s"]

    # who did what, and what allowed it
    def did(self, job, bot, title, how):
        self._q("INSERT INTO activity(at,job,bot,title,how) VALUES(?,?,?,?,?)", time.time(), job, bot, title[:200], how)

    def activity(self, before=None, count=50):
        return [dict(r) for r in self._q("SELECT * FROM activity WHERE id<? ORDER BY id DESC LIMIT ?", before or 1 << 60, count)]

    # old versions of files: yours under files/, a bot's own under bots/, the shared guidance under harness/
    def keep(self, path, data, by):
        if len(data) <= MOST_KEPT:
            self._q("INSERT INTO versions(path,at,by,data) VALUES(?,?,?,?)", path, time.time(), by, data)

    def versions(self, path):
        return [dict(r) for r in self._q("SELECT id, at, by, length(data) size FROM versions WHERE path=? ORDER BY id DESC LIMIT 50", path)]

    def last_versions(self, lead):
        return [dict(r) for r in self._q("SELECT max(id) id, path, at, by, length(data) size FROM versions WHERE substr(path, 1, ?)=? GROUP BY path ORDER BY id DESC", len(lead), lead)]

    def version(self, vid):
        rows = self._q("SELECT * FROM versions WHERE id=?", vid)
        return dict(rows[0]) if rows else None

    # what bots may do with a file or folder: read (only read) or hidden. No row means edit
    def access(self):
        return {r["path"]: r["level"] for r in self._q("SELECT * FROM access")}

    def set_access(self, path, level):
        self._q("DELETE FROM access WHERE path=?", path)
        if level != "edit":
            self._q("INSERT INTO access VALUES(?,?)", path, level)

    def moved(self, old, new):
        """A file or folder has a new name: what's known about it goes along. An empty name means it's gone."""
        for table, lead in (("access", ""), ("files", ""), ("versions", "files/")):
            for r in self._q(f"SELECT DISTINCT path FROM {table}"):
                path = r["path"].removeprefix(lead)
                if r["path"].startswith(lead) and (path == old or path.startswith(old + "/")):
                    if new:
                        self._q(f"UPDATE OR REPLACE {table} SET path=? WHERE path=?", lead + new + path[len(old):], r["path"])
                    elif table != "versions":
                        self._q(f"DELETE FROM {table} WHERE path=?", r["path"])

    # getting better: recorded jobs to test changes on, and the changes suggested to you
    def add_check(self, case, by):
        cid = uuid.uuid4().hex[:12]
        self._q("INSERT INTO checks VALUES(?,?,?,?,?,?,?,?)", cid, case["job"], case["bot"], case["title"], case["want"], json.dumps(case), time.time(), by)
        return cid

    def checks(self):
        return [{**dict(r), "data": json.loads(r["data"])} for r in self._q("SELECT * FROM checks ORDER BY at DESC")]

    def marked(self, job):
        """Your thumbs down in one job: {message id: {"id", "want"}}"""
        return {r["message"]: {"id": r["id"], "want": r["want"]} for r in self._q("SELECT id, want, json_extract(data, '$.message') message FROM checks WHERE job=? AND by='you'", job)}

    def change_check(self, cid, want):
        """With new words it's worth another look, so what was tried without them goes."""
        self._q("UPDATE checks SET want=? WHERE id=?", want, cid)
        self._q("DELETE FROM ideas WHERE \"check\"=? AND status='closed'", cid)

    def settle_check(self, cid, case):
        """A workflow's case is now about the one step that went wrong."""
        self._q("UPDATE checks SET bot=?, data=? WHERE id=?", case["bot"], json.dumps(case), cid)

    def drop_check(self, cid):
        self._q("DELETE FROM checks WHERE id=?", cid)

    def add_idea(self, job, bot, check, status, data):
        self._q("INSERT INTO ideas VALUES(?,?,?,?,?,?,?)", uuid.uuid4().hex[:12], job, bot, time.time(), status, json.dumps(data), check)

    def ideas(self):
        """The latest 100: open, applied, dismissed, or closed (it didn't help)."""
        return [{**dict(r), "data": json.loads(r["data"])} for r in self._q("SELECT * FROM ideas ORDER BY at DESC LIMIT 100")]

    def open_ideas(self):
        return self._q("SELECT count(*) n FROM ideas WHERE status='open'")[0]["n"]

    def close_idea(self, iid, status):
        self._q("UPDATE ideas SET status=? WHERE id=? AND status='open'", status, iid)

    # when a soft memory last helped
    def recalled(self):
        return {(r["bot"], r["text"]): (r["used"], r["at"]) for r in self._q("SELECT * FROM recalled")}

    def recall(self, bot, text, count=1):
        self._q("INSERT INTO recalled VALUES(?,?,?,?) ON CONFLICT(bot, text) DO UPDATE SET used=used+excluded.used, at=excluded.at", bot, text, count, time.time())

    def usage(self, since):
        return [dict(r) for r in self._q("SELECT * FROM usage WHERE at>=? ORDER BY at", since)]

    def last_use(self):
        rows = self._q("SELECT * FROM usage ORDER BY id DESC LIMIT 1")
        return dict(rows[0]) if rows else None

    def get(self, key, default=None):
        rows = self._q("SELECT value FROM settings WHERE key=?", key)
        return json.loads(rows[0]["value"]) if rows else default

    def set(self, key, value):
        self._q("INSERT OR REPLACE INTO settings VALUES(?,?)", key, json.dumps(value))
