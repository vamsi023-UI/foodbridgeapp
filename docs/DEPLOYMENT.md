# FoodBridge — Free Deployment Runbook

**Target: alwaysdata Free · Python WSGI + MariaDB · GitHub Pages static frontend**

**Status: preparation complete, not deployed.** No hosting account, database,
credential, domain, Git push, or remote deployment has been created. The owner
must perform the account and credential steps below. This runbook is a plan,
not evidence of a live site.

> **Deployment topology:** the existing static frontend (`index.html`,
> `style.css`, `script.js`, `api.js`, `images/`) is already served by GitHub
> Pages at `https://vamsi023-ui.github.io/foodbridgeapp/`. The Flask REST API is
> deployed separately on alwaysdata at `https://<account>.alwaysdata.net`. The
> browser calls the API across origins with credentialed requests, so:
>
> - `index.html` must set `<meta name="foodbridge-api-base" content="...">` to
>   the deployed HTTPS API address;
> - `CORS_ALLOWED_ORIGINS` must list the exact frontend origin
>   (`https://vamsi023-ui.github.io`);
> - `APP_BASE_URL` must be the GitHub Pages frontend URL so verification and
>   reset email links open the site.
>
> Flask can still serve the frontend files at its own root for smoke checks and
> local development; public users use the GitHub Pages URL.

The cross-origin production configuration was exercised locally on 2026-12-18
against the disposable `foodbridge_test` database: the full automated suite
passed **222/222**, including the new CORS/preflight/Origin tests, production
cookie-attribute tests, cross-origin register/login/session/logout tests, the
Node-based `api.js` functional checks, and the MySQL integration tests. A
headless Edge cross-origin browser pass also passed **18/18** checks. The
earlier production-configuration read-only smoke test passed **46/46** on
2026-12-07. All five migrations also ran from an empty schema to revision
`e9a1b7c3d5f2`, and the test database was restored to its verified baseline
afterward.

The schema was made MariaDB-portable for this host. Every table now declares
`utf8mb4_unicode_ci`; the previous MySQL 8-only `utf8mb4_0900_ai_ci` collation
does not exist in MariaDB and would have failed during `db upgrade`.

---

## 1. Why alwaysdata Free

The original PythonAnywhere free target is no longer viable: new free accounts
do not include MySQL, external databases require a paid plan, and outbound
access is restricted. The alternatives reviewed were:

| Option | Result |
|---|---|
| **alwaysdata Free** | **Selected.** MariaDB/MySQL, Python WSGI, SSH/SFTP, Let's Encrypt, 1 GB SSD, 256 MB RAM, 1/4 CPU, 3-day backups, free `alwaysdata.net` subdomain, €0/month. |
| HelioHost Free | No-card fallback. Requires module requests for Flask-Migrate, PyMySQL, cryptography, email-validator, and boto3; WSGI code changes can take up to two hours to appear and cannot be restarted on the free servers. |
| PythonAnywhere Developer | Reliable, but $10/month, so it needs explicit owner approval. |
| Render Free + TiDB Free | Rejected. Render free blocks outbound SMTP ports, has an ephemeral filesystem, spins down, has no shell or one-off jobs, and explicitly says not to use free instances for production. |
| PythonAnywhere Free | Rejected. No MySQL for accounts created after 2026-01-15, and no external database on the free plan. |

alwaysdata's free plan is a real Flask/MySQL fit because it provides a managed
MariaDB database and a Python WSGI site in the same account. The application
does not need Redis, Docker, root access, or a 24/7 background service.

### Free-plan limits that matter

- **1 GB total disk** shared by files, databases, email, and backups.
- **256 MB RAM** and **1/4 CPU** for the account.
- **3 days** of provider backups.
- Websites only on the account's **`alwaysdata.net`** address; no custom domain.
- **No profit-making use.** FoodBridge is a VTU community project, so this fits.
- A **one-time credit-card validation** at signup. alwaysdata states that no
  fee is charged; this is an anti-abuse check, not a purchase. The owner must
  perform it. Do not enter card details into chat.
- Sites may stop after 30 minutes of inactivity and start again on the next
  request. The first request after an idle period can be slower.
- No root, Docker, Redis, or always-on “services” on the free plan. None are
  required. Scheduled tasks are available.

