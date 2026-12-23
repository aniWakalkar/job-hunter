"""Job sources. Each one yields job dicts built by make()."""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from .rules import INDIA, JAPAN, ROLE_BAD, clean, country_of, find_email, parse_experience
from .settings import write

UA = "Mozilla/5.0 (compatible; personal-job-finder/1.0)"
MAX_BYTES = 15_000_000
REMOTE_BOARDS = ("Himalayas", "Remote OK", "Remotive", "Jobicy")  # these list only remote jobs


def fetch(url, params=None, timeout=30):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(MAX_BYTES).decode("utf-8", "replace")


def fetch_json(url, params=None):
    return json.loads(fetch(url, params))


def when(value):
    """Epoch seconds or ISO text to an aware datetime, else None."""
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value, timezone.utc)
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (ValueError, OSError, OverflowError):
        return None


def ago(text):
    """'3 days ago' to a datetime, else None."""
    m = re.search(r"(\d+)\+?\s*(minute|min|hour|day|week|month)s?\s+ago", text or "", re.I)
    if not m:
        return None
    hours = {"min": 1 / 60, "minute": 1 / 60, "hour": 1, "day": 24, "week": 168, "month": 720}[m[2].lower()]
    return datetime.now(timezone.utc) - timedelta(hours=hours * int(m[1]))


def linkedin_time(url):
    """LinkedIn post ids start with the posting time in milliseconds."""
    m = re.search(r"(?:activity|share|ugcPost)[-:](\d{19})(?!\d)", url or "")
    return when((int(m[1]) >> 22) / 1000) if m else None


def yearly(low, high, currency, period, country, cfg):
    """Structured pay to (low, high) yearly local currency, or None if not usable."""
    try:
        low, high = float(low or high or 0), float(high or low or 0)
    except (TypeError, ValueError):
        return None
    if high <= 0:
        return None
    times = {"month": 12, "monthly": 12, "year": 1, "yearly": 1, "annual": 1, "": 1}.get(str(period or "").lower())
    local = {"india": "INR", "japan": "JPY"}.get(country)
    rate = 1 if currency == local else cfg["approx_exchange_rates"].get(f"{currency}_{local}")
    return (low * times * rate, high * times * rate) if times and rate else None


def make(source, url, title, company, location, body, posted):
    text = clean(body)
    return dict(source=source, url=url, title=clean(title)[:200], company=clean(company)[:120],
                location=clean(location)[:200], country=country_of(location), text=text,
                email=find_email(text), posted=posted, salary=None, experience=None, flags=[],
                remote=source in REMOTE_BOARDS)


def himalayas(cfg, store):
    seen = set()
    for country in ("India", "Japan"):
        for q in ("fastapi", "flask", "python"):
            for page in (1, 2):
                data = fetch_json("https://himalayas.app/jobs/api/search", {"q": q, "country": country, "page": page})
                for j in data["jobs"]:
                    places = j.get("locationRestrictions") or []
                    if j["guid"] in seen or not 0 < len(places) <= 3:
                        continue  # "anywhere" and whole-region listings are not India/Japan jobs
                    seen.add(j["guid"])
                    job = make("Himalayas", j["guid"], j["title"], j["companyName"], ", ".join(places),
                               j["description"], when(j.get("pubDate")))
                    job["salary"] = yearly(j.get("minSalary"), j.get("maxSalary"), j.get("currency"),
                                           j.get("salaryPeriod"), job["country"], cfg)
                    yield job
                time.sleep(1)
                if len(data["jobs"]) < 20:
                    break


def remoteok(cfg, store):
    for j in fetch_json("https://remoteok.com/api", {"tag": "python"}):
        if "position" in j:
            job = make("Remote OK", j["url"], j["position"], j["company"], j.get("location"),
                       j["description"], when(j["date"]))
            job["salary"] = yearly(j.get("salary_min"), j.get("salary_max"), "USD", "year", job["country"], cfg)
            yield job


def remotive(cfg, store):
    for j in fetch_json("https://remotive.com/api/remote-jobs", {"search": "python"})["jobs"]:
        yield make("Remotive", j["url"], j["title"], j["company_name"], j["candidate_required_location"],
                   j["description"] + "\nSalary: " + (j.get("salary") or ""), when(j["publication_date"]))


