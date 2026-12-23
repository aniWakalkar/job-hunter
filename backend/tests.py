"""python -X utf8 -m unittest backend.tests      Uses no real searches and sends no real email."""
import http.client
import json
import os
import shutil
import smtplib
import tempfile
import threading
import time
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from . import mail, search, sites
from . import sites as sources_like
from .places import CHOICES, places
from .rules import city_fit, evaluate
from .settings import ROOT, Settings
from .store import IST, Store, job_id
from .tracker import make_server

GOOD = "Python, FastAPI, 2-4 years experience. Salary 10-15 LPA. Send resume to jobs@acme.in"
JAPAN = "Python Flask, 3+ years of experience, ¥7M ~ ¥9M, visa sponsorship available, no Japanese required, mail hr@acme.jp"
PDF = b"%PDF-1.7 new %%EOF"


def job(title="Python Backend Developer", body=GOOD, location="Pune, India", days=1, company="Acme"):
    return sites.make("Test", "https://x.test/1", title, company, location, body, datetime.now(timezone.utc) - timedelta(days=days))


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        for d in ("templates", "resume"):
            shutil.copytree(ROOT / d, self.dir / d)
        config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        (self.dir / "config.json").write_text(json.dumps({**config, "dashboard_port": 18765, "auto_send": False}))
        (self.dir / ".env").write_text("GMAIL_ADDRESS=me@test.dev\nGMAIL_APP_PASSWORD=ab cd\nSERPAPI_KEY=k\n"
                                      "DASHBOARD_PASSWORD=correct-horse-battery\nPUBLIC_HOST=jobs.test\n")
        self.cfg = Settings(self.dir)
        self.store = Store(self.cfg.data)
        p = mock.patch.object(mail.smtplib, "SMTP_SSL")
        self.gmail = p.start().return_value
        self.addCleanup(p.stop)

    def tearDown(self):
        self.store.db.close()
        shutil.rmtree(self.dir)

    def add(self, **kw):
        j = job(**kw)
        self.store.save(j, *evaluate(j, self.cfg))
        return job_id(j)

    def sent(self):
        return [c[0][0]["To"].split("@")[0] for c in self.gmail.send_message.call_args_list]


class Rules(Base):
    def test_rules(self):
        for want, kw in (("ready", {}), ("rejected", {"days": 6}), ("rejected", {"body": GOOD.replace("FastAPI", "Django")}),
                         ("rejected", {"body": GOOD.replace("10-15", "3-4.9")}), ("ready", {"body": GOOD.replace("10-15", "3-5")}),
                         ("rejected", {"body": GOOD.replace("2-4", "0-1")}), ("ready", {"body": GOOD.replace("2-4", "1-2")}),
                         ("ready", {"body": GOOD.replace("2-4", "4-6")}), ("rejected", {"body": GOOD.replace("2-4", "5-7")}),
                         ("ready", {"location": "Tokyo", "body": JAPAN.replace("¥9M", "¥7M")}), ("rejected", {"location": "Tokyo", "body": JAPAN.replace("¥7M ~ ¥9M", "¥4M ~ ¥5.9M")}), ("ready", {"location": "Tokyo", "body": JAPAN.replace("¥7M ~ ¥9M", "¥5M ~ ¥6M")}),
                         ("ready", {"location": "Tokyo", "body": JAPAN.replace("¥7M ~ ¥9M", "¥15M ~ ¥20M")}), ("ready", {"location": "Tokyo", "body": JAPAN.replace("3+", "0-1")}),
                         ("rejected", {"location": "Tokyo", "body": JAPAN.replace("3+", "4+")}), ("ready", {"location": "Tokyo", "body": JAPAN.replace("3+", "2-4")}), ("ready", {"body": GOOD.replace("2-4", "3+")}), ("rejected", {"body": GOOD.replace("2-4", "4+")}), ("rejected", {"location": "Tokyo", "body": JAPAN.replace("3+", "5+")}), ("rejected", {"company": "Caredose"}),
                         ("no_email", {"body": GOOD.replace("jobs@acme.in", "us")}), ("review", {"body": GOOD.replace("Salary 10-15 LPA.", "")}),
                         ("ready", {"location": "Chennai"}), ("ready", {"location": "Gurugram, Haryana"}), ("ready", {"location": "Haryana", "body": GOOD + " Office in Gurgaon"}),
                         ("review", {"location": "Haryana"}), ("review", {"location": "India"}), ("rejected", {"location": "Kolkata"}),
                         ("rejected", {"location": "Kolkata", "body": GOOD.replace("Salary 10-15 LPA.", "")}), ("rejected", {"location": "Coimbatore, Tamil Nadu"}),
                         ("ready", {"location": "Remote, India"}), ("ready", {"body": GOOD.replace("10-15", "12-20")}), ("rejected", {"body": GOOD.replace("10-15", "12.5-20")}),
                         ("rejected", {"body": GOOD.replace("10-15", "18")}),
                         ("ready", {"location": "Tokyo", "body": JAPAN}), ("rejected", {"location": "Tokyo", "body": JAPAN + "\nBusiness level Japanese"}),
                         ("rejected", {"location": "Tokyo", "body": JAPAN.replace("visa sponsorship available, ", "")}), ("rejected", {"location": "Tokyo", "body": JAPAN.replace("visa sponsorship available", "no visa sponsorship")}),
                         ("rejected", {"location": "Tokyo", "body": JAPAN.replace("no Japanese required, ", "")}), ("rejected", {"location": "Tokyo", "body": JAPAN.replace("no Japanese required", "basic Japanese required")}),
                         ("ready", {"location": "Tokyo", "body": JAPAN.replace("no Japanese required", "Japanese is a plus")})):
            self.assertEqual(evaluate(job(**kw), self.cfg)[0], want, kw)


