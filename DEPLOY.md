# Deploy Job Hunter with Open Server

## What changes per server

| What | Example |
|---|---|
| `<FOLDER>` | `C:\Users\dev\Desktop\PLAYGROUND\\job-hunter` |
| `<DOMAIN>` | IP `54.153.162.130` → `54-153-162-130.sslip.io` |

`<DOMAIN>` is a domain, or the server's IP with dashes and `.sslip.io`. Not the plain IP: login needs HTTPS.

## 1. Add app

- Type: **Python**
- App name: `job-hunter`
- Project folder: `<FOLDER>`
- Domain: `<DOMAIN>`
- App port: `8765`
- Start command: `/usr/bin/python3 -X utf8 main.py`
- Press **Next: Configuration**.

## 2. Configuration

- **Settings file (.env)**: tick it, press **Edit**, and add `PUBLIC_HOST=<DOMAIN>`
- **Upload project files**: press **Configure** and add `data` on a new line. `config.json` must be uploaded
- **Install app packages**: untick it, there are none
- **SSL certificate**: tick it. Ports 80 and 443 must be open in Lightsail
- Press **Next: Review**, then **Deploy**.

## 3. Cron

Paste this once into the server's terminal. Running it again replaces the old line, so there is never more than one.

```
(crontab -l 2>/dev/null | grep -vF 'apps/job-hunter '; echo '0 */3 * * * cd /home/ubuntu/apps/job-hunter && /usr/bin/python3 -X utf8 main.py search >> data/search.log 2>&1') | crontab -
```

It runs every 3 hours. When the server uses UTC, that is 2:30, 5:30, 8:30 and 11:30 India time, both am and pm.
See what happened: `tail -n 30 /home/ubuntu/apps/job-hunter/data/search.log`

## 4. Check it

- Open `https://<DOMAIN>` and log in with `DASHBOARD_PASSWORD`.
- **Settings**: set the rules you want, such as the Japan experience maximum, and press **Save**. The server keeps its
  own settings, apart from your PC's.
- Press **Run search now**.

