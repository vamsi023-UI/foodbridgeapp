# FoodBridge — Food Waste & Donation Platform

**Vintage Edition · A VTU Community Project**

**Original Creator & Lead Developer: Sharon Rose**

FoodBridge is a responsive community food-rescue web app that connects food donors, NGOs, and volunteers. Surplus food can be listed, requested, reserved, collected, and tracked so that good food reaches a shared table instead of being wasted. The interface can be read in **English, Telugu, Kannada, Tamil, or Hindi**, and every collected donation unlocks a printable **Certificate of Rescue**.

The application is now **database-backed**. The existing HTML, CSS, and vanilla JavaScript interface loads domain data from a Flask REST API and stores it in MySQL through SQLAlchemy. For local development Flask serves the frontend; for deployment the same static files can be published on GitHub Pages and call the separately deployed HTTPS Flask backend with credentialed exact-origin CORS and a configured API base URL. Public visitors can browse the catalogue, nearby food, NGO partners, the volunteer roster, and the request board. Signing in is required for donations, requests, connections, and volunteer changes.

Phase 5 completed the frontend/backend integration and added dynamic account greetings, action-level loading states, authentication-transition resilience, and partial-refresh preservation. The verified implementation record is in [docs/PHASE5.md](docs/PHASE5.md).

Phase 6 Stage 1 adds email verification, forgot/reset password, single-use hashed tokens, database-backed login throttling, session revocation, and SMTP delivery with a safe development outbox. Stage 3 adds best-effort workflow emails for donations and food requests. All **222 automated tests** and the **145-check browser regression** pass. The static GitHub Pages frontend can now call a separately deployed HTTPS Flask API: `api.js` resolves the backend URL from `index.html`'s `foodbridge-api-base` meta tag, sends credentialed requests, and fails with clear configuration or network messages, while the backend enforces exact-origin CORS, Origin checks, and cross-site secure cookies. Stage 5 has a tested free-deployment runbook for alwaysdata Free (Python WSGI + MariaDB), including a 46/46 production-configuration smoke test, but no hosting account or live backend exists yet and the `foodbridge-api-base` value is intentionally empty until the owner deploys one. Cloud food photos, scheduled pickup reminders, optimization, and the live launch remain staged behind provider approval and connection details. See [docs/PHASE6.md](docs/PHASE6.md) and [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

---

## 1. Project Details

| Item | Details |
|---|---|
| Project title | FoodBridge — Food Waste & Donation Platform |
| Application name | FoodBridge |
| Original creator & lead developer | Sharon Rose |
| Edition | Vintage Edition |
| Project type | Full-stack community web application |
| Front end | HTML5, CSS3, vanilla JavaScript (ES6+) |
| Backend | Flask 3.1, Flask-SQLAlchemy, Flask-Migrate |
| Database | MySQL 8 or MariaDB 10.11+/11.x (SQLite fallback for local development and tests) |
| Authentication | Flask-Login sessions, Flask-WTF CSRF, email verification, password reset, database-backed throttling |
| Email delivery | SMTP through Python `smtplib`; authentication and workflow emails; development outbox when suppressed |
| External APIs | None required at runtime; cloud storage and production email provider credentials are pending approval |
| Deployment entry point | `wsgi.py` (`app` and `application`) for a WSGI server; static frontend on GitHub Pages calling the HTTPS API |

---

## 2. Description

FoodBridge is a coordination platform for surplus food. Households, restaurants, bakeries, market vendors, and event organisers can list food that is safe to share. Nearby NGOs can request a listing, and volunteers can support pickup and delivery. A dashboard, catalogue, nearby map, NGO request board, volunteer register, and donation tracker give the community steward a complete view of the journey from surplus to a shared table.

The interface keeps its vintage editorial style: aged cream paper, sage and olive accents, coffee-brown ink, muted gold details, serif headings, letterpress labels, double-rule frames, and a circular community-pantry stamp. The circular **VS** loading screen is preserved.

Accounts add a thin layer of coordination without changing the visual language:

- **Donors** manage the donations they create.
- **NGO accounts** request food for their linked organisation and collect assigned pickups.
- **Volunteers** maintain their own roster profile.
- **The community steward** is the administrator and can manage any record, connection, or request.
- **Public visitors** can read the community data, with private contact details removed.

---

## 3. Problem Statement

Large quantities of safe, edible food are thrown away every day by households, restaurants, markets, and events, while nearby shelters and community kitchens continue to face food insecurity. The gap is usually not a lack of food — it is the lack of a simple bridge between people with surplus and organisations that can distribute it quickly. FoodBridge provides that bridge with one place to list, request, approve, collect, and track surplus food.

---

## 4. Objectives

