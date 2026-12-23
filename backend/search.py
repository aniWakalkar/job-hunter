"""One search, then stop. Cron runs this 8 times a day:  python3 -X utf8 main.py search

1. Read the free job sites, and make ONE Google search.
2. Sort every job by the rules, and save it for the tracker.
3. Email the matching jobs, only if automatic applying is on.
"""
import json
import math
import re
import time
from datetime import datetime, timedelta, timezone

from . import mail
from .rules import TOKYO_AREA, country_of, evaluate, japan_problem, outside_limits, preview_problem, send_priority
from .settings import ROOT, Settings
from .sites import GOOGLE, GOOGLE_GAP, MOST_SEARCHES, REMOTE_BOARDS, SITES
from .store import IST, Store


def say(text):
    print(f"{datetime.now(IST):%d %b %H:%M:%S}  {text}", flush=True)


BOARDS = ("TokyoDev", "Japan Dev")  # checked by their own labels when they were read


def from_row(row):
    """A saved job in the form that rules.py works with."""
    years = re.match(r"(\d+)(?:-(\d+))?", row["experience"] or "")
    return {**row, "remote": row["source"] in REMOTE_BOARDS, "partial": row["source"] in ("LinkedIn post", "Google"),
            "flags": [] if country_of(row["location"] or row["text"]) == row["country"] else ["country not stated"],
            "salary": (row["salary_low"], row["salary_high"]) if row["salary_high"] else None,
            "experience": (int(years[1]), int(years[2]) if years[2] else None) if years else None,
            "posted": datetime.fromtimestamp(row["posted"], timezone.utc) if row["posted"] else None}


def recheck(cfg, store):
    """Move saved jobs that break a rule to Filtered out, after a change of the rules or because they became too old, and bring
    back those that fit now. Returns how many of each. Jobs that were applied to or skipped are left alone."""
    store.clean_up()
    oldest, gone, back = time.time() - cfg["max_age_days"] * 86400, 0, 0
    for row in store.all("SELECT * FROM jobs WHERE status IN ('ready','review','no_email')"):
        job = from_row(row)
        problem = preview_problem(job) or outside_limits(job, cfg)
        if problem:
            pass
        elif not row["posted"]:
            problem = "posting date not given"
        elif row["posted"] < oldest:
            problem = f"posted {job['posted']:%d %b %Y}, too old"
        elif not problem and row["country"] == "japan" and row["source"] not in BOARDS:
            problem = japan_problem(job)
        if problem:
            store.filter_out(row["id"], problem)
            gone += 1
    for row in store.all("""SELECT * FROM jobs WHERE status='rejected' AND (notes LIKE '["asks for %' OR notes LIKE '["salary %'
                            OR notes LIKE '["not in your cities%' OR notes LIKE '["posted %')"""):
        status, notes = evaluate(from_row(row), cfg)
        if status != "rejected":
            store.restore(row["id"], status, notes)
            back += 1
    return gone, back


def today():
    return datetime.fromtimestamp(time.time(), IST).replace(hour=0, minute=0, second=0, microsecond=0)


def google_pause(cfg, store):
    """Why Google is not searched right now, or None when it is. The searches of a day are spread over the day."""
    limit, start, now = cfg["max_searches_per_day"], today(), time.time()
    if GOOGLE in cfg.paused_sites:
        return "Google is paused in Sources."
    if not limit:
        return "Google searches are turned off in Settings."
    used = store.searches_since(start.timestamp())
    if used >= limit:
        return f"Today's limit of {limit} Google search{'' if limit == 1 else 'es'} is reached."
    # The day has 8 parts of 3 hours, like cron. With a limit of 4, every second part gets a search.
    part = next(n for n in range(MOST_SEARCHES) if math.ceil(limit * (n + 1) / MOST_SEARCHES) > used)
    after = start + timedelta(hours=24 / MOST_SEARCHES * part)
    last = store.one("SELECT at FROM runs WHERE source=? AND error=''", GOOGLE)
    after = max(after.timestamp(), last["at"] + GOOGLE_GAP * 60 if last else 0)
    return f"To save your limit, Google is not searched before {datetime.fromtimestamp(after, IST):%H:%M}." if after > now else None


def search(cfg, store, sites=None):
    for name, (read, minutes) in (sites or SITES).items():
        if name in cfg.paused_sites:
            say(f"{name}: paused in the tracker")
            continue
        if name == GOOGLE and (reason := google_pause(cfg, store)):
            say(f"{name}: skipped. {reason}")
            continue
        last = store.one("SELECT at FROM runs WHERE source=? AND error=''", name)
        if last and time.time() - last["at"] < minutes * 60:
            say(f"{name}: skipped, it was read less than {minutes} minutes ago")
            continue
        store.progress("Google" if name == GOOGLE else name)
        read_now = fits = new = 0
        try:
            for job in read(cfg, store):
                status, notes = evaluate(job, cfg)
                read_now += 1
                fits += status != "rejected"
                new += store.save(job, status, notes)
                store.still_running()
            store.record_run(name, read_now)
            say(f"{name}: {read_now} read, {fits} fit, {new} new")
        except Exception as e:  # one broken site must not stop the others
            store.record_run(name, read_now, f"{type(e).__name__}: {e}")
            say(f"{name}: {type(e).__name__}: {e}")


def send(cfg, store, wait=time.sleep):
    """Best matches first, then newest first, and Japan jobs outside Tokyo last."""
    queue = []
    for job in store.all("SELECT id,notes,country,posted,location,text FROM jobs WHERE status IN ('ready','review') AND posted>?",
                         time.time() - cfg["max_age_days"] * 86400):
        priority = send_priority(job["country"], json.loads(job["notes"]), cfg)
        if priority is not None:
            far = job["country"] == "japan" and not TOKYO_AREA.search(job["location"] or job["text"])
            queue.append((priority, far, -job["posted"], job))
    for priority, far, posted, job in sorted(queue, key=lambda x: x[:3]):
        cfg = Settings(cfg.root)  # read again, so that turning it off in the tracker works at once
        if not cfg["auto_send"]:
            say("Automatic applying is off, so nothing is emailed")
            return
        if send_priority(job["country"], json.loads(job["notes"]), cfg) is None:
            continue
        store.still_running()
        try:
            say(f"Emailed {mail.apply(cfg, store, job['id'], auto=True)}")
        except mail.CannotSend as e:
            say(f"Not emailed: {e}")
            if e.stop:
                return
            continue
        wait(cfg["seconds_between_emails"])


def main(root=ROOT):
    cfg = Settings(root)
    store = Store(cfg.data)
    try:
        if not store.start_running():
            say("Another search is still running")
            return
        try:
            store.recover()
            recheck(cfg, store)
            search(cfg, store)
            send(cfg, store)
            say("Finished")
        finally:
            store.stop_running()
    finally:
        store.db.close()
