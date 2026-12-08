# Phase 4 — Database-Backed Frontend Integration

> **Phase 5 note:** This document records Phase 4 as it was implemented. Phase 5
> completed and hardened the same integration without schema or API changes.
> See [PHASE5.md](PHASE5.md) for the current verification counts and behavior.

Phase 4 connects the existing FoodBridge interface to the Flask/MySQL
backend. The vintage design, page structure, navigation, responsive layout,
language switcher, certificate, and circular VS loading screen are preserved.
Domain data now lives in the database instead of the browser's
`localStorage`.

## Scope

Included:

- Additive ownership links between accounts and domain records
- Database-backed donation, request, NGO, connection, and volunteer APIs
- Public read access with private fields redacted
- Authentication and authorization for every domain write
- A frontend API client with cookie, CSRF, JSON, and error handling
- A minimal account panel opened from the existing profile chip
- Sign-in, self-registration with automatic sign-in, and sign-out
- Role-aware permission flags and UI guards
- `flask link-ngo` for verified NGO account linking
- Automated API, authorization, validation, and CLI tests
- Browser QA across desktop and mobile layouts

Not included:

- Phase 5 completion work (recorded separately in [PHASE5.md](PHASE5.md))
- New database tables
- Self-service NGO claiming
- Email verification, password reset, login rate limiting, or account lockout
- Remember-me sessions
- Image uploads
- Push, email, or SMS notifications
- Importing or deleting the legacy domain `localStorage` keys

## Database changes

The Phase 4 migration is additive and does not delete or rewrite existing
records.

| Table | Column | Rules |
|---|---|---|
| `donations` | `created_by_id` | Nullable integer, indexed, foreign key to `users.id`, `ON DELETE SET NULL` |
| `ngos` | `user_id` | Nullable integer, unique, foreign key to `users.id`, `ON DELETE SET NULL` |
| `volunteers` | `user_id` | Nullable integer, unique, foreign key to `users.id`, `ON DELETE SET NULL` |

Migration:

```text
b7e4c1a9d2f0 — link domain records to user accounts
revises ac4223d534ac
```

The nullable columns allow seeded and historical rows to remain valid without
an owner. Unique NGO and volunteer links enforce one account per organisation
or volunteer profile. Deleting an account detaches its records rather than
deleting them.

Upgrade, downgrade, and re-upgrade were verified on disposable SQLite and
MySQL databases. Seeded rows and counts survived the downgrade and re-upgrade
unchanged.

## Account linking

### Administrators

Administrators are the community stewards. Public registration cannot create
an admin account. Use the interactive CLI:

```powershell
.\.venv\Scripts\python.exe -m flask --app run.py create-user --role admin
```

### NGO accounts

An NGO account is linked to a partner record only by an administrator after
the organisation has been verified:

```powershell
.\.venv\Scripts\python.exe -m flask --app run.py link-ngo --email ngo@example.com --ngo-id greenplate
```

The command requires:

- an existing account with the `ngo` role
- an existing NGO partner ID
- an NGO that is not already linked to another account
- an account that is not already linked to another NGO

NGO accounts cannot claim an organisation through the public API.

### Volunteer accounts

A signed-in account can create a volunteer profile from the Volunteer
Management page. For non-admin accounts, the new profile is linked to the
creator. Admin-created profiles remain unlinked so the steward can maintain
the seeded roster or create profiles on behalf of volunteers. An account can
have at most one linked volunteer profile.

## Roles and permissions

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

The frontend mirrors these rules with permission flags and friendly guards,
but the backend remains authoritative. Direct API calls that bypass the UI
are still checked.

## API endpoints

Base path: `/api/v1`

### Authentication

| Method | Path | Authentication | CSRF | Purpose |
|---|---|---|---|---|
| `POST` | `/auth/register` | No | Yes | Create a donor, NGO, or volunteer account |
| `POST` | `/auth/login` | No | Yes | Start a session and rotate the CSRF token |
| `POST` | `/auth/logout` | Yes | Yes | End the session |
| `GET` | `/auth/me` | Yes | No | Return the current account; guests receive `401` |
| `GET` | `/auth/csrf` | No | No | Issue a CSRF token |

Registration does not start a session. The frontend signs in immediately
after a successful registration so the user experience remains a single step.

### Donations