1. Let donors list surplus food with quantity, category, pickup details, and freshness timing.
2. Help NGOs discover available food and submit requests.
3. Give the community steward a clear approve, reject, and collect workflow.
4. Connect volunteers with pickup and delivery support.
5. Show nearby available food using GPS, with a Bengaluru city-centre demo fallback.
6. Track every donation through Available, Reserved, and Collected.
7. Persist domain data in a shared database so it survives refreshes and is visible across devices and accounts.
8. Provide sign-in, role-based permissions, and private contact details without changing the existing interface.
9. Make the interface accessible in five languages: English, Telugu, Kannada, Tamil, and Hindi.
10. Measure the rescue impact in meals, kilograms, and avoided CO₂e.
11. Reward completed rescues with a printable Certificate of Rescue.
12. Encourage food rescue, community sharing, and reduced food waste.

---

## 5. Features

### Accounts and permissions

- Public browsing remains available for every read view.
- The profile chip opens a minimal account panel in the existing modal style.
- Sign in, create a donor, NGO, or volunteer account, and sign out.
- Registration signs the new account in automatically and sends a verification link.
- The account panel shows the linked NGO or volunteer profile when one exists.
- Unverified accounts see a reminder with a **resend verification** action.
- **Forgot password** sends a single-use, one-hour reset link; a reset revokes older sessions and verifies the mailbox.
- Verification and reset links carry their token in the URL fragment, so it is never sent to the server or included in asset requests.
- Repeated failures are throttled per account and per IP with a `Retry-After` response.
- Every domain write requires authentication.
- The server checks ownership and role permissions even if the interface is bypassed.
- Donation contact numbers and volunteer phone numbers are redacted from public responses.

### Dashboard

- Live totals for donations, available food, completed donations, and active volunteers.
- Vintage masthead, community-pantry stamp, and recent donation cards.
- **Rescue ledger** showing estimated meals shared, kilograms rescued, kilograms of CO₂e avoided, and completed pickups.
- Quick actions and a pickup impact counter.
- Notification centre for pending requests, expiring food, active volunteers, and partner NGOs.

### Food Donations

- Donation catalogue with category artwork and mounted-print card frames.
- **Rubber-stamp status badges** (Available / Reserved / Collected) tilted over each card's artwork.
- Add, edit, and delete donations with confirmation. Creating, editing, and deleting require sign-in.
- Donors can change their own listings; the community steward can change any listing.
- Search by food, donor, category, pickup location, description, ID, or contact number.
- Filter by category and status (`Available`, `Reserved`, `Collected`).
- Result counts, clear filters, and a friendly empty state.
- Freshness indicator based on preparation and expiry time.
- **Certificate of Rescue** action on every collected donation.

### Donate Food

- Validated form for food name, donor, category, quantity, preparation date/time, expiry time, pickup location, contact number, and description.
- Edit mode that preserves the existing ID and status.
- Success panel and toast confirmation.
- Food-safety guidance and a three-step explainer.
- The form is visible to everyone, but saving requires sign-in.

### Find Nearby Food

- Browser GPS with a Bengaluru city-centre fallback.
- Haversine distance calculation, nearest-first list, and radius filter.
- Category filter and a hand-drawn local map with food pins.
- “Use demo centre” reset.

### NGO Connections

- Six sample NGO partners with focus areas, needs, response times, and distance.
- The community steward can connect or disconnect partners.
- A linked NGO account can request an available donation.
- Request board with Approve, Reject, and Mark collected actions.
- Donation owners and the community steward can review requests for their listings.
- Approving reserves the donation and declines competing pending requests.

### Volunteer Management

- Volunteer register with active/paused status.
- Public roster with phone numbers kept private.
- Signed-in users can register a volunteer profile, which is linked to their account.
- Volunteers can pause or reactivate their own profile; the community steward can manage any profile.
- Active volunteers, total crew, and pickups-supported metrics.

### Donation Tracking

- Available / Reserved / Collected counts and a completion-rate meter.
- Full donation ledger with status filters.
- Request or collect shortcuts.
- Certificate shortcut for collected records.

### Language Switcher

- Five built-in languages: **English, తెలుగు (Telugu), ಕನ್ನಡ (Kannada), தமிழ் (Tamil), and हिंदी (Hindi)**.
- Globe selector in the top bar, next to the search field.
- Translates navigation, headings, forms, buttons, filters, validation messages, toasts, statuses, the rescue ledger, the account panel, and the certificate.
- Remembers the chosen language in `localStorage` (`foodbridge_lang_v1`) and updates the page `<html lang>` attribute.
- Proper Indic script typography: uppercase and letter-spacing effects are relaxed so Telugu, Kannada, Tamil, and Hindi labels remain readable.

