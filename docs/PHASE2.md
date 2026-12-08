# Phase 2 — MySQL foundation and seed data

> **Historical note:** This document records Phase 2 as it was implemented.
> Phase 4 connected the frontend to the backend and moved domain data from
> `localStorage` into the database. Statements below about the website still
> using `localStorage` describe Phase 2 only. See [PHASE4.md](PHASE4.md) for
> the integration and [PHASE5.md](PHASE5.md) for the final verification.

Phase 2 connects the existing FoodBridge Flask backend to MySQL and adds the
five domain tables used by the current frontend. The website itself still uses
`localStorage`; no frontend file, REST endpoint, authentication flow, or CORS
setting is changed in this phase.

## Scope

- Dedicated `foodbridge_app` MySQL account with least-privilege grants.
- SQLAlchemy models for NGOs, donations, food requests, volunteers, and NGO
  connections.
- Flask-Migrate schema management. Tables are never created at app startup.
- Idempotent `flask seed` command using the frontend's sample records.
- SQLite model tests plus an optional MySQL integration suite.
- No API, frontend integration, authentication, notifications, certificates,
  language tables, or category tables in this phase.

## Schema

| Table | Primary key | Purpose |
|---|---|---|
| `ngos` | slug, e.g. `greenplate` | NGO partners and their needs |
| `donations` | `FD-####` | Surplus food listings |
| `food_requests` | `RQ-####` | NGO requests linked to donations |
| `volunteers` | `VOL-###` | Volunteer register |
| `ngo_connections` | integer | Saved community–NGO connections |

Important rules:

- Donation status is one of `Available`, `Reserved`, `Collected`.
- Request status is one of `Pending`, `Approved`, `Rejected`, `Collected`.
- Deleting a donation cascades to its requests.
- Deleting an NGO with donations or requests is restricted.
- Deleting an NGO cascades to its connection record.
- Each NGO can have at most one connection record.
- All tables use `utf8mb4`. The collation is `utf8mb4_unicode_ci` so the
  schema runs on both MySQL 8 and MariaDB (used by the free deployment host).
  Existing local databases created earlier retain `utf8mb4_0900_ai_ci`; this
  does not affect application behavior.

The initial migration is
`migrations/versions/4154cb144328_initial_foodbridge_schema.py`.

## One-time MySQL setup

1. Open MySQL Workbench and connect as an administrator (for example
   `root@localhost`).
2. Open `scripts/setup_mysql.sql`.
3. Replace `<GENERATED_APP_PASSWORD>` with the value stored in the local
   `.env` file. Do not save the filled-in SQL file in the repository.
4. Run the script. It creates:
   - `foodbridge`
   - `foodbridge_test`
   - `foodbridge_app@localhost`
   - `foodbridge_app@127.0.0.1`
5. Delete the filled-in SQL file after it succeeds.

The app account is not a MySQL administrator. It has `SELECT`, `INSERT`,
`UPDATE`, `DELETE`, `CREATE`, `ALTER`, `INDEX`, `DROP`, and `REFERENCES` only
on the two FoodBridge databases.

## Apply and verify

From the project root in PowerShell:

```powershell
.\.venv\Scripts\python.exe -m flask --app run.py db-check
.\.venv\Scripts\python.exe -m flask --app run.py db upgrade
.\.venv\Scripts\python.exe -m flask --app run.py db check
.\.venv\Scripts\python.exe -m flask --app run.py seed
```

`flask db-check` prints the server version, database, charset, collation,
current migration, and table list without printing the password.

`flask seed` is idempotent. It inserts only missing sample rows and never
overwrites an existing record:

- 6 NGOs
- 12 donations
- 5 food requests
- 6 volunteers
- 1 GreenPlate connection

Running it a second time should report every record as already present.

## Tests

Normal tests use fast in-memory SQLite and do not require MySQL:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The optional MySQL integration class uses `TEST_MYSQL_URL` and the dedicated
`foodbridge_test` database. It skips if that database is unavailable. The
suite creates and drops only tables inside `foodbridge_test`.

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_phase2_mysql -v
```

## Future schema changes

After changing a model:

```powershell
.\.venv\Scripts\python.exe -m flask --app run.py db migrate -m "describe the change"
.\.venv\Scripts\python.exe -m flask --app run.py db upgrade
.\.venv\Scripts\python.exe -m flask --app run.py db check
```

Review every generated migration before applying it.

## Rollback

For local development only, the initial schema can be removed with:

```powershell
.\.venv\Scripts\python.exe -m flask --app run.py db downgrade base
```

This drops the FoodBridge tables and their data. It does not drop the
databases or the app user.

## Security notes

- `.env` is Git-ignored and contains the local generated secrets.
- Do not commit `.env`, filled-in setup SQL, database dumps, or logs.
- Do not use the MySQL `root` account for the Flask application.
- Never put real passwords in `.env.example`, documentation, tests, or source
  code.
