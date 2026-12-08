# Phase 3 — User Authentication

> **Historical note:** This document records Phase 3 as it was implemented.
> Phase 4 connected the frontend to these endpoints and moved domain data into
> the database. Statements below about the frontend being unchanged and still
> using `localStorage` describe Phase 3 only. See [PHASE4.md](PHASE4.md) for
> the integration and [PHASE5.md](PHASE5.md) for the final verification.

Phase 3 adds backend-only authentication to FoodBridge. The existing frontend
is unchanged: `index.html`, `style.css`, `script.js`, and `api.js` are still
served byte-for-byte as before. The frontend continues to use `localStorage`;
connecting it to these endpoints is Phase 4 work.

## Scope

Included:

- A `users` table managed by Flask-Migrate
- Secure password hashing
- Registration, login, logout, and current-user endpoints
- Signed session cookies via Flask-Login
- CSRF protection via Flask-WTF
- Input validation and consistent JSON errors
- An interactive `flask create-user` command
- Automated SQLite and optional MySQL tests

Not included:

- Frontend changes or API integration
- Domain APIs or role-based domain authorization
- Email verification
- Password reset
- Remember-me sessions
- Login rate limiting or account lockout
- Server-side session revocation
- Phase 4 work

## Roles

| Role | Purpose | Public registration |
|---|---|---|
| `donor` | Food donor | Yes, default |
| `ngo` | NGO partner | Yes, but no domain privileges until Phase 4 |
| `volunteer` | Delivery volunteer | Yes, but no domain privileges until Phase 4 |
| `admin` | Platform administrator | No — CLI only |

Phase 3 stores the role and returns it through the user object. It does not
grant any domain privileges based on the role. Phase 4 will add the
account-to-NGO/volunteer linkage, verification, and authorization rules.

## Database

New table: `users`. Existing domain tables are unchanged.

| Column | Type | Rules |
|---|---|---|
| `id` | `INTEGER` | Primary key, auto-increment |
| `email` | `VARCHAR(255)` | Not null, unique, normalized lowercase |
| `password_hash` | `VARCHAR(255)` | Not null, Werkzeug scrypt hash |
| `full_name` | `VARCHAR(120)` | Not null |
| `role` | `VARCHAR(20)` | Not null, default `donor`, constrained to the four roles |
| `is_active` | `BOOLEAN` | Not null, default true |
| `last_login_at` | `DATETIME` | Nullable |
| `created_at` | `DATETIME` | Not null |
| `updated_at` | `DATETIME` | Not null |

Constraints:

- `uq_users_email` — unique email
- `ck_users_role` — `role IN ('donor', 'ngo', 'volunteer', 'admin')`

The migration is additive and revises `4154cb144328`:

```text
ac4223d534ac — add users table
```

No default users or credentials are inserted by the seed command.

## API endpoints

Base path: `/api/v1/auth`

| Method | Path | Authentication | CSRF | Purpose |
|---|---|---|---|---|
| `POST` | `/register` | No | Yes | Create an account |
| `POST` | `/login` | No | Yes | Start a session |
| `POST` | `/logout` | Yes | Yes | End the session |
| `GET` | `/me` | Yes | No | Return the current user |
| `GET` | `/csrf` | No | No | Issue a CSRF token |

### CSRF flow

Unsafe requests (`POST`, `PUT`, `PATCH`, `DELETE`) require a CSRF token. The
token is tied to the signed session cookie.

1. Call `GET /api/v1/auth/csrf`.
2. Send the returned token in the `X-CSRFToken` header on the next unsafe
   request.
3. Login rotates the session and returns a new `csrf_token` in the response.
4. Logout clears the session; fetch a new token before logging in again.

Tokens expire after one hour by default. API responses use
`Cache-Control: no-store`.

### Register

```http
POST /api/v1/auth/register
Content-Type: application/json
X-CSRFToken: <token>
```

```json
{
  "email": "user@example.com",
  "password": "a-long-passphrase1",
  "full_name": "Example User",
  "role": "donor"
}
```

`role` is optional and defaults to `donor`. Public registration accepts
`donor`, `ngo`, and `volunteer`; `admin` is rejected.

Success: `201 Created`

```json
{
  "ok": true,
  "user": {
    "id": 1,
    "email": "user@example.com",
    "full_name": "Example User",
    "role": "donor",
    "is_active": true,
    "created_at": "2026-12-05T10:00:00",
    "last_login_at": null
  }
}
```

Registration does not start a session.

### Login

```http
POST /api/v1/auth/login
Content-Type: application/json
X-CSRFToken: <token>
```

```json
{
  "email": "user@example.com",
  "password": "a-long-passphrase1"
}
```

Success: `200 OK`

```json
{
  "ok": true,
  "user": {
    "id": 1,
    "email": "user@example.com",
    "full_name": "Example User",
    "role": "donor",
    "is_active": true,
    "created_at": "2026-12-05T10:00:00",
    "last_login_at": "2026-12-05T10:05:00"
  },
  "csrf_token": "<new-token>"
}
```

Wrong password, unknown email, and inactive accounts all return the same
generic `401 INVALID_CREDENTIALS` response.

### Logout

