"""Decide whether a posting fits, and pull emails / salary / experience out of text."""
import html
import re
from datetime import datetime, timedelta, timezone

from .cities import INDIA as STATES

# Names that show that a place is in India. Not every city, because some names also exist elsewhere.
INDIA = re.compile(
    r"\b(?:india|delhi|nagpur|noida|maharashtra|karnataka|telangana|uttar pradesh|pune|pimpri|chinchwad|hinjewadi|hinjawadi|"
    r"mumbai|bombay|thane|bangalore|bengaluru|hyderabad|secunderabad|goa|panaji|panjim)\b|"
    r"\b(?:delhi(?![\s/,-]*ncr)|gurgaon|gurugram|faridabad|ghaziabad|chennai|coimbatore|madurai|kolkata|ahmedabad|surat|vadodara|"
    r"gandhinagar|kochi|cochin|trivandrum|thiruvananthapuram|indore|bhopal|jaipur|udaipur|nashik|nasik|aurangabad|lucknow|"
    r"kanpur|mysore|mysuru|mangalore|mangaluru|chandigarh|mohali|visakhapatnam|vizag|vijayawada|bhubaneswar|patna|ranchi|"
    r"raipur|dehradun|guwahati|tamil nadu|haryana|gujarat|kerala|west bengal|rajasthan|madhya pradesh|punjab|odisha|"
    r"andhra pradesh|bihar|jharkhand|chhattisgarh|uttarakhand|assam)\b", re.I)
# {city: its names as a pattern} and {city: its state}, all in small letters
CITY = {c.lower(): "|".join([c.lower()] + [o for o in others.split("|") if o]) for s in STATES.values() for c, others in s.items()}
STATE_OF = {c.lower(): state.lower() for state, cities in STATES.items() for c in cities}
# "Delhi NCR" can also mean Noida or Gurgaon, so that is not Delhi
ANY_PLACE = re.compile(r"\b(?:" + "|".join(sorted((set(CITY.values()) | set(STATE_OF.values())) - {"delhi"}, key=len, reverse=True))
                       + r"|delhi(?![\s/,-]*ncr))\b", re.I)
REMOTE = re.compile(r"\bremote\b|\banywhere\b|work from home|\bwfh\b", re.I)
TOKYO_AREA = re.compile(r"\b(?:tokyo|yokohama|kawasaki|kanagawa|chiba|saitama)\b|東京|横浜|川崎|神奈川|千葉|埼玉", re.I)
JAPAN = re.compile(r"\b(japan|tokyo|osaka|kyoto|fukuoka|yokohama|nagoya|sapporo)\b|日本|東京|大阪|[一-龥]{2,3}県", re.I)

EMAIL = re.compile(r"(?<![A-Za-z0-9_.+-])[A-Za-z0-9][A-Za-z0-9._%+-]{0,63}@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,12}(?![A-Za-z0-9_@])")
BAD_LOCAL = re.compile(r"^(no-?reply|do-?not-?reply|privacy|abuse|legal|dpo|gdpr|press|media|sales|support|billing|"
                       r"accommodations?|accessibility|security|webmaster|unsubscribe)\b", re.I)
BAD_DOMAIN = re.compile(r"(^|\.)(example\.(com|org|net)|sentry\.io|domain\.com|email\.com)$", re.I)
BAD_CONTEXT = re.compile(r"accommodation|disabilit|accessib|privacy|fraud|scam|phishing|personal data", re.I)
GOOD_LOCAL = re.compile(r"job|career|hr|hiring|recruit|talent|people|resume|cv|apply", re.I)


# Aniket's current and past employers and client. Never apply to them.
BLOCKED = re.compile(r"care[\s_-]*dose|marg[\s_-]*maker|global[\s_-]*financial[\s_-]*impact|\bgfi", re.I)


def is_blocked(job):
    """True when a posting names a blocked company anywhere, including in its address or link."""
    domain = (job["email"] or "").rpartition("@")[2]
    everything = " \n ".join(str(job[k] or "") for k in ("company", "title", "location", "email", "url", "text"))
    return bool(BLOCKED.search(everything)) or "gfi" in domain.lower()


def clean(text):
    """HTML to plain text."""
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text or "")
    text = re.sub(r"(?i)<(br|/p|p|/li|/h\d|/div)\b[^>]*>", "\n", text)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return re.sub(r"[ \t\xa0]+", " ", text).strip()


