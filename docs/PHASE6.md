# Phase 6 — Security, Media, Notifications, and Deployment

Phase 6 upgrades FoodBridge in five stages while preserving the existing
Flask/MySQL application and the vintage interface. The design, navigation,
five languages, certificate, circular VS loader, and Phase 1–5 behavior remain
unchanged.

**Current status: Stage 1 (advanced authentication and security) is complete
and verified. Stage 3 now has basic domain-event email notifications
implemented and tested locally; real Brevo delivery and scheduled pickup
reminders still require provider credentials and a scheduler. Stage 5
deployment preparation is complete with a verified free-host runbook and
production-configuration smoke test for alwaysdata Free, but no host account
has been created and nothing is deployed.
Stages 2 and 4, real Brevo delivery, scheduled reminders, and the live launch
remain pending owner decisions, owner actions, and credentials.** No paid
service, domain, or subscription has been purchased.

## Scope and constraints

Completed so far:

- Email verification for new accounts
- Forgot-password and reset-password flows
- Single-use, expiring, hashed verification and reset tokens
- Database-backed login and email throttling with lockout and `Retry-After`
- Session revocation after a password reset or account security change
- SMTP delivery with a safe development outbox
- Basic domain-event notifications for donations, requests, approvals,
  rejections, superseded requests, and collection receipts
- Production configuration gates for HTTPS links and real email delivery
- Operator CLI commands for verified accounts and expired security data
- alwaysdata Free deployment preparation: runbook, environment template,
  MariaDB-portable schema, WSGI entry point, and Linux dependency check
- Backend, MySQL, frontend-contract, and browser verification

Deliberately deferred until the owner approves a provider:

- Stage 2: cloud food-photo storage
- Stage 3 remainder: real Brevo delivery and scheduled pickup reminders
- Stage 4: optimization and performance work
- Stage 5: live hosting and deployment

Preserved without redesign:

- Every existing section, form, modal, and navigation target
- The dashboard, catalogue, nearby map, NGO board, volunteer register,
  tracking, filters, notifications, certificate, and print workflow
- The circular **VS** loader with its moving LED border
- The **Sharon Rose / Community Steward** certificate signatory
- English, Telugu, Kannada, Tamil, and Hindi
- Public reads with private contact fields redacted
- Authenticated writes, CSRF protection, ownership checks, and role checks

No credentials are stored in frontend code or written to logs. Tokens are
never included in server access logs because email links put them in the URL
fragment (`#verify=…`, `#reset=…`), which browsers do not send to the server.

## Implementation summary

### 1. Account security data model

The Stage 1 migration `c4e8b1f6a2d9` (revision after `b7e4c1a9d2f0`)
adds:

| Object | Purpose |
|---|---|
| `users.email_verified_at` | When the mailbox was verified; `NULL` means unverified |
| `users.auth_version` | Session generation; incrementing it revokes older sessions |
| `auth_tokens` | Hashed, single-use verification and reset tokens |
| `auth_throttles` | Database-backed rate-limit counters shared by all workers |

`auth_tokens` stores only an HMAC-SHA256 digest of each token, the purpose
(`email_verification` or `password_reset`), the expiry time, an optional used
time, and the requesting IP. A user deletion cascades to their token rows.
Check constraints reject unknown purposes and negative counters.

Existing accounts are marked verified during the migration so the upgrade does
not retroactively lock out Phase 1–5 users. CLI-created accounts are also
marked verified because the operator has already established the account.

### 2. Single-use tokens

`app/security/tokens.py`:

- Generates 32 random bytes (`secrets.token_urlsafe`) for 256 bits of entropy
- Stores HMAC-SHA256 digests keyed by the application secret
- Issues a new token only after marking earlier unused tokens for the same
  user and purpose as used
- Checks purpose, expiry, and used state before accepting a token
- Uses `SELECT … FOR UPDATE` on MySQL to serialize token consumption
- Invalidates outstanding tokens on password reset and security changes
- Supports cleanup of spent or long-expired rows

Default lifetimes:

| Token | Default |
|---|---|
| Email verification | 24 hours |
| Password reset | 1 hour |

### 3. Rate limiting and lockout

`app/security/rate_limit.py` stores counters in the database, so limits remain
effective across restarts and multiple WSGI workers without Redis. Email and
IP keys are stored only as keyed HMAC digests.