### Certificate of Rescue

- Opens from a collected donation card or a collected tracking row.
- Vintage certificate sheet with double-rule frame, circular seal, donation details, and the existing **Sharon Rose / Community Steward** signature.
- Unique serial in the form `CERT-2026-FD-1048`.
- **Print certificate** uses a dedicated print stylesheet that prints only the certificate on an A4 landscape page.
- Fully translated along with the rest of the interface.

### General

- Toast notifications for success, information, and errors.
- Accessible labels, visible focus styles, and keyboard-friendly account and confirmation dialogs.
- Keyboard support: `/` focuses search; `Esc` closes overlays.
- Hash navigation (`#dashboard`, `#donations`, etc.).
- Responsive layout for desktop, tablet, and mobile.
- No console errors on first load.
- All names, food, NGO, and volunteer sample data remain in English; UI chrome is translated.
- Creator showcase: a professional footer credit across every view, an About section on the dashboard, a subtle credit on sign-in and registration, and a styled credit on the VS loading screen for **Sharon Rose — Creator & Lead Developer**. No external or portfolio links are included.

---

## 6. Technologies Used

- **HTML5** — semantic structure, forms, and dialogs.
- **CSS3** — custom properties, grid, flexbox, media queries, animations, paper texture, and vintage ornaments.
- **JavaScript (ES6+)** — state, rendering, validation, filters, Geolocation API, and event handling.
- **Flask 3.1** — application factory, blueprints, CLI commands, and frontend serving.
- **Flask-SQLAlchemy and SQLAlchemy** — models, relationships, and database access.
- **Flask-Migrate and Alembic** — versioned schema migrations.
- **Flask-Login** — session-based authentication.
- **Flask-WTF** — CSRF protection.
- **Python `secrets` and `hmac`** — random single-use tokens and keyed token/throttle digests.
- **Python `smtplib`** — transactional authentication email without a third-party package.
- **PyMySQL and cryptography** — MySQL connectivity.
- **python-dotenv** — local environment configuration.
- **email-validator** — account email validation.
- **MySQL 8** — shared application database; SQLite is used for local development and automated tests.
- **Browser Geolocation API** — optional nearby search.
- **SVG** — icons, logo, and the illustrated local map.
- **unittest** — automated backend, frontend-contract, and MySQL integration tests.
- **Playwright** — local browser QA only; not required at runtime.
- **No frontend framework or build step.** Cloud storage and production SMTP are optional/pending configuration.

---

## 7. Architecture

```text
Browser
  GitHub Pages static frontend (https://vamsi023-ui.github.io/foodbridgeapp/)
  or Flask-served frontend during local development
    index.html + style.css
    script.js   (state, rendering, validation, interactions)
    api.js      (fetch, credentialed cookies, CSRF, JSON envelopes, errors)
          |
          |  HTTPS /api/v1  (credentialed cross-origin requests from Pages)
          v
  Flask REST API (separate HTTPS origin, e.g. alwaysdata)
    exact-origin CORS allowlist + Origin check
    auth blueprint (sessions, verification, reset, throttling)
    domain blueprint
    CLI commands
    Flask-Login + Flask-WTF
    token/throttle services + SMTP client
          |
          v
  SQLAlchemy models and migrations
          |
          v
  MySQL 8 / MariaDB  (SQLite for local development and tests)
          |
          +--> SMTP provider (production)
               instance/outbox (development when mail is suppressed)
```

- **Deployment shape:** the static frontend is published from this repository on
  GitHub Pages, and the Flask REST backend runs separately over HTTPS (target:
  alwaysdata Free). During local development Flask can still serve the frontend
  from the project root.
- **API address:** `index.html` declares
  `<meta name="foodbridge-api-base" content="...">`. Set it to the deployed
  HTTPS backend origin (for example `https://<account>.alwaysdata.net`; `/api/v1`
  is appended automatically if no path is given). Optional runtime override:
  `window.FOODBRIDGE_CONFIG = { apiBaseUrl: 'https://...' }`. Leave it empty
  when Flask serves the page directly; local development falls back to
  `/api/v1`. On a `*.github.io` host an empty or invalid value fails with a
  clear configuration message instead of a generic 404.
- **Cross-origin rules:** `api.js` sends `credentials: 'include'`. Production
  sets `CORS_ALLOWED_ORIGINS` (default `https://vamsi023-ui.github.io`) to exact
  origins only - wildcards, paths, credentials, queries, and fragments are
  rejected at startup. State-changing API requests must pass both the CSRF
  token check and the exact-origin check; production disables Flask-WTF's
  same-origin `Referer` comparison because the valid frontend `Referer` is on a
  different host.
