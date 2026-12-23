"""Settings, passwords and file locations.

config.json          the rules, changed on your PC
data/settings.json   what was changed in the tracker; wins over config.json and survives a deploy
.env                 passwords and keys
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # the folder of main.py
RESUME_NAME = "Aniket_Wakalkar_CV.pdf"  # every resume is sent under this name
COUNTRIES = {"india": "India", "japan": "Japan"}


def write(path, content):
    """Replace a file in one step, so that nobody ever reads half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_bytes(content)
    temp.replace(path)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}


class Settings:
    def __init__(self, root=ROOT):
        self.root, self.data = Path(root), Path(root) / "data"
        self.data.mkdir(exist_ok=True)
        start, saved = read_json(self.root / "config.json"), read_json(self.data / "settings.json")
        if "min" in saved.get("experience_years", {}):
            # Saved when both countries had the same rules: that stays for India, and Japan gets its own from config.json
            saved["experience_years"] = {"india": saved["experience_years"], "japan": start["experience_years"]["japan"]}
            for key in ("min_salary", "max_salary"):
                if key in saved:
                    saved[key]["japan"] = start[key]["japan"]
        self.values = {**start, **saved}
        self.secrets = {}
        env = self.root / ".env"
        for line in env.read_text(encoding="utf-8-sig").splitlines() if env.is_file() else []:
            key, sep, value = line.partition("=")
            if sep and not key.strip().startswith("#"):
                self.secrets[key.strip()] = value.strip().strip("\"'")

    def __getitem__(self, key):
        return self.values[key]

    def secret(self, key):
        return self.secrets.get(key, "")

    @property
    def india_cities(self):
        return self["india_cities"]

    @property
    def paused_sites(self):
        """Names of sites that were turned off in the tracker."""
        return self.values.get("paused_sites", [])

    def save(self, **changes):
        path = self.data / "settings.json"
        write(path, json.dumps({**read_json(path), **changes}, indent=2).encode())

    # A resume or email saved in the tracker is kept in data/ and wins over the one in the project folder.
    def own_resume(self, country):
        return self.data / "resumes" / country / RESUME_NAME

    def resume(self, country):
        """The resume for exactly this country, never the other one."""
        for path in (self.own_resume(country), self.root / "resume" / COUNTRIES[country] / RESUME_NAME):
            if path.is_file():
                return path
        raise FileNotFoundError(f"The {COUNTRIES[country]} resume is missing")

    def save_resume(self, country, content):
        if country not in COUNTRIES:
            raise ValueError("Unknown country")
        if not content.startswith(b"%PDF-") or b"%%EOF" not in content[-2048:]:
            raise ValueError("That file is not a complete PDF. Your resume was not changed")
        write(self.own_resume(country), content)

    def own_template(self, name):
        return self.data / "templates" / f"{name}.txt"

    def template(self, name):
        own = self.own_template(name)
        return own if own.is_file() else self.root / "templates" / f"{name}.txt"