| Scope | Limit |
|---|---|
| Failed logins per email | 5 per 15 minutes |
| Failed logins per IP | 30 per 15 minutes |
| Forgot-password requests per email | 3 per hour |
| Forgot-password requests per IP | 10 per hour |
| Verification resends per email | 3 per hour |
| Verification resends per IP | 10 per hour |
| Verification attempts per IP | 30 per hour |
| Reset attempts per IP | 20 per hour |

Blocked actions return `429 RATE_LIMITED` with a `Retry-After` header. A
successful login clears the failed-login counter for that account. Counters
are also cleaned up by `flask purge-auth-data`.

### 4. Transactional authentication email

`app/mail.py` uses Python's standard-library `smtplib`; no third-party email
package was added.

- Development and tests can suppress delivery with `MAIL_SUPPRESS_SEND=1`.
- Suppressed messages are written to `instance/outbox/*.eml`; the automated
  tests use an in-memory outbox instead.
- Production requires a real `SMTP_HOST` unless delivery is explicitly
  suppressed for staging.
- SMTP supports STARTTLS or implicit TLS, a port, username, and password.
- Delivery failures return a safe registration response without exposing SMTP
  details or tokens in logs.

Verification and reset emails include both text and HTML bodies. The links
point at `APP_BASE_URL` and carry the token in the fragment.

### 5. Domain-event email notifications

`app/notifications.py` composes plain-text and vintage-styled HTML messages for
the main donation and request events. Delivery uses the same `send_email`
transport as authentication mail. Set `EMAIL_NOTIFICATIONS_ENABLED=0` to turn
workflow email off without disabling verification or reset messages.

| Event | Recipients |
|---|---|
| Donation published | Donation creator |
| New request | Donation creator |
| Request approved | Linked NGO account and donation creator |
| Request rejected | Requesting NGO account |
| Pending request closed by another approval | Requesting NGO account |
| Request collected | Linked NGO account and donation creator |
| Donation collected directly | Donation creator and assigned NGO account |

Notification rules:

- Delivery is best-effort. A composition or SMTP failure is logged with the
  event name, user id, and error class only, then the API response continues.
- Only active accounts are emailed. Missing or unlinked accounts are skipped,
  and duplicate recipients are removed.
- Message details come from stored records, never request input. HTML content is
  escaped.
- Emails include the listing or request id, food, quantity, pickup location,
  and relevant times. Contact numbers are not copied into email; users sign in
  to see permission-protected contact details.
- No notification is sent when an action fails validation or authorization.

### 6. API endpoints

New endpoints under `/api/v1/auth`:

| Method | Endpoint | Behavior |
|---|---|---|
| `POST` | `/verify-email` | Consume a verification token and mark the account verified |
| `POST` | `/resend-verification` | Send a fresh verification link to an unverified account |
| `POST` | `/forgot-password` | Send a reset link; the response does not reveal account state |
| `POST` | `/reset-password` | Set a new password, verify the mailbox, and revoke sessions |

`GET /auth/me` now includes `email_verified`. Login responses include the same
field, and the frontend displays a verification reminder until the account is
verified. Registration sends the verification email but still signs the new
account in automatically, preserving the Phase 3 workflow.

### 7. Frontend flows

`api.js` now exposes `verifyEmail`, `resendVerification`, `forgotPassword`, and
`resetPassword`, and preserves `Retry-After` on API errors.

`script.js` adds:

- Sign-in, registration, forgot-password, reset-password, and account modes
- A verification reminder with a resend action
- Password confirmation and the 12-character minimum policy hint
- Fragment-link handling for verification and reset links
- Removal of the token from the address bar with `history.replaceState`
- Rate-limit messages that do not reveal whether an account exists
- `hashchange` handling so links work in an already-open tab
- `popstate` routing that does not consume authentication fragments
- Full translation coverage for all new strings in five languages

`style.css` adds only the small `.account-notice`, `.account-hint`, and
`.account-verify` styles needed by the new panels.

### 8. CLI and configuration

New or changed commands:

```powershell
flask create-user --role admin      # now creates a verified account
flask verify-user --email USER      # operator verification fallback
flask purge-auth-data               # remove expired tokens and idle counters
```

Production configuration validation now requires:

- `SECRET_KEY` of at least 32 characters and not a known placeholder
- `APP_BASE_URL` beginning with `https://`
- A real `SMTP_HOST` unless `MAIL_SUPPRESS_SEND=1`
- A valid SMTP port, and not both TLS and SSL at once

`.env.example` documents all new settings. No real secret is committed.

