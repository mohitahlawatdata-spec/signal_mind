# SignalMind rules

Commands and layout are in `README.md`. Reasons for the main choices are in `docs/decisions.md`.

## Never

- Commit a secret. Real keys go in `.env` locally and in the host's settings when deployed.
- Scrape pages. Use official feeds and APIs only.
- Put source text in the instruction part of a prompt. It is data, in its own marked section.
- Log private data, secrets or source text.

## Modules

Each folder in `backend/src/signalmind/` is a module, and its `__init__.py` says what it owns:
`sources`, `events`, `briefs`, `delivery`, `accounts`, `llm`, `jobs`.

- A change stays in its own module and adds its own migration. If it touches another module's tables
  or public functions, say so in the pull request.
- Import another module only through what its `__init__.py` exports.
- HTTP: a module defines an `APIRouter`, included in `api/app.py`.
- Jobs: a module defines a `procrastinate.Blueprint` in `tasks.py`, listed in `jobs/app.py`. Enqueue
  a job by name, as `tests/test_jobs.py` does.
- Settings: add a typed field to `settings.py`, a line to `.env.example`, and an entry for each service
  that needs it in `render.yaml`. A secret there is `sync: false`, and gets a row in `docs/staging.md`.
- Log at ERROR only what a person should be emailed about; `alerts.py` sends it. Otherwise use WARNING.
- The web app calls the API only through `web/lib/api.ts`, and never the database.

## Database

- Application tables go in the `signalmind` schema (`APP_SCHEMA`), queue tables in `jobs`, and
  nothing in `public`.
- Database code is async. Every migration has a working `downgrade`.
- The previous version runs while a migration is applied, so do not remove or rename what it still uses.
- Staging allows 15 database connections in all, so keep to the pool sizes in `db.py` and `jobs/app.py`.
- Migrations form one line. If another one merged first, point your `down_revision` at it.
- Private data is reached only through `workspace_session`, and shared content and operations records
  are written only through `system_session`. A function that reads private tables takes a
  `WorkspaceSession`. Never switch role or use the login role in application code.
- A new private table extends `PrivateRecord`, refers to other private tables with `same_workspace`,
  and gets row-level security, a policy and grants in its migration, as in the data model migration.
  Add a row for each sample person in `sample_data.py`; `tests/test_isolation.py` then covers it.
- Tables are described in each module's `tables.py`. A new module's tables also go in
  `signalmind/tables.py`. `alembic revision --autogenerate` drafts a migration, without security.
- Anything that touches private data has a test that another workspace cannot read, change or delete it.

## Tests

- Tests use a real PostgreSQL through the `database` or `settings` fixture. If it is not running,
  start it; do not skip the tests.
- Tests never call a live site or a live model. Use recorded responses and a stand-in model.
- Warnings fail the backend tests. Fix the cause.

## Done

`make check` passes, and the pull request shows how each acceptance check was met. Lock files are
committed. A new CI job goes in the `needs` list of `All checks`.