class Previews(Base):
    def post(self, snippet, link="https://www.linkedin.com/posts/a_hiring-activity-1"):
        fresh = (int((datetime.now(timezone.utc) - timedelta(days=1)).timestamp() * 1000)) << 22
        link = link.replace("activity-1", f"activity-{fresh}")
        return next(sources_like.serp_jobs("google", "india", {"organic_results": [{"title": "Asha's Post", "link": link, "snippet": snippet}]}))

    def test_previews(self):
        good = "WE ARE HIRING | Python Backend Developer. FastAPI, Pune. Send your resume to hr@acme.in"
        j = self.post(good)
        self.assertEqual((j["title"], evaluate(j, self.cfg)[0]), ("Python Backend Developer", "review"))
        for snippet, link, why in (
                (good.replace("Python Backend", "Senior Python Backend"), "", "a senior or lead role"),
                ("Hiring Sr. Python Developer, FastAPI, Pune hr@acme.in", "", "a senior or lead role"),
                (good, "https://www.linkedin.com/posts/a_hiring-leadfullstackdeveloper-activity-1", "a senior or lead role"),
                ("I'm a Python Full Stack Developer with 4+ years of experience in FastAPI, React. Exploring new roles in Pune", "", "a post from someone looking for work"),
                ("Python FastAPI developer in Pune, open to work. hr@acme.in", "", "a post from someone looking for work")):
            j = self.post(snippet, link or "https://www.linkedin.com/posts/a_hiring-activity-1")
            self.assertEqual(evaluate(j, self.cfg), ("rejected", [why]), snippet)
        self.assertEqual(evaluate(job(title="Senior Python Developer"), self.cfg)[1], ["a senior or lead role"])
        self.assertEqual(evaluate({**job(), "posted": None}, self.cfg), ("rejected", ["posting date not given"]))
        with_lead = job(body=GOOD + " You will lead a small team.")
        self.assertEqual(evaluate(with_lead, self.cfg)[0], "ready")  # a full posting is judged by its title

    def test_saved_senior_posts_are_moved_out(self):
        j = self.post("WE ARE HIRING | Python Backend Developer. FastAPI, Pune. Send your resume to hr@acme.in")
        self.store.save(j, *evaluate(j, self.cfg))
        self.store.run("UPDATE jobs SET text=?", "WE ARE HIRING | Senior Python Developer. FastAPI / Django.")  # saved by an older version
        self.assertEqual(search.recheck(self.cfg, self.store), (1, 0))
        self.assertEqual(self.store.one("SELECT status, notes FROM jobs"), {"status": "rejected", "notes": '["a senior or lead role"]'})

    def test_skipped_jobs_do_not_come_back(self):
        j = job()
        self.store.save(j, *evaluate(j, self.cfg))
        self.assertTrue(self.store.skip(job_id(j)))
        self.assertFalse(self.store.save(j, *evaluate(j, self.cfg)))
        self.assertEqual(self.store.one("SELECT status, notes FROM jobs"), {"status": "rejected", "notes": '["skipped by you"]'})
        self.assertEqual(search.recheck(self.cfg, self.store), (0, 0))
        self.store.run("UPDATE jobs SET status='ready', posted=NULL")
        self.assertEqual(search.recheck(self.cfg, self.store), (1, 0))  # saved by an older version without a date


class Pages(Base):
    def test_a_site_that_does_not_answer_is_left_quickly(self):
        urls = [f"https://board.example/jobs/python-developer-{n}" for n in range(10)]
        opened = []

        def down(url, params=None, timeout=30):
            opened.append(url)
            raise urllib.error.URLError("no answer")
        with mock.patch.object(sites, "fetch", down):
            self.assertEqual(list(sites._pages("Board", urls, self.cfg, self.store)), [])
        self.assertEqual(len(opened), 2)

    def test_progress(self):
        seen = []

        def page(url, params=None, timeout=30):
            seen.append(self.store.progress())
            return "<html></html>"
        self.assertTrue(self.store.start_running())
        urls = [f"https://board.example/jobs/python-developer-{n}" for n in range(3)]
        with mock.patch.object(sites, "fetch", page), mock.patch.object(sites.time, "sleep"):
            list(sites._pages("Board", urls, self.cfg, self.store))
        self.assertEqual(seen, ["Board, 1 of 3", "Board, 2 of 3", "Board, 3 of 3"])
        self.store.stop_running()
        self.assertEqual(self.store.progress(), "")

    def test_unwanted_roles_are_not_opened(self):
        opened = []

        def page(url, params=None, timeout=30):
            opened.append(url)
            return "<html></html>"
        urls = ["https://board.example/jobs/senior-platform-engineer", "https://board.example/jobs/global-intern",
                "https://board.example/jobs/python-backend-developer"]
        with mock.patch.object(sites, "fetch", page), mock.patch.object(sites.time, "sleep"):
            list(sites._pages("Board", urls, self.cfg, self.store))
        self.assertEqual(opened, ["https://board.example/jobs/python-backend-developer"])


class JapanBoards(Base):
    def test_software_engineer_titles(self):
        for title, want in (("Software Engineer", True), ("Software Developer", True), ("ソフトウェアエンジニア", True),
                            ("Senior Software Engineer", False), ("Engineer", False)):
            j = {**job(title=title, location="Tokyo", body="Python, Django, 3+ years of experience"), "visa": True, "japanese": "no"}
            self.assertEqual(evaluate(j, self.cfg)[0] != "rejected", want, title)
        india = job(title="Software Engineer", body="Python, Django, 3+ years of experience, Pune")
        self.assertEqual(evaluate(india, self.cfg)[1], ["no FastAPI or Flask"])  # India still needs one of them

    def test_their_own_labels(self):
        for visa, japanese, want in ((True, "no", True), (True, "not required", True), (True, "basic", True), (True, "business", False), (False, "no", False), (None, "no", False), (True, None, False)):
            j = {**job(location="Tokyo", body="Python Flask, 3+ years of experience"), "visa": visa, "japanese": japanese}
            self.assertEqual(evaluate(j, self.cfg)[0] != "rejected", want, (visa, japanese))