## Verification results

### Automated suite

Command:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Result: **198/198 tests passed.**

| File | Tests |
|---|---|
| `test_phase1_smoke.py` | 7 |
| `test_phase2_models.py` | 9 |
| `test_phase2_mysql.py` | 4 |
| `test_phase3_auth.py` | 39 |
| `test_phase3_mysql.py` | 4 |
| `test_phase4_domain.py` | 32 |
| `test_phase5_frontend_contract.py` | 13 |
| `test_phase6_auth_security.py` | 29 |
| `test_phase6_frontend_contract.py` | 13 |
| `test_phase6_media.py` | 26 |
| `test_phase6_media_frontend_contract.py` | 8 |
| `test_phase6_mysql.py` | 6 |
| `test_phase6_notifications.py` | 8 |

The Phase 6 backend tests cover:

- Registration creates an unverified account and a hashed token
- Verification marks the mailbox and the token is single-use
- Expired tokens and wrong-purpose tokens are rejected without consuming
- Resend rotates earlier links and does not reveal account state
- Verification and forgot-password throttles return `Retry-After`
- Reset changes the password, verifies the mailbox, revokes sessions, and
  invalidates outstanding links
- Weak passwords do not consume a reset token
- Five failed logins lock the account; the next attempt returns `429`
- A successful login clears failed-email counters
- IP limits apply across different account names
- Disabled throttling writes no counters
- Throttle keys are scoped 64-character digests, not raw emails
- CLI verification and cleanup commands behave safely
- Production rejects weak secrets, non-HTTPS base URLs, missing SMTP, invalid
  ports, and simultaneous TLS and SSL

The frontend contract tests cover:

- All 26 new translation keys exist in all five languages
- The API client exposes every Phase 6 method and endpoint
- Recovery and verification panels exist in the account dialog
- Email links use fragments and are removed before use
- No reset token is kept in `localStorage`, `sessionStorage`, or the API client
- Boot order restores the session before processing auth links
- `hashchange` and `popstate` handle links without losing tokens
- Password confirmation, the 12-character hint, and `new-password` autocomplete
- Rate-limit copy contains no email address
- Verified/unverified state is visible
- The sign-in panel renders notices after a reset
- Phase 5 loader, certificate, asset order, and styling remain intact

The MySQL tests verify the new tables, constraints, cascades, throttling, and
the complete verification/login/reset flow on the real `foodbridge_test`
database.

The Stage 3 notification tests verify:

- Donation-published, new-request, approved, rejected, superseded, and
  collection-receipt messages reach the correct accounts
- Subjects and bodies contain the right listing/request ids, food, quantity,
  pickup, and status details
- HTML escapes user-supplied request notes
- Delivery failures leave the database change committed and log no email
  address or message body
- Disabled notifications send nothing
- Failed or unauthenticated actions send nothing
- Seeded records without linked accounts are skipped
- The same eight tests also pass against MySQL

### Browser QA

A dedicated Chrome run through Playwright exercised the live development
server on MySQL.

Result: **20/20 Phase 6 checks passed.**

- Loader dismissal and the Sharon Rose certificate signatory
- Registration signs the account in and shows the unverified warning
- Resend shows a notice and sends a fresh link
- Verification removes the token from the URL and updates the account panel
- The verified account can sign out and sign in
- Forgot-password shows a privacy-preserving notice
- A reset link opens the reset form
- Mismatched confirmations are rejected with a field error
- A successful reset returns to sign-in, shows the notice, and the new
  password works
- Login lockout is surfaced without revealing account data
- Telugu labels translate the recovery UI with no raw keys
- The phone layout has no horizontal overflow and the dialog fits the viewport
- No uncaught page exceptions and no unexpected console errors

Screenshots were saved outside the repository at
`C:\Users\vamsi\AppData\Local\Temp\opencode\phase6-screens`.

The 145-check Phase 5 regression suite was rerun after the Stage 3 changes
against the disposable `foodbridge_test` database.

Result: **145/145 browser checks passed.** The run also produced suppressed
outbox messages for a published donation, an approval, a collection receipt,
and a rejection. Subjects and recipients were inspected, then the messages were
removed and the test database was restored to its verified baseline.

Playwright was installed only in the local virtual environment for this QA
run. It is not a runtime dependency and is not listed in `requirements.txt`.

### Session verification log