If the project later needs a custom domain, more memory, or commercial use,
the Plus plan starts at €5/month excluding tax. That is a separate owner
decision and has **not** been purchased.

---

## 2. Owner actions before deployment

Do these in order. Do not send passwords, SMTP keys, or card details in chat.

1. **Create the alwaysdata account**
   - Sign up at <https://www.alwaysdata.com/en/register/>.
   - Choose the **Free** plan.
   - Complete the $0 card validation.
   - Enable two-factor authentication in the account profile.
   - Record the account name; it becomes the free subdomain
     `https://[account].alwaysdata.net`.

2. **Create the production database**
   - Open **Databases → MySQL → Add a database**.
   - Use a name such as `foodbridge`. The panel may show the full name as
     `[account]_foodbridge`; use the full name everywhere.
   - Create a dedicated database user such as `foodbridge_app` with a strong,
     unique password and **full access to this one database**. Do not reuse the
     account login as the application database user.
   - Set the database default charset before migrating. In phpMyAdmin, run:
     ```sql
     ALTER DATABASE `[full-database-name]`
       CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
     ```
     The migrations also set `utf8mb4_unicode_ci` on every application table.
   - Note the connection host: `mysql-[account].alwaysdata.net`, port `3306`.
   - Test the connection from an SSH session before deploying:
     `mysql -h mysql-[account].alwaysdata.net -u [db-user] -p [database]`
     (enter the password at the prompt).

3. **Create an SSH/SFTP user**
   - Open **Remote access → SSH/SFTP**.
   - Create or note an SSH user and add an SSH public key if possible. Password
     login is acceptable for the first deployment, but a key is safer.
   - The host is `ssh-[account].alwaysdata.net`, port `22`.

4. **Optional but required before inviting users: Brevo email**
   - Create a free Brevo account.
   - Verify a sender address or domain.
   - Create an SMTP key.
   - The SMTP host is `smtp-relay.brevo.com`, port `587`, STARTTLS.
   - The free tier currently allows 300 emails/day. No purchase is required.
   - Until this is configured, keep `MAIL_SUPPRESS_SEND=1`. The site can be
     smoke-tested, but public registration and password-reset emails will not
     reach users.

5. **Choose the community-steward email address**
   - The administrator account is created interactively on the server.
   - The password is entered at a hidden prompt and is never passed as a
     command-line argument or written to this repository.

6. **Connect the GitHub Pages frontend to the live API (after backend HTTPS works)**
   - GitHub Pages already serves the static frontend from the `main` branch at
     `https://vamsi023-ui.github.io/foodbridgeapp/`.
   - In `index.html`, set the API meta tag to the deployed backend HTTPS URL:
     `<meta name="foodbridge-api-base" content="https://[account].alwaysdata.net">`
     (or include `/api/v1`; both are accepted). This value is public
     configuration, not a secret, and replaces the empty placeholder.
   - Publishing that change means committing and pushing to GitHub Pages. Do
     this only with the owner's explicit permission. Until then the live Pages
     site shows a clear "backend address is not configured" message instead of
     a misleading 404.
   - If the frontend origin ever changes, update both this meta tag and
     `CORS_ALLOWED_ORIGINS` on the backend.

7. **Plan for third-party cookie behavior**
   - GitHub Pages and alwaysdata are different sites. Production session
     cookies are set with `SameSite=None; Secure; Partitioned`, and Chromium
     browsers support partitioned cross-site cookies.
   - Firefox or Safari privacy settings that block third-party cookies may
     prevent a GitHub Pages page from keeping an API session. The owner must
     validate live login in the target browsers before inviting users. If a
     target browser blocks it, the owner would need to choose a same-site
     hosting arrangement (for example a later custom-domain/reverse-proxy
     design) before launch.

8. **Approve the deployment**
   - A fresh encrypted backup is required immediately before deployment.
   - Do not upload, migrate, or enable the public site until the owner gives
     explicit deployment permission.

---

## 3. Prepare the release archive

Run these commands from the project root on Windows. The archive deliberately
excludes local secrets, virtual environments, test data, docs, and tools that
do not need to be on the server.