| Method | Path | Access | Purpose |
|---|---|---|---|
| `GET` | `/donations` | Public | List donations |
| `GET` | `/donations/<id>` | Public | Read one donation |
| `POST` | `/donations` | Signed in | Create an owned donation |
| `PATCH` | `/donations/<id>` | Owner or admin | Update a donation |
| `DELETE` | `/donations/<id>` | Owner or admin | Delete a donation and its requests |
| `POST` | `/donations/<id>/collect` | Owner, assigned NGO, or admin | Mark a reserved donation collected |

### Requests

| Method | Path | Access | Purpose |
|---|---|---|---|
| `GET` | `/requests` | Public | List requests |
| `GET` | `/requests/<id>` | Public | Read one request |
| `POST` | `/requests` | Linked NGO or admin | Request an available donation |
| `POST` | `/requests/<id>/approve` | Donation owner or admin | Approve and reserve the donation |
| `POST` | `/requests/<id>/reject` | Donation owner or admin | Reject a pending request |
| `POST` | `/requests/<id>/collect` | Donation owner, assigned NGO, or admin | Complete the pickup |

Approving a request reserves the donation and rejects other pending requests
for the same donation.

### NGOs and connections

| Method | Path | Access | Purpose |
|---|---|---|---|
| `GET` | `/ngos` | Public | List NGO partners with permission flags |
| `GET` | `/ngos/<id>` | Public | Read one NGO partner |
| `GET` | `/connections` | Public | List saved community connections |
| `POST` | `/connections` | Admin | Connect an NGO |
| `DELETE` | `/connections/<ngo_id>` | Admin | Disconnect an NGO |

### Volunteers

| Method | Path | Access | Purpose |
|---|---|---|---|
| `GET` | `/volunteers` | Public | List the roster with phone numbers redacted |
| `GET` | `/volunteers/<id>` | Public | Read one profile with permission-aware fields |
| `POST` | `/volunteers` | Signed in | Create a profile linked to the account |
| `PATCH` | `/volunteers/<id>` | Linked owner or admin | Pause or reactivate a profile |

### Health

| Method | Path | Access | Purpose |
|---|---|---|---|
| `GET` | `/health` | Public | Lightweight liveness check |

## Request and response conventions

Successful responses use:

```json
{"ok": true, "donation": {}}
```

Errors use:

```json
{
  "ok": false,
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Please correct the highlighted fields.",
    "status": 422,
    "fields": {"quantity": "Enter a quantity greater than zero."}
  }
}
```

Serialized domain records include a `permissions` object so the interface can
show or hide actions consistently. Permission flags are advisory UI hints;
the server checks every write independently.

### CSRF flow

Unsafe methods (`POST`, `PUT`, `PATCH`, `DELETE`) require a CSRF token.

1. Fetch `GET /api/v1/auth/csrf`.
2. Send the token in the `X-CSRFToken` header.
3. Login rotates the session and returns a new token.
4. `api.js` caches the token and retries once if the server reports
   `CSRF_TOKEN_INVALID`.

### Sessions

- Cookie name: `foodbridge_session`
- `HttpOnly` and `SameSite=Lax`
- `Secure` in production
- Eight-hour sliding lifetime
- Strong session protection
- Session and CSRF token rotate on login
- Logout clears the session

## Validation

- **Donation:** food name, donor name, category, quantity, unit,
  preparation date/time, expiry time, pickup location, contact number, and
  optional description.
  - Preparation date cannot be in the future.
  - Quantity must be greater than zero and at most `999999.99`.
  - Contact numbers must contain 10 to 13 digits.
  - Category and unit must match the supported values.
  - Description is limited to 2000 characters.
- **Request:** donation, NGO, and an optional note of at most 180 characters.
  - The donation must be available.
  - The NGO must exist.
  - A duplicate pending request from the same NGO is rejected.
- **Volunteer:** name, phone, neighbourhood, role, and availability.
  - Phone numbers must contain 10 to 13 digits.
  - Role and availability must match the supported values.
- **Account:** email, password, full name, and role follow the Phase 3 rules.
  - Passwords are 12 to 128 characters with at least one letter and one digit.
  - Public registration accepts `donor`, `ngo`, and `volunteer` only.

## Privacy and redaction

- Public donation responses omit `contact_number`.
- Public volunteer responses omit `phone`.
- A donation contact number is visible to the donor who created the listing,
  an administrator, or the NGO assigned to the donation.
- A volunteer phone number is visible to the linked account and administrators.
- Public reads remain available without an account.
- Every domain write requires authentication.

The legacy browser keys `foodbridge_donations_v1`,
`foodbridge_requests_v1`, `foodbridge_volunteers_v1`, and
`foodbridge_connections_v1` are intentionally left untouched and are not
imported. Only `foodbridge_lang_v1` remains in active use for the language
preference.

