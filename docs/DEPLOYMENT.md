# FoodBridge — Free Deployment Runbook

**Target: alwaysdata Free · Python WSGI + MariaDB/MySQL**

**Status: preparation complete, not deployed.** No hosting account, database,
credential, domain, Git push, or remote deployment has been created. The owner
must perform the account and credential steps below. This runbook is a plan,
not evidence of a live site.

The production configuration was exercised locally on 2026-12-07 against the
disposable `foodbridge_test` database: **46/46 read-only smoke checks passed**,
and the full automated suite passed **198/198**, including the MySQL tests. All
five migrations also ran from an empty schema to revision `e9a1b7c3d5f2`, and
the test database was restored to its verified baseline afterward.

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

6. **Approve the deployment**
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

Set `APP_BASE_URL=https://[account].alwaysdata.net` with no trailing slash.
Keep `TRUST_PROXY_HEADERS=1`: alwaysdata's reverse proxy overwrites
`X-Forwarded-For` and `X-Real-IP`, so this is both safe and necessary for
per-IP throttling.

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
- `/api/v1/auth/csrf` returns a token.
- Browser developer tools show the session cookie as `Secure`, `HttpOnly`, and
  `SameSite=Lax`.
- `http://` redirects to `https://`.
- No debug traceback or stack trace is shown.

Sign in as the steward account created in step 7. Do not run the 145-check
browser suite against production: it mutates data and expects seeded IDs. Use
the local `foodbridge_test` database for destructive QA.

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
   arrives. The link must use `https://[account].alwaysdata.net/#reset=...`
   with the token in the fragment.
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
  Production cookies are already `Secure`.
- **Proxy headers:** keep `TRUST_PROXY_HEADERS=1`; alwaysdata removes incoming
  `X-Forwarded-For`/`X-Real-IP` values and writes the real client address.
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
| Full automated suite, including MySQL | **198/198 passed** |
| Production-configuration smoke test on `foodbridge_test` | **46/46 passed** |
| Migration chain from an empty schema | All five revisions applied; revision `e9a1b7c3d5f2` |
| Application table collation after migration | `utf8mb4_unicode_ci` on all eight tables |
| MariaDB DDL and offline migration SQL | Compiled cleanly for a MariaDB connection |
| Linux CPython 3.14 runtime dependencies | All wheels resolved for `manylinux2014_x86_64` |
| WSGI `app` and `application` aliases | Verified |
| Production HTTPS base URL, secure cookies, proxy headers | Verified |
| Public reads and static assets under production config | Verified |
| MySQL charset, migration head, baseline counts | Verified |
| Test database restored after each run | Revision `e9a1b7c3d5f2`, exact baseline |
| Application logic changes | None; only the WSGI alias and portable collation changed |

A live MariaDB server was not available on this Windows machine: the portable
MariaDB server binary is blocked by the local Application Control policy. The
migration chain was therefore executed from scratch on MySQL 8, and the
MariaDB-specific DDL and offline migration SQL were compiled for the MariaDB
dialect. The first `db upgrade` on alwaysdata is the final live MariaDB check
and is part of the deployment smoke test.

The production smoke test was read-only. It did not create an account, send
email, seed data, or touch the development `foodbridge` database.

---

## 14. Open items

- [ ] Owner creates the alwaysdata Free account and completes $0 validation.
- [ ] Owner creates the production MySQL database and dedicated user.
- [ ] Owner creates the SSH/SFTP user and preferably an SSH key.
- [ ] Owner creates a Brevo account, verifies a sender, and creates an SMTP key.
- [ ] Owner chooses the steward email address.
- [ ] Fresh encrypted backup immediately before deployment.
- [ ] Owner gives explicit permission to upload, migrate, and enable the site.
- [ ] After deployment: run the smoke test, enable Brevo, and record the live
      verification in `docs/PHASE6.md`.