- `index.html` loads `api.js` before `script.js`.
- Public reads are available without an account. Domain writes require a signed-in session and a CSRF token.
- The frontend uses permission flags to show or hide actions, but the backend checks every write independently.
- Database changes are applied through Alembic migrations. Tables are never created automatically at startup.

---

## 8. Project Structure

```text
FoodBridge/
├── app/                  # Flask app factory, auth, domain APIs, models, CLI
├── migrations/           # Alembic migration history
├── tests/                # unittest suite, including optional MySQL tests
├── docs/                 # Phase 2–6 implementation and verification notes
├── images/               # Food category artwork
├── instance/             # Local fallback database and mail outbox (gitignored)
├── index.html            # Screens, forms, modals, and shared markup
├── style.css             # Vintage theme, components, responsive rules
├── script.js             # State, rendering, API integration, interactions
├── api.js                # Configurable same-origin/cross-origin API client
├── run.py                # Development entry point
├── wsgi.py               # WSGI entry point for production servers
├── requirements.txt      # Python dependencies
├── .env.example          # Environment template; copy to .env
├── README.md             # This documentation
└── HOW-TO-COPY.txt       # Legacy copy/paste notes
```

The `.txt` copies (`index.html.txt`, `style.css.txt`, `script.js.txt`) are
legacy snapshots from the frontend-only edition. They are not used by the
Flask application and may not include the API integration. Do not overwrite
the live files with them.

---

## 9. Setup

### Prerequisites

- Python 3.11 or newer (tested with Python 3.14)
- MySQL 8, or SQLite for a quick local start
- PowerShell examples below; adapt the activation command for your shell

### 1. Create and activate a virtual environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 2. Install dependencies

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 3. Configure the environment

```powershell
Copy-Item .env.example .env
```

Edit `.env`:

- Set a long random `SECRET_KEY` (at least 32 characters).
- Set `DATABASE_URL` to the MySQL application database.
- Optionally set `TEST_MYSQL_URL` for MySQL integration tests.
- Set `APP_BASE_URL` to the public frontend URL used in verification,
  password-reset, and notification email links. Development defaults to
  `http://127.0.0.1:5000`; production must use `https://`. For the GitHub
  Pages deployment use `https://vamsi023-ui.github.io/foodbridgeapp`.
- Set `CORS_ALLOWED_ORIGINS` to exact frontend origins allowed to call the API
  with credentials (comma-separated, no paths or wildcards). Production
  defaults to `https://vamsi023-ui.github.io`; same-origin Flask requests are
  always allowed. Do not use `*`.
- Set the `<meta name="foodbridge-api-base" content="...">` value in
  `index.html` to the deployed HTTPS backend origin when the frontend is served
  from GitHub Pages. Leave it empty for Flask-served local development.
- Leave `MAIL_SUPPRESS_SEND=1` for development. Messages are written to
  `instance/outbox` instead of being sent.
- For real email, set `MAIL_FROM`, `SMTP_HOST`, `SMTP_PORT`, and the SMTP
  credentials. Use STARTTLS or implicit TLS, not both.
- Leave `EMAIL_NOTIFICATIONS_ENABLED=1` for workflow emails, or set it to `0`
  to disable donation/request notifications without affecting account email.
- Token lifetimes and throttle limits have safe defaults and can be overridden
  with the documented variables.
- Keep `.env` out of version control. Never commit real credentials.

If `DATABASE_URL` is not set, development falls back to
`instance/foodbridge_dev.sqlite3`.

### 4. Apply migrations and seed sample data

```powershell
.\.venv\Scripts\python.exe -m flask --app run.py db upgrade
.\.venv\Scripts\python.exe -m flask --app run.py seed
.\.venv\Scripts\python.exe -m flask --app run.py db-check
```

The seed command inserts missing sample rows and never overwrites existing
records. `db-check` shows the database, migration revision, tables, ownership
columns, unique links, and foreign-key rules.

### 5. Create accounts

Create the community steward:

```powershell
.\.venv\Scripts\python.exe -m flask --app run.py create-user --role admin
```

The command prompts for email, full name, and password. Passwords are hidden
and never accepted as command-line arguments. CLI-created accounts are marked
email-verified because an operator already established them.

If a web-registered account cannot receive its verification email, an operator
can verify it directly:

```powershell
.\.venv\Scripts\python.exe -m flask --app run.py verify-user --email user@example.com
```

Create an NGO account, then link it to a verified partner:

```powershell
.\.venv\Scripts\python.exe -m flask --app run.py create-user --role ngo
.\.venv\Scripts\python.exe -m flask --app run.py link-ngo --email ngo@example.com --ngo-id greenplate
```

Donors and volunteers can also register from the account panel. A volunteer
creates their roster profile after signing in.

### 6. Run the application