def country_of(location):
    """'india' or 'japan'. Both or neither gives None: the resume is never guessed."""
    india, japan = bool(INDIA.search(location or "")), bool(JAPAN.search(location or ""))
    return None if india == japan else ("india" if india else "japan")


def city_fit(job, cities):
    """For an India job: 'yes', 'no' or 'unclear'. The location decides; the description only when that names no city."""
    if not cities or job.get("remote") or REMOTE.search(f"{job['title']} {job['location']}"):
        return "yes"
    cities = [c.lower() for c in cities]
    names = "|".join(CITY.get(c, re.escape(c)) for c in cities)
    wanted = re.compile(rf"\b(?:{names})\b", re.I)
    if wanted.search(job["location"]):
        return "yes"
    # Only the state of a chosen city is not "elsewhere": the job can still be in that city
    ours = re.compile(rf"\b(?:{names}|{'|'.join(STATE_OF.get(c, c) for c in cities)})\b", re.I)
    if ANY_PLACE.search(ours.sub(" ", job["location"])):
        return "no"
    here, other = bool(wanted.search(job["text"])), bool(ANY_PLACE.search(ours.sub(" ", job["text"])))
    return "unclear" if here == other else "yes" if here else "no"


def find_email(text):
    """Best application address actually written in the posting, or ''."""
    text = re.sub(r"\s*[\[({]\s*at\s*[\])}]\s*", "@", text or "", flags=re.I)
    text = re.sub(r"\s*[\[({]\s*dot\s*[\])}]\s*", ".", text, flags=re.I)
    best, best_score = "", -1
    for line in text.split("\n"):
        for m in EMAIL.finditer(line):
            address = m.group().lower()
            local, _, domain = address.partition("@")
            if BAD_LOCAL.search(local) or BAD_DOMAIN.search(domain) or ".." in address:
                continue
            # Skip addresses meant for accommodation requests, fraud reports and so on.
            if BAD_CONTEXT.search(line[max(0, m.start() - 120):m.end() + 60]):
                continue
            score = 1 if GOOD_LOCAL.search(local) else 0
            if score > best_score:
                best, best_score = address, score
    return best


def _num(s):
    return float(s.replace(",", ""))


N = r"(\d+(?:,\d+)*(?:\.\d+)?)"
TO = r"\s*(?:-|–|—|~|〜|to)\s*"


def parse_salary(text, country):
    """(low, high) per year in local currency, or None when not stated."""
    t = text or ""
    # Google's style: "₹6L–₹12L a year", "¥350K–¥1.05M a month"
    sign = "₹" if country == "india" else "¥"
    m = re.search(rf"{sign}{N}([KLM]?)(?:{TO}{sign}?{N}([KLM]?))?\s*an?\s(year|month)", t)
    if m:
        size, times = {"": 1, "K": 1e3, "L": 1e5, "M": 1e6}, 12 if m[5] == "month" else 1
        low = _num(m[1]) * size[m[2]] * times
        high = _num(m[3]) * size[m[4]] * times if m[3] else low
        return round(low), round(high)
    if country == "india":
        rupee = r"(?:₹|rs\.?|inr)?\s*"
        unit = r"(?:lpa|lakhs?|lacs?|l\.p\.a\.?)\b"
        m = re.search(rf"{N}\s*(?:{unit})?{TO}{rupee}{N}\s*{unit}", t, re.I)
        if m:
            return _num(m[1]) * 1e5, _num(m[2]) * 1e5
        m = re.search(rf"{N}\s*\+?\s*(?:lpa|l\.p\.a)\b", t, re.I) or re.search(
            rf"(?:salary|ctc|package|compensation)[^\n]{{0,30}}?{N}\s*\+?\s*{unit}", t, re.I)
        if m:
            return (_num(m[1]) * 1e5,) * 2
        m = re.search(rf"(?:₹|\brs\.?|\binr)\s*{N}(?:{TO}{rupee}{N})?\s*(?:/|per|an|a)?\s*(month|year|annum)?", t, re.I)
        if m:
            low, high = _num(m[1]), _num(m[2] or m[1])
            if (m[3] or "").lower() == "month":
                low, high = low * 12, high * 12
            elif not m[3] and high < 300000:
                return None  # unclear whether monthly
            return low, high
        return None
    m = re.search(rf"[¥￥]\s*{N}\s*m?{TO}[¥￥]?\s*{N}\s*m\b", t, re.I) or \
        re.search(rf"{N}\s*(?:million|m)?{TO}{N}\s*(?:million|m)\s*(?:yen|jpy)", t, re.I)
    if m:
        return _num(m[1]) * 1e6, _num(m[2]) * 1e6
    m = re.search(rf"{N}\s*万?円?{TO}{N}\s*万", t)
    if m:
        low, high = _num(m[1]) * 1e4, _num(m[2]) * 1e4
        return (low, high) if high >= 2e6 else None  # smaller figures are monthly pay
    m = re.search(rf"(?:[¥￥]|jpy)\s*{N}{TO}(?:[¥￥]|jpy)?\s*{N}", t, re.I)
    if m and _num(m[2]) >= 2e6:
        return _num(m[1]), _num(m[2])
    m = re.search(rf"(?:[¥￥]\s*{N}\s*m\b|{N}\s*(?:million|m)\s*(?:yen|jpy))", t, re.I)
    if m:
        return (_num(m[1] or m[2]) * 1e6,) * 2
    return None


