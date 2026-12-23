# Job Hunter

live url : https://16-178-115-157.sslip.io/

Finds Python backend, full stack and software engineer jobs in India and Japan, shows them in a tracker for phone and computer, and can apply by
email. Needs only Python 3.12 or newer, no packages.

Everything starts from `main.py`:

| Command | What it does | Who starts it on the server |
|---|---|---|
| `python3 -X utf8 main.py` | The tracker: the pages you open | The background service, always running |
| `python3 -X utf8 main.py search` | Searches once, saves the jobs, emails the matching ones if automatic applying is on, then stops | Cron, 8 times a day |

## On your PC

```
python -X utf8 main.py
```

Open http://127.0.0.1:8765 and log in with the `DASHBOARD_PASSWORD` from `.env`. Stop with Ctrl+C.

- After a change in `backend/`, `.env` or `config.json`: stop and start again. If a page shows "undefined", this was forgotten.
- After a change in `web/`: only refresh the browser.
- There is no cron on the PC, so searches only start with the button "Run search now".
- "Send application" sends a real email, also while testing.

Tests, without real searches or emails: `python -X utf8 -m unittest backend.tests`

## .env

| Name | Value |
|---|---|
| `GMAIL_ADDRESS` | The address that sends the applications |
| `GMAIL_APP_PASSWORD` | A 16-letter Google app password from https://myaccount.google.com/apppasswords, not the normal password |
| `SERPAPI_KEY` | From https://serpapi.com/manage-api-key |
| `DASHBOARD_PASSWORD` | Opens the tracker, at least 12 characters |
| `PUBLIC_HOST` | Only on the server: the domain, without `https://` |

Never share this file.

## On the server, with Open Server

See [DEPLOY.md](DEPLOY.md) for the steps.

## Searches

Each run reads the free sites and makes at most one Google search through SerpApi.

- **Free sites**: TokyoDev, Japan Dev, Himalayas, Hacker News, Remote OK, Remotive, Jobicy. No limit, and each can be turned off in Sources.
- **Google**: LinkedIn posts, Indeed, Naukri and others. One search costs 1, however many jobs it finds. The free plan has 250 a month.
- **Daily limit**: 0 to 8 in Settings. Fewer than 8 are spread over the day, and 0 turns Google off. 8 a day is at most 248 a month.
- Google is searched at most once in 170 minutes, also with "Run search now". The button then reads only the free sites.
- There are two Google searches for each city, plus five others. The one that was not made for the longest time goes first.
- The PC and the server share the 250 searches, so set the limit to 0 on the one that is not in use.

The filters on the Jobs page do not change what is searched. The rules do.

## Rules

`config.json` has the rules to start with. What is saved in Settings goes to `data/settings.json` and wins, also after a deploy.

| Rule | India | Japan |
|---|---|---|
| Salary | 5 to 12 LPA | 6 million yen or more |
| Experience | 2 to 4 years | Up to 4 years |
| Place | The chosen cities, or remote | Anywhere |
| Posted | In the last 5 days | In the last 5 days |

- A range fits when part of it is inside: 10 to 15 LPA fits 5 to 12. "4+ years" does not fit a maximum of 4.
- A posting that does not give its salary or experience is not filtered out for that.

Always checked, and not in Settings:

- A developer or engineer job that asks for Python. India also needs FastAPI or Flask; in Japan a backend, full stack or software engineer title is enough. A full stack title also needs React.
- Japan: the posting must say that a visa is offered, and that Japanese is not required or only basic Japanese is needed.
- A posting date must be given. Senior and lead roles are left out.
- LinkedIn posts and other Google results: only Google's preview of two or three lines is read. Posts from people who look
  for work are left out, and so are senior or lead roles named in the preview or in the link. Their cards say "Preview only":
  the experience may be further down in the post. They are emailed by themselves like other jobs when they fit.
- Own employers and clients are never emailed (`BLOCKED` in `backend/rules.py`).

After saving, all saved jobs are checked again: some move to Filtered out, others come back.

## Groups on the Jobs page

| Group | Jobs that |
|---|---|
| Ready | fit every rule and have an email address |
| Check first | have an email address, but something is unclear or not given |
| Applied | were emailed, or whose posting was opened |
| With email | have an email address: Ready, Check first, and those already applied to |
| No email | give no email address, applied to or not. Apply on their website |
| Filtered out | broke a rule. The reason is on the card. Deleted after 30 days |

All has every group except Filtered out, and a job can be in two groups. "Total found" does not use the filters, the groups do.

The filters start with a salary of 5 or more (LPA in India, million yen in Japan) and 3 years. Jobs that give no salary or
experience are always shown: only "No salary given" and "No experience given" pick them out. Filtered out ignores these two filters.

Opening a posting marks the job as applied. "Not applied" takes that back. Skip moves a job to Filtered out for good.

## Automatic applying

Off until it is turned on. Then, after each search, these are emailed with the resume and email format for their country and role:

1. Ready jobs.
2. Jobs where only the salary is not given, if that is on in Settings. Japan jobs only if they may leave it out.
3. Jobs where only the experience is not given and the salary fits, if that is on.

In each group the newest go first, and Japan jobs outside the Tokyo area last. Emails go out 90 seconds apart, up to the daily
email limit, and the same address gets another one only after 30 days.

## Other pages

- **Applied history**: a calendar with the jobs that were applied to, and whether the app or you did it.
- **Sources**: for each site how many postings were read last time, and how many saved jobs from there fit the rules. The second
  numbers add up to "Total found". Also how many Google searches are left this month.
- **Settings**: automatic applying, rules, limits, resumes and email formats.
- **Log out**, at the bottom of the sidebar, is for this browser only. A new `DASHBOARD_PASSWORD` logs out every device.

## Data

Everything is in the folder `data/`. Do not delete it, and never upload it from the PC to the server.

| File | Contents |
|---|---|
| `jobs.db` | The database (SQLite, part of Python): jobs, applications, opened postings, searches |
| `settings.json` | Rules, limits and switches that were changed in Settings |
| `google.json` | The last known SerpApi balance |
| `resumes/`, `templates/` | Resumes and email formats that were changed in Settings |
| `search.log` | What each search did |

The PC and the server each have their own. There is no automatic backup: copy the folder to keep one.

## Files

| File | Contents |
|---|---|
| `config.json` | The rules to start with |
| `DEPLOY.md` | How to put the app on a server with Open Server |
| `backend/rules.py` | Decides whether a job fits |
| `backend/sites.py` | Reads the job sites and Google |
| `backend/search.py` | One search: read, sort, email |
| `backend/tracker.py` | Gives the pages their data under `/api/`, and does what the buttons ask |
| `backend/mail.py` | Writes and sends an application |
| `backend/store.py` | The database |
| `backend/settings.py`, `cities.py`, `places.py` | Settings, the cities, and the filters |
| `web/index.html`, `login.html` | The pages: texts, buttons, filters |
| `web/style.css` | The look. The colours are at the top |
| `web/js/jobs.js`, `history.js`, `sources.js`, `settings.js`, `login.js` | What each page does |
| `web/js/common.js`, `status.js`, `main.js` | Shared by all pages: job cards, loaders, the sidebar, the menu |
| `web/inter.woff2` | The font, Inter (SIL Open Font License) |
| `web/icon.svg` | The icon in the browser tab |
| `resume/`, `templates/` | The resumes and email formats to start with |