class Recheck(Base):
    def ids(self):
        return {r["id"] for r in self.store.all("SELECT id FROM jobs WHERE status!='rejected'")}

    def test_jobs_follow_the_rules(self):
        for bad in ({"company": "K", "location": "Kolkata"}, {"location": "Berlin"}, {"days": 9}, {"body": GOOD.replace("FastAPI", "Django")}, {"location": "Tokyo", "body": GOOD}, {"title": "Sales Manager"}):
            self.add(**bad)
        self.assertEqual(self.ids(), set())
        pune, nagpur = self.add(), self.add(location="Nagpur", company="N", body=GOOD.replace("10-15", "11-12"))
        unknown = self.add(company="U", body=GOOD.replace("Salary 10-15 LPA.", "").replace("2-4 years experience.", ""))
        aging, sent, skipped = self.add(company="A", days=4), self.add(company="S", days=4), self.add(company="X", days=4)
        self.store.run("UPDATE jobs SET status='sent' WHERE id=?", sent)
        self.store.skip(skipped)
        self.assertEqual(search.recheck(self.cfg, self.store), (0, 0))
        self.store.run("UPDATE jobs SET posted=posted-200000 WHERE id IN (?,?,?)", aging, sent, skipped)  # two days pass
        self.assertEqual(search.recheck(self.cfg, self.store), (1, 0))
        self.assertEqual(self.ids(), {pune, nagpur, unknown, sent})  # applied ones stay, so they are never emailed again
        self.cfg.values["max_salary"] = {"india": 1050000, "japan": None}
        self.assertEqual(search.recheck(self.cfg, self.store), (1, 0))
        self.cfg.values["experience_years"] = {"india": {"min": 5, "max": 9}, "japan": {"min": 0, "max": 4}}
        self.assertEqual(search.recheck(self.cfg, self.store), (1, 0))
        self.assertEqual(self.ids(), {unknown, sent})
        reasons = {r["id"]: json.loads(r["notes"]) for r in self.store.all("SELECT id,notes FROM jobs WHERE status='rejected'")}
        self.assertEqual((reasons[pune], reasons[nagpur]), (["asks for 2-4 years"], ["salary above your maximum"]))
        self.assertRegex(reasons[aging][0], r"^posted .*, too old$")
        self.cfg.values.update(experience_years={"india": {"min": 2, "max": 4}, "japan": {"min": 0, "max": 4}}, max_salary={"india": 1200000, "japan": None}, max_age_days=20)
        gone, back = search.recheck(self.cfg, self.store)
        self.assertEqual((gone, {pune, nagpur, aging} <= self.ids(), len(self.ids()) - back), (0, True, 2))  # wider rules bring them back
        self.store.run("UPDATE jobs SET found=found-31*86400 WHERE company IN ('K','Sent')")
        search.recheck(self.cfg, self.store)
        self.assertIsNone(self.store.one("SELECT 1 FROM jobs WHERE company='K'"))  # not kept for longer than a month

    def test_database_without_the_newest_column(self):
        self.store.run("ALTER TABLE applications DROP COLUMN auto")
        self.store.run("INSERT INTO applications(job_id,at,status) VALUES('x',1,'sent')")
        again = Store(self.cfg.data)
        self.assertEqual(again.one("SELECT auto FROM applications")["auto"], 0)
        again.db.close()

    def test_records_of_earlier_versions(self):
        def put(status, **kw):
            j = job(**kw)
            self.store.save(j, "ready", [])
            self.store.run("UPDATE jobs SET status=?, source=? WHERE id=?", status, kw.get("title", "Test"), job_id(j))
            return job_id(j)
        put("rejected", company="Old")
        put("no_email", company="Board", location="Tokyo", title="TokyoDev")
        put("review", company="No visa", location="Tokyo", body=GOOD)
        good, sent, opened = put("ready", company="Good", location="Tokyo", body=JAPAN), put("sent", company="Sent", location="Tokyo", title="TokyoDev"), put("clicked", company="Opened", location="Paris")
        self.store.run("INSERT INTO clicked VALUES(?,?,'rejected')", opened, time.time())
        self.store.mark_fetched("https://x.test")
        self.store.run("PRAGMA user_version=4")  # the first Job Hunter
        search.recheck(self.cfg, self.store)
        self.assertEqual((self.ids(), self.store.recently_fetched("https://x.test")), ({good, sent, opened}, False))
        self.assertTrue(self.store.unclick(opened))
        self.assertEqual(self.ids(), {good, sent})  # back in Filtered out
        self.store.mark_fetched("https://x.test")
        search.recheck(self.cfg, self.store)
        self.assertTrue(self.store.recently_fetched("https://x.test"))  # only once

    def test_any_chosen_city_is_recognised(self):
        def fit(location, text="", cities=("Pune",)):
            return city_fit({"location": location, "text": text, "title": "Developer"}, list(cities))
        for state, names in CHOICES["india"].items():
            for city in names:
                self.assertEqual((fit(f"{city}, {state}", cities=[city]), fit(f"{city}, {state}", cities=["Pune"])), ("yes", "yes" if city == "Pune" else "no"), city)
                self.assertEqual(fit(state, cities=[city]), "yes" if city in state else "unclear", state)
        self.assertEqual((fit("Cochin", cities=["Kochi"]), fit("Mysuru", cities=["Mysore"]), fit("Kolhapur, Maharashtra")), ("yes", "yes", "no"))
        self.assertEqual((fit("Delhi NCR", cities=["Noida"]), fit("New Delhi", cities=["Noida"]), fit("Delhi NCR", cities=["Delhi"])), ("unclear", "no", "yes"))
        self.assertEqual((fit("Karnataka"), fit("India"), fit("India", "Pune or Chennai"), fit("India", "Office in Pune")), ("no", "unclear", "unclear", "yes"))


