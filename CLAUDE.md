# SignalMind rules

Commands and layout are in `README.md`. Reasons for the main choices are in `docs/decisions.md`.

## Never

- Commit a secret. Real keys go in `.env` locally and in the host's settings when deployed.
- Scrape pages. Use official feeds and APIs only.
- Put source text in the instruction part of a prompt. It is data, in its own marked section.
- Log private data, secrets or source text.

## Modules

Each folder in `backend/src/signalmind/` is a module, and its `__init__.py` says what it owns:
`sources`, `events`, `briefs`, `delivery`, `accounts`, `llm`, `jobs`, `quality`, `privacy`, `alarms`.

- A change stays in its own module and adds its own migration. If it touches another module's tables
  or public functions, say so in the pull request.
- Import another module only through what its `__init__.py` exports.
- HTTP: a module defines an `APIRouter`, included in `api/app.py`.
- A route that needs a person takes `SignedIn` or `OwnWorkspace` from `signalmind.accounts`, and is
  listed in `ROUTES` in `tests/test_sign_in.py`.
- A route that reaches other people's briefs takes `Reviewer`. A route for a link in an email checks
  its `LinkKey`, changes nothing on GET, and is listed in `OPEN` there with a test of its own.
- Email goes out only through `delivery`: `open_mailer`, with a key that is the same on every try.
- Jobs: a module defines a `procrastinate.Blueprint` called `blueprint` in `tasks.py`, and its name goes
  in `MODULES_WITH_JOBS` in `jobs/app.py`. Enqueue a job by name, as `tests/test_jobs.py` does. A task
  takes its settings and database from `resources(context)`, wraps its work in `recorded_run`, and
  raises `JobFailure` for a failure it understands. It can run twice, so make repeating it harmless.
- Sources: fetch an address only through `sources/fetch.py`. Add a source to `sources/starter.py` only
  after checking its terms, with a row in `docs/source-rights.md`.
- Settings: add a typed field to `settings.py` and a line to `.env.example`. If a deploy cannot start
  without it, add it to each service that needs it in `render.yaml`. A secret gets a row in `docs/staging.md`.
- A new kind of alert gets a guide in `docs/alerts.md`.
- Log at ERROR only what a person should be emailed about; `alerts.py` sends it. Otherwise use WARNING.
- The web app calls the API only through `web/lib/api.ts`, and never the database.
- A web page for signed-in people goes in `web/app/(app)/`, which adds the navigation. Use the
  loading, empty and error states in `components/states.tsx`, and the colours in `globals.css`.
- A rating is recorded only through `rate_event` in `briefs`, whether it comes from email or the web.
- A page shows a brief, or an event from one, only through the functions in `briefs/reading.py`. They leave
  out whatever is not approved and due.
- Topics are the keys in `events/topics.py`, for both events and preferences.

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
- Deleting an account must leave nothing: what is not in a table with a `workspace_id` goes in the
  `delete_account` function. Keep private text out of a job's arguments.
- A new use of personal data, or a new service that gets some, also changes the privacy page.
- Anything that touches private data has a test that another workspace cannot read, change or delete it.

## Model calls

- Call a model only through `signalmind.llm`. Its `__init__.py` says how.
- A task is a name in `llm/catalog.py` and a prompt file in `llm/prompts/` (see its README).
- Source text goes in `data` and a user's own details in `private`, never in a prompt file.
- An output format extends `Answer`. Allow `None` where the source may not say.
- A job that calls a model uses `retry=PauseAtCap(otherwise=...)`, so that it waits at a spending cap.
- Never put text in a span, a batch key or a `usage_record`.

## Events

- Items reach a model or an event only through `events/materials.py`, which obeys source policies.
- Text that a model wrote is never stored as fact on its own word. A claim passes the checks in
  `events/writing.py`, and the database refuses a quote that is not in the version it cites.
- When it is not clear that two items report the same event, they stay apart.

## Briefs

- What goes into a brief is decided only by `compose_brief`. It pads nothing: fewer items, or none, is a
  right answer.
- A sentence that a model wrote for a brief is not backed by quotes. It passes `_usable` in
  `briefs/matching.py` first, and a project match always says what is uncertain.
- Someone's project or profile goes only into a `ranking` call, in `private`.

## Quality

- After changing a prompt, a model, a `RANK_` setting or how items are merged, run `make quality`. Say in the
  pull request what changed, or that only a rehearsal was possible.
- A rehearsal never prints or saves a quality score. Never quote its numbers as quality.
- The labelled set holds only texts with an open licence, listed in its README, and nothing about real readers.
- The weekly report returns totals only: no names, addresses or texts from a workspace.

## Tests

- Tests use a real PostgreSQL through the `database` or `settings` fixture. If it is not running,
  start it; do not skip the tests.
- Tests never call a live site or a live model. Use recorded responses and a stand-in model.
- Warnings fail the backend tests. Fix the cause.

## Done

`make check` passes, and the pull request shows how each acceptance check was met. Lock files are
committed. A new CI job goes in the `needs` list of `All checks`.