```powershell
tar -czf foodbridge-deploy.tar.gz `
  --exclude=.git `
  --exclude=.env `
  --exclude=".env.*" `
  --exclude=.venv `
  --exclude=instance `
  --exclude=tests `
  --exclude=docs `
  --exclude=__pycache__ `
  --exclude="*.pyc" `
  --exclude="*.sqlite3" `
  --exclude="*.sqlite" `
  --exclude="*.db" `
  --exclude="*.log" `
  --exclude="deploy/alwaysdata/.env" `
  --exclude="deploy/alwaysdata/.env.*" `
  --exclude="index.html.txt" `
  --exclude="style.css.txt" `
  --exclude="script.js.txt" `
  --exclude="HOW-TO-COPY.txt" `
  --exclude="tatus --short" `
  .
```

Verify that no local secrets or test data are present:

```powershell
$bad = tar -tzf foodbridge-deploy.tar.gz |
  Select-String -Pattern '(^|/)\.env(\.|$)|\.venv/|instance/|tests/|\.sqlite'
if ($bad) { $bad; throw 'Release archive contains a secret or test path.' }
tar -tzf foodbridge-deploy.tar.gz |
  Select-String -Pattern 'deploy/alwaysdata/env.production.example'
```

The first command must print nothing and must not throw. The second must show
the template at `deploy/alwaysdata/env.production.example`. The real `.env` is
never included; the template contains placeholders only.

The archive contains the application code, `migrations/`, `images/`,
`wsgi.py`, `requirements.txt`, and the deployment template. It does **not**
contain a Git history, so nothing is pushed to a remote repository.

---

## 4. Upload and unpack

Using the SSH/SFTP user from the admin panel:

```powershell
scp .\foodbridge-deploy.tar.gz [ssh-user]@ssh-[account].alwaysdata.net:~/
```

Then connect:

```powershell
ssh [ssh-user]@ssh-[account].alwaysdata.net
```

On the server:

```bash
mkdir -p ~/foodbridge
tar -xzf ~/foodbridge-deploy.tar.gz -C ~/foodbridge
cd ~/foodbridge
ls -la
```

Use WinSCP instead of `scp` if a GUI is preferred. Upload the archive to the
account home directory, not to a world-readable web root, then unpack it over
SSH.

---

## 5. Create the production environment file

```bash
cd ~/foodbridge
cp deploy/alwaysdata/env.production.example .env
chmod 600 .env
nano .env
```

Replace every `<placeholder>`. Keep the file private. If `nano` is not
comfortable, edit a copy locally with Notepad and upload it directly to
`~/foodbridge/.env` over SFTP, then run `chmod 600 .env` again.

Generate the application secret on the server:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Copy the result into `SECRET_KEY`. Keep a copy in a password manager. Changing
this value later signs every user out and invalidates unused email links.

URL-encode the database password before placing it in `DATABASE_URL`:

```bash
python -c "from urllib.parse import quote; import getpass; print(quote(getpass.getpass('DB password: '), safe=''))"
```

Use the encoded value in the connection URL. The URL shape is:

```text
mysql+pymysql://[db-user]:[encoded-password]@mysql-[account].alwaysdata.net:3306/[full-database-name]?charset=utf8mb4
```

Set `APP_BASE_URL=https://vamsi023-ui.github.io/foodbridgeapp` (no trailing
slash). Email links open the GitHub Pages frontend, so this must be the
frontend URL, not the alwaysdata host. Keep
`CORS_ALLOWED_ORIGINS=https://vamsi023-ui.github.io`: exact origins only, no
path and never `*`. Production rejects malformed or non-HTTPS entries at
startup and defaults to `https://vamsi023-ui.github.io` if the variable is
omitted.

Keep `TRUST_PROXY_HEADERS=1`: alwaysdata's reverse proxy overwrites
`X-Forwarded-For` and `X-Real-IP`, so this is both safe and necessary for
per-IP throttling, and it lets the API recognize its own HTTPS origin behind
the proxy during Origin checks.

The API's public address (`https://[account].alwaysdata.net`) is not an
environment variable. After the backend is live, publish it in the GitHub
Pages `index.html` meta tag as described in sections 2 and 9. Do not put the
API address in `.env`.

Check that no value still begins with a placeholder:

```bash
grep -nE '=<' .env
```

This should print nothing. Do not print the whole file to the terminal or to
chat.

---

## 6. Install the Python environment