class Searching(Base):
    def setUp(self):
        super().setUp()
        self.asked, self.code = [], None

        def fetch(url, params=None):
            if "account" in url:
                return {"total_searches_left": 7, "searches_per_month": 250, "plan_renewal_date": "2027-01-20"}
            self.asked.append((params["engine"], params["gl"], params["q"]))
            if self.code:
                raise urllib.error.HTTPError(url, self.code, "", {}, None)
            return {"jobs_results": [{"title": "Python Developer", "company_name": "Acme", "location": "Pune", "description": GOOD,
                                      "detected_extensions": {"posted_at": "1 day ago"}}]} if params["engine"] == "google_jobs" else {}
        for p in (mock.patch.object(sites, "fetch_json", fetch), mock.patch.object(search, "say")):
            p.start()
            self.addCleanup(p.stop)
        self.google = {sites.GOOGLE: sites.SITES[sites.GOOGLE]}

    def later(self, minutes=180):
        for table in ("runs", "searches"):
            self.store.run(f"UPDATE {table} SET at=at-?", minutes * 60)

    def test_eight_runs_a_day_use_eight_searches(self):
        for _ in range(23):
            for _ in range(3):  # pressing Search now, or running it by hand, costs nothing extra
                search.search(self.cfg, self.store, self.google)
            self.later()
        self.assertEqual((len(self.asked), len(set(self.asked))), (23, 23))  # almost 3 days without the same search twice
        search.search(self.cfg, self.store, self.google)
        self.assertEqual(self.asked[23], self.asked[0])
        self.assertEqual(json.loads((self.cfg.data / "google.json").read_text())["left"], 7)

    def test_daily_limit_is_spread_over_the_day(self):
        midnight = datetime(2026, 12, 22, tzinfo=IST).timestamp()
        for limit, hours in ((8, [2.5, 5.5, 8.5, 11.5, 14.5, 17.5, 20.5, 23.5]), (4, [2.5, 8.5, 14.5, 20.5]), (5, None), (3, None), (1, [2.5]), (0, [])):
            for table in ("runs", "searches"):
                self.store.run(f"DELETE FROM {table}")
            self.cfg.values["max_searches_per_day"] = limit
            for day in range(2):
                made = []
                for n in range(8):
                    hour = 2.5 + 3 * n
                    for extra in (0, 0.2, 0.4):  # cron, and pressing the button twice after it, still before midnight
                        before = len(self.asked)
                        with mock.patch("time.time", return_value=midnight + (day * 24 + hour + extra) * 3600):
                            search.search(self.cfg, self.store, self.google)
                        made += [hour + extra] * (len(self.asked) - before)
                self.assertEqual(len(made), limit, (limit, made))
                if hours is not None and day == 0:
                    self.assertEqual(made, hours, limit)

    def test_what_does_not_fit_is_not_counted(self):
        jobs = [job(), job(company="B", location="Berlin"), job(company="C", days=20), job(company="D", location="Pune")]
        with mock.patch.object(search, "SITES", {"Free": (lambda c, s: jobs, 0)}):
            search.main(self.dir)
            self.assertEqual(self.store.one("SELECT found FROM runs")["found"], 4)
        self.assertEqual({r["status"]: r["c"] for r in self.store.all("SELECT status, COUNT(*) c FROM jobs GROUP BY status")}, {"ready": 2, "rejected": 2})

    def test_no_searches_left(self):
        self.code = 429
        search.search(self.cfg, self.store, {**self.google, "Free": (lambda c, s: [job()], 0)})
        self.assertIn("No searches left", self.store.one("SELECT error FROM runs WHERE source=?", sites.GOOGLE)["error"])
        self.assertEqual(self.store.one("SELECT status FROM jobs")["status"], "ready")  # the free sites still work
        self.code = None
        search.search(self.cfg, self.store, self.google)
        self.assertEqual(self.asked[0], self.asked[1])

    def test_one_at_a_time(self):
        other = Store(self.cfg.data)
        self.assertTrue(self.store.start_running())
        self.assertFalse(other.start_running())
        self.store.run("UPDATE running SET at=at-1000")  # it crashed
        self.assertTrue(other.start_running())
        other.db.close()
        with mock.patch.object(search, "SITES", {}):
            search.main(self.dir)  # busy: must not remove the other's mark
            self.assertTrue(self.store.is_running())
            self.store.stop_running()
            search.main(self.dir)
        self.assertFalse(self.store.is_running())


class Sending(Base):
    def test_only_when_on_and_best_first(self):
        years, pay = "2-4 years experience.", "Salary 10-15 LPA."
        for title, text, who, days, place in (("A", pay, "noyears", 1, "Pune"), ("B", years, "nopay", 2, "Pune"), ("C", years + pay, "full", 4, "Pune"), ("D", "", "neither", 1, "Pune")):
            self.add(title="Python Engineer " + title, body=f"Python, FastAPI. {text} Apply: {who}@acme.in", days=days, location=place)
        self.add(title="Python Engineer O", location="Osaka, Japan", body=JAPAN.replace("hr@", "osaka@"), days=1)
        self.add(title="Python Engineer T", location="Tokyo", body=JAPAN.replace("hr@", "tokyo@"), days=3)
        with mock.patch.object(search, "say"):
            search.send(self.cfg, self.store, lambda s: None)
            self.assertEqual(self.sent(), [])
            self.cfg.save(auto_send=True, max_emails_per_day=2)
            search.send(Settings(self.dir), self.store, lambda s: None)
            self.assertEqual(self.sent(), ["tokyo", "full"])
            self.cfg.save(max_emails_per_day=20)
            search.send(Settings(self.dir), self.store, lambda s: None)
        self.assertEqual(self.sent(), ["tokyo", "full", "osaka", "nopay", "noyears"])

    def refuse(self, jid, why):
        with self.assertRaisesRegex(mail.CannotSend, why):
            mail.apply(self.cfg, self.store, jid)

    def test_never_twice(self):
        a, b = self.add(), self.add(title="Python Engineer")
        mail.apply(self.cfg, self.store, a)
        self.refuse(a, "already handled")
        self.refuse(b, "already emailed")
        message = self.gmail.send_message.call_args[0][0]
        self.assertEqual(next(message.iter_attachments()).get_content(), self.cfg.resume("india").read_bytes())
        self.assertEqual(self.store.one("SELECT status FROM jobs WHERE id=?", a)["status"], "sent")

    def test_two_programs_at_once(self):
        jid, other = self.add(), Store(self.cfg.data)
        self.gmail.login.side_effect = lambda *a: other.start_application(other.one("SELECT * FROM jobs WHERE id=?", jid), "", "", "", 20, 30)
        self.refuse(jid, "already handled")
        self.gmail.send_message.assert_not_called()
        other.run("UPDATE applications SET at=at-1000")
        other.recover()
        self.assertEqual(other.one("SELECT status FROM jobs")["status"], "uncertain")
        other.db.close()

    def test_problems(self):
        blocked = job(company="Marg Maker")
        self.store.save(blocked, "ready", [])
        self.refuse(job_id(blocked), "blocked")
        self.gmail.send_message.side_effect = smtplib.SMTPServerDisconnected("gone")
        a = self.add()
        self.refuse(a, "dropped")
        self.refuse(a, "already handled")