## Frontend integration

- `index.html` loads `api.js` before `script.js`.
- `api.js` is a same-origin fetch client covering authentication, CSRF,
  donations, requests, NGOs, connections, and volunteers.
- `script.js` loads domain data from the API on boot, maps snake_case
  responses to the existing camelCase UI state, and performs asynchronous
  mutations with optimistic UI updates where appropriate.
- The profile chip opens a minimal account panel in the existing modal style.
- The panel supports sign-in, registration, sign-out, and linked NGO or
  volunteer notes.
- The request modal offers only the NGO linked to the signed-in NGO account.
- The interface prompts for sign-in when a write requires authentication.
- Account and permission messages are translated in English, Telugu, Kannada,
  Tamil, and Hindi.
- The certificate keeps the existing **Sharon Rose / Community Steward**
  signatory.
- The circular VS loader remains in place and is removed after the
  application is ready.

## Database setup

Apply migrations and seed the sample data:

```powershell
.\.venv\Scripts\python.exe -m flask --app run.py db upgrade
.\.venv\Scripts\python.exe -m flask --app run.py seed
.\.venv\Scripts\python.exe -m flask --app run.py db-check
```

Expected migration head:

```text
b7e4c1a9d2f0
```

`db-check` reports the database dialect, database name, current migration,
tables, new ownership columns, unique links, and foreign-key delete rules.

The seed command is idempotent. It inserts missing sample rows and never
overwrites existing records.

## Testing

Run the full automated suite:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

At the end of Phase 4, the suite contained 95 tests. The normal run uses in-memory SQLite. When
`TEST_MYSQL_URL` is configured, optional MySQL integration tests also run
against a database whose name ends in `_test`.

Phase 4 coverage includes:

- Public reads and field redaction
- Authentication required for every domain write
- Donation create, update, delete, validation, and collection
- Request create, approve, reject, collect, duplicate, and state rules
- NGO connection lifecycle and admin-only access
- Volunteer creation, ownership, and pause/reactivation
- Account-to-donation, account-to-NGO, and account-to-volunteer links
- CSRF enforcement for domain writes
- `flask link-ngo` success and failure cases
- Ownership columns, unique links, and foreign-key behavior

Browser QA was run through the Chrome DevTools Protocol against a disposable
SQLite database. No Playwright dependency was added. At the end of Phase 4, the 125 browser checks
covered:

- The loader, VS emblem, progress, and removal
- Public dashboard, catalogue, filters, nearby map, tracking, and certificate
- Language switching and reload persistence
- Account modal focus, registration, duplicate email, wrong password, and login
- Session persistence and cookie flags
- Donation validation, create, edit, delete, and public redaction
- NGO request creation, duplicate prevention, approval, rejection, and collection
- Admin connection and volunteer actions
- Volunteer profile creation, ownership, and phone redaction
- Mobile navigation, responsive layout, and horizontal overflow
- Uncaught exceptions, console errors, API 5xx responses, and failed requests

## Migration verification

The following were verified on disposable SQLite and MySQL databases:

```powershell
.\.venv\Scripts\python.exe -m flask --app run.py db upgrade ac4223d534ac
.\.venv\Scripts\python.exe -m flask --app run.py db upgrade
.\.venv\Scripts\python.exe -m flask --app run.py db downgrade ac4223d534ac
.\.venv\Scripts\python.exe -m flask --app run.py db upgrade
```

Verified properties:

- `donations.created_by_id` is nullable and indexed
- `ngos.user_id` and `volunteers.user_id` are nullable and unique
- Foreign keys use `ON DELETE SET NULL`
- Existing rows survive downgrade and re-upgrade
- The migration head is `b7e4c1a9d2f0`

## Security notes and limitations

- Passwords are hashed with Werkzeug scrypt and never returned.
- Unknown-email logins perform a dummy hash check to reduce timing differences.
- Login errors do not reveal whether an email is registered.
- Registration returns `409` for an existing email.
- CSRF protection covers every unsafe method.
- There is no email verification, password reset, login rate limiting, account
  lockout, remember-me, or server-side session revocation.
- NGO linking is administrator-only.
- Legacy domain `localStorage` data is not migrated.
- Public donation and volunteer contact details are redacted, but other
  listing and profile fields remain public by design.
- The map uses a stylised local illustration and approximate Bengaluru
  coordinates rather than live geocoding.
- Impact figures are estimates, not an audit trail.
- Food safety remains a human responsibility.
