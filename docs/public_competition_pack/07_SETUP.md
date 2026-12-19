# Local Setup and Execution

## Requirements

- Windows.
- Python 3.14.
- A project virtual environment.
- A configured Python package index or approved local package cache.

The application uses local CSS and JavaScript. No external frontend CDN is
required at runtime.

## Create the environment

Open PowerShell in the project directory:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Review `.env` before use. Never commit it or place real credentials in it.
For local loopback HTTP, keep cookie security disabled. Use secure-cookie
settings only when serving over HTTPS.

## Initialize a local database

```powershell
python -m app.cli init-db
```

`init-db` creates missing tables and fictional demonstration departments
without dropping existing tables or records. It does not create default
privileged accounts.

Create a reviewer or administrator interactively:

```powershell
python -m app.cli create-account --role reviewer
python -m app.cli create-account --role administrator
```

The CLI prompts for passwords through a hidden input and does not accept a
password as a command-line argument.

## Start the application

```powershell
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`.

## Isolated demonstration databases

Tests and browser demonstrations should use isolated temporary SQLite
databases. Set `CAMPUSOS_DATABASE_URL` to a disposable database before running
seeders or migrations.

Do not point test seeders, browser checks, or synthetic fixtures at a shared,
production, or live development database.

## Database migration safety

Alembic migrations are authoritative for existing database schemas.
`create_all()` is not a migration mechanism and cannot be expected to alter
existing table structures. Back up a database before applying a migration.

The current public package does not include a live database or any database
backup.
