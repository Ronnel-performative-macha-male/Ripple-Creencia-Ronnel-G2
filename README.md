# Ripple

Ripple is a Django web app where students and young adults can vent publicly or anonymously and receive
simple, private peer support (heart, hug, "I hear you") instead of public like counts.

**Core feature:** Rant Board with Support Reactions.
**Standard features:** registration, login/logout, role-based dashboards (Member / Moderator), user profile.
**Support features:** daily mood check-in, peer matching (share / listen) with private one-to-one chat,
block and report with a moderator review queue, hotline resources page, tester feedback survey.

Stack: Django 6.1, PostgreSQL (Supabase), Django templates.

## Deployment Link

**https://ripple-creencia-ronnel-g2.onrender.com**

Hosted on Render (free web service) with a Supabase PostgreSQL database, served over HTTPS.
Free Render services sleep when idle, so the first request after a while can take 30-60 seconds.

## Test Accounts (test passwords only)

| Role | Username | Password |
|---|---|---|
| Moderator | `testmoderator` | `Ripple#Mod1` |
| Member | `testmember` | `Ripple#Member1` |
| Member (second account, for reactions) | `testmember2` | `Ripple#Member2` |

They are created (and their passwords reset) on every deploy by `python manage.py seed_demo`, together with a few
sample rants, a mood check-in and a sample chat so each feature can be demonstrated.

---

## Setup

```bash
git clone https://github.com/Ronnel-performative-macha-male/Ripple-Creencia-Ronnel-G2.git
cd Ripple-Creencia-Ronnel-G2

python -m venv venv
venv\Scripts\activate          # Windows   (macOS/Linux: source venv/bin/activate)
pip install -r requirements.txt

copy .env.example .env         # Windows   (macOS/Linux: cp .env.example .env)
# then open .env and fill in SECRET_KEY and the DB_* values

python manage.py migrate
python manage.py seed_tags     # mood and interest tags (needed by the mood check-in)
python manage.py createsuperuser   # optional: becomes a Moderator automatically
python manage.py runserver
```

### Environment variables (`.env`, never committed)

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Required. The app refuses to start without it. |
| `DEBUG` | `True` for development only. Defaults to `False`. |
| `ALLOWED_HOSTS` | Comma-separated hosts (default `localhost,127.0.0.1`). |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | PostgreSQL / Supabase connection. |
| `USE_SQLITE` | Optional. `True` uses a local SQLite file instead of Supabase (handy for tests). |
| `SECURE_COOKIES`, `SECURE_SSL_REDIRECT`, `SECURE_HSTS_SECONDS` | Production HTTPS settings. |

With `DEBUG=False` Django does not serve static files. To check the custom 404/500 pages locally, run
`python manage.py runserver --insecure`.

---

## Running the tests

```bash
python manage.py test
```

Django creates a temporary test database, runs every test, then removes it. On Supabase the database user
must be allowed to create databases. If it is not, or you want a fast offline run, use SQLite:

```bash
# Windows PowerShell
$env:USE_SQLITE="True"; python manage.py test

# macOS / Linux
USE_SQLITE=True python manage.py test
```

Run one app or one class:

```bash
python manage.py test board
python manage.py test board.tests.AccessControlTests
python manage.py test accounts
python manage.py test wellbeing connect safety
```

The suite (92 tests) covers valid input, invalid input, login required, blocked access to another user's
record, CSRF, POST-only actions, role checks, soft delete, reactions, custom 404/500 pages, query counts,
mood check-ins, matching rules, private chat, blocking, reporting and the moderator queue.

---

## Roles

| Role | Can do |
|---|---|
| Member | Post, edit and delete own rants; post anonymously; react to other members' rants; see support totals on own rants; daily mood check-in; request a match (share or listen) and chat one-to-one; end chats, block members, report rants / messages / members. |
| Moderator | Read all rants (sees real author of anonymous ones); delete any rant; board totals; review the report queue (dismiss, remove a rant, suspend a member); see tester feedback totals. Cannot edit others' rants, react, or read private chats (only text that a member reports). |