| Session | Work | Verified result |
|---|---|---|
| 1 | Backup, restore, encryption | Complete dirty-tree backup, MySQL dump restore, Git bundle clone, and AES-256-GCM round trip |
| 2 | Authentication and security audit | No application changes; the then-current suite and 20/20 Phase 6 browser checks passed |
| 3 | Main-website audit on `foodbridge_test` | 145/145 browser checks passed; generated data was removed and the baseline restored |
| 4 | Domain-event notifications | 198/198 automated tests, including 8/8 notification tests on MySQL; 145/145 browser checks; outbox messages inspected; test database restored |
| 5 | Free-host deployment preparation | alwaysdata Free runbook and environment template; WSGI `application` alias; MariaDB-portable collation; 198/198 automated tests; 46/46 production smoke checks; all five migrations applied from an empty schema; Linux CPython 3.14 wheels verified; test database restored |

### Deployment preparation

- **Host:** alwaysdata Free was selected after checking MySQL availability,
  Python WSGI support, package installation, outbound access, TLS, and disk.
- **Production configuration:** 46/46 read-only checks passed with
  `FLASK_ENV=production`, a strong `SECRET_KEY`, an HTTPS base URL, trusted
  proxy headers, suppressed mail, local-media opt-in, and MySQL.
- **Schema:** all model and migration table options use
  `utf8mb4_unicode_ci`. MariaDB DDL and offline migration SQL compiled without
  the MySQL 8-only collation.
- **Migration chain:** all five revisions applied from an empty
  `foodbridge_test` schema to `e9a1b7c3d5f2`; all eight application tables
  reported `utf8mb4_unicode_ci`.
- **Dependencies:** every runtime requirement resolved from Linux CPython 3.14
  `manylinux2014_x86_64` wheels, so the host needs no compiler.
- **Live MariaDB caveat:** the portable MariaDB server binary is blocked by the
  local Application Control policy. The migration chain was executed on MySQL
  8, and MariaDB-specific SQL was compiled for the MariaDB dialect. The first
  alwaysdata `db upgrade` is the live MariaDB execution check.
- **Cleanup:** `foodbridge_test` was restored to the verified baseline after
  every run.

### Syntax checks

```text
node --check script.js      passed
node --check api.js         passed
python compileall           passed
```

### Migration and database status

- `foodbridge_test` and the development `foodbridge` database are at revision
  `e9a1b7c3d5f2`. That migration adds the food-photo columns, but no cloud
  storage provider is configured or activated.
- `flask db-check` reports MySQL 26.10.0, `utf8mb4`, and these tables:

```text
alembic_version, auth_throttles, auth_tokens, donations,
food_requests, ngo_connections, ngos, users, volunteers
```

The Session 1 backup dump restored into `foodbridge_test` at revision
`e9a1b7c3d5f2` with exact baseline counts: users `0`, ngos `6`, donations `12`,
food requests `5`, volunteers `6`, NGO connections `1`, tokens `0`, and
throttles `0`.

## Security verification

- Passwords remain Werkzeug scrypt hashes.
- Verification and reset tokens are never stored in plaintext.
- Tokens are single-use, purpose-bound, expiring, and rotated on resend.
- A password reset increments `auth_version`, so older sessions stop working.
- Login failures do not distinguish an unknown email from a wrong password.
- Forgot-password and resend responses are identical for unknown, verified,
  and unverified accounts.
- Rate-limit keys are keyed HMAC digests; raw email addresses are not stored.
- `Retry-After` is returned for blocked actions.
- Email tokens travel in URL fragments and are removed from history before the
  API call.
- SMTP failures do not expose configuration or tokens.
- Production refuses non-HTTPS base URLs and placeholder secrets.
- Session cookies remain HttpOnly and SameSite=Lax; production adds Secure.
- CSRF protection still covers every unsafe request.
- Public domain responses still redact contact numbers and phone numbers.

## Stage 2–5 status and decisions

The owner approved these no-cost targets. Accounts and credentials still need
to be created by the owner before the production paths can be enabled.

### Stage 2 — Cloud food photos

Target: **Cloudflare R2 free tier**.

Not started. The application still uses category artwork. R2 needs a bucket,
an account ID, an access-key pair, and a public or signed-read strategy.
No images will be stored as database BLOBs. The implementation will use a
provider-neutral storage adapter so development can stay on local disk and
tests can run without network access.

### Stage 3 — Production email notifications

Target: **Brevo free tier**.

