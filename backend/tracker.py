"""The tracker. Keeps running:  python3 -X utf8 main.py

The pages are in the folder web/ (HTML, CSS and JavaScript). This program gives them their data and does what the buttons ask.
Searching is done by search.py, which cron starts. It listens on 127.0.0.1; Nginx puts it on the internet with HTTPS.
"""
import hashlib
import hmac
import json
import re
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl

from . import mail
from .places import CHOICES, NONE, SIZES, Filters, places
from .settings import COUNTRIES, RESUME_NAME, ROOT, Settings, read_json
from .search import google_pause, recheck, today
from . import sites
from .sites import GOOGLE, MOST_SEARCHES, SITES
from .store import IST, Store

WEB = ROOT / "web"
PAGES = ("/", "/history", "/sources", "/settings")  # all are web/index.html; main.js shows the right part
TYPES = {".css": "text/css", ".js": "text/javascript", ".woff2": "font/woff2", ".svg": "image/svg+xml"}
APPLIED = ("sent", "clicked", "sending", "uncertain", "failed")  # clicked: the posting was opened, to apply there
TABS = {"all": ("ready", "review", "no_email") + APPLIED, "applied": APPLIED, "ready": ("ready",), "review": ("review",),
        "email": ("ready", "review") + APPLIED, "no_email": ("no_email",), "rejected": ("rejected",)}
SWITCHES = ("auto_send", "auto_send_when_salary_missing", "auto_send_when_experience_missing", "japan_salary_must_be_stated")
MOST_CITIES = 12  # Google does not read longer searches
MOST_EMAILS, MOST_SHOWN, MAX_RESUME, MAX_FORM = 100, 300, 5_000_000, 200_000


class Refused(Exception):
    """The message is shown to the visitor."""
    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


class Access:
    """One password, 10 guesses in 10 minutes per visitor, and a cookie that changes when the password does."""
    def __init__(self, password):
        if len(password) < 12:
            raise SystemExit("Set DASHBOARD_PASSWORD in .env to at least 12 characters")
        self.password = password.encode()
        self.cookie = hmac.new(self.password, b"jobhunter session", hashlib.sha256).hexdigest()
        self.wrong, self.lock = {}, threading.Lock()

    def check(self, given, visitor):
        with self.lock:
            recent = time.time() - 600
            self.wrong = {v: [t for t in times if t > recent] for v, times in self.wrong.items() if times[-1] > recent}
            if len(self.wrong.get(visitor, [])) >= 10:
                raise Refused("Too many wrong passwords. Wait 10 minutes.", 403)
            if not hmac.compare_digest(given.strip().encode(), self.password):
                self.wrong.setdefault(visitor, []).append(time.time())
                raise Refused("Wrong password.", 403)

    def signed_in(self, header):
        try:
            cookie = SimpleCookie(header or "").get("jobhunter")
        except CookieError:
            return False
        return bool(cookie) and hmac.compare_digest(cookie.value.encode(), self.cookie.encode())


def start_search(root):
    with open(root / "data" / "search.log", "ab") as log:
        subprocess.Popen([sys.executable, "-X", "utf8", "main.py", "search"], cwd=root, stdin=subprocess.DEVNULL, stdout=log, stderr=log)


def read_day(text):
    try:
        day = date.fromisoformat(text)
        return day if 2000 <= day.year <= 2100 else None
    except ValueError:
        return None


def midnight(day):
    return datetime(day.year, day.month, day.day, tzinfo=IST).timestamp()