def jobicy(cfg, store):
    for j in fetch_json("https://jobicy.com/api/v2/remote-jobs", {"count": 50, "tag": "python"})["jobs"]:
        yield make("Jobicy", j["url"], j["jobTitle"], j["companyName"], j["jobGeo"],
                   j["jobDescription"], when(j["pubDate"]))


def hackernews(cfg, store):
    """Monthly 'Who is hiring?' threads: founders and hiring managers, often with an email."""
    api = "https://hn.algolia.com/api/v1/search_by_date"
    threads = fetch_json(api, {"tags": "story,author_whoishiring", "hitsPerPage": 6})["hits"]
    since = int(time.time()) - (cfg["max_age_days"] + 1) * 86400
    for t in [t for t in threads if "who is hiring" in t["title"].lower()][:2]:
        hits = fetch_json(api, {"tags": f"comment,story_{t['objectID']}", "hitsPerPage": 1000,
                                "numericFilters": f"created_at_i>{since}"})["hits"]
        for c in hits:
            if str(c.get("parent_id")) != str(t["objectID"]):
                continue
            header = clean(c["comment_text"]).split("\n", 1)[0]
            parts = [p.strip() for p in header.split("|")]
            role = next((p for p in parts[1:] if re.search(r"engineer|developer|stack|backend", p, re.I)), header)
            yield make("Hacker News", f"https://news.ycombinator.com/item?id={c['objectID']}", role, parts[0],
                       header, c["comment_text"], when(c["created_at"]))


def city_of(posting):
    """'Minato, Tokyo, Japan' from a schema.org JobPosting, or just 'Japan'."""
    places = posting.get("jobLocation") or []
    parts = []
    for place in places if isinstance(places, list) else [places]:
        address = place.get("address") if isinstance(place, dict) else None
        if isinstance(address, dict):
            parts += [address.get("addressLocality"), address.get("addressRegion")]
    return ", ".join(dict.fromkeys([p for p in parts if p and isinstance(p, str)] + ["Japan"]))