class Tracker(Base):
    def setUp(self):
        super().setUp()
        self.jid = self.add(company="Acme")
        self.started, self.cookie = [], ""
        server = make_server(self.dir, self.store, self.started.append)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def ask(self, method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", 18765)
        c.request(method, path, body, {"Host": "jobs.test", "Cookie": self.cookie, "X-Forwarded-For": "1.1.1.1",
                                       **({"X-Tracker": "1"} if method == "POST" else {}), **{k.replace("_", "-"): v for k, v in headers.items()}})
        r = c.getresponse()
        out = r.status, r.read(), r.headers
        c.close()
        return out

    def get(self, path, status=200):
        got = self.ask("GET", "/api/" + path)
        self.assertEqual(got[0], status, path)
        return json.loads(got[1])

    def post(self, path, status=200, **form):
        got = self.ask("POST", "/api/" + path, json.dumps(form))
        self.assertEqual(got[0], status, (path, got[1]))
        return json.loads(got[1])["message"]

    def sign_in(self):
        got = self.ask("POST", "/api/login", json.dumps({"password": "correct-horse-battery"}))
        self.assertIn("Secure", got[2]["Set-Cookie"])
        self.cookie = got[2]["Set-Cookie"].split(";")[0]

    def test_locked(self):
        self.assertEqual(self.ask("GET", "/", Host="evil.test")[0], 403)
        for path in ("/", "/history", "/sources", "/settings"):
            self.assertIn(b'type="password"', self.ask("GET", path)[1])
        for path in ("jobs", "job?id=" + self.jid, "history", "sources", "settings", "status", "template?name=india_backend"):
            self.get(path, 401)
        self.assertEqual(self.ask("GET", "/resume?country=india")[0], 401)
        for path in ("scan", "apply", "skip", "click", "unclick", "switch", "limit", "template", "resume?country=india"):
            self.post(path, 401)
        for path in ("/.env", "/config.json", "/main.py", "/backend/tracker.py", "/js/../../.env", "/%2e%2e/.env", "/data/jobs.db", "/index.html"):
            self.assertEqual(self.ask("GET", path)[0], 401, path)
        for _ in range(10):
            self.assertEqual(self.post("login", 403, password="wrong"), "Wrong password.")
        self.assertIn("Too many", self.post("login", 403, password="correct-horse-battery"))
        self.assertEqual(self.ask("POST", "/api/login", json.dumps({"password": "correct-horse-battery"}), X_Forwarded_For="2.2.2.2")[0], 200)

    def test_log_out(self):
        self.sign_in()
        self.get("status")
        status, _, headers = self.ask("POST", "/api/logout", "{}")
        self.assertEqual(status, 200)
        for part in ("jobhunter=;", "Max-Age=0", "Path=/", "Secure"):  # the same cookie as at login, but empty
            self.assertIn(part, headers["Set-Cookie"])
        self.cookie = headers["Set-Cookie"].split(";")[0]
        self.get("status", 401)
        self.assertIn(b'type="password"', self.ask("GET", "/")[1])
        self.sign_in()
        self.get("status")
        self.assertEqual(self.ask("POST", "/api/logout", "{}", X_Tracker="")[0], 403)  # another website cannot do it

    def test_other_websites_cannot_press_buttons(self):
        self.sign_in()
        self.assertEqual(self.ask("POST", "/api/skip", json.dumps({"id": self.jid}), X_Tracker="")[0], 403)
        self.assertEqual(self.store.one("SELECT status FROM jobs")["status"], "ready")

    def test_files(self):
        self.sign_in()
        for path, kind in (("/", "text/html"), ("/history", "text/html"), ("/style.css", "text/css"), ("/js/main.js", "text/javascript"), ("/js/login.js", "text/javascript"), ("/inter.woff2", "font/woff2"), ("/icon.svg", "image/svg+xml")):
            status, body, headers = self.ask("GET", path)
            self.assertEqual((status, headers["Content-Type"].split(";")[0]), (200, kind), path)
        for path in ("/.env", "/config.json", "/js/../../.env", "/nothing"):
            self.assertEqual(self.ask("GET", path)[0], 404, path)

    def test_filters(self):
        self.sign_in()
        tokyo = self.add(title="Tokyo Python Engineer", location="Minato, Tokyo, Japan", body=JAPAN)
        pune = self.jid
        for query, want in (("", {pune, tokyo}), ("country=india", {pune}), ("country=japan", {tokyo}), ("state=Maharashtra", {pune}), ("city=Tokyo", {tokyo}),
                            ("country=india&city=Tokyo", set()), ("country=india&salary_min=15", {pune}), ("country=india&salary_min=15.5", set()), ("country=india&salary_max=10", {pune}),
                            ("country=india&salary_max=9.9", set()), ("country=india&salary_min=11&salary_max=12", {pune}), ("country=japan&salary_min=8", {tokyo}),
                            ("country=japan&salary_max=6", set()), ("salary_min=99", set()), ("salary_min=8.5", {pune, tokyo}), ("salary_min=10", {pune}),  # LPA and million yen
                            ("salary=none", set()), ("salary=all&exp=all", {pune, tokyo}), ("salary=x", {pune, tokyo}), ("exp=5", {tokyo}), ("exp=2", {pune}), ("exp=3", {pune, tokyo}), ("exp=1", set()), ("exp=none", set()), ("tab=ready", {pune, tokyo}), ("tab=applied", set()),
                            ("tab=x&salary_min=x&exp=x&unstated=x", {pune, tokyo})):
            self.assertEqual({j["id"] for j in self.get("jobs?" + query)["jobs"]}, want, query)
        data = self.get("jobs?country=india")
        self.assertEqual((data["counts"]["ready"], data["total"]), (1, 1))
        choices = self.get("places")
        self.assertEqual((len(choices["japan"]), choices["japan"]["Tokyo"]), (47, ["Tokyo"]))
        self.assertEqual(choices["india"], {"Goa": ["Goa"], "Haryana": ["Gurgaon"], "Karnataka": ["Bangalore"], "Maharashtra": ["Mumbai", "Nagpur", "Pune"],
                                           "Tamil Nadu": ["Chennai"], "Telangana": ["Hyderabad"], "Uttar Pradesh": ["Noida"]})
        silent = self.add(title="Python Developer", company="Silent", body="Python FastAPI hr@silent.in")
        for query, shown in (("", True), ("&salary_min=5", True), ("&exp=3", True), ("&exp=none", True), ("&salary=none", True), ("&salary_min=5&exp=3", True)):
            self.assertEqual(silent in {j["id"] for j in self.get("jobs?country=india" + query)["jobs"]}, shown, query)
        for country, states in CHOICES.items():  # every city that can be chosen is also recognised
            for state, cities in states.items():
                for city in cities:
                    place = places({"location": f"{city}, {state}", "text": "", "country": country, "title": "", "source": ""})
                    self.assertEqual(place, [(state, city)])
        job = self.get("job?id=" + self.jid)
        self.assertEqual((job["email"], job["place"], job["application"]), ("jobs@acme.in", "Pune", None))
        self.assertIn("Application for", job["email_text"]["subject"])
        self.get("job?id=no", 404)

    def test_jobs_that_give_no_salary_are_always_shown(self):
        self.sign_in()
        self.add(title="Python Developer", company="A", body="Python FastAPI hr@a.in")
        self.add(title="Python Developer", company="B", body=GOOD.replace("Salary 10-15 LPA.", ""))
        self.add(title="Python Developer", company="C", body=GOOD.replace("Salary 10-15 LPA.", "").replace("2-4", "4-4"))  # does not suit 3 years
        for query, shown in (("salary_min=5&exp=3", 3), ("", 4), ("salary_min=5&exp=3&tab=ready", 1), ("salary_min=5&exp=3&tab=review", 2), ("salary=none&exp=3", 2), ("exp=none", 1)):
            data = self.get("jobs?" + query)
            self.assertEqual((data["total"], data["saved"]), (shown, {"ready": 1, "review": 3}.get(query.rpartition("tab=")[2], 4)), query)

    def test_no_email_counts_every_job_without_an_address(self):
        self.sign_in()
        silent = [self.add(company=c, body=GOOD.replace("jobs@acme.in", "us")) for c in ("A", "B", "C")]
        self.post("click", id=silent[0])
        self.post("apply", id=self.jid)
        self.post("skip", id=silent[2])
        data = self.get("jobs?tab=no_email")
        self.assertEqual(({j["id"] for j in data["jobs"]}, data["total"]), (set(silent[:2]), 2))
        self.assertEqual(data["counts"], {"all": 3, "ready": 0, "review": 0, "applied": 2, "email": 1, "no_email": 2, "rejected": 1})

    def test_filtered_out(self):
        self.sign_in()
        senior = self.add(company="Senior", body=GOOD.replace("2-4", "8-10"))
        berlin = self.add(company="Berlin", location="Berlin", body="Python hr@x.de")
        kolkata = self.add(company="K", location="Kolkata", body="Python Flask")
        data = self.get("jobs?tab=rejected&salary_min=5&exp=3")  # the filters that are always chosen do not hide them
        self.assertEqual({j["id"]: j["reason"] for j in data["jobs"]}, {senior: "asks for 8-10 years", berlin: "not clearly an India or Japan job", kolkata: "not in your cities"})
        self.assertEqual((data["counts"], data["saved"]), ({"all": 1, "ready": 1, "review": 0, "applied": 0, "email": 1, "no_email": 0, "rejected": 3}, 3))
        self.assertEqual({j["id"] for j in self.get("jobs?tab=rejected&country=india")["jobs"]}, {senior, kolkata})
        self.assertEqual((self.get("status")["jobs"]["found"], self.get("jobs")["jobs"][0]["reason"]), (1, ""))
        self.assertIn("already handled", self.post("apply", 400, id=senior))  # never emailed
        self.post("click", id=senior)
        self.assertEqual(self.get("jobs")["counts"]["applied"], 1)
        self.post("unclick", id=senior)
        self.assertEqual(self.get("job?id=" + senior)["status"], "rejected")

    def test_month_at_serpapi(self):
        self.sign_in()
        asked = []

        def fetch(url, params=None):
            asked.append(url)
            if len(asked) == 3:
                raise urllib.error.URLError("offline")
            return {"total_searches_left": 200 - len(asked), "searches_per_month": 250, "plan_renewal_date": "2027-01-20"}
        with mock.patch.object(sites, "fetch_json", fetch):
            self.assertEqual(self.get("balance"), {"left": 199, "month": 250, "renews": "2027-01-20"})
            self.assertEqual(self.get("balance")["left"], 199)  # not asked again so soon
            for left in (198, 198):  # the second time SerpApi does not answer, so the last known numbers stay
                os.utime(self.cfg.data / "google.json", (0, 0))
                self.assertEqual(self.get("balance")["left"], left)
        self.assertEqual(asked, ["https://serpapi.com/account.json"] * 3)  # never a search, so it costs nothing
        with mock.patch.object(sites, "fetch_json", side_effect=urllib.error.URLError("offline")):
            (self.cfg.data / "google.json").write_text("{}")
            self.assertIn("did not answer", self.get("balance", 502)["message"])

    def test_buttons(self):
        self.sign_in()
        self.assertIn("Searching", self.post("scan"))
        self.store.start_running()
        self.assertIn("already", self.post("scan"))
        self.assertEqual((self.started, self.get("sources")["running"]), ([self.dir], True))
        self.post("switch", key="auto_send", on=True)
        self.post("switch", 400, key="dashboard_port", on=True)
        self.assertTrue(self.get("status")["switches"]["auto_send"])
        for name, tries in (("emails", (("35", 35), ("101", None), ("-1", None), ("", None), ("0", 0), (20, 20))),
                            ("searches", (("4", 4), ("9", None), ("1.5", None), ("x", None), ("0", 0)))):
            for text, want in tries:
                before = self.get("settings")[name]["limit"]
                self.post("limit", 400 if want is None else 200, **{name: text})
                self.assertEqual(self.get("settings")[name]["limit"], before if want is None else want, text)
        self.post("limit", 400)
        self.store.stop_running()
        self.assertIn("Searching the free sites now", self.post("scan"))
        self.assertIn("turned off in Settings", self.post("scan"))
        self.post("limit", searches=8)
        self.store.start_search("google", "india", "q")
        self.store.fail_search(self.store.start_search("google", "india", "q"), "HTTP 500")
        status = self.get("status")
        self.assertEqual((status["searches"], status["most_searches"]), (1, 8))
        self.started.clear()
        self.store.start_running()
        self.post("template", 400, name="india_backend", subject="Hi", body="{boss}")
        self.post("template", 404, name="../x", subject="Hi", body="x")
        self.post("template", name="india_backend", subject="Hi {company}", body="Text")
        self.assertEqual(self.get("template?name=india_backend"), {"subject": "Hi {company}", "body": "Text"})
        for country, content, status in (("japan", b"no pdf", 400), ("../x", PDF, 400), ("japan", PDF, 200)):
            self.assertEqual(self.ask("POST", "/api/resume?country=" + country, content)[0], status)
        self.assertEqual(self.ask("GET", "/resume?country=japan")[1], PDF)
        self.assertNotEqual(self.ask("GET", "/resume?country=india")[1], PDF)
        self.assertEqual(self.post("apply", id=self.jid), "Application sent to jobs@acme.in")
        self.assertIn("already handled", self.post("apply", 400, id=self.jid))
        self.assertEqual(self.get("job?id=" + self.jid)["application"]["status"], "sent")
        self.assertEqual(self.post("skip", id=self.add(title="Python Engineer")), "Moved to Filtered out.")
        self.post("nothing", 404)
        for body in (b"[1]", b"not json", b"\xff"):
            self.assertEqual(self.ask("POST", "/api/skip", body)[0], 400)

    def test_rules(self):
        self.sign_in()
        rules = self.get("settings")["rules"]
        self.assertEqual(rules, {"india_min": 5, "india_max": 12, "japan_min": 6, "exp_min": 2, "exp_max": 4, "japan_exp_max": 4, "age": 5, "again": 30,
                                 "cities": self.cfg.india_cities})
        self.assertEqual(self.post("rules", **rules), "Rules saved.")
        before = Settings(self.dir).values
        for wrong in ({"india_min": 13}, {"india_min": "x"}, {"india_min": -1}, {"india_max": ""}, {"japan_min": 101}, {"japan_exp_max": 31}, {"japan_exp_max": ""}, {"exp_min": 5}, {"exp_min": 1.5},
                      {"age": 0}, {"age": 31}, {"again": 0}, {"cities": []}, {"cities": ["Paris"]}, {"cities": "Pune"}, {"cities": [None]},
                      {"cities": self.get("settings")["cities"][:13]}, {"india_min": "٣"}):
            self.assertIn("Not saved", self.post("rules", 400, **{**rules, **wrong}), wrong)
        self.assertEqual(Settings(self.dir).values, before)
        low = self.add(company="Low", body=GOOD.replace("10-15", "3-4"))
        self.store.mark_fetched("https://x.test")
        message = self.post("rules", **{**rules, "india_min": "3", "india_max": "9.5", "cities": ["kolkata", "Pune", "Pune"]})
        self.assertEqual(message, "Rules saved. 1 saved job brought back and 1 saved job moved to Filtered out.")
        self.assertEqual((self.get("job?id=" + low)["status"], self.get("job?id=" + self.jid)["status"]), ("ready", "rejected"))
        self.assertFalse(self.store.recently_fetched("https://x.test"))
        now = Settings(self.dir)
        self.assertEqual((now["min_salary"], now["max_salary"], now.india_cities), ({"india": 300000, "japan": 6000000}, {"india": 950000, "japan": None}, ["Kolkata", "Pune"]))
        self.assertEqual(self.get("places")["india"], {"Maharashtra": ["Pune"], "West Bengal": ["Kolkata"]})

    def test_rules_saved_before_japan_had_its_own(self):
        old = {"min_salary": {"india": 400000, "japan": 7000000}, "max_salary": {"india": 1100000, "japan": 10000000}, "experience_years": {"min": 1, "max": 5}, "india_cities": ["Pune"]}
        (self.cfg.data / "settings.json").write_text(json.dumps(old))
        for _ in range(2):
            cfg = Settings(self.dir)
            self.assertEqual((cfg["min_salary"], cfg["max_salary"]), ({"india": 400000, "japan": 6000000}, {"india": 1100000, "japan": None}))
            self.assertEqual(cfg["experience_years"], {"india": {"min": 1, "max": 5}, "japan": {"min": 0, "max": 4}})
            cfg.save(auto_send=False)  # another setting is changed: nothing is lost
        self.assertEqual(cfg.india_cities, ["Pune"])

    def test_status_and_sources(self):
        self.sign_in()
        self.add(title="Python Engineer", body=GOOD.replace("Salary 10-15 LPA.", "").replace("jobs@", "hr@"))
        old = self.add(title="Python Developer")
        self.store.run("UPDATE jobs SET found=found-90000 WHERE id=?", old)
        self.post("apply", id=self.jid)
        status = self.get("status")
        self.assertEqual({k: status["jobs"][k] for k in ("all", "ready", "review", "applied")}, {"all": 3, "ready": 1, "review": 1, "applied": 1})
        self.assertEqual((status["today"], status["sent"], status["limit"], status["sites"], status["problems"]), (2, 1, 20, 8, []))
        self.post("pause", 400, site="Other", paused=True)
        self.post("pause", site="TokyoDev", paused=True)
        self.store.record_run("Himalayas", 5)
        found = {s["source"]: s for s in self.get("sources")["sites"]}
        self.assertEqual((len(found), found["TokyoDev"]["paused"], found["Himalayas"]["found"], found["Himalayas"]["paused"]), (8, True, 5, False))
        self.assertEqual(self.get("status")["sites"], 7)
        read = []
        with mock.patch.object(search, "say"):
            fake = {name: (lambda c, s, name=name: read.append(name) or [], 0) for name in ("TokyoDev", "Himalayas")}
            search.search(Settings(self.dir), self.store, fake)
            self.post("pause", site="TokyoDev", paused=False)
            search.search(Settings(self.dir), self.store, fake)
        self.assertEqual(read, ["Himalayas", "TokyoDev", "Himalayas"])
        self.assertIn("Application for", self.get("settings")["templates"]["japan_backend"])

    def test_automatic_emails_and_opened_postings_count_as_applied(self):
        self.sign_in()
        silent = self.add(title="Python Engineer", company="Silent", body=GOOD.replace("jobs@acme.in", "us"))
        ready = self.add(title="Python Engineer", company="Other", body=GOOD.replace("jobs@", "hr@"))
        applied = lambda: {j["id"]: j["status"] for j in self.get("jobs?tab=applied")["jobs"]}
        self.assertEqual(applied(), {})
        self.assertIn("Marked as applied", self.post("click", id=silent))
        self.assertIn("already", self.post("click", id=silent))
        self.post("click", id=ready)  # opened, so it must not be emailed as well
        Settings(self.dir).save(auto_send=True)
        with mock.patch.object(search, "say"):
            search.send(Settings(self.dir), self.store, lambda s: None)
        self.assertEqual((self.sent(), self.get("history")["jobs"][0]["how"], self.store.one("SELECT auto FROM applications")["auto"]), (["jobs"], "auto", 1))
        self.assertEqual(applied(), {self.jid: "sent", silent: "clicked", ready: "clicked"})
        status = self.get("status")
        self.assertEqual((status["jobs"]["applied"], status["sent"], status["clicked"]), (3, 1, 2))  # opening does not use the email limit
        self.assertTrue(self.get("job?id=" + silent)["clicked"])
        self.assertIn("already", self.post("click", id=self.jid))
        self.assertIn("not marked", self.post("unclick", id=self.jid))
        search.recheck(Settings(self.dir), self.store)
        again = job(title="Python Engineer", company="Silent", body=GOOD)
        self.assertFalse(self.store.save(again, *evaluate(again, self.cfg)))  # found again: stays applied
        self.post("unclick", id=silent)
        self.post("unclick", id=ready)
        self.assertEqual((applied(), self.get("job?id=" + silent)["status"], self.get("job?id=" + ready)["status"]), ({self.jid: "sent"}, "no_email", "ready"))
        self.post("click", id="no")

    def test_sources_add_up_to_the_total(self):
        self.sign_in()
        for n, (source, kw) in enumerate((("Google Jobs / Indeed", {}), ("LinkedIn post", {}), ("Google", {}), ("Himalayas", {}), ("Himalayas", {"location": "Berlin"}), ("Remotive", {"days": 20}))):
            j = {**job(company=f"C{n}", **kw), "source": source}
            self.store.save(j, *evaluate(j, self.cfg))
        self.store.record_run("Himalayas", 76)
        self.post("skip", id=self.jid)
        found = {s["source"]: (s["found"], s["fits"]) for s in self.get("sources")["sites"]}
        self.assertEqual((found[sites.GOOGLE], found["Himalayas"], found["Remotive"]), ((0, 3), (76, 1), (0, 0)))
        self.assertEqual(sum(fits for _, fits in found.values()), self.get("status")["jobs"]["found"])

    def test_history(self):
        self.sign_in()
        empty = self.get("history")
        self.assertEqual((empty["day"], empty["days"], empty["jobs"]), (None, {}, []))
        by_app = self.add(company="Auto", body=GOOD.replace("jobs@", "auto@"))
        linked = self.add(company="Link", body=GOOD.replace("jobs@acme.in", "us"))
        failed = self.add(company="Failed", body=GOOD.replace("jobs@", "bad@"))
        self.add(company="Waiting", body=GOOD.replace("jobs@", "hr@"))
        self.post("apply", id=self.jid)
        mail.apply(self.cfg, self.store, by_app, auto=True)
        self.post("click", id=linked)
        self.gmail.send_message.side_effect = smtplib.SMTPRecipientsRefused({})
        self.post("apply", 400, id=failed)  # it did not reach the company
        noon = datetime(2026, 12, 20, 12, tzinfo=IST).timestamp()
        for table, jid, at in (("applications", self.jid, noon - 86400), ("applications", by_app, noon), ("clicked", linked, noon + 43199)):  # the last is just before midnight
            self.store.run(f"UPDATE {table} SET at=? WHERE job_id=?", at, jid)
        self.store.run("UPDATE applications SET at=? WHERE job_id=?", noon, failed)
        data = self.get("history?month=2026-12")
        self.assertEqual((data["day"], data["days"]), ("2026-12-20", {"2026-12-19": 1, "2026-12-20": 2}))
        self.assertEqual([(j["id"], j["how"]) for j in data["jobs"]], [(linked, "link"), (by_app, "auto")])
        self.assertEqual([(j["id"], j["how"]) for j in self.get("history?day=2026-12-19")["jobs"]], [(self.jid, "email")])
        self.assertEqual(self.get("history?day=2026-12-01")["jobs"], [])
        self.post("unclick", id=linked)
        self.assertEqual(self.get("history?day=2026-12-20")["days"], {"2026-12-19": 1, "2026-12-20": 1})
        for query in ("month=9999-12", "day=0001-01-01", "day=x", "day=2100-12-31", "month=2100-12"):
            self.get("history?" + query)