def parse_experience(text):
    """(min, max) years asked for; max None means open ended. None when not stated."""
    text = text or ""
    found = []
    pattern = r"(\d{1,2})\s*\+?\s*(?:(?:-|–|—|~|to)\s*(\d{1,2})\s*)?\+?\s*(?:years?|yrs?)"
    for m in re.finditer(pattern, text, re.I):
        before, after = text[max(0, m.start() - 45):m.start()], text[m.end():m.end() + 60]
        if not (re.search(r"exp", before, re.I) or
                re.search(r"exp|hands|professional|in (?:python|software|web|backend)", after, re.I)):
            continue
        if int(m[1]) <= 20:
            found.append((int(m[1]), int(m[2]) if m[2] else None))
    found += [(int(y), None) for y in re.findall(r"(\d{1,2})\s*年以上", text)]
    return max(found, key=lambda r: r[0]) if found else None


ROLE_OK = re.compile(r"python|back[\s-]?end|full[\s-]?stack|software|web|api|server|application|developer|engineer|sde|エンジニア", re.I)
ROLE_BAD = re.compile(r"\b(senior|sr|snr|lead|principal|staff|architect|manager|director|head|vp|intern|internship|data scientist|"
                      r"data engineer|data analyst|qa|test|tester|sdet|devops|sre|site reliability|android|ios|mobile|"
                      r"designer|sales|support|security|embedded|trainer|teacher)\b", re.I)
CLEAR_ROLE = re.compile(r"python|back[\s-]?end|full[\s-]?stack|server[\s-]?side|\bweb\b|(?:software|application)\s*(?:engineer|developer)|"
                        r"ソフトウェア|バックエンド|サーバーサイド|アプリケーション", re.I)
# In the text of a LinkedIn preview, or joined together in its link ("hiring-leadfullstackdeveloper"): a senior role
SENIOR = re.compile(r"\b(?:senior|sr\.?|snr|lead|principal|staff)\s*(?:python|full[\s-]?stack|back[\s-]?end|software|web|api|fastapi|django|developer|engineer)|"
                    r"(?:senior|lead|principal)(?:python|fullstack|backend|software|developer|engineer)", re.I)
# The post is from someone who looks for work, not from someone who hires
JOB_SEEKER = re.compile(r"\bI (?:have|am|already|would love|hold)\b|\bI['’]m (?:a|an|looking|open|seeking|currently|exploring)\b|#?open\s?to\s?work|"
                        r"my (?:cv|resume)\b|if your team is hiring|(?:exploring|seeking|looking for) (?:new )?(?:opportunities|roles?|a role)", re.I)
FRONT_ONLY = re.compile(r"front[\s-]?end", re.I)


NO_SALARY, NO_EXPERIENCE = "salary not stated", "experience not stated"


def role_kind(title, text):
    """Which email format fits: 'fullstack' or 'backend'. The title decides, then the description."""
    full = r"full[\s-]?stack|フルスタック"
    if re.search(full, title, re.I):
        return "fullstack"
    if re.search(r"back[\s-]?end|python", title, re.I):
        return "backend"
    return "fullstack" if re.search(full, text, re.I) and re.search(r"\breact", text, re.I) else "backend"