## How the support features work

- **Mood check-in** (`/mood/`): one per member per day (saving again updates it), 14-day history and streak. Private to the member.
- **Matching** (`/connect/`): a member asks to *share* or to *listen*, optionally with a topic tag. The request is paired with
  the oldest waiting member who chose the opposite role and a compatible topic (same topic preferred, no topic matches any).
  Blocked members (either direction), people you already chat with, suspended accounts and requests older than 24 hours are skipped.
- **Chat** (`/chats/`): private to the two members (anyone else gets a 404). Messages are up to 500 characters; the page polls for new ones every 4 seconds.
- **Block** (from a chat): ends the chat, prevents future matches and hides that member's *public* rants from the blocker's board.
  Anonymous rants are never hidden, because that would reveal who wrote them.
- **Report** (rants, chat messages, or a chat partner): goes to `/safety/reports/`. The message text is copied into the report,
  since moderators cannot open private chats. Moderators can dismiss, remove the rant, or suspend the member (not other moderators or staff).
- **Help and hotlines** (`/resources/`, public) and **Feedback** (`/feedback/`, results shown on the Moderator dashboard and in the admin).

## Git workflow

`main` (stable, deployed) <- `develop` (integration) <- work branches `feature/*`, `fix/*`, `hardening/*`, `test/*`, `docs/*`, `deploy/*`.

---

## Deployment Steps (Render + Supabase)

1. **Database.** In Supabase open *Connect* and copy the **Session pooler** details: host
   `aws-0-<region>.pooler.supabase.com`, port `5432`, user `postgres.<project-ref>`, and your database password.
   Use the pooler, not the direct host: Render's free tier is IPv4-only and Supabase's direct host is IPv6-only.
2. **Code.** On branch `deploy/production-settings` (from `develop`): `config/settings.py` (WhiteNoise,
   `STATIC_ROOT`, Render hostname in `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`, proxy HTTPS header),
   `requirements.txt` (adds `gunicorn`, `whitenoise`), `build.sh`, `render.yaml`, `.python-version`,
   `accounts/management/commands/seed_demo.py`.
3. **Pull Requests.** `deploy/production-settings` -> `develop`, then `develop` -> `main`. Render deploys from `main`.
4. **Render service.** New + -> Web Service -> connect this GitHub repository, branch `main`.
   - Runtime: Python 3 - Plan: Free - Region: Oregon (US West)
   - Root directory: left blank (`manage.py` is in the repository root)
   - Build command: `bash build.sh`
   - Start command: `gunicorn config.wsgi:application --bind 0.0.0.0:$PORT`
5. **Environment variables** (Render -> Environment; never in the code):

   | Variable | Value |
   |---|---|
   | `SECRET_KEY` | a long random string |
   | `DEBUG` | `False` |
   | `DB_NAME` / `DB_PORT` | `postgres` / `5432` |
   | `DB_USER` / `DB_PASSWORD` / `DB_HOST` | from the Supabase Session pooler |
   | `SECURE_COOKIES`, `SECURE_SSL_REDIRECT` | `True` |
   | `SECURE_HSTS_SECONDS` | `3600` |
   | `PYTHON_VERSION` | `3.13.5` |

   `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` for the Render domain are added automatically from
   Render's `RENDER_EXTERNAL_HOSTNAME`.
6. **Deploy.** Click *Deploy web service*. `build.sh` installs packages, runs `collectstatic`, applies all migrations
   to the hosted database, then seeds the tags and test accounts. Render redeploys automatically on every push to `main`.
7. **Verify** over HTTPS: log in with each test account, open a made-up URL such as `/board/99999/` to see the
   custom 404 page, and confirm the page is styled.

Generate a secret key with
`python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"`.