```http
POST /api/v1/auth/logout
X-CSRFToken: <token>
```

Success: `200 OK`

```json
{"ok": true, "message": "Logged out."}
```

### Current user

```http
GET /api/v1/auth/me
```

Success: `200 OK`

```json
{
  "ok": true,
  "user": {
    "id": 1,
    "email": "user@example.com",
    "full_name": "Example User",
    "role": "donor",
    "is_active": true,
    "created_at": "2026-12-05T10:00:00",
    "last_login_at": "2026-12-05T10:05:00"
  }
}
```

### CSRF token

```http
GET /api/v1/auth/csrf
```

Success: `200 OK`

```json
{"ok": true, "csrf_token": "<token>"}
```

## Validation

- **Email:** required, valid format, maximum 255 characters, trimmed and
  lowercased.
- **Password:** 12–128 characters, at least one letter and one digit, no
  control characters, and not the same as the email address.
- **Full name:** 2–120 characters, trimmed and whitespace-collapsed, no control
  characters.
- **Role:** `donor`, `ngo`, or `volunteer` for public registration.
- **Request body:** must be a JSON object with
  `Content-Type: application/json`.

Passwords are never trimmed or logged. The public user object never includes
`password_hash`.

## Error format

API errors keep the existing envelope, with an optional `fields` object for
validation errors:

```json
{
  "ok": false,
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Please correct the highlighted fields.",
    "status": 422,
    "fields": {
      "email": "Enter a valid email address."
    }
  }
}
```

Common codes:

| Code | Status | Meaning |
|---|---|---|
| `VALIDATION_ERROR` | 422 | One or more fields are invalid |
| `EMAIL_ALREADY_REGISTERED` | 409 | Email already has an account |
| `INVALID_CREDENTIALS` | 401 | Login failed |
| `UNAUTHORIZED` | 401 | Authentication required |
| `CSRF_TOKEN_INVALID` | 400 | CSRF token missing, expired, or mismatched |
| `INVALID_JSON` | 400 | Body is not a JSON object |
| `UNSUPPORTED_MEDIA_TYPE` | 415 | Body is not `application/json` |

## Sessions and cookies

- Flask-Login signed session cookie named `foodbridge_session`
- `HttpOnly` and `SameSite=Lax`
- `Secure` in production
- Eight-hour sliding lifetime
- `SESSION_PROTECTION = "strong"`
- Session and CSRF token are rotated on login
- Logout clears the session
- Deactivating an account invalidates its existing sessions on the next request
- No passwords or personal data are stored in the cookie

Production requires a strong `SECRET_KEY` in the environment. Development uses
an ephemeral key when one is not configured, so development sessions do not
survive a restart.

## Creating users from the CLI

Public registration cannot create administrators. Use the interactive command:

```powershell
.\.venv\Scripts\python.exe -m flask --app run.py create-user --role admin
```

The command prompts for email, full name, and password. The password is hidden
and must be entered twice. Passwords are never accepted as command-line
arguments, so they do not appear in shell history.

Other roles:

```powershell
.\.venv\Scripts\python.exe -m flask --app run.py create-user --role donor
.\.venv\Scripts\python.exe -m flask --app run.py create-user --role ngo
.\.venv\Scripts\python.exe -m flask --app run.py create-user --role volunteer
```

## Migration and verification

```powershell
# Apply the users table migration
.\.venv\Scripts\python.exe -m flask --app run.py db upgrade

# Confirm there are no pending schema changes
.\.venv\Scripts\python.exe -m flask --app run.py db check

# Show the current revision and tables
.\.venv\Scripts\python.exe -m flask --app run.py db-check
```

Expected revision: `ac4223d534ac`. Expected tables include `users` alongside
the Phase 2 tables.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The normal suite uses in-memory SQLite. When `TEST_MYSQL_URL` is configured,
the optional MySQL tests also run against the `foodbridge_test` database. The
Phase 3 tests cover:

- Password hashing and verification
- User defaults and constraints
- Registration, validation, duplicate emails, and role restrictions
- Login success and generic credential failures
- Inactive-account rejection and session invalidation
- Logout and unauthenticated access
- Cookie flags and production cookie settings
- CSRF token issuance, enforcement, and rotation
- The interactive `create-user` CLI
- MySQL table, Unicode, unique-email, and role-constraint behavior

## Security notes and limitations

- Passwords are hashed with Werkzeug scrypt; plaintext passwords are never
  stored or returned.
- Unknown-email logins perform a dummy hash check to reduce timing differences.
- Login errors do not reveal whether an email is registered.
- Registration returns `409` for an existing email; this is a deliberate
  usability tradeoff.
- There is no rate limiting, account lockout, email verification, password
  reset, remember-me, or server-side session revocation in Phase 3.
- Strong session protection compares request identifiers. If the app runs
  behind a proxy that changes client IP addresses or user agents, review
  `SESSION_PROTECTION` and the proxy headers before production deployment.
- NGO and volunteer accounts have no domain privileges until Phase 4 adds
  verification and linkage.
- In Phase 3, the frontend remained unchanged and was not yet connected to
  these endpoints. Phase 4 completed that integration; see
  [PHASE4.md](PHASE4.md).