class Data:
    """What the pages ask for. Each method in `reads` and `changes` answers one address under /api/."""
    def __init__(self, root, store, search):
        self.root, self.store, self.search, self.known_places, self.started = root, store, search, {}, 0
        self.reads = {"jobs": self.jobs, "job": self.job, "history": self.history, "sources": self.sources, "settings": self.settings,
                      "template": self.template, "status": self.status, "places": self.choices, "balance": self.balance}
        self.changes = {"apply": self.apply, "skip": self.skip, "click": self.click, "unclick": self.unclick, "scan": self.scan, "switch": self.switch, "limit": self.limit, "rules": self.save_rules, "pause": self.pause,
                        "template": self.save_template}

    # ---------- reading: q holds what is after the ? in the address ----------
    def places(self, job):
        """Kept in memory, because the description may have to be read for it."""
        key = (job["id"], job["found"])
        if key not in self.known_places:
            text = job.get("text") or self.store.one("SELECT text FROM jobs WHERE id=?", job["id"])["text"]
            self.known_places[key] = places({**job, "text": text})
        return self.known_places[key]

    def place(self, job):
        names = [city if city != NONE else state for state, city in self.places(job) if state != NONE]
        return ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "") or COUNTRIES.get(job["country"], "")

    def running(self):
        """Also just after the button was pressed, while the search is still starting."""
        return self.store.is_running() or time.time() - self.started < 4

    def balance(self, q):
        """The month at SerpApi, asked again when the last answer is older than 10 minutes."""
        cfg = Settings(self.root)
        file = cfg.data / "google.json"
        known = read_json(file)
        if known and time.time() - file.stat().st_mtime < 600:
            return known
        if not cfg.secret("SERPAPI_KEY"):
            raise Refused("There is no SERPAPI_KEY in .env, so Google is not searched.")
        try:
            return sites.balance(cfg)
        except (OSError, ValueError, KeyError):
            if known:
                return known
            raise Refused("SerpApi did not answer, so this month's searches are not known.", 502) from None

    def status(self, q):
        """For the sidebar and the numbers above the jobs."""
        cfg = Settings(self.root)
        rows = {r["status"]: r for r in self.store.all("SELECT status, COUNT(*) c, SUM(found>=?) today FROM jobs GROUP BY status", midnight(datetime.now(IST)))}
        return {"jobs": {**{name: sum(rows[s]["c"] for s in states if s in rows) for name, states in TABS.items()},
                         "found": sum(r["c"] for s, r in rows.items() if s not in ("rejected", "skipped"))},
                "today": sum(r["today"] for s, r in rows.items() if s not in ("rejected", "skipped")),
                "sent": self.store.sent_last_day(), "clicked": self.store.clicked_last_day(), "limit": cfg["max_emails_per_day"],
                "searches": self.store.searches_since(today().timestamp()), "most_searches": cfg["max_searches_per_day"], "switches": {key: cfg[key] for key in SWITCHES},
                "sites": sum(name not in cfg.paused_sites for name in SITES), "running": self.running(),
                "doing": self.store.progress() if self.running() else "",
                "last_search": self.store.one("SELECT MAX(at) t FROM runs")["t"], "problems": mail.problems(cfg)}

    def choices(self, q):
        """The states and cities of the filters: for India only the cities in config.json."""
        cities = {c.lower() for c in Settings(self.root).india_cities}
        india = {state: [c for c in names if c.lower() in cities] for state, names in CHOICES["india"].items()}
        return {**CHOICES, "india": {state: names for state, names in india.items() if names}}

    def row(self, job):
        return {**{k: job[k] or "" for k in ("id", "title", "company", "country", "source", "status", "experience", "email", "url")},
                "salary_low": job["salary_low"], "salary_high": job["salary_high"], "posted": job["posted"],
                "preview": job["source"] in ("LinkedIn post", "Google"),
                "place": self.place(job), "reason": json.loads(job["notes"])[0] if job["status"] == "rejected" else ""}

    def jobs(self, q):
        chosen, tab = Filters(q), q.get("tab") if q.get("tab") in TABS else "all"

        def belongs(job, name):  # "No email" is every job without an address, also when it was applied to by its link
            if name in ("email", "no_email"):  # every job with or without an address, also when it was applied to
                return job["status"] != "rejected" and bool(job["email"]) == (name == "email")
            return job["status"] in TABS[name]

        def fits(job):  # Salary and experience are often why a job was filtered out, so there they are not used
            return chosen.in_place(job) if job["status"] == "rejected" else chosen.fits(job)
        everything = self.store.all("SELECT id,title,company,country,location,source,status,salary_low,salary_high,experience,email,url,found,notes,posted "
                                    "FROM jobs WHERE status!='skipped' ORDER BY found DESC, posted DESC")
        for job in everything:
            job["places"] = self.places(job)
        fitting = [j for j in everything if fits(j)]
        rows = [j for j in fitting if belongs(j, tab)]
        return {"jobs": [self.row(j) for j in rows[:MOST_SHOWN]], "total": len(rows), "saved": sum(belongs(j, tab) for j in everything),
                "counts": {name: sum(belongs(j, name) for j in fitting) for name in TABS}}

    def job(self, q):
        job = self.store.one("SELECT * FROM jobs WHERE id=?", q.get("id", ""))
        if not job:
            raise Refused("This job was not found", 404)
        sent = self.store.one("SELECT status,at,resume,subject,body,error FROM applications WHERE job_id=? ORDER BY n DESC LIMIT 1", job["id"])
        email, problem, click = None, "", self.store.one("SELECT at FROM clicked WHERE job_id=?", job["id"])
        if sent:
            email, problem = {"subject": sent["subject"], "body": sent["body"]}, sent["error"]
        elif job["status"] in ("ready", "review"):
            try:
                email = dict(zip(("subject", "body"), mail.render(Settings(self.root), job)))
            except mail.CannotSend as e:
                problem = str(e)
        return {**self.row(job), "location": job["location"], "posted": job["posted"], "text": job["text"],
                "notes": json.loads(job["notes"]), "application": sent, "clicked": click and click["at"], "email_text": email, "problem": problem}

    def history(self, q):
        """The jobs that were applied to: how many on each day of a month, and those of one day."""
        day = read_day(q.get("day", ""))
        month = (day or read_day(q.get("month", "") + "-01") or datetime.now(IST).date()).replace(day=1)
        jobs = self.store.applied(midnight(month), midnight((month + timedelta(days=31)).replace(day=1)))
        dates = [str(datetime.fromtimestamp(j["at"], IST).date()) for j in jobs]
        day = str(day) if day else max(dates, default=None)
        return {"month": f"{month:%Y-%m}", "days": {d: dates.count(d) for d in dates}, "day": day,
                "jobs": [{**self.row(j), "at": j["at"], "how": j["how"]} for j, d in zip(jobs, dates) if d == day]}

    def sources(self, q):
        cfg, runs = Settings(self.root), {r["source"]: r for r in self.store.all("SELECT source,at,found,error FROM runs")}
        balance = read_json(cfg.data / "google.json") or None
        fits = dict.fromkeys(SITES, 0)  # counted in the saved jobs, so together they are the total on the Jobs page
        for r in self.store.all("SELECT source, COUNT(*) c FROM jobs WHERE status NOT IN ('rejected','skipped') GROUP BY source"):
            fits[r["source"] if r["source"] in SITES else GOOGLE] += r["c"]  # Google's jobs have the name of the site that Google found
        return {"running": self.running(), "sites": [
            {"at": None, "found": 0, "error": "", **runs.get(name, {}), "source": name, "fits": fits[name], "paused": name in cfg.paused_sites,
             "google": balance if name == GOOGLE else None} for name in SITES]}

    def settings(self, q):
        cfg = Settings(self.root)

        def subject(name):
            try:
                return mail.load_template(cfg, name)[0]
            except mail.CannotSend:
                return ""
        return {"emails": {"limit": cfg["max_emails_per_day"], "most": MOST_EMAILS}, "searches": {"limit": cfg["max_searches_per_day"], "most": MOST_SEARCHES},
                "rules": self.rules(cfg),
                "cities": sorted(c for cities in CHOICES["india"].values() for c in cities), "templates": {name: subject(name) for name in mail.TEMPLATES},
                "resumes": {c: cfg.own_resume(c).stat().st_mtime if cfg.own_resume(c).is_file() else None for c in COUNTRIES}}

    @staticmethod
    def rules(cfg):
        """The rules that can be changed, with salaries in LPA and in million yen."""
        def amount(key, country):
            return round(cfg[key][country] / SIZES[country], 2)
        years = cfg["experience_years"]
        return {"india_min": amount("min_salary", "india"), "india_max": amount("max_salary", "india"), "japan_min": amount("min_salary", "japan"),
                "exp_min": years["india"]["min"], "exp_max": years["india"]["max"], "japan_exp_max": years["japan"]["max"], "age": cfg["max_age_days"],
                "again": cfg["days_before_emailing_same_address_again"], "cities": cfg.india_cities}

    def template(self, q):
        if q.get("name") not in mail.TEMPLATES:
            raise Refused("Unknown email format", 404)
        try:
            return dict(zip(("subject", "body"), mail.load_template(Settings(self.root), q["name"])))
        except mail.CannotSend:
            return {"subject": "", "body": ""}  # missing: write a new one

    # ---------- changing: form holds what the page sent; the answer is a message ----------
    def apply(self, form):
        try:
            return "Application sent to " + mail.apply(Settings(self.root), self.store, str(form.get("id")))
        except mail.CannotSend as e:
            raise Refused(f"Not sent. {e}") from None

    def skip(self, form):
        return "Moved to Filtered out." if self.store.skip(str(form.get("id"))) else "That job was already handled."

    def click(self, form):
        return "Marked as applied. If you did not apply, press Not applied." if self.store.click(str(form.get("id"))) else "This job was already marked."

    def unclick(self, form):
        return "No longer marked as applied." if self.store.unclick(str(form.get("id"))) else "This job was not marked by its link."

    def scan(self, form):
        if self.store.is_running():
            return "A search is already running."
        reason = google_pause(Settings(self.root), self.store)
        self.search(self.root)
        self.started = time.time()
        return f"Searching {'the free sites ' if reason else ''}now. New jobs will appear in a few minutes. {reason or ''}".strip()

    def switch(self, form):
        if form.get("key") not in SWITCHES:
            raise Refused("Unknown setting")
        Settings(self.root).save(**{form["key"]: form.get("on") is True})
        return "Setting saved."

    def pause(self, form):
        site, paused = form.get("site"), set(Settings(self.root).paused_sites)
        if site not in SITES:
            raise Refused("Unknown site")
        paused = paused | {site} if form.get("paused") is True else paused - {site}
        Settings(self.root).save(paused_sites=sorted(paused))
        return f"{site}: {'paused. It is not searched until you turn it on.' if site in paused else 'on again, from the next search.'}"

    def limit(self, form):
        for name, key, most in (("emails", "max_emails_per_day", MOST_EMAILS), ("searches", "max_searches_per_day", MOST_SEARCHES)):
            if name in form:
                text = str(form[name]).strip()
                if not (text.isascii() and text.isdecimal() and len(text) < 4 and int(text) <= most):
                    raise Refused(f"Not saved. Use a whole number from 0 to {most}.")
                Settings(self.root).save(**{key: int(text)})
                return "Limit saved."
        raise Refused("Unknown setting")

    def save_rules(self, form):
        def number(name, label, least, most, whole=False):
            text = str(form.get(name, "")).strip()
            if not re.fullmatch(r"\d{1,4}" if whole else r"\d{1,4}(\.\d{1,2})?", text, re.A) or not least <= float(text) <= most:
                raise Refused(f"Not saved. {label} must be a {'whole ' if whole else ''}number from {least} to {most}.")
            return int(text) if whole else float(text)
        india = {end: number(f"india_{end}", f"The {word} salary in India", 0, 500) for end, word in (("min", "lowest"), ("max", "highest"))}
        years = {end: number(f"exp_{end}", "Experience in India", 0, 30, True) for end in ("min", "max")}
        if india["min"] > india["max"]:
            raise Refused("Not saved. The lowest salary in India is more than the highest.")
        if years["min"] > years["max"]:
            raise Refused("Not saved. The lowest experience is more than the highest.")
        new = {"min_salary": {"india": round(india["min"] * SIZES["india"]), "japan": round(number("japan_min", "The lowest salary in Japan", 0, 100) * SIZES["japan"])},
               "max_salary": {"india": round(india["max"] * SIZES["india"]), "japan": None},  # Japan has no maximum
               "experience_years": {"india": years, "japan": {"min": 0, "max": number("japan_exp_max", "Experience in Japan", 0, 30, True)}}}
        known = {c.lower(): c for cities in CHOICES["india"].values() for c in cities}
        cities = form.get("cities") if isinstance(form.get("cities"), list) else []
        cities = list(dict.fromkeys(known.get(str(c).lower()) for c in cities))
        if not cities or None in cities or len(cities) > MOST_CITIES:
            raise Refused(f"Not saved. Choose 1 to {MOST_CITIES} cities.")
        Settings(self.root).save(**new, india_cities=cities, max_age_days=number("age", "The age of a posting", 1, 30, True),
                                 days_before_emailing_same_address_again=number("again", "The days before emailing again", 1, 365, True))
        gone, back = recheck(Settings(self.root), self.store)
        self.store.read_again()
        moved = [f"{n} saved job{'' if n == 1 else 's'} {what}" for n, what in ((back, "brought back"), (gone, "moved to Filtered out")) if n]
        return "Rules saved." + (f" {' and '.join(moved)}." if moved else "")

    def save_template(self, form):
        name = form.get("name")
        if name not in mail.TEMPLATES:
            raise Refused("Unknown email format", 404)
        try:
            mail.save_template(Settings(self.root), name, str(form.get("subject", "")), str(form.get("body", "")))
        except mail.CannotSend as e:
            raise Refused(f"{e}.") from None
        return f"{mail.TEMPLATES[name]}: email replaced. It is used from the next application."

    def save_resume(self, country, content):
        try:
            Settings(self.root).save_resume(country, content)
        except ValueError as e:
            raise Refused(f"{e}.") from None
        return f"{COUNTRIES[country]} resume replaced. It is used from the next application."