```bash
cd ~/foodbridge
python --version
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Use Python 3.14 (the version verified locally) or another supported version
(3.11+). If the default `python` is not the version you want, select it in
**Environment → Python** or create the virtualenv with
`PYTHON_VERSION=3.14 python -m venv .venv`.

Keep an eye on the 1 GB disk quota:

```bash
du -sh ~/foodbridge ~/foodbridge/.venv
python -m pip cache purge
```

The application code is small; the virtualenv and Pillow/boto3/cryptography
wheels are the main consumers. Do not upload the local `.venv`.

All runtime requirements were resolved from Linux CPython 3.14
`manylinux2014_x86_64` wheels during preparation, so no compiler is required on
the host.

---

## 7. Migrate and create the steward

Run these commands from `~/foodbridge`. Prefixing `FLASK_ENV=production`
ensures the production configuration is used even if a shell does not load
`.env` automatically.

```bash
FLASK_ENV=production .venv/bin/python -m flask --app wsgi.py db upgrade
FLASK_ENV=production .venv/bin/python -m flask --app wsgi.py db-check
```

Expected result: the MariaDB version, the full database name, `utf8mb4`, the
migration revision `e9a1b7c3d5f2`, and the application tables. Every
application table should show `utf8mb4_unicode_ci`; the small
`alembic_version` table may inherit the database default. If the connection
fails, check `DATABASE_URL`, the URL-encoded password, and the database user's
permissions. The CLI prints only a password-free database label.

Optional sample data for a demonstration deployment:

```bash
FLASK_ENV=production .venv/bin/python -m flask --app wsgi.py seed
```

The seed inserts missing sample NGOs, donations, requests, volunteers, and one
NGO connection. It never overwrites existing rows. Skip it for an empty
community site.

Create the community steward interactively:

```bash
FLASK_ENV=production .venv/bin/python -m flask --app wsgi.py create-user --role admin
```

Enter the owner-approved email, full name, and a strong password at the hidden
prompts. CLI-created accounts are marked email-verified. Do not pass the
password as a command-line argument.

If an NGO account is created later, link it to a seeded partner as the
administrator:

```bash
FLASK_ENV=production .venv/bin/python -m flask --app wsgi.py link-ngo --email ngo@example.com --ngo-id greenplate
```

---

## 8. Configure the alwaysdata site

In **Web → Sites → Add a site**:

| Field | Value |
|---|---|
| Address | `[account].alwaysdata.net` |
| Type | **Python WSGI** |
| Application path | `/home/[account]/foodbridge/wsgi.py` |
| Working directory | `/home/[account]/foodbridge` |
| Virtualenv | `/home/[account]/foodbridge/.venv` |
| Python version | Match the virtualenv (3.14 recommended) |
| Environment variables | Optional second safeguard: `FLASK_ENV=production` |
| SSL | Enable **Let's Encrypt** and redirect HTTP to HTTPS |

`wsgi.py` exposes both `app` and the conventional `application` callable for
uWSGI-based hosts. The real secrets live in `.env`, not in the site panel. Do
not add database or SMTP passwords to the site's environment fields unless the
owner prefers that over `.env`; keep one source of truth.

This alwaysdata site is the **API host**, not the user-facing frontend. The
public frontend remains on GitHub Pages. Flask still serves the project's
static files at `/` so the checks below and local development keep working,
but verification and reset links use
`APP_BASE_URL=https://vamsi023-ui.github.io/foodbridgeapp`. Enable Let's
Encrypt and HTTPS because production cookies are `Secure` and cross-origin
requests only work from the HTTPS Pages origin to this HTTPS API.

Save and restart the site. If it returns `502` or `500`, inspect:

```text
/home/[account]/admin/logs/uwsgi/[site-id].log
```

Common causes are an incorrect application path, a virtualenv without the
dependencies, or a `.env` file readable only by a different user. The site
runs as the account user; `chmod 600 .env` is correct.

The free plan may stop an idle site after 30 minutes. The next request starts
it again; the first response can take a few seconds. To avoid idle stops, set
**Web → Sites → Edit → Advanced → idle time** to `0`. alwaysdata still gives no
permanent-runtime guarantee, so do not depend on an always-on background
process.

---

## 9. Smoke test

Start with read-only checks:

```text
https://[account].alwaysdata.net/api/v1/health
https://[account].alwaysdata.net/
https://[account].alwaysdata.net/style.css
https://[account].alwaysdata.net/script.js
https://[account].alwaysdata.net/api.js
https://[account].alwaysdata.net/api/v1/donations
https://[account].alwaysdata.net/api/v1/requests
https://[account].alwaysdata.net/api/v1/ngos
https://[account].alwaysdata.net/api/v1/volunteers
https://[account].alwaysdata.net/api/v1/auth/csrf
```

Expected:

- `/api/v1/health` returns `{"ok": true, "message": "FoodBridge backend is running"}`.
- The home page keeps the vintage layout, the circular **VS** loader with its
  moving LED border, the five-language selector, and the Sharon Rose
  certificate signatory.
- CSS, JavaScript, API client, and category images load.
- Public donations, requests, NGOs, and volunteers load without contact
  numbers or phone numbers.
- `/api/v1/auth/csrf` returns a token and sets the session cookie with
  `Secure`, `HttpOnly`, `SameSite=None`, and `Partitioned`.
- `http://` redirects to `https://`.
- No debug traceback or stack trace is shown.

Check the cross-origin contract on the live API:

```bash
curl -i -H "Origin: https://vamsi023-ui.github.io" \
  https://[account].alwaysdata.net/api/v1/auth/csrf
```

Expect `200`, `Access-Control-Allow-Origin: https://vamsi023-ui.github.io`,
`Access-Control-Allow-Credentials: true`, `Vary` including `Origin`, and the
`Set-Cookie` attributes listed above. Preflight:

```bash
curl -i -X OPTIONS \
  -H "Origin: https://vamsi023-ui.github.io" \
  -H "Access-Control-Request-Method: POST" \
  -H "Access-Control-Request-Headers: content-type, x-csrftoken" \
  https://[account].alwaysdata.net/api/v1/auth/login
```

Expect `204` with `Access-Control-Allow-Origin`, `Access-Control-Allow-Credentials: true`,
`Access-Control-Allow-Methods` including `POST`, `Access-Control-Allow-Headers`
including `X-CSRFToken`, and `Access-Control-Max-Age: 600`. An unknown origin
must be rejected:

```bash
curl -i -X OPTIONS \
  -H "Origin: https://evil.example" \
  -H "Access-Control-Request-Method: POST" \
  https://[account].alwaysdata.net/api/v1/auth/login
```

Expect `403` with JSON error code `ORIGIN_NOT_ALLOWED` and no
`Access-Control-Allow-Origin` header in the response.

Do not run the 145-check browser suite against production: it mutates data and
expects seeded IDs. Use the local `foodbridge_test` database for destructive QA.

### Connect and verify the GitHub Pages frontend

1. In the repository's `index.html`, set
   `<meta name="foodbridge-api-base" content="https://[account].alwaysdata.net">`
   (or `https://[account].alwaysdata.net/api/v1`). Leave the rest of the
   vintage page, two script tags, VS loader, language selector, and Sharon
   Rose certificate untouched.
2. Commit and push that change to the branch GitHub Pages serves, **only with
   the owner's permission**.
3. Open `https://vamsi023-ui.github.io/foodbridgeapp/` in Chrome or Edge.
   Confirm API requests in developer tools go to
   `https://[account].alwaysdata.net/api/v1/...` and there are no `404`
   responses pointing at `vamsi023-ui.github.io`.
4. Register a test account, sign in (or use the steward account created in
   step 7), reload the page, and confirm `/auth/me` keeps the session. Sign out
   and confirm the session is cleared.
5. Check that the submit buttons show their loading spinner/label while busy
   and that wrong credentials, duplicate email, missing fields, and offline
   API calls show readable messages instead of a blank error.
6. Confirm the API session cookie is `Secure`, `HttpOnly`, `SameSite=None`, and
   `Partitioned` for the alwaysdata site.
7. Repeat live sign-in in Firefox and Safari. If the browser blocks
   third-party cookies, the session will not persist from GitHub Pages; do not
   invite public users until the owner approves a same-site hosting change. Do
   not weaken the cookie attributes to work around browser settings.

---

## 10. Enable Brevo email

Only after the read-only smoke test passes:

