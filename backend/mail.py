"""Write and send one application. Used by search.py and by the Send button in the tracker."""
import re
import smtplib
import ssl
from email.message import EmailMessage

from .rules import is_blocked, role_kind
from .settings import RESUME_NAME, write

TEMPLATES = {"india_backend": "India, Python backend", "india_fullstack": "India, full stack",
             "japan_backend": "Japan, Python backend", "japan_fullstack": "Japan, full stack"}
FIELDS = ("job_title", "company", "source")


class CannotSend(Exception):
    """The message says why. stop=True means that other emails would fail too."""
    def __init__(self, message, stop=False):
        super().__init__(message)
        self.stop = stop


def check_fields(text):
    unknown = set(re.findall(r"\{(\w+)\}", text)) - set(FIELDS)
    if unknown:
        raise CannotSend(f"The email uses unknown field(s): {', '.join(sorted(unknown))}", True)


def load_template(cfg, name):
    """(subject, text)"""
    path = cfg.template(name)
    first, _, body = (path.read_text(encoding="utf-8-sig") if path.is_file() else "").strip().partition("\n")
    if not first.lower().startswith("subject:") or not first[8:].strip() or not body.strip():
        raise CannotSend(f"The email format {name}.txt is missing or not complete", True)
    return first[8:].strip(), body.strip()


def save_template(cfg, name, subject, body):
    subject, body = " ".join(subject.split()), body.replace("\r\n", "\n").strip()
    if not subject or not body:
        raise CannotSend("The subject and the email text cannot be empty")
    if len(subject) > 200 or len(body) > 10000:
        raise CannotSend("That is too long: at most 200 characters for the subject and 10,000 for the email")
    check_fields(subject + body)
    write(cfg.own_template(name), f"Subject: {subject}\n\n{body}\n".encode())


def render(cfg, job):
    """(subject, text) for this job's country and role."""
    subject, body = load_template(cfg, f"{job['country']}_{role_kind(job['title'], job['text'])}")
    check_fields(subject + body)
    values = {"job_title": job["title"], "company": job["company"] or "your company", "source": job["source"]}

    def fill(text):
        return re.sub(r"\{(\w+)\}", lambda m: values[m[1]], text)
    return " ".join(fill(subject).split()), fill(body) + "\n"


def problems(cfg):
    """What is still missing, for the tracker."""
    out = []
    for name in TEMPLATES:
        try:
            check_fields("".join(load_template(cfg, name)))
        except CannotSend as e:
            out.append(str(e))
    for country in ("india", "japan"):
        try:
            cfg.resume(country)
        except FileNotFoundError as e:
            out.append(str(e))
    if not (cfg.secret("GMAIL_ADDRESS") and cfg.secret("GMAIL_APP_PASSWORD")):
        out.append("Gmail address and app password are not in .env yet")
    if not cfg.secret("SERPAPI_KEY"):
        out.append("No SERPAPI_KEY in .env, so Google is not searched")
    return out


def apply(cfg, store, jid, auto=False):
    """Send the application for one job and record it. Returns the address."""
    job = store.one("SELECT * FROM jobs WHERE id=?", jid)
    if not job:
        raise CannotSend("This job was not found")
    if is_blocked(job):
        raise CannotSend("This is your current or past employer, so it is blocked")
    if not job["email"]:
        raise CannotSend("This posting has no email address")
    user, password = cfg.secret("GMAIL_ADDRESS"), cfg.secret("GMAIL_APP_PASSWORD").replace(" ", "")
    if not user or not password:
        raise CannotSend("Add your Gmail address and app password to .env first", True)
    limits = cfg["max_emails_per_day"], cfg["days_before_emailing_same_address_again"]
    reason = store.why_not(job, *limits)
    if reason:
        raise CannotSend(*reason)

    subject, body = render(cfg, job)
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = user, job["email"], subject
    message.set_content(body)
    try:
        resume = cfg.resume(job["country"]).read_bytes()
    except OSError as e:
        raise CannotSend(str(e), True)
    message.add_attachment(resume, maintype="application", subtype="pdf", filename=RESUME_NAME)

    try:
        gmail = smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60, context=ssl.create_default_context())
    except (OSError, smtplib.SMTPException) as e:
        raise CannotSend(f"Could not reach Gmail: {e}", True)
    try:
        try:
            gmail.login(user, password)
        except (OSError, smtplib.SMTPException):
            raise CannotSend("Gmail refused the login. Check the address and app password in .env", True)
        n, reason = store.start_application(job, f"{RESUME_NAME} ({job['country'].title()} version)", subject, body, *limits, auto)
        if reason:
            raise CannotSend(*reason)
        try:
            gmail.send_message(message)
        except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError) as e:
            store.finish_application(n, jid, "failed", str(e))
            raise CannotSend(f"Gmail rejected the email: {e}", not isinstance(e, smtplib.SMTPRecipientsRefused))
        except Exception as e:
            store.finish_application(n, jid, "uncertain", str(e))
            raise CannotSend("Connection dropped while sending. Check your Gmail Sent folder", True)
        store.finish_application(n, jid, "sent")
    finally:
        gmail.close()
    return job["email"]