```powershell
.\.venv\Scripts\python.exe run.py
```

Open `http://127.0.0.1:5000`.

For the Flask CLI development server:

```powershell
.\.venv\Scripts\python.exe -m flask --app run.py run
```

### 7. Production

Production requires a strong `SECRET_KEY` (at least 32 characters), a
`DATABASE_URL` using `mysql+pymysql://`, and an `APP_BASE_URL` beginning with
`https://`. Real email delivery also requires `SMTP_HOST` and valid SMTP
settings unless `MAIL_SUPPRESS_SEND=1` is explicitly set for an isolated
staging environment. The application refuses to start with placeholder
secrets, a non-HTTPS base URL, an invalid SMTP port, TLS and SSL enabled
together, or a `CORS_ALLOWED_ORIGINS` entry that is not an exact `https://`
origin (wildcards are rejected).

Use a WSGI server with `wsgi.py`, which exposes both `app` and the conventional
`application` callable. Terminate TLS at the proxy, keep `.env` private, and set
`TRUST_PROXY_HEADERS=1` only when a trusted proxy overwrites
`X-Forwarded-For` and reports the external HTTPS scheme.

For the split deployment, the static frontend stays on GitHub Pages
(`https://vamsi023-ui.github.io/foodbridgeapp/`) and the Flask API runs on a
separate HTTPS origin (target: **alwaysdata Free**, Python WSGI + MariaDB):

1. Set `APP_BASE_URL=https://vamsi023-ui.github.io/foodbridgeapp` so email links
   open the frontend.
2. Keep `CORS_ALLOWED_ORIGINS=https://vamsi023-ui.github.io` (the code default)
   or the exact origin of the deployed frontend.
3. Set `<meta name="foodbridge-api-base" content="https://<account>.alwaysdata.net">`
   in `index.html` and publish the updated static files to GitHub Pages.
4. Enable HTTPS on the backend. Production cookies are `HttpOnly`, `Secure`,
   `SameSite=None`, and `Partitioned`, and `api.js` uses
   `credentials: 'include'` so the session survives credentialed cross-origin
   requests where the browser permits third-party cookies.

Cross-origin sessions rely on third-party cookie support. Chromium-based
browsers support partitioned cookies (`Partitioned`); Firefox and Safari may
block third-party cookies by default, which would prevent login persistence
from the GitHub Pages origin. Validate sign-in live in each target browser
after deployment and see the caveat in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

The full owner runbook is [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md), and the
production environment template is
`deploy/alwaysdata/env.production.example`. No hosting account or live
deployment has been created. The schema uses the portable `utf8mb4_unicode_ci`
collation so the same migrations run on MySQL 8 and MariaDB; the offline
migration SQL and a from-scratch migration chain were verified locally.

---

## 10. Accounts and Permissions

| Capability | Public | Donor | NGO | Volunteer | Admin |
|---|---|---|---|---|---|
| Read donations, requests, NGOs, volunteers | Yes, redacted | Yes | Yes | Yes | Yes |
| Create a donation | No | Yes | Yes | Yes | Yes |
| Edit or delete a donation | No | Own | Own | Own | Any |
| Approve or reject a request | No | Own donation | Own donation | Own donation | Any |
| Collect a reserved donation or approved request | No | Own donation | Assigned NGO | Own donation | Any |
| Request food | No | No | Linked NGO | No | Any NGO |
| Connect or disconnect NGOs | No | No | No | No | Yes |
| Create a volunteer profile | No | Yes | Yes | Yes | Yes |
| Pause or reactivate a volunteer | No | Own linked profile | Own linked profile | Own linked profile | Any |
| View a donation contact number | No | Own | Assigned NGO | Own | Any |
| View a volunteer phone number | No | Own linked profile | Own linked profile | Own linked profile | Any |

- The administrator is the **community steward**.
- NGO accounts are linked only by an administrator through `flask link-ngo`.
- A volunteer profile is linked to the signed-in account that creates it.
- Admin-created volunteer profiles remain unlinked so the steward can manage
  the sample roster or create profiles on behalf of volunteers.
- The backend remains authoritative for every permission check.

Detailed API and permission rules are in [docs/PHASE4.md](docs/PHASE4.md).
The Phase 5 completion record is in [docs/PHASE5.md](docs/PHASE5.md), the
Phase 6 security/deployment record is in [docs/PHASE6.md](docs/PHASE6.md), and
the free-host runbook is in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

---

## 11. How to Use