Basic domain-event notifications are implemented in `app/notifications.py`:
donation published, new request, approved, rejected, superseded pending request,
request collected, and donation collected. They are tested on SQLite and MySQL
and use the development outbox when delivery is suppressed.

Still pending:

- Brevo SMTP credentials and a verified sender for real inbox delivery.
- Scheduled pickup reminders. These need a daily scheduler plus an idempotency
  marker so a request is not reminded twice; no schema change was made for this
  session.

The existing `smtplib` path supports the Brevo host, port, username, and
password needed for the final step.

### Stage 4 — Optimization

Not started. It will follow the media/email work so caching, image delivery,
query plans, and indexes can be measured against realistic data.

### Stage 5 — Live deployment

Target: **alwaysdata Free** (Python WSGI + MariaDB).

Prepared, not deployed. No hosting account, production database, domain, TLS
certificate, or paid plan has been created, and nothing has been uploaded or
pushed. PythonAnywhere's free tier was rejected because new accounts no longer
include MySQL and external databases require a paid plan. Render Free has no
MySQL, blocks outbound SMTP, and is documented as unsuitable for production.
HelioHost is a no-card fallback but lacks several required Python packages and
can take two hours to reflect WSGI changes.

alwaysdata Free provides MariaDB 10.11/11.4/11.8, Python WSGI, SSH/SFTP, Let's
Encrypt, and a free `alwaysdata.net` subdomain at €0/month. The owner must
complete a one-time $0 card validation, and the free plan is for
non-commercial use. The 1 GB disk, 256 MB RAM, and 1/4 CPU limits fit this
application; it needs no Docker, Redis, or always-on background service.

Deployment preparation completed:

- `docs/DEPLOYMENT.md` is the owner runbook for account, database, SSH,
  release upload, environment, migration, WSGI site, smoke test, Brevo, and
  rollback.
- `deploy/alwaysdata/env.production.example` is the production environment
  template. It contains placeholders only; the real `.env` is ignored by Git.
- `wsgi.py` exposes both `app` and the conventional `application` callable.
- The schema now uses the portable `utf8mb4_unicode_ci` collation on every
  table. The previous `utf8mb4_0900_ai_ci` value is MySQL 8-only and would
  have failed on alwaysdata's MariaDB.
- All five migrations ran from an empty schema to `e9a1b7c3d5f2`, and the
  application tables reported `utf8mb4_unicode_ci`.
- The production configuration passed 46/46 read-only smoke checks against
  `foodbridge_test`, and the full suite passed 198/198.
- All runtime requirements resolved from Linux CPython 3.14
  `manylinux2014_x86_64` wheels.

Still required: the owner's hosting/database/SSH/Brevo accounts, the steward
email address, a fresh backup, and explicit permission to upload, migrate, and
launch. The first `db upgrade` on alwaysdata is the live MariaDB execution
check. Custom domains and paid plans will not be purchased without explicit
approval.

### Administrator account

The development database currently has no administrator account. Creating the
community steward requires the owner's chosen email address and a password
entered interactively; no credentials should be invented or posted in logs.

```powershell
.\.venv\Scripts\python.exe -m flask --app run.py create-user --role admin
```

## Backup and repository status

- The pre-Phase 6 verified backup remains at
  `C:\Users\vamsi\FoodBridge-Backups\20261206-144513`.
- The newest Phase 6 Session 1 backup is at
  `C:\Users\vamsi\FoodBridge-Backups\20261207-174407`. It contains the complete
  dirty working tree, a PyMySQL logical MySQL dump, a Git history bundle, the
  dependency snapshot, and manifest hashes. The dump restored into
  `foodbridge_test` at revision `e9a1b7c3d5f2` with the exact baseline counts.
- Its AES-256-GCM encrypted copy is at
  `C:\Users\vamsi\FoodBridge-Backups\20261207-174407-encrypted`. A full
  decrypt/extract/hash round trip passed. The preserved DPAPI-protected key is
  `C:\Users\vamsi\FoodBridge-Backups\keys\20261206-153317.key.dpapi`.
- The key is protected for the current Windows account only. It must be
  exported to a password manager, and the encrypted archive moved to separate
  offline media, before it can be relied on as an off-machine backup.
- The Stage 3 notification module, the Stage 5 deployment artifacts, and the
  MariaDB collation change were added after this backup. Create a fresh backup
  before deployment.
- No Git commit was made for Phase 6. The last repository commit remains
  `274b460 First website upload`.
- The working tree contains the Phase 1–6 application, migrations, tests, and
  documentation.