def make_server(root, store, search=start_search):
    cfg, data = Settings(root), Data(root, store, search)
    port, access, public = cfg["dashboard_port"], Access(cfg.secret("DASHBOARD_PASSWORD")), cfg.secret("PUBLIC_HOST").lower()
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"} | ({public} if public else set())
    files = {"/" + f.relative_to(WEB).as_posix(): f for f in WEB.rglob("*") if f.suffix in TYPES}  # nothing else can be opened

    class Handler(BaseHTTPRequestHandler):
        timeout = 30

        def log_message(self, *args):
            pass

        def reply(self, code, content, kind="application/json", **headers):
            body = content if isinstance(content, bytes) else json.dumps(content).encode()
            self.send_response(code)
            for k, v in {"Content-Type": kind + ("; charset=utf-8" if kind.startswith("text/") else ""), "Content-Length": str(len(body)),
                         "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
                         "Content-Security-Policy": "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; font-src 'self'; img-src 'self'; "
                                                    "form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
                         **{k.replace("_", "-"): v for k, v in headers.items()}}.items():
                self.send_header(k, v)
            self.end_headers()
            try:
                self.wfile.write(body)
            except ConnectionError:  # the page was closed or refreshed before the answer arrived
                pass

        def answer(self, work):
            """Run work and send what it returns; a refusal becomes its message."""
            try:
                if (self.headers.get("Host") or "").lower() not in hosts:
                    raise Refused("Unknown address", 403)
                self.path, _, query = self.path.partition("?")
                self.q = dict(parse_qsl(query))
                work()
            except Refused as e:
                self.reply(e.code, {"message": str(e)})

        def need_password(self):
            if not access.signed_in(self.headers.get("Cookie")):
                raise Refused("Enter the password first", 401)

        def do_GET(self):
            self.answer(self.get)

        def do_POST(self):
            self.answer(self.post)

        def get(self):
            # Files are read each time, so a change in web/ shows after a refresh.
            if self.path in PAGES:
                page = "index.html" if access.signed_in(self.headers.get("Cookie")) else "login.html"
                return self.reply(200, (WEB / page).read_bytes(), "text/html")
            if self.path in files:
                kind = TYPES[files[self.path].suffix]
                return self.reply(200, files[self.path].read_bytes(), kind, Cache_Control="max-age=2592000" if kind == "font/woff2" else "no-store")
            self.need_password()
            if self.path == "/resume" and self.q.get("country") in COUNTRIES:
                try:
                    content = Settings(root).resume(self.q["country"]).read_bytes()
                except FileNotFoundError as e:
                    raise Refused(str(e), 404) from None
                return self.reply(200, content, "application/pdf", Content_Disposition=f'attachment; filename="{RESUME_NAME}"')
            read = data.reads.get(self.path.removeprefix("/api/"))
            if not read:
                raise Refused("Not found", 404)
            self.reply(200, read(self.q))

        def post(self):
            # Another website, open in the same browser, cannot add this header. So it cannot press buttons here.
            if self.headers.get("X-Tracker") != "1":
                raise Refused("Refused", 403)
            name = self.path.removeprefix("/api/")
            if name != "login":
                self.need_password()
            length, most = int(self.headers.get("Content-Length") or 0), MAX_RESUME if name == "resume" else MAX_FORM
            if not 0 < length <= most:
                raise Refused("That file is empty or larger than 5 MB. Your resume was not changed." if name == "resume" else "That is too long", 413)
            body = self.rfile.read(length)
            if name == "resume":
                return self.reply(200, {"message": data.save_resume(self.q.get("country"), body)})
            try:
                form = json.loads(body)
            except ValueError:
                form = None
            if not isinstance(form, dict):
                raise Refused("Refused")
            if name == "login":
                # Nginx adds the visitor's address last, so an earlier, faked one is ignored.
                access.check(str(form.get("password", "")), (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[-1].strip())
                return self.reply(200, {"message": "Welcome"}, Set_Cookie=f"jobhunter={access.cookie}; Max-Age=31536000; HttpOnly; SameSite=Strict; Path=/"
                                  + ("; Secure" if public else ""))
            if name == "logout":
                return self.reply(200, {"message": "Logged out"}, Set_Cookie="jobhunter=; Max-Age=0; HttpOnly; SameSite=Strict; Path=/" + ("; Secure" if public else ""))
            if name not in data.changes:
                raise Refused("Not found", 404)
            self.reply(200, {"message": data.changes[name](form)})

    class Server(ThreadingHTTPServer):
        allow_reuse_address = sys.platform != "win32"  # on Windows this would let two copies use the port
        daemon_threads = True
    return Server(("127.0.0.1", port), Handler)


def main():
    store = Store(Settings().data)
    recheck(Settings(), store)
    server = make_server(ROOT, store)
    print(f"Tracker: http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