1. **Dashboard** — review statistics, the rescue ledger, recent donations, and quick actions.
2. **Account** — click the profile chip to sign in, register, or sign out. The panel shows a linked NGO or volunteer profile when present.
3. **Donate Food** — sign in, submit a listing, and it receives an `FD-####` ID and `Available` status.
4. **Food Donations** — search, filter, edit, or delete listings. Owners manage their own listings; the community steward can manage any listing. Collected cards carry a certificate button.
5. **NGO Connections** — the steward connects partners. A linked NGO account submits requests. Donation owners and the steward approve or reject them, then mark approved pickups collected.
6. **Find Nearby Food** — use GPS or the demo centre, choose radius and category, and request the nearest pickup.
7. **Volunteer Management** — sign in to register a volunteer profile, or pause/reactivate your own profile. The steward can manage any profile.
8. **Donation Tracking** — filter the ledger, complete reserved pickups, or open a certificate for a collected record.
9. **Language** — choose English, Telugu, Kannada, Tamil, or Hindi from the globe selector. The choice is remembered in the browser.
10. **Certificate of Rescue** — open a collected donation and choose **Certificate**, then **Print certificate**. Use the browser print dialog to print or save as PDF.

```text
Donation: Available → Reserved → Collected
Request:  Pending   → Approved → Collected
                    ↘ Rejected
```

Approving a request reserves the donation. Marking it collected completes both
the request and the donation.

---

## 12. API Overview

Default base path: `/api/v1`. When the frontend is hosted statically on GitHub
Pages, `api.js` resolves the API base from the
`<meta name="foodbridge-api-base">` tag in `index.html` (or
`window.FOODBRIDGE_CONFIG.apiBaseUrl`) and sends every request with
`credentials: 'include'`.

| Group | Endpoints | Access |
|---|---|---|
| Authentication | `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`, `GET /auth/csrf`, `POST /auth/verify-email`, `POST /auth/resend-verification`, `POST /auth/forgot-password`, `POST /auth/reset-password` | Public except logout and current user; the newer email flows are public and throttled |
| Donations | `GET /donations`, `GET /donations/<id>`, `POST /donations`, `PATCH /donations/<id>`, `DELETE /donations/<id>`, `POST /donations/<id>/collect` | Reads public; writes authenticated and ownership-aware |
| Requests | `GET /requests`, `GET /requests/<id>`, `POST /requests`, `POST /requests/<id>/approve`, `POST /requests/<id>/reject`, `POST /requests/<id>/collect` | Reads public; writes authenticated and role-aware |
| NGOs and connections | `GET /ngos`, `GET /ngos/<id>`, `GET /connections`, `POST /connections`, `DELETE /connections/<ngo_id>` | Reads public; connection changes admin-only |
| Volunteers | `GET /volunteers`, `GET /volunteers/<id>`, `POST /volunteers`, `PATCH /volunteers/<id>` | Reads public with phone redacted; writes authenticated and ownership-aware |
| Health | `GET /health` | Public |

Unsafe methods require a CSRF token in the `X-CSRFToken` header. The frontend
client fetches and caches the token and retries once if it expires.

Cross-origin access is restricted to the exact origins in
`CORS_ALLOWED_ORIGINS`. Preflight `OPTIONS` requests are answered only for an
allowed `Origin` and the expected methods/headers; credentialed responses carry
`Access-Control-Allow-Origin` for that exact origin and
`Access-Control-Allow-Credentials: true`. Unsafe API requests from a foreign
browser origin are rejected with `403 ORIGIN_NOT_ALLOWED`, including in
production where Flask-WTF's same-origin `Referer` check is disabled in favor
of the CSRF token plus this Origin check.

Successful responses use `{"ok": true, ...}`. Errors use a consistent envelope
with a code, message, status, and optional field errors.

See [docs/PHASE4.md](docs/PHASE4.md) for the complete endpoint, validation,
redaction, and permission reference.

---

## 13. Database and Migrations

Main tables:

- `users`
- `ngos`
- `donations`
- `food_requests`
- `volunteers`
- `ngo_connections`
- `auth_tokens`
- `auth_throttles`
- `alembic_version`

Phase 4 adds three nullable ownership columns without creating new tables:

| Table | Column | Rules |
|---|---|---|
| `donations` | `created_by_id` | Indexed foreign key to `users.id`, `ON DELETE SET NULL` |
| `ngos` | `user_id` | Unique foreign key to `users.id`, `ON DELETE SET NULL` |
| `volunteers` | `user_id` | Unique foreign key to `users.id`, `ON DELETE SET NULL` |

Phase 6 adds `users.email_verified_at` and `users.auth_version`, plus the
`auth_tokens` and `auth_throttles` tables. Tokens are stored only as HMAC
digests; throttle keys are keyed digests of normalized emails or IPs. The
current migration chain also includes the Phase 6 food-photo columns.

Migration head:

```text
e9a1b7c3d5f2
```

Useful commands:

```powershell
# Apply all migrations
.\.venv\Scripts\python.exe -m flask --app run.py db upgrade

# Check the current revision and schema
.\.venv\Scripts\python.exe -m flask --app run.py db-check

# Seed missing sample records
.\.venv\Scripts\python.exe -m flask --app run.py seed
```

The seed contains 12 donations, 6 NGOs, 6 volunteers, 5 requests, and 1 NGO
connection. The migration is additive, and existing seeded rows survive
upgrade, downgrade, and re-upgrade.

---

## 14. Data Privacy

- Public donation responses omit `contact_number`.
- Public volunteer responses omit `phone`.
- A donation contact number is visible to the donor who created the listing,
  an administrator, or the NGO assigned to the donation.
- A volunteer phone number is visible to the linked account and administrators.
- Public reads remain available without an account; every domain write requires
  sign-in.
- Session cookies are `HttpOnly` and `SameSite=Lax` in local development.
  Production cookies are `HttpOnly`, `Secure`, `SameSite=None`, and
  `Partitioned` so the GitHub Pages frontend can use a session on the separate
  HTTPS API origin.
- Passwords are stored only as Werkzeug scrypt hashes.
- Verification and reset tokens are stored only as HMAC-SHA256 digests, are
  single-use, purpose-bound, and expire.
- A password reset increments `auth_version`, revoking older sessions.
- Verification and reset links keep tokens in the URL fragment; the frontend
  removes the fragment before calling the API.
- Forgot-password and resend responses do not reveal whether an account
  exists or is already verified.
- Login throttling stores keyed digests instead of raw email addresses.
- CSRF tokens protect every unsafe method; production also rejects unsafe API
  requests whose browser `Origin` is neither same-origin nor in the exact CORS
  allowlist.

The legacy domain keys `foodbridge_donations_v1`,
`foodbridge_requests_v1`, `foodbridge_volunteers_v1`, and
`foodbridge_connections_v1` are intentionally left untouched and are not
imported. Only `foodbridge_lang_v1` remains in active use for the language
preference.

---

## 15. Testing

Run the full automated suite:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The suite contains **222 tests**. The normal run uses in-memory SQLite. When
`TEST_MYSQL_URL` is configured, optional MySQL integration tests also run
against a database whose name ends in `_test`.

Coverage includes:

- Models, constraints, seed data, and CLI commands
- Registration, login, logout, sessions, CSRF, and password hashing
- Public domain reads and private-field redaction
- Donation create, update, delete, collection, and validation
- Request create, approve, reject, collect, duplicate, and state rules
- NGO connection lifecycle and admin-only access
- Volunteer creation, ownership, and pause/reactivation
- Account-to-donation, account-to-NGO, and account-to-volunteer links
- MySQL table, Unicode, unique-email, role-constraint, and seed behavior
- Phase 6 verification, reset, token expiry/single-use/purpose, resend privacy,
  throttling, lockout, session revocation, CLI behavior, and production gates
- Phase 6 table constraints, cascades, and the verification/login/reset flow on
  MySQL
- Workflow-email recipients, subjects, details, HTML escaping, disabled mode,
  skipped missing accounts, and non-fatal delivery failure on SQLite and MySQL
- Frontend asset order, storage policy, loader markup, navigation, certificate,
  API coverage, translations, busy states, auth resilience, and partial-refresh
  behavior
- Fragment-link handling, `hashchange`/`popstate` routing, password confirmation,
  rate-limit copy, and the verified/unverified account state
- Cross-origin deployment configuration: exact-origin CORS allow/deny,
  preflight methods/headers, credentialed response headers on success and error
  envelopes, unsafe-request `Origin` rejection, production `SameSite=None;
  Secure; HttpOnly; Partitioned` cookies, `CORS_ALLOWED_ORIGINS` validation,
  and cross-origin CSRF/login/register/logout behavior with HTTPS referrers
- Frontend API base validation and error mapping (`API_NOT_CONFIGURED`,
  `API_CONFIG_INVALID`, `API_NOT_FOUND`, `NETWORK_ERROR`), CSRF token rotation
  and retry, `credentials: 'include'`, loading labels/spinners, and all five
  languages for new account status strings; exercised by a Node.js VM harness
  against the real `api.js` when Node is available
- Account form retry behavior clears the previous form-level error before the
  loading spinner starts; verified by a headless Edge cross-origin browser QA
  pass (18/18 checks) covering seeded loads, missing fields, wrong credentials,
  duplicate email, loading labels/spinners, registration, session restore, and
  sign-out
- Creator showcase: the required footer wording across every SPA view, the
  dashboard About section, the five-language sign-in/registration credit, the
  loader credit preserving the VS emblem and animations, and the README credit
  for Sharon Rose, with no external personal links