NO_VISA = re.compile(
    r"residents only|apply from japan only|must (?:currently |already )?(?:live|reside|be (?:based|located|living)) in japan|"
    r"\bno (?:overseas |work |working )?(?:visa|sponsorship|relocation)|"
    r"(?:\bnot|n't|\bunable to|\bcannot)\s+(?:\w+\s+){0,4}(?:visas?|sponsor\w*)\b|"
    r"visa[^.\n]{0,30}(?:not (?:available|provided|offered|supported|possible)|unavailable)|"
    r"valid (?:work(?:ing)? )?(?:visa|right to work|work permit)", re.I)
VISA = re.compile(
    r"visas?[^.\n]{0,25}(?:sponsor|support|assistance|provided|available|offered)|sponsor\w*[^.\n]{0,25}visa|"
    r"relocat\w+ to japan|apply from (?:abroad|overseas)|ビザ(?:サポート|支援|取得)", re.I)


def offers_visa(text):
    """True or False when the posting says so, None when it does not."""
    return False if NO_VISA.search(text) else True if VISA.search(text) else None


LEVEL = r"(?:fluent|native|business|conversational|advanced|intermediate)"
STRONG_JAPANESE = re.compile(
    rf"{LEVEL}(?:[- ]level)?\s+(?:\w+ in\s+)?japanese|japanese[: (-]{{1,3}}{LEVEL}|(?:fluen\w+|proficien\w+) (?:in|with) japanese|"
    r"japanese[^.\n]{0,30}(?:required|mandatory|must|essential|fluen|proficien)|(?:must|need to|able to) [^.\n]{0,20}japanese|"
    r"日本語[^。\n]{0,15}(?:必須|ネイティブ|ビジネス|流暢)", re.I)
EASY_JAPANESE = re.compile(
    r"\bno japanese|japanese[^.\n]{0,40}(?:a plus|preferred|not (?:required|necessary|mandatory|needed)|optional|nice to have|bonus|advantage)|"
    r"(?:a plus|nice to have|preferred|bonus)[^.\n]{0,30}japanese|(?:basic|beginner|elementary)[\w -]{0,15}japanese|"
    r"japanese[: (-]{1,3}(?:basic|beginner|elementary)|\bN[45]\b", re.I)


# The posting says itself that no Japanese is needed. Basic Japanese is still needed Japanese.
NO_JAPANESE = re.compile(
    r"\bno japanese|\bwithout japanese|japanese[^.\n]{0,40}(?:a plus|preferred|not (?:required|necessary|mandatory|needed)|optional|nice to have|bonus|advantage)|"
    r"(?:a plus|nice to have|preferred|bonus)[^.\n]{0,30}japanese", re.I)


def needs_japanese(text):
    """True when more than basic Japanese is mandatory."""
    if len(re.findall(r"[ぁ-んァ-ヶ]", text)) > 40:
        return True  # written in Japanese, so the applicant has to read and write it
    for sentence in re.split(r"[.。\n]", text):
        if EASY_JAPANESE.search(sentence):
            continue
        if STRONG_JAPANESE.search(sentence) or (re.search(r"\bN[123]\b", sentence) and re.search(r"japanese|jlpt|日本語", sentence, re.I)):
            return True
    return False


def japan_problem(job):
    """Why a Japan job is not kept, or None. The posting must say itself that it offers a visa and that Japanese is not required,
    or that basic Japanese is enough.
    visa and japanese are the job board's own labels, when it has them."""
    text = f"{job['title']}\n{job['text']}"
    visa = offers_visa(text) if job.get("visa") is None else job["visa"]
    if not visa:
        return "does not say that a visa is offered" if visa is None else "no visa sponsorship"
    level = job.get("japanese")
    if level not in ("no", "not required", "basic") if level else needs_japanese(text):
        return "Japanese is required"
    return None if level or NO_JAPANESE.search(text) else "does not say that Japanese is not required"


def send_priority(country, notes, cfg):
    """Order for automatic emails: 0 is sent first, None is never sent without a person."""
    if not notes:
        return 0  # everything is stated and fits
    if notes == [NO_SALARY] and cfg["auto_send_when_salary_missing"]:
        return None if country == "japan" and cfg["japan_salary_must_be_stated"] else 1
    if notes == [NO_EXPERIENCE] and cfg["auto_send_when_experience_missing"]:
        return 2  # the salary is stated and in range
    return None