1. In Brevo, verify the sender address or domain and create an SMTP key.
2. Edit `.env` on the server:
   - `MAIL_SUPPRESS_SEND=0`
   - `MAIL_FROM=[verified-sender@example.com]`
   - `SMTP_HOST=smtp-relay.brevo.com`
   - `SMTP_PORT=587`
   - `SMTP_USERNAME=[Brevo SMTP login]`
   - `SMTP_PASSWORD=[Brevo SMTP key]`
   - `SMTP_USE_TLS=1`
   - `SMTP_USE_SSL=0`
3. Restart the alwaysdata site so the new environment is loaded.
4. Use **Forgot password** for the steward account and confirm the message
   arrives. The link must use
   `https://vamsi023-ui.github.io/foodbridgeapp/#reset=...` with the token in
   the fragment (verification and resend links use the same
   `APP_BASE_URL` frontend base).
5. Check the spam folder and the alwaysdata/Brevo logs if delivery fails.
6. Do not invite public users until this test passes.

`EMAIL_NOTIFICATIONS_ENABLED=1` sends donation/request workflow email in
addition to authentication mail. Set it to `0` if workflow email should be
paused while keeping verification and reset messages.

---

## 11. Operations and security

- **Secrets:** `.env` is `chmod 600`, never committed, never served, and never
  pasted into chat. Back up `SECRET_KEY` in a password manager.
- **Database:** use a dedicated user with full access to the FoodBridge
  database only. Do not use the account-wide login.
- **Account security:** enable alwaysdata two-factor authentication and use a
  unique password.
- **HTTPS:** keep Let's Encrypt and the HTTP-to-HTTPS redirect enabled.
  Production cookies are `Secure`, `HttpOnly`, `SameSite=None`, and
  `Partitioned`.
- **CORS and Origin checks:** keep `CORS_ALLOWED_ORIGINS` limited to the exact
  GitHub Pages origin (`https://vamsi023-ui.github.io`), never `*` and never a
  URL with a path. Production refuses to start with malformed or non-HTTPS
  origins. Unsafe API requests must pass both the CSRF token check and the
  exact-origin check (`403 ORIGIN_NOT_ALLOWED` otherwise). If the frontend
  origin changes, update `CORS_ALLOWED_ORIGINS` and the
  `foodbridge-api-base` meta tag together.
- **Cross-site cookies:** GitHub Pages and alwaysdata are different sites, so
  login persistence depends on browser third-party cookie support. Chromium
  supports partitioned cookies; Firefox/Safari privacy modes may block them.
  Validate live login after every release.
- **Proxy headers:** keep `TRUST_PROXY_HEADERS=1`; alwaysdata removes incoming
  `X-Forwarded-For`/`X-Real-IP` values and writes the real client address, and
  the API uses the trusted forwarded HTTPS scheme when comparing same-origin
  requests behind the proxy.
- **Media:** `MEDIA_ALLOW_LOCAL=1` is a temporary constrained-host opt-in. The
  food-photo upload UI is not enabled. Move to Cloudflare R2 before enabling
  uploads, and keep the 256 MB media quota conservative on the 1 GB disk.
- **Backups:** alwaysdata keeps 3 days. Export a logical dump regularly and
  keep the encrypted off-site copy current. Create a fresh backup immediately
  before deployment.
- **Cleanup task:** schedule a daily `purge-auth-data` command in alwaysdata's
  scheduled tasks:
  ```bash
  cd /home/[account]/foodbridge && FLASK_ENV=production .venv/bin/python -m flask --app wsgi.py purge-auth-data
  ```
- **Monitoring:** check the uWSGI and HTTP logs after the first day, watch
  disk usage, and monitor Brevo's daily send count.
- **Do not** enable `DEBUG`, `SQLALCHEMY_ECHO`, or the Flask development
  server in production.

### Updating a deployed release

1. Create a fresh backup.
2. Build a new archive and upload it to a new directory such as
   `~/foodbridge-20261208`.
3. Install dependencies and run `db upgrade` against the production database.
4. Change the site's application path/working directory to the new release,
   or upload over the existing tree after the backup if a short maintenance
   window is acceptable.
5. Keep the previous release directory until the smoke test passes.
6. Roll back by pointing the site back to the previous release and restoring
   the database from the pre-deployment dump if a migration must be undone.

---

## 12. Cost and approval boundaries