The Phase 5 baseline of **145 browser checks** covered the loader, public
views, language persistence, account flows, validation, CRUD, NGO requests,
admin actions, volunteer ownership, refresh persistence, public redaction,
mobile layout, console state, and failed requests. The same 145-check suite was
rerun after the Phase 6 Stage 3 email changes and passed **145/145** against
`foodbridge_test`. A dedicated Phase 6 browser
pass then ran **20 checks** against the live development server on MySQL,
covering registration, verification, resend, forgot/reset, password
confirmation, lockout, translated recovery UI, and the phone layout. That pass
used Playwright installed only in the local virtual environment for QA; it is
not a runtime dependency and is not listed in `requirements.txt`.

The Phase 5 record is [docs/PHASE5.md](docs/PHASE5.md). The Phase 6 record,
provider decisions, and remaining stage plan are in
[docs/PHASE6.md](docs/PHASE6.md). Migration upgrade, downgrade, and data
preservation were verified on both SQLite and MySQL; the current migration head
is `e9a1b7c3d5f2`.

---

## 16. Browser Support

- Microsoft Edge (tested)
- Google Chrome (tested)
- Mozilla Firefox
- Safari (modern versions)

The frontend works both when Flask serves it locally and when it is hosted on
GitHub Pages calling a separate HTTPS backend configured through
`foodbridge-api-base`. GitHub Pages sign-in uses a cross-origin session cookie
(`SameSite=None; Secure; Partitioned`). Chromium-based browsers support
partitioned cookies; Firefox and Safari may block third-party cookies by
default, which would prevent the session from persisting from the GitHub Pages
origin. Verify live sign-in in each target browser after deployment.

Use `http://localhost` or HTTPS for geolocation. Opening `index.html` directly
as a `file://` URL is not supported because the application calls the API over
HTTP(S).

---

## 17. Limitations

- **Remember-me is not enabled** — sessions last up to eight hours and can be
  revoked by a password reset, but there is no persistent login option.
- **NGO linking is administrator-only** — an NGO account cannot claim an
  organisation through the public API.
- **Legacy browser data is not migrated** — the old domain `localStorage`
  keys remain untouched and are not imported.
- **Sample data is fictional** — the six NGO partners and seeded donations,
  requests, and volunteers are demonstration data.
- **Built-in translations** — the five languages are maintained by hand inside
  `script.js`; sample names, food names, and NGO names intentionally stay in
  English.
- **Estimated impact** — meals, kilograms, and CO₂e are approximate
  conversions from the stored quantity and unit, intended for demonstration
  rather than audit.
- **Printing depends on the browser** — use the print dialog's preview and
  choose landscape orientation if your browser does not apply the page size
  automatically.
- **Demo geocoding** — donation locations use a built-in Bengaluru lookup with
  small offsets; the map is a stylised local illustration.
- **GPS depends on the browser** — permission may be denied or inaccurate; the
  app falls back to the city centre.
- **Cross-origin deployment needs configuration** — the GitHub Pages frontend
  requires `index.html`'s `foodbridge-api-base` to point at the deployed HTTPS
  API; otherwise sign-in shows a clear configuration message. Firefox/Safari
  third-party cookie blocking may also prevent cross-origin sessions.
- **No image uploads yet** — category artwork is used until a cloud storage
  provider and credentials are approved for Phase 6 Stage 2.
- **Email notifications are basic** — published donations, new requests,
  approvals, rejections, superseded requests, and collection receipts are
  implemented. Real inbox delivery still needs SMTP/Brevo credentials, and
  scheduled pickup reminders, push, and SMS are not implemented. Development
  writes to an outbox.
- **No payments, tax receipts, or audit workflow.**
- **Food safety remains a human responsibility.**

---

## 18. Community Benefits

- **Less food waste** — surplus food is rescued instead of discarded.
- **Faster coordination** — one shared request-and-pickup flow for donors, NGOs, and volunteers.
- **More meals shared** — community kitchens and shelters can find nearby food quickly.
- **Stronger local networks** — NGO connections and volunteer roles build neighbourhood relationships.
- **Dignity and inclusion** — food reaches shared tables through a respectful community process.
- **Awareness** — freshness indicators and food-safety guidance encourage responsible donation.
- **Low barrier to entry** — public browsing needs only a browser, and accounts are free to create.

---

## 19. Acknowledgements

FoodBridge was originally created and is led by **Sharon Rose** as Creator & Lead Developer. Her concept, design direction, and development shaped the platform into the community food-rescue project it is today.

FoodBridge was built as a VTU community project to show how accessible web technology can support local food-rescue efforts. All names, donations, NGOs, and volunteers are fictional sample data.
