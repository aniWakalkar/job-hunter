"""Which states and cities a job is in, and the filters of the Jobs page."""
import re

from .cities import INDIA, JAPAN
from .rules import REMOTE
from .sites import REMOTE_BOARDS

NONE = "none"  # the filter value for "Not stated"
CHOICES = {country: {state: list(cities) for state, cities in states.items()} for country, states in (("india", INDIA), ("japan", JAPAN))}


def _finder(states):
    names = {}
    for state, cities in states.items():
        names[state.lower()] = (state, NONE)
        for city, others in cities.items():
            for name in [city.lower()] + [o for o in others.split("|") if o]:
                names[name] = (state, city)
    latin = "|".join(sorted((n for n in names if n.isascii()), key=len, reverse=True))
    other = "|".join(n for n in names if not n.isascii())
    return re.compile(rf"\b(?:{latin})\b" + (f"|{other}" if other else ""), re.I), names


FINDERS = {"india": _finder(INDIA), "japan": _finder(JAPAN)}


def places(job):
    """[(state, city)]. The description is only used when the location names no city."""
    if job["country"] not in FINDERS:
        return [(NONE, NONE)]
    pattern, names = FINDERS[job["country"]]

    def find(text):
        return {names[m.lower()] for m in pattern.findall(text or "")}
    found = find(job["location"])
    remote = job["source"] in REMOTE_BOARDS or bool(REMOTE.search(f"{job['title']} {job['location']}"))
    if not remote and all(city == NONE for _, city in found):
        states = {state for state, _ in found}
        found |= {p for p in find(job["text"]) if not states or p[0] in states}
    with_city = {state for state, city in found if city != NONE}
    found = {p for p in found if p[1] != NONE or p[0] not in with_city}
    # "Kitakyushu, Fukuoka": here Fukuoka is the state, although a city has that name too
    found = {(s, c) for s, c in found if s != c or not any(s == s2 and c != c2 for s2, c2 in found)}
    if remote:
        found.add(("Remote", "Remote"))
    return sorted(found) or [(NONE, NONE)]


SIZES = {"india": 1e5, "japan": 1e6}  # the salary filter counts in LPA and in million yen


def _number(text):
    return float(text) if re.fullmatch(r"\d{1,4}(\.\d{1,2})?", text) else None


def _within(low, high, least, most):
    """True when low to high touches least to most. high, least and most may be None: no limit."""
    return (least is None or high is None or high >= least) and (most is None or low <= most)


class Filters:
    """What was chosen on the Jobs page: country, state, city, salary (all or none), salary_min, salary_max and exp.
    Amounts are in LPA for India and in million yen for Japan."""
    def __init__(self, q):
        self.country, self.state, self.city = (q.get(k, "") for k in ("country", "state", "city"))
        self.exp, self.no_salary = q.get("exp", ""), q.get("salary") == NONE
        self.salary = _number(q.get("salary_min", "")), _number(q.get("salary_max", ""))

    def in_place(self, job):
        return self.country in ("", job["country"]) and any(self.state in ("", state) and self.city in ("", city) for state, city in job["places"])

    def fits(self, job):
        """job needs country, places, salary_low, salary_high and experience. A job that does not give the salary or the
        experience is not left out by an amount or a number of years: only by "No salary given" or "No experience given"."""
        if not self.in_place(job):
            return False
        if self.no_salary:
            if job["salary_high"]:
                return False
        elif self.salary != (None, None):
            if job["salary_high"]:
                size = SIZES.get(job["country"])
                if not size or not _within(job["salary_low"], job["salary_high"], *(n if n is None else n * size for n in self.salary)):
                    return False
        years = re.match(r"(\d+)(?:-(\d+))?", job["experience"] or "")  # "2-4 years" or "3+ years"
        if self.exp == NONE:
            return not years
        if re.fullmatch(r"[1-9]", self.exp):
            return _within(int(years[1]), int(years[2]) if years[2] else None, int(self.exp), int(self.exp)) if years else True
        return True