- alwaysdata Free: **€0/month**, with a one-time $0 card validation.
- GitHub Pages: **€0/month** for the public static frontend on the existing
  `vamsi023-ui.github.io` site.
- Brevo Free: **€0**, 300 emails/day.
- No domain, custom domain, paid plan, or subscription is purchased.
- The free plan is non-commercial. If FoodBridge becomes a commercial service,
  the owner must approve a paid plan before continuing.
- Nothing in this runbook authorizes a Git push, a public launch, or account
  creation by the assistant. The owner performs those steps.

---

## 13. Local verification already completed

| Check | Result |
|---|---|
| Full automated suite, including MySQL (2026-12-18) | **222/222 passed** |
| Local split-origin browser QA in headless Edge (static frontend on one local port, Flask API on another) | **18/18 passed** (cross-origin seeded load, CORS/CSRF/cookies, missing fields, wrong credentials, duplicate email, loading labels/spinners, registration, reload session restore, sign-out) |
| Cross-origin CORS, preflight, Origin rejection, production cookie attributes, cross-origin register/login/session/logout | **Passed** (12 backend tests; HTTPS `Referer` from GitHub Pages simulated) |
| `api.js` real-code function checks via Node.js VM | **Passed** (API base validation, `API_NOT_CONFIGURED`/`API_CONFIG_INVALID`/`API_NOT_FOUND`/`NETWORK_ERROR`, credentials include, CSRF rotation/retry) |
| Frontend contracts | **Passed** (meta tag, loading labels/spinners, five-language account strings, two script tags, loader, certificate) |
| Production-configuration smoke test on `foodbridge_test` (2026-12-07) | **46/46 passed**; repeat live after deployment |
| Migration chain from an empty schema | All five revisions applied; revision `e9a1b7c3d5f2` |
| Application table collation after migration | `utf8mb4_unicode_ci` on all eight tables |
| MariaDB DDL and offline migration SQL | Compiled cleanly for a MariaDB connection |
| Linux CPython 3.14 runtime dependencies | All wheels resolved for `manylinux2014_x86_64` |
| WSGI `app` and `application` aliases | Verified |
| Production HTTPS base URL, secure cross-site cookies, CORS allowlist, proxy headers | Verified locally against `foodbridge_test` |
| Public reads and static assets under production config | Verified |
| MySQL charset, migration head, baseline counts | Verified |
| Test database restored after each run | Revision `e9a1b7c3d5f2`; exact baseline counts and checksums restored (2026-12-18) |
| Development `foodbridge` database | Untouched by this test run |

A live MariaDB server was not available on this Windows machine: the portable
MariaDB server binary is blocked by the local Application Control policy. The
migration chain was therefore executed from scratch on MySQL 8, and the
MariaDB-specific DDL and offline migration SQL were compiled for the MariaDB
dialect. The first `db upgrade` on alwaysdata is the final live MariaDB check
and is part of the deployment smoke test.

The local split-origin browser QA used temporary in-memory SQLite data and
temporary ports; it did not write to `foodbridge_test` or `foodbridge`.

The production smoke test was read-only. It did not create an account, send
email, seed data, or touch the development `foodbridge` database. The
cross-origin automated tests ran against in-memory SQLite and verified the
credentialed CORS/cookie/CSRF behavior without needing a live hosting account;
the live Pages-to-API check still belongs to the post-deployment smoke test.

---

## 14. Open items

- [ ] Owner creates the alwaysdata Free account and completes $0 validation.
- [ ] Owner creates the production MySQL database and dedicated user.
- [ ] Owner creates the SSH/SFTP user and preferably an SSH key.
- [ ] Owner creates a Brevo account, verifies a sender, and creates an SMTP key.
- [ ] Owner chooses the steward email address.
- [ ] Owner approves setting and publishing the `foodbridge-api-base` meta tag
      in `index.html` to the live HTTPS backend URL.
- [ ] Fresh encrypted backup immediately before deployment.
- [ ] Owner gives explicit permission to upload, migrate, and enable the site.
- [ ] After deployment: run the smoke test (including CORS/preflight checks),
      enable Brevo, verify registration/login/verification/reset from GitHub
      Pages in Chrome/Edge and test Firefox/Safari cookie behavior, and record
      the live verification in `docs/PHASE6.md`.
