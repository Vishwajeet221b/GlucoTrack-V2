# Deploying GlucoTrack to Render

GlucoTrack is a normal server-rendered Flask app (Jinja templates, SQLAlchemy,
Flask-Login sessions), so it deploys the same way any Flask app does on
Render: a long-running gunicorn process, not a static site or function.
This has been tested end-to-end (gunicorn boot, production config, disk-backed
SQLite, security headers) before being handed off.

Two supported setups, pick one:

* **A - SQLite + persistent disk** (simplest, no code changes). Needs a paid
  "Starter" instance ($7/mo) because Render disks are not available on the
  free instance type.
* **B - Managed Postgres** (more standard for production, survives instance
  replacement/region moves). Can run on Render's free web service tier; the
  free Postgres database itself expires after 30 days and then needs a paid
  plan (from $6/mo) to keep the data.

Either way the app code does not change - `SQLALCHEMY_DATABASE_URI` is read
from the `GLUCOTRACK_DATABASE_URI` environment variable in `app/config.py`.

---

## 0. Push the code to GitHub

Render deploys from a git repo (GitHub or GitLab).

```bash
cd glucotrack
git init
git add .
git commit -m "Initial commit"
```

Create an empty repo on GitHub (no README/license, so there's no conflict),
then:

```bash
git remote add origin https://github.com/<you>/glucotrack.git
git branch -M main
git push -u origin main
```

---

## Option A - SQLite on a persistent disk (Starter plan)

1. **Sign up / log in** at https://dashboard.render.com (GitHub login is the
   quickest path, since you'll be connecting a GitHub repo anyway).

2. **New -> Web Service**, then **Build and deploy from a Git repository** and
   select your `glucotrack` repo. If Render doesn't already see it, click
   "Configure account" to grant it access to that repo.

3. Fill in the service form:
   - **Name**: `glucotrack` (or anything - this becomes part of the URL,
     `glucotrack.onrender.com`)
   - **Region**: whichever is closest to you
   - **Branch**: `main`
   - **Runtime**: `Python 3`
   - **Build Command**: `pip install -r requirements.txt && python manage.py bootstrap`
   - **Start Command**: `gunicorn --workers 2 --threads 4 --timeout 30 --bind 0.0.0.0:$PORT wsgi:app`
   - **Instance Type**: `Starter` ($7/mo) - required, because disks aren't
     offered on the Free tier.

4. **Add a disk** (this is what makes the SQLite file survive restarts and
   deploys): in the same form, under "Advanced" -> "Add Disk":
   - **Name**: `glucotrack-data`
   - **Mount Path**: `/var/data`
   - **Size**: `1 GB` (plenty for SQLite + a food library this size)

5. **Environment variables** (same "Advanced" section, "Add Environment
   Variable"):

   | Key | Value |
   |---|---|
   | `GLUCOTRACK_CONFIG` | `production` |
   | `GLUCOTRACK_DATABASE_URI` | `sqlite:////var/data/glucotrack.sqlite3` |
   | `GLUCOTRACK_COOKIE_SECURE` | `true` |
   | `GLUCOTRACK_SECRET_KEY` | click "Generate" for a random value |

   (Four slashes after `sqlite:` is not a typo - it's `sqlite://` + the
   absolute path `/var/data/glucotrack.sqlite3`.)

6. **Create Web Service.** Render clones the repo, runs the build command
   (which also runs `manage.py bootstrap` - creates the schema and loads the
   265-food library onto the disk the first time, and is a no-op on later
   deploys since seeding is idempotent), then starts gunicorn.

7. Watch the **Logs** tab. You should see `schema created`, then
   `food library: 265 inserted, 0 updated, 0 skipped`, then gunicorn's
   "Listening at" line. Once it says the service is live, open the URL Render
   gives you (`https://glucotrack.onrender.com`) - you should land on the
   GlucoTrack landing page.

8. Register a real account through the UI, or create a demo one via the
   **Shell** tab (Render gives you a shell into the running instance):
   `python manage.py demo`.

That's it - every future `git push` to `main` triggers a new deploy
automatically, and your data on `/var/data` survives deploys, restarts, and
the free-tier idle spin-down (this doesn't apply to Starter, which doesn't
spin down).

### Alternative: one click with the included `render.yaml`

Instead of steps 2-6, you can use the Blueprint file already in the repo:
Render dashboard -> **New -> Blueprint** -> select the repo -> Render reads
`render.yaml` and creates the service, disk, and env vars for you (it still
asks you to confirm before creating anything). Edit `render.yaml` first if
you want a different region or disk size.

---

## Option B - Managed Postgres instead of SQLite

Use this if you'd rather not pay for a disk, or want the app to be able to
move between instances/regions freely.

1. **New -> PostgreSQL** in the Render dashboard. Name it `glucotrack-db`,
   pick a region, and choose the Free plan (fine for evaluation - expires in
   30 days) or a paid plan (from $6/mo) if this needs to stay up.

2. Once it's created, open it and copy the **Internal Database URL** (starts
   with `postgresql://...`) - use the internal one, not the external one, so
   traffic between your web service and the database stays inside Render's
   network.

3. Create the web service the same way as steps 2-3 in Option A, except:
   - **Instance Type** can be `Free`
   - Skip the disk entirely
   - Environment variables:

     | Key | Value |
     |---|---|
     | `GLUCOTRACK_CONFIG` | `production` |
     | `GLUCOTRACK_DATABASE_URI` | *(paste the Internal Database URL)* |
     | `GLUCOTRACK_COOKIE_SECURE` | `true` |
     | `GLUCOTRACK_SECRET_KEY` | click "Generate" |

   `psycopg2-binary` is already in `requirements.txt`, so SQLAlchemy will
   pick it up automatically for a `postgresql://` URI - no other code change
   needed. (The SQLite-only code, e.g. the `PRAGMA foreign_keys=ON` hook in
   `app/__init__.py`, already checks the driver and simply does nothing on
   Postgres.)

4. Deploy. The same build command (`python manage.py bootstrap`) creates the
   schema and seeds the food library into Postgres this time.

Free-tier caveat: a free web service instance spins down after 15 minutes of
no traffic and takes ~30-50 seconds to wake back up on the next request; the
free Postgres database itself is deleted 30 days after creation unless
upgraded. Fine for a demo/portfolio link, not for something you need to stay
reliably up.

---

## Custom domain, HTTPS

Render issues a free TLS certificate and subdomain (`*.onrender.com`)
automatically. To use your own domain: service -> **Settings** -> **Custom
Domains** -> add the domain and follow the DNS instructions Render shows
(a CNAME, usually). Nothing in the app needs to change -
`GLUCOTRACK_COOKIE_SECURE=true` and `PREFERRED_URL_SCHEME=https` are already
set by `ProductionConfig`.

## Checking it after deploy

- `GET /about` is a good health-check path (no auth, cheap) - already wired
  up as `healthCheckPath` in `render.yaml`.
- `manage.py stats` (via the Shell tab) prints row counts if you want to
  confirm the food library seeded and that new signups are landing in the
  database you expect.