def posting_from_page(source, url, page, cfg):
    """Read the schema.org JobPosting block that job boards embed for search engines."""
    for block in re.findall(r'(?s)<script[^>]*ld\+json[^>]*>(.*?)</script>', page):
        try:
            d = json.loads(block)
        except ValueError:
            continue
        if not isinstance(d, dict) or d.get("@type") != "JobPosting":
            continue
        job = make(source, url, d.get("title", ""), (d.get("hiringOrganization") or {}).get("name", ""), city_of(d),
                   d.get("description", ""), when(d.get("datePosted")))
        job["country"] = "japan"  # these boards list only Japan jobs
        # The top of the visible page has the board's own labels for visa and language, which the block leaves out.
        summary = re.sub(r"\s+", " ", clean(page))[:3000]
        # Japan Dev: "Apply from Anywhere", "Relocation to Japan (Overseas visa sponsorship supported)", "Apply from Japan Only"
        if re.search(r"no relocation to japan|residents only|apply from japan only", summary, re.I):
            job["visa"] = False
        elif re.search(r"relocation to japan|relocate to japan|apply from abroad", summary, re.I):
            job["visa"] = True
        label = re.search(r"\b(No|Basic|Conversational|Business|Fluent|Native) Japanese\b|"
                          r"Japanese: (Not Required|Basic|Conversational|Business|Fluent|Native)", summary)
        if label:
            job["japanese"] = (label[1] or label[2]).lower()
        pay = d.get("baseSalary") or {}
        value = pay.get("value") if isinstance(pay.get("value"), dict) else {}
        job["salary"] = yearly(value.get("minValue"), value.get("maxValue"), pay.get("currency"),
                               value.get("unitText"), "japan", cfg)
        exp = d.get("experienceRequirements")
        months = exp.get("monthsOfExperience") if isinstance(exp, dict) else None
        if months:
            job["experience"] = (int(float(months)) // 12, None)
        elif level := re.search(r"Minimum Experience (Senior|Mid-level|Junior) or above", summary):
            # Japan Dev explains these as about 5+, 2-3+ and 0+ years
            job["experience"] = parse_experience(job["text"]) or ({"Senior": 5, "Mid-level": 2, "Junior": 0}[level[1]], None)
        return job
    return None


def _pages(source, urls, cfg, store):
    todo = []
    for url in urls:
        if store.recently_fetched(url):
            continue
        # The link holds the job title ("senior-platform-engineer"): a role that would be filtered out is not opened
        if ROLE_BAD.search(url.rstrip("/").rsplit("/", 1)[-1].replace("-", " ").replace("_", " ")):
            store.mark_fetched(url)
            continue
        todo.append(url)
    failed = 0
    for n, url in enumerate(todo, 1):
        store.progress(f"{source}, {n} of {len(todo)}")
        try:
            job = posting_from_page(source, url, fetch(url, timeout=15), cfg)
            failed = 0
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            print(f"{source}: could not read {url} ({e})", flush=True)
            failed += 1
            if failed == 2:  # the site does not answer now: try again at the next search instead of waiting on every page
                print(f"{source}: not answering, the rest is left for the next search", flush=True)
                return
            continue
        if job:
            yield job
        store.mark_fetched(url)
        time.sleep(1.5)


def tokyodev(cfg, store):
    # The Python jobs, then all jobs, for software engineer and developer roles that use Python
    paths, problem = {}, None
    for listing in ("https://www.tokyodev.com/jobs/python", "https://www.tokyodev.com/jobs"):
        try:
            paths.update(dict.fromkeys(re.findall(r'href="(/companies/[\w-]+/jobs/[\w-]+)"', fetch(listing, timeout=20))))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            problem = e
    if not paths and problem:
        raise problem
    yield from _pages("TokyoDev", ["https://www.tokyodev.com" + p for p in paths], cfg, store)


def japandev(cfg, store):
    xml = fetch("https://japan-dev.com/cdn/sitemaps/sitemap.xml")
    cutoff = (datetime.now(timezone.utc) - timedelta(days=cfg["max_age_days"] + 1)).strftime("%Y-%m-%d")
    urls = []
    for block in re.findall(r"(?s)<url>.*?</url>", xml):
        loc = re.search(r"<loc>(https://japan-dev\.com/jobs/[\w-]+/[\w-]+)</loc>", block)
        mod = re.search(r"<lastmod>([\d-]{10})", block)
        if loc and mod and mod[1] >= cutoff:
            urls.append(loc[1])
    yield from _pages("Japan Dev", urls, cfg, store)


# (engine, country, query), used in turn. {city} is one of india_cities, {cities} is all of them.
SEARCHES = [
    ("google", "india", 'site:linkedin.com/posts hiring python (fastapi OR flask) ({cities}) "@" resume'),
    ("google_jobs", "india", "python fastapi developer {city}"),
    ("google", "japan", 'site:linkedin.com/posts hiring python (fastapi OR flask) (Japan OR Tokyo) "@"'),
    ("google", "japan", 'site:linkedin.com/posts hiring python engineer (Japan OR Tokyo) "visa sponsorship"'),
    ("google", "india", 'hiring "python developer" (fastapi OR flask) ({cities}) "send your resume" "@"'),
    ("google_jobs", "india", "full stack developer react python fastapi {city}"),
    ("google", "japan", 'site:linkedin.com/posts hiring "full stack" react python (Japan OR Tokyo) visa "@"'),
]


def next_search(cities, last):
    """The search that was not made for the longest time: (engine, country, query). last: {search: when}"""
    everything = []
    for engine, country, q in SEARCHES:
        for city in cities if "{city}" in q else [""]:
            everything.append((engine, country, q.replace("{city}", city).replace("{cities}", " OR ".join(cities))))
    return min(everything, key=lambda s: last.get(s, 0))


def settle_country(job, searched):
    """When a result names no place, use the country that was searched, but let a person check it."""
    if not job["country"] and not (INDIA.search(job["location"]) or JAPAN.search(job["location"])):
        job["country"] = searched
        job["flags"].append(f"country not stated, assumed {searched.title()}")
    return job


POST_ROLE = re.compile(r"\b((?:(?:senior|sr\.?|junior|jr\.?|lead|principal|staff|python|full[\s-]?stack|back[\s-]?end|software|web|api|fastapi|django|flask|react(?:\.js)?)[\s/&+-]+)+"
                       r"(?:developers?|engineers?|programmers?))\b", re.I)


def serp_jobs(engine, country, data):
    """Jobs in one search's results."""
    if engine == "google_jobs":
        for j in data.get("jobs_results", []):
            ext = j.get("detected_extensions") or {}
            links = j.get("apply_options") or []
            url = (links[0].get("link") if links else "") or j.get("share_link", "")
            body = j.get("description", "") + "\nSalary: " + str(ext.get("salary", ""))
            yield settle_country(make(
                "Google Jobs / " + str(j.get("via", "")).replace("via ", ""), url, j.get("title", ""),
                j.get("company_name", ""), j.get("location", ""), body, ago(ext.get("posted_at"))), country)
        return
    for r in data.get("organic_results", []):
        text = f"{r.get('title', '')}\n{r.get('snippet', '')}"
        # Post titles are just the author's name: the role is taken from the text, as it is written there
        named = POST_ROLE.search(r.get("snippet", ""))
        role = (" ".join(named[1].split()) if named else
                "Full Stack Developer" if re.search(r"full[\s-]?stack", text, re.I) else
                "Backend Developer" if re.search(r"back[\s-]?end", text, re.I) else "Python Developer")
        url = r.get("link", "")
        job = make("LinkedIn post" if "linkedin.com" in url else "Google", url, role, "", text, text,
                   linkedin_time(url) or ago(r.get("date")))
        job["partial"] = True
        settle_country(job, country)
        job["location"] = ""  # it held the whole preview, only to find the country
        yield job


def google(cfg, store):
    """One Google search through SerpApi: LinkedIn posts, Indeed, Naukri and others. Costs 1 from the monthly limit."""
    key = cfg.secret("SERPAPI_KEY")
    if not key:
        raise RuntimeError("not searched, no SERPAPI_KEY in .env")
    engine, country, q = next_search(cfg.india_cities, store.last_searched())
    params = {"engine": engine, "q": q, "gl": {"india": "in", "japan": "jp"}[country], "hl": "en", "api_key": key}
    params.update({"tbs": f"qdr:d{cfg['max_age_days']}", "num": 20} if engine == "google" else {"location": country.title()})
    n = store.start_search(engine, country, q)
    try:
        data = fetch_json("https://serpapi.com/search.json", params)
    except urllib.error.HTTPError as e:
        store.fail_search(n, f"SerpApi answered HTTP {e.code}")
        raise RuntimeError(f"SerpApi answered HTTP {e.code}. " + ("No searches left this month" if e.code == 429 else "Check the key")) from None
    yield from serp_jobs(engine, country, data)
    try:
        balance(cfg)
    except (OSError, ValueError, KeyError):
        pass


def balance(cfg):
    """How many searches SerpApi gives per month and how many are left. Asking for this is free."""
    a = fetch_json("https://serpapi.com/account.json", {"api_key": cfg.secret("SERPAPI_KEY")})
    found = {"left": a["total_searches_left"], "month": a["searches_per_month"], "renews": a["plan_renewal_date"]}
    write(cfg.data / "google.json", json.dumps(found).encode())
    return found


GOOGLE = "LinkedIn, Indeed, Naukri via Google"
MOST_SEARCHES = 8  # a day: one in each run of cron. 8 a day is 248 in a month, and the free SerpApi plan has 250
GOOGLE_GAP = 170  # minutes. Just under cron's 3 hours, so extra runs or pressing Search now never use up the limit
# name -> (function, minutes that must pass before it is read again)
SITES = {GOOGLE: (google, GOOGLE_GAP), "TokyoDev": (tokyodev, 0), "Japan Dev": (japandev, 0), "Himalayas": (himalayas, 0),
         "Hacker News": (hackernews, 0), "Remote OK": (remoteok, 0), "Remotive": (remotive, 350), "Jobicy": (jobicy, 350)}
