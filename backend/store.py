"""The database: data/jobs.db. The tracker and a search use it at the same time."""
import hashlib
import json
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))  # shown everywhere, whatever the server clock uses

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs(
  id TEXT PRIMARY KEY, source TEXT, url TEXT, title TEXT, company TEXT, country TEXT, location TEXT, text TEXT,
  email TEXT, posted REAL, salary_low REAL, salary_high REAL, status TEXT, notes TEXT, found REAL, experience TEXT);
CREATE TABLE IF NOT EXISTS applications(
  n INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT, at REAL, email TEXT, title TEXT, company TEXT, country TEXT,
  resume TEXT, subject TEXT, body TEXT, url TEXT, status TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS fetched(url TEXT PRIMARY KEY, at REAL);
CREATE TABLE IF NOT EXISTS runs(source TEXT PRIMARY KEY, at REAL, found INTEGER, error TEXT);
CREATE TABLE IF NOT EXISTS searches(
  n INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, engine TEXT DEFAULT '', country TEXT DEFAULT '', q TEXT DEFAULT '', error TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS clicked(job_id TEXT PRIMARY KEY, at REAL, before TEXT);
CREATE TABLE IF NOT EXISTS running(one INTEGER PRIMARY KEY, at REAL);
CREATE TABLE IF NOT EXISTS progress(one INTEGER PRIMARY KEY, what TEXT);  -- what a running search reads now, for the tracker
"""
RANK = {"rejected": 0, "no_email": 1, "review": 2, "ready": 3}
WAITING = "('ready','review','no_email')"  # not applied to and not skipped
COUNTED = "('sent','sending','uncertain')"  # may have reached the employer
STUCK = 15 * 60  # a search that gave no sign of life for this long has crashed


def years(exp):
    return f"{exp[0]}-{exp[1]} years" if exp and exp[1] is not None else f"{exp[0]}+ years" if exp else ""


def job_id(job):
    def norm(s):
        return re.sub(r"\W+", "", s.lower())
    key = f"{norm(job['company'])}|{norm(job['title'])}|{job['country']}" if job["company"] else job["url"]
    return hashlib.sha1(key.encode()).hexdigest()[:16]


class Store:
    def __init__(self, folder):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(folder / "jobs.db", check_same_thread=False, timeout=30, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        if "auto" not in [c["name"] for c in self.db.execute("PRAGMA table_info(applications)")]:
            try:
                self.db.execute("ALTER TABLE applications ADD COLUMN auto INTEGER DEFAULT 0")  # 1: emailed by the app itself
            except sqlite3.OperationalError:
                pass  # the tracker and a search started at the same moment, and the other one did it

    @contextmanager
    def tx(self):
        """All or nothing, and no other program can write in between."""
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                yield self.db
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
            self.db.execute("COMMIT")

    def all(self, sql, *args):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args)]

    def one(self, sql, *args):
        rows = self.all(sql, *args)
        return rows[0] if rows else None

    def run(self, sql, *args):
        with self.tx() as db:
            return db.execute(sql, args)

    # ---- only one search at a time ----
    def is_running(self):
        return bool(self.one("SELECT 1 x FROM running WHERE at>?", time.time() - STUCK))

    def start_running(self):
        """False when another search is busy."""
        with self.tx() as db:
            if db.execute("SELECT 1 FROM running WHERE at>?", (time.time() - STUCK,)).fetchone():
                return False
            db.execute("INSERT OR REPLACE INTO running VALUES(1,?)", (time.time(),))
            db.execute("DELETE FROM progress")
            return True

    def still_running(self):
        self.run("UPDATE running SET at=?", time.time())

    def stop_running(self):
        self.run("DELETE FROM running")
        self.run("DELETE FROM progress")

    def progress(self, what=None):
        """Note what the search reads now, such as "Japan Dev, 12 of 40", or with no argument read it."""
        if what is None:
            row = self.one("SELECT what FROM progress")
            return row["what"] if row else ""
        self.run("INSERT OR REPLACE INTO progress VALUES(1,?)", what)
        self.still_running()

    # ---- jobs ----
    def save(self, job, status, notes):
        """Add a job, or improve one that was not applied to. Returns True when it is new and fits the rules."""
        jid, (low, high) = job_id(job), job.get("salary") or (None, None)
        with self.tx() as db:
            old = db.execute("SELECT status, notes FROM jobs WHERE id=?", (jid,)).fetchone()
            if old and json.loads(old["notes"] or "[]") == ["skipped by you"]:
                return False
            if old and RANK.get(old["status"], 99) >= RANK[status]:
                return False
            db.execute("INSERT OR REPLACE INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (jid, job["source"], job["url"], job["title"], job["company"], job["country"], job["location"],
                        job["text"][:20000], job["email"], job["posted"].timestamp() if job["posted"] else None,
                        low, high, status, json.dumps(notes), time.time(), years(job.get("experience"))))
        return status != "rejected" and (not old or old["status"] == "rejected")

    def filter_out(self, jid, reason):
        self.run(f"UPDATE jobs SET status='rejected', notes=? WHERE id=? AND status IN {WAITING}", json.dumps([reason]), jid)

    def restore(self, jid, status, notes):
        self.run("UPDATE jobs SET status=?, notes=? WHERE id=? AND status='rejected'", status, json.dumps(notes), jid)

    def read_again(self):
        """Forget which pages were read, so that jobs that did not fit the old rules are found again."""
        self.run("DELETE FROM fetched")

    def clean_up(self):
        with self.tx() as db:
            if db.execute("PRAGMA user_version").fetchone()[0] < 5:
                # Earlier versions did not check the visa and language labels of the Japan boards as strictly, so those are read again
                db.execute(f"DELETE FROM jobs WHERE source IN ('TokyoDev','Japan Dev') AND status IN {WAITING}")
                db.execute("DELETE FROM fetched")
                db.execute("PRAGMA user_version=5")
            # The sites give hundreds of jobs a week that do not fit
            db.execute("DELETE FROM jobs WHERE status='rejected' AND found<?", (time.time() - 30 * 86400,))

    def skip(self, jid):
        """Filtered out, with the reason "skipped by you". Finding it again does not bring it back."""
        return self.run(f"UPDATE jobs SET status='rejected', notes='[\"skipped by you\"]' WHERE id=? AND status IN {WAITING}", jid).rowcount == 1

    def click(self, jid):
        """The posting was opened, so count it as applied to. Remembers the status before, for unclick()."""
        with self.tx() as db:
            old = db.execute("SELECT status FROM jobs WHERE id=? AND status IN ('ready','review','no_email','rejected','skipped')", (jid,)).fetchone()
            if old:
                db.execute("INSERT OR REPLACE INTO clicked VALUES(?,?,?)", (jid, time.time(), old["status"]))
                db.execute("UPDATE jobs SET status='clicked' WHERE id=?", (jid,))
            return bool(old)

    def unclick(self, jid):
        with self.tx() as db:
            done = db.execute("UPDATE jobs SET status=(SELECT before FROM clicked WHERE job_id=jobs.id) WHERE id=? AND status='clicked'", (jid,)).rowcount == 1
            db.execute("DELETE FROM clicked WHERE job_id=?", (jid,))
            return done

    def clicked_last_day(self):
        return self.one("SELECT COUNT(*) c FROM clicked WHERE at>?", time.time() - 86400)["c"]

    # ---- what was searched ----
    def recently_fetched(self, url):
        return bool(self.one("SELECT 1 x FROM fetched WHERE url=? AND at>?", url, time.time() - 7 * 86400))

    def mark_fetched(self, url):
        self.run("INSERT OR REPLACE INTO fetched VALUES(?,?)", url, time.time())

    def record_run(self, source, found, error=""):
        self.run("INSERT OR REPLACE INTO runs VALUES(?,?,?,?)", source, time.time(), found, error[:300])

    def last_searched(self):
        """{(engine, country, query): when}"""
        return {(r["engine"], r["country"], r["q"]): r["t"] for r in
                self.all("SELECT engine,country,q,MAX(at) t FROM searches WHERE error='' GROUP BY engine,country,q")}

    def searches_since(self, start):
        return self.one("SELECT COUNT(*) c FROM searches WHERE at>=? AND error=''", start)["c"]  # failed ones are not charged

    def start_search(self, engine, country, q):
        return self.run("INSERT INTO searches(at,engine,country,q) VALUES(?,?,?,?)", time.time(), engine, country, q).lastrowid

    def fail_search(self, n, error):
        self.run("UPDATE searches SET error=? WHERE n=?", error, n)

    # ---- history ----
    def applied(self, start, end):
        """Jobs that were applied to from start until end, newest first, each with at and how: auto, email or link."""
        return self.all(f"""SELECT * FROM (
            SELECT j.*, a.at at, CASE a.auto WHEN 1 THEN 'auto' ELSE 'email' END how FROM applications a JOIN jobs j ON j.id=a.job_id WHERE a.status IN {COUNTED}
            UNION ALL SELECT j.*, c.at at, 'link' how FROM clicked c JOIN jobs j ON j.id=c.job_id WHERE j.status='clicked')
            WHERE at>=? AND at<? ORDER BY at DESC""", start, end)

    # ---- applications ----
    def sent_last_day(self):
        return self.one(f"SELECT COUNT(*) c FROM applications WHERE status IN {COUNTED} AND at>?", time.time() - 86400)["c"]

    def why_not(self, job, limit, days):
        """(reason, True if every other email would fail too), or None when this job may be emailed."""
        now = self.one("SELECT status FROM jobs WHERE id=?", job["id"])
        if not now or now["status"] not in ("ready", "review"):
            return "This job was already handled", False
        if self.sent_last_day() >= limit:
            return f"Daily limit of {limit} emails reached", True
        if self.one(f"SELECT 1 x FROM applications WHERE email=? AND status IN {COUNTED} AND at>?", job["email"], time.time() - days * 86400):
            return f"You already emailed {job['email']} recently", False
        return None

    def start_application(self, job, resume, subject, body, limit, days, auto=False):
        """(number, None), or (None, reason). Checks again in one step, so that two programs never send the same email."""
        with self.tx() as db:
            reason = self.why_not(job, limit, days)
            if reason:
                return None, reason
            db.execute("UPDATE jobs SET status='sending' WHERE id=?", (job["id"],))
            return db.execute(
                "INSERT INTO applications(job_id,at,email,title,company,country,resume,subject,body,url,status,error,auto)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,'sending','',?)",
                (job["id"], time.time(), job["email"], job["title"], job["company"], job["country"], resume, subject, body, job["url"], int(auto))).lastrowid, None

    def finish_application(self, n, jid, status, error=""):
        with self.tx() as db:
            db.execute("UPDATE applications SET status=?, error=? WHERE n=?", (status, error, n))
            db.execute("UPDATE jobs SET status=? WHERE id=?", (status, jid))

    def recover(self):
        """A crash while sending: the email may have gone out, so it is never sent again by itself."""
        with self.tx() as db:
            for r in db.execute("SELECT n,job_id FROM applications WHERE status='sending' AND at<?", (time.time() - STUCK,)).fetchall():
                db.execute("UPDATE applications SET status='uncertain' WHERE n=?", (r["n"],))
                db.execute("UPDATE jobs SET status='uncertain' WHERE id=? AND status='sending'", (r["job_id"],))