def outside_limits(job, cfg):
    """Why the experience, pay or city is not what config.json asks for, or None. What is not stated is not a reason."""
    want, exp, salary = cfg["experience_years"][job["country"]], job["experience"], job["salary"]
    most = cfg["max_salary"][job["country"]]  # None: no maximum
    if exp and (exp[0] > want["max"] or (exp[1] is None and exp[0] >= want["max"]) or (exp[1] is not None and exp[1] < want["min"])):  # "4+" goes over 4
        return f"asks for {exp[0]}{'-' + str(exp[1]) if exp[1] is not None else '+'} years"
    if salary and salary[1] < cfg["min_salary"][job["country"]]:
        return "salary below your minimum"
    if salary and most is not None and salary[0] > most:  # a range that starts lower still fits
        return "salary above your maximum"
    if job["country"] == "india" and city_fit(job, cfg.india_cities) == "no":
        return "not in your cities"
    return None


def preview_problem(job):
    """For a job of which only Google's preview was read: why it does not fit, from those few lines and its link, or None."""
    if not job.get("partial"):
        return None
    text = f"{job['title']}\n{job['text']}"
    if JOB_SEEKER.search(text):
        return "a post from someone looking for work"
    if SENIOR.search(f"{text} {job['url']}"):
        return "a senior or lead role"
    return None


def evaluate(job, cfg, now=None):
    """Return (status, notes). status is ready, review, no_email or rejected, which the tracker calls Filtered out."""
    now = now or datetime.now(timezone.utc)
    title, text = job["title"], f"{job['title']}\n{job['text']}"

    def reject(why):
        return "rejected", [why]
    if is_blocked(job):
        return reject("your current or past employer")
    if job["country"] not in ("india", "japan"):
        return reject("not clearly an India or Japan job")
    flags = list(job.get("flags", []))
    if job["posted"] is None:
        return reject("posting date not given")
    elif now - job["posted"] > timedelta(days=cfg["max_age_days"]):
        return reject(f"posted {job['posted']:%d %b %Y}, too old")
    problem = preview_problem(job)
    if problem:
        return reject(problem)
    full = bool(re.search(r"full[\s-]?stack|フルスタック", title, re.I))
    if re.search(r"\b(?:senior|sr|snr|lead|principal|staff)\b", title, re.I):
        return reject("a senior or lead role")
    if ROLE_BAD.search(title) or not ROLE_OK.search(title) or (FRONT_ONLY.search(title) and not full):
        return reject("role is not Python backend or full stack")
    # ASCII word edges, so that "Pythonエンジニア" counts as Python
    for skill, wanted in ((r"(?<![a-z])python(?![a-z])", "Python"),
                          (r"(?<![a-z])(?:fast[\s-]?api|flask)(?![a-z])", "FastAPI or Flask"),
                          (r"(?<![a-z])react(?:\.?js)?(?![a-z])(?!\s*native)", "React")):
        if (wanted != "React" or full) and not re.search(skill, text, re.I):
            if wanted == "FastAPI or Flask" and job["country"] == "japan":
                # Japan postings rarely name the framework, so a clear backend or full stack title is enough.
                if CLEAR_ROLE.search(title):
                    continue
                return reject("no FastAPI or Flask, and the title is not clearly Python backend or full stack")
            if not job.get("partial"):
                return reject(f"no {wanted}")
            flags.append(f"{wanted} not visible in the preview")  # only a few lines of the post are known

    job["experience"] = job.get("experience") or parse_experience(text)
    job["salary"] = job.get("salary") or parse_salary(text, job["country"])
    problem = outside_limits(job, cfg)
    if problem:
        return reject(problem)
    if job["experience"] is None:
        flags.append(NO_EXPERIENCE)
    if job["salary"] is None:
        flags.append(NO_SALARY)
    if job["country"] == "india" and city_fit(job, cfg.india_cities) == "unclear":
        flags.append("city not clear")

    if job["country"] == "japan" and (problem := japan_problem(job)):
        return reject(problem)
    if not job["email"]:
        return "no_email", flags
    return ("review" if flags else "ready"), flags
